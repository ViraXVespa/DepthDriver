"""Recreate the known-verdict mesh set from the repo's records (#945).

The manifest (tools/meshset/manifest.yaml) is the contract; the set
home beside the smoke ledger holds the only copies of the meshes.
The manifest always knew how to verify a home — this tool is the
other direction: what a clean machine needs to produce one, and the
proof that the deterministic half of that production is exact.

What recreation takes, per entry:

  case entries    a live re-run of the entry's case under the ask
                  its recreation record carries (harvest records
                  the enrolled run's full request and its inputs'
                  store paths and hashes at enrolment) — a
                  generation act on the machine that serves
                  ComfyUI, recorded on issue #945. No file
                  operation here recreates one, and this tool never
                  copies a case mesh and calls it recreated.
  constructions   a rebuild: construct.py's deterministic edits over
                  the base entry's mesh, stated by the entry's
                  own source (recipe, base, side — or, in the corpus
                  v2 variant form, the stated construction factor
                  over the base, #945). The rebuild is
                  exact — the written mesh must carry the manifest's
                  sha256 and read back its enrolment measurements.

Two verbs:

  plan    state, per entry, the recreation step and whether the
          record states it — from repo contents alone. A case
          entry with no recreation record, a record whose ask the
          enrolled run never recorded, a case that no longer
          derives, a construction whose base chain does not
          resolve: named, never passed over.
  build   execute the deterministic half: rebuild every
          construction entry into a clean home from a standing
          home's bases, in dependency order (a construction over a
          construction builds over the recreated base), verifying
          each against the manifest as it lands. Case entries are
          reported as owed-live, their meshes absent from the
          built home by design.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from depthdriver.smoke import cases as cases_mod  # noqa: E402
from tools.meshset import construct as construct_mod  # noqa: E402
from tools.meshset import setlib  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST = REPO / "tools" / "meshset" / "manifest.yaml"


def _references_of(entry: dict) -> list[dict]:
    if entry.get("references") is not None:
        return entry["references"]
    if entry.get("reference"):
        return [{"path": entry["reference"]}]
    return []


def _order(doc: dict) -> list[dict]:
    """The manifest's entries with every base before its constructions."""
    by_id = {e.get("id"): e for e in doc.get("entries") or []}
    out: list[dict] = []
    seen: set[str] = set()

    def visit(entry: dict) -> None:
        eid = entry.get("id")
        if eid in seen:
            return
        seen.add(eid)
        base = (entry.get("source") or {}).get("base")
        if base and base in by_id:
            visit(by_id[base])
        out.append(entry)

    for entry in doc.get("entries") or []:
        visit(entry)
    return out


def plan_rows(doc: dict, case_ids: set[str] | None = None) -> list[dict]:
    """Per entry: the recreation step and its readiness, judged from
    the record alone. `case_ids` is the set of case ids the repo
    still derives (the caller reads it from the case derivation);
    None skips that one check."""
    ids = {e.get("id") for e in doc.get("entries") or []}
    rows: list[dict] = []
    for entry in doc.get("entries") or []:
        source = entry.get("source") or {}
        recipe = source.get("recipe")
        problems: list[str] = []
        if recipe:
            mode = "construct"
            if recipe not in construct_mod.RECIPES:
                problems.append(f"recipe {recipe!r} is not a construction recipe")
            base = source.get("base")
            if not base:
                problems.append("the construction names no base entry")
            elif base not in ids:
                problems.append(f"base {base!r} is not in the set")
            if recipe == "proportion_break" and not entry.get("gates"):
                problems.append("proportion_break carries no gates to break against")
        elif source.get("constructed") == "good-variant":
            mode = "construct"
            base = source.get("base")
            if not base:
                problems.append("the variant construction names no base entry")
            elif base not in ids:
                problems.append(f"base {base!r} is not in the set")
            factor = source.get("construction_factor")
            if (not isinstance(factor, (int, float))
                    or isinstance(factor, bool) or factor <= 0):
                problems.append("the variant construction states no "
                                "construction factor")
        else:
            mode = "rerun"
            case_id = source.get("case")
            if not case_id:
                problems.append("the entry names no source case")
            elif case_ids is not None and case_id not in case_ids:
                problems.append(f"its case {case_id} no longer derives")
            rec = entry.get("recreation")
            if rec is None:
                problems.append("carries no recreation record — its "
                                "recreation is not stated")
            else:
                problems.extend(setlib.recreation_problems(entry))
                if rec.get("ask") is None:
                    problems.append("the enrolled run recorded no ask — "
                                    "recreation owes a re-enrolment")
        rows.append({"id": entry.get("id"), "mode": mode,
                     "ready": not problems, "problems": problems})
    return rows


