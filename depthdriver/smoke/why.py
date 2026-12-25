"""``dd smoke --why <case>``: why a case reads stale, in plain words.

Coverage can say a case is stale; until now nothing shipped could say
WHY — finding out meant diffing fingerprint payloads against git history
by hand (issue #356, after the two full-size Qwen cases staled on
2026-12-08 and the answer turned out to be a machinery bug, issue #339).

The runner records, with each run, the parts the case's fingerprint is
made of (cases.fingerprint_parts). This read compares the recorded parts
against the case as it stands now and names each part that differs —
with what it was and what it is, and, where git can tell, the commits
that touched the files behind the part since the run. Runs recorded
before parts were kept get an honest answer instead of a guess:
something changed, but that record cannot say which part.

Read-only, no GPU, no generation — the same posture as the coverage read.
"""
from __future__ import annotations

import json
import subprocess

from depthdriver import REPO_DIR

from . import cases as cases_mod
from . import ledger as ledger_mod

# The order parts are reported in: the case's own words first, then what
# it loads, then what is derived from those.
PART_ORDER = ("decl", "scenario", "file", "row", "run", "workflows", "models", "inputs",
              "input_files", "fixtures", "action", "recipe_file", "type_file", "expect",
              "dataset", "driver", "judge")

_JUDGE_PATHS = ["depthdriver/smoke/verdicts.py", "depthdriver/smoke/judgeid.py",
                "depthdriver/smoke/review.py", "depthdriver/smoke/media.py",  # release-check: allow
                "depthdriver/drivers/proportion.py", "depthdriver/drivers/mesh.py",
                "depthdriver/drivers/review.py", "depthdriver/mesh/glb.py",
                "depthdriver/imaging/animqa.py", "depthdriver/imaging/guidecheck.py",
                "depthdriver/imaging/tile.py", "depthdriver/imaging/color.py"]

_DRIVER_PATHS = ["depthdriver/smoke/driverid.py", "depthdriver/drivers/run.py",
                 "depthdriver/comfy/workflows.py", "depthdriver/comfy/client.py",
                 "depthdriver/drivers/review.py", "depthdriver/drivers/backends.py",
                 "depthdriver/data/lora.py", "depthdriver/style/panels.py"]

_DECL_PATHS = ["depthdriver/catalog/smoke.yaml"]
_CATALOG_PATHS = ["workflows/catalog.yaml"]
_ACTIONS_PATHS = ["depthdriver/catalog/actions.yaml"]
_DERIVE_PATHS = ["depthdriver/smoke/cases.py", "depthdriver/smoke/fixtures.py"]
_FIXTURE_PATHS = ["depthdriver/smoke/fixtures.py", "depthdriver/smoke/cases.py"]


def _part_info(case, key: str) -> tuple[str, list[str]]:
    """A part's plain-words name, and the repo files behind it (for the
    commit read). The workflow file's path is the case's own."""
    if key == "decl":
        return ("its declaration in smoke.yaml (size, model steer and the rest of "
                "what the declaration says)", list(_DECL_PATHS))
    if key == "scenario":
        return ("the scenario — the plain words the VL review judges the kept "
                "result against; a rewording re-proves the cases the review "
                "reads, because the standing review was rendered against the "
                "old words (issue #935)", ["depthdriver/smoke/cases.py"])
    if key == "file":
        row = (case.parts.get("row") or {})
        path = f"workflows/{row.get('file')}" if row.get("file") else None
        return ("the workflow file's contents (the saved graph the run fills)",
                [path] if path else [])
    if key == "row":
        return ("the workflow's catalog row (kind, inputs, models, native size)",
                list(_CATALOG_PATHS))
    if key == "run":
        return ("the derived run — the ask, size and fixtures the case runs with",
                list(_DERIVE_PATHS))
    if key == "workflows":
        return ("the workflows the action can pick", list(_CATALOG_PATHS))
    if key == "models":
        return ("the model files those workflows load", list(_CATALOG_PATHS))
    if key == "inputs":
        return ("the declared inputs — the fixtures and files the case is fed",
                list(_DECL_PATHS))
    if key == "input_files":
        paths = [f"workflows/{v.split(':', 1)[1]}"
                 for v in (case.parts.get("inputs") or {}).values()
                 if isinstance(v, str) and v.startswith("workflow-file:")]
        return ("the contents of the workflow files the case feeds as inputs "
                "(the saved graphs an action case hands its run)", paths)
    if key == "fixtures":
        return ("the fixture material the run feeds — the drawn pictures, mask "
                "and mesh the case consumes", list(_FIXTURE_PATHS))
    if key == "action":
        return ("the action's catalog row (what it makes and takes, its job "
                "fields, ops and recipe wiring)", list(_ACTIONS_PATHS))
    if key == "recipe_file":
        run = case.run or {}
        path = (f"depthdriver/templates/project/depthdriver/recipes/"
                f"{run.get('type')}/{run.get('step')}.yaml")
        return ("the recipe file the case's step runs through, in the starter "
                "template the scratch game is copied from", [path])
    if key == "type_file":
        run = case.run or {}
        path = f"depthdriver/templates/project/depthdriver/types/{run.get('type')}.yaml"
        return ("the type file for the case's subject type, in the starter "
                "template the scratch game is copied from", [path])
    if key == "expect":
        return ("what the judge expects, derived from the fixtures", list(_FIXTURE_PATHS))
    if key == "dataset":
        return ("the dataset exporter the case runs (depthdriver/data/dataset.py), "
                "so an edit there re-proves the export",
                ["depthdriver/data/dataset.py"])
    if key == "driver":
        return ("the driver the run travels — the code that turns the saved "
                "workflow into the graph ComfyUI receives, as one hash per "
                "leg of the run path the case's run exercises: the core "
                "(drivers.run's plan and run, the local route's execution, "
                "the fill and the client), and the gated legs the case "
                "carries (the review asker, the panels composition, the "
                "subject-record read); a change to a leg re-proves exactly "
                "the cases whose runs exercise it, because the standing "
                "pass was proved under that leg as it stood then "
                "(issues #1754, #2601)", list(_DRIVER_PATHS))
    if key == "judge":
        return ("the judge that read the result — the verdict and measure code "
                "behind the case's verdict, and, for cases the VL review reads, "
                "the review's workflow, model and contract; a judge change "
                "re-proves the case, because the standing verdict was the old "
                "judge's (issue #717)", list(_JUDGE_PATHS))
    return (key, [])


def diff_parts(recorded: dict, current: dict) -> list[tuple[str, str]]:
    """(part, state) for every part in either record, in report order:
    "changed", "same", "new" (part of the fingerprint now, not recorded
    then) or "gone" (recorded then, no longer part of it)."""
    keys = [k for k in PART_ORDER if k in recorded or k in current]
    keys += sorted((set(recorded) | set(current)) - set(keys))
    out = []
    for key in keys:
        if key not in recorded:
            out.append((key, "new"))
        elif key not in current:
            out.append((key, "gone"))
        elif recorded[key] != current[key]:
            out.append((key, "changed"))
        else:
            out.append((key, "same"))
    return out


def _short(value: object) -> str:
    text = json.dumps(value, sort_keys=True, default=str)
    return text if len(text) <= 140 else text[:137] + "..."


def _leaf_diffs(old: object, new: object, prefix: str = "") -> list[str]:
    """The differences inside one part, leaf by leaf, in plain words:
    'size: [512, 512] -> [1024, 1024]'. Capped — a part that changed
    wholesale says so instead of listing everything."""
    if isinstance(old, dict) and isinstance(new, dict):
        out: list[str] = []
        for key in sorted(set(old) | set(new)):
            name = f"{prefix}{key}"
            if key not in old:
                out.append(f"{name}: not there then, now {_short(new[key])}")
            elif key not in new:
                out.append(f"{name}: was {_short(old[key])}, now gone")
            else:
                out += _leaf_diffs(old[key], new[key], name + ".")
        return out
    if old == new:
        return []
    name = prefix.rstrip(".") or "value"
    if isinstance(old, list) and isinstance(new, list):
        added = [v for v in new if v not in old]
        removed = [v for v in old if v not in new]
        if added or removed:
            bits = []
            if added:
                bits.append(f"added {_short(added)}")
            if removed:
                bits.append(f"removed {_short(removed)}")
            return [f"{name}: " + "; ".join(bits)]
    return [f"{name}: {_short(old)} -> {_short(new)}"]


def _part_detail(key: str, old: object, new: object, state: str) -> list[str]:
    if state == "new":
        return ["this part was not recorded with the run — it joined the "
                "fingerprint after that run was recorded"]
    if state == "gone":
        return ["this part is no longer part of the case's fingerprint"]
    if key == "file":
        return [f"the file's fingerprint was {old}, now {new}"]
    diffs = _leaf_diffs(old, new)
    if len(diffs) > 6:
        return diffs[:6] + [f"...and {len(diffs) - 6} more differences in this part"]
    return diffs or [f"was {_short(old)}, now {_short(new)}"]