def build(doc: dict, from_home: Path, home: Path) -> tuple[list[str], list[str]]:
    """Rebuild the set's constructions into a clean home. Returns
    (problems, owed): the verification failures, and the case entries
    whose recreation is a live re-run this tool does not perform.
    A base standing in the target home (itself recreated) is built
    over in preference to the standing home's copy; a base read from
    the standing home is verified against the manifest first — a
    stale base is named, never silently built on."""
    by_id = {e.get("id"): e for e in doc.get("entries") or []}
    problems: list[str] = []
    owed: list[str] = []
    for entry in _order(doc):
        source = entry.get("source") or {}
        if (not source.get("recipe")
                and source.get("constructed") != "good-variant"):
            owed.append(entry["id"])
            continue
        base = by_id.get(source.get("base") or "")
        if base is None:
            problems.append(f"{entry['id']}: base {source.get('base')!r} "
                            f"is not in the set")
            continue
        recreated_base = home / base["mesh"]
        standing_base = from_home / base["mesh"]
        if recreated_base.is_file():
            base_mesh = recreated_base
        elif standing_base.is_file():
            problems.extend(setlib.verify_entry(base, from_home))
            base_mesh = standing_base
        else:
            problems.append(f"{entry['id']}: base {base['id']}'s mesh stands "
                            f"in neither home")
            continue
        for ref in _references_of(entry):
            src = from_home / ref["path"]
            if src.is_file():
                (home / ref["path"]).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, home / ref["path"])
            else:
                problems.append(f"{entry['id']}: reference {ref['path']} is "
                                f"not in the standing home")
        kw: dict = {}
        builder = source.get("recipe")
        if builder == "limb_removed":
            kw["side"] = source.get("side", "right")
        if builder == "proportion_break":
            kw["gates"] = base.get("gates")
        if builder is None:
            builder = "head_scaled"
            kw["factor"] = float(source["construction_factor"])
        (home / "meshes").mkdir(parents=True, exist_ok=True)
        construct_mod.build(builder, base_mesh,
                            home / entry["mesh"], **kw)
        problems.extend(setlib.verify_entry(entry, home))
    return problems, owed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="meshset-recreate",
                                     description=__doc__)
    sub = parser.add_subparsers(dest="verb", required=True)

    p = sub.add_parser("plan")
    p.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)

    p = sub.add_parser("build")
    p.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    p.add_argument("--from-home", type=Path, required=True,
                   help="the standing set home the bases are read from")
    p.add_argument("--home", type=Path, required=True,
                   help="the clean home to build the constructions into")

    args = parser.parse_args(argv)
    doc = setlib.load_manifest(args.manifest)
    if args.verb == "plan":
        case_ids = {c.id for c in cases_mod.derive_cases()}
        rows = plan_rows(doc, case_ids)
        unready = 0
        for row in rows:
            if row["ready"]:
                print(f"{row['id']}: {row['mode']} — ready")
            else:
                unready += 1
                for problem in row["problems"]:
                    print(f"{row['id']}: {row['mode']} — NOT READY: {problem}")
        print(f"{len(rows)} entries, {unready} not ready")
        return 1 if unready else 0
    if args.verb == "build":
        problems, owed = build(doc, args.from_home, args.home)
        for entry_id in owed:
            print(f"{entry_id}: owed-live — a case entry's recreation is "
                  f"its re-run, not a copy")
        for problem in problems:
            print("PROBLEM:", problem)
        print(f"{len(doc.get('entries') or [])} entries, "
              f"{len(owed)} owed-live, {len(problems)} problems")
        return 1 if problems else 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