def _commits_since(paths: list[str], since: str) -> list[str]:
    """Commits that touched `paths` since `since` (an ISO time), newest
    first, as 'hash date subject' lines — where git can tell. Any trouble
    (no checkout, no git, a timeout) reads as no answer, never an error:
    attribution is a courtesy on top of the part diff, not the diff."""
    if not paths or not since or not (REPO_DIR / ".git").exists():
        return []
    try:
        out = subprocess.run(
            ["git", "-C", str(REPO_DIR), "log", "--format=%h %cs %s",
             f"--since={since}", "--", *paths],
            capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return []
    if out.returncode != 0:
        return []
    return [ln for ln in out.stdout.splitlines() if ln.strip()][:3]


def explain(name: str, doc: dict | None = None, all_cases: list | None = None,
            commits_since=None) -> tuple[str, bool]:
    """The --why read for one case name: (the plain-words answer, whether
    the name resolved to anything). `commits_since` is injectable so the
    tests never depend on this checkout's history."""
    doc = doc if doc is not None else ledger_mod.load()
    all_cases = all_cases if all_cases is not None else cases_mod.derive_cases()
    commits_since = commits_since or _commits_since
    entries = doc.get("cases") or {}
    case = cases_mod.case_by_id(all_cases, name)
    if case is None:
        entry = entries.get(name)
        if entry is None:
            entry = next((e for cid, e in entries.items()
                          if cid.split(":", 1)[-1] == name), None)
        if entry is not None:
            return (f"{name}: no case by that name exists now, but the ledger holds a run "
                    f"from {(entry.get('at') or '?')[:10]} ({entry.get('verdict', '?')}) — "
                    f"the case was renamed or removed after it ran.", True)
        known = ", ".join(c.id for c in all_cases)
        return (f"No smoke case matches '{name}'. Cases are: {known}", False)
    head = f"{case.id} — {case.label}"
    entry = entries.get(case.id)
    if entry is None:
        return (f"{head}\nNever run — there is no recorded run to compare against, "
                f"so nothing can be said about what changed.", True)
    ran = f"last run {(entry.get('at') or '?')[:10]}, {entry.get('verdict', '?')}"
    # The server build the run ran against, when the entry records
    # one (issue #1754): a pass is a fact about a named ComfyUI and
    # its node packs, so the read names them beside the run. Entries
    # recorded before the field existed — and runs whose server
    # stated nothing — carry no build to name, and the line stands
    # as it always has.
    server = entry.get("server")
    if isinstance(server, dict) and server.get("comfyui"):
        ran += f", on ComfyUI {server['comfyui']}"
        packs = server.get("packs")
        if isinstance(packs, list) and packs:
            ran += f" with node packs {', '.join(str(p) for p in packs)}"
    if entry.get("fingerprint") == case.fingerprint:
        return (f"{head}\nUp to date — {ran}, and it tested exactly what the case "
                f"tests now; nothing the case is made of has changed since.", True)
    lines = [head, f"Stale — {ran}, but what the case tests has changed since. What changed:"]
    recorded = entry.get("parts")
    if not isinstance(recorded, dict) or not recorded:
        lines.append("  This run was recorded before the ledger kept the parts of a case's "
                     "fingerprint, so the record can say that something changed but not "
                     "which part. Re-running the case records the parts; from then on "
                     "this read can name them.")
        lines.append(f"  (recorded fingerprint {entry.get('fingerprint')}, "
                     f"now {case.fingerprint})")
        return ("\n".join(lines), True)
    current = cases_mod.fingerprint_parts(case)
    changed: list[str] = []
    same: list[str] = []
    for key, state in diff_parts(recorded, current):
        label, paths = _part_info(case, key)
        if state == "same":
            same.append(label)
            continue
        changed.append(key)
        lines.append(f"  changed: {label}")
        for detail in _part_detail(key, recorded.get(key), current.get(key), state):
            lines.append(f"    {detail}")
        for commit in commits_since(paths, entry.get("at") or ""):
            lines.append(f"    commit {commit}")
    if not changed:
        lines.append("  Every recorded part matches the case as it stands now — so what "
                     "changed is how the fingerprint itself is put together (the case "
                     "machinery), not the case's ingredients.")
    elif same:
        lines.append("  unchanged: " + "; ".join(same))
    return ("\n".join(lines), True)
