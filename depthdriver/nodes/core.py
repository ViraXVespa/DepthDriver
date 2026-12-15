"""The node-pack registry and the three-way read behind `dd nodes`.

Three sources name a pack, and `status` puts them side by side:

- **declared** — each workflow's catalog entry (`nodes:` in
  workflows/catalog.yaml) says which packs it needs and at what rev;
- **pinned** — the shared registry (nodes/packs.yaml) lists each pack
  once, so two workflows cannot pin the same pack differently without
  a visible decision;
- **installed** — the folders under the host's ComfyUI `custom_nodes/`,
  each git checkout read for the rev it actually stands at.

Every disagreement between the three is a named problem on the
report's face. The registry's own shape and its agreement with the
catalog are machine-independent, so `dd check` judges those too
(`registry_problems`); what is installed is this machine's state and
belongs only to the report.

Installing is planned before it is done (`plan_install`): clone a
missing pack at its pinned rev, move a checkout that stands at the
wrong rev, copy a pack that ships in this repo. A pack with no pinned
rev and no shipped folder is refused by name — never unpinned. Every
step is reported as it runs — never silent. A pack's own
requirements.txt is named, not run: no host record names ComfyUI's
Python, and guessing an interpreter to install into would be worse
than naming the step (the design's installing paragraph in
design/nodes-and-ops.md asks for the run; the record to run it with
does not exist yet).
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from depthdriver import REPO_DIR, shared, yamlio
from depthdriver.core import catalog


class NodesError(Exception):
    """A plain-words refusal: the registry cannot be read, or the
    install cannot be planned as asked."""


def registry_path() -> Path:
    return shared("nodes") / "packs.yaml"


def _run(cmd: list[str]) -> tuple[int, str]:
    """The one subprocess seam: (exit code, combined output). Tests
    pass their own runner, so no test clones or checks out for real."""
    done = subprocess.run(cmd, capture_output=True, text=True)
    return done.returncode, (done.stdout + done.stderr).strip()


# ---- the registry -------------------------------------------------------------


def load_registry(path: Path | None = None) -> dict[str, dict]:
    """The registry as {pack name: entry}, entries normalized to the
    full field set (pack, repo, license, rev, path, platform, note,
    workflows). Raises NodesError when the file cannot be read or an
    entry names no pack — a registry that cannot be read is not a
    registry a report can be built on."""
    path = registry_path() if path is None else path
    try:
        doc = yamlio.load(path)
    except (OSError, ValueError) as exc:
        raise NodesError(f"the node pack registry cannot be read: {path}: {exc}") from None
    if not isinstance(doc, dict) or not isinstance(doc.get("packs"), list):
        raise NodesError(f"the node pack registry {path} has no packs list — "
                         "it does not read as a dd.node-packs/1 file")
    out: dict[str, dict] = {}
    for entry in doc["packs"]:
        if not isinstance(entry, dict) or not entry.get("pack"):
            raise NodesError(f"the node pack registry {path} has an entry with no pack name")
        name = str(entry["pack"])
        if name in out:
            raise NodesError(f"the node pack registry {path} lists {name} twice — "
                             "each pack is listed once")
        out[name] = {
            "pack": name,
            "repo": entry.get("repo"),
            "license": entry.get("license"),
            "rev": entry.get("rev"),
            "path": entry.get("path"),
            "platform": entry.get("platform"),
            "note": entry.get("note"),
            "workflows": [str(w) for w in entry.get("workflows") or []],
        }
    return out


def declared_packs() -> dict[str, dict]:
    """The catalog's declarations merged per pack: {pack name: entry}
    with the workflows that declare it. Two workflows pinning one pack
    differently is recorded on the entry (`pin_conflict`) rather than
    silently merged — the registry exists to make that a decision."""
    out: dict[str, dict] = {}
    for w in catalog.workflows():
        for pack in catalog.node_packs(w):
            name = pack.get("pack")
            if not name:
                continue  # a bare class entry declares a class, not a pack
            row = out.setdefault(str(name), {
                "pack": str(name), "repo": None, "license": None, "rev": None,
                "path": None, "platform": None, "workflows": [], "pin_conflict": None})
            row["workflows"].append(w["id"])
            for key in ("repo", "license", "rev", "path", "platform"):
                value = pack.get(key)
                if value is None:
                    continue
                if row[key] is not None and row[key] != value and row["pin_conflict"] is None:
                    row["pin_conflict"] = (key, row[key], value, w["id"])
                row[key] = value if row[key] is None else row[key]
    return out


def registry_problems(path: Path | None = None) -> list[str]:
    """The registry judged on its own and against the catalog — the
    machine-independent half of the status read, shared with
    `dd check`. Install state is not judged here: what a machine has
    installed is its own business, named by `dd nodes status`."""
    path = registry_path() if path is None else path
    try:
        doc = yamlio.load(path)
    except (OSError, ValueError) as exc:
        return [f"node pack registry: cannot be read: {exc}"]
    from depthdriver.config.schema import validate

    problems = [f"node pack registry: {p}"
                for p in validate(doc, "node-packs", "node pack registry")]
    if problems:
        return problems
    try:
        registry = load_registry(path)
    except NodesError as exc:
        return [f"node pack registry: {exc}"]
    declared = declared_packs()
    for name, entry in sorted(registry.items()):
        if name not in declared:
            problems.append(f"node pack {name}: pinned in nodes/packs.yaml "
                            f"(used by {', '.join(entry['workflows']) or 'no workflow'}) "
                            "but no workflow's catalog entry declares it — declare it "
                            "where it is used, or take it out of the registry")
            continue
        want = declared[name]
        if want["pin_conflict"] is not None:
            key, first, second, wid = want["pin_conflict"]
            problems.append(f"node pack {name}: the catalog pins it two ways — {key} "
                            f"{first!r} and {second!r} (workflow {wid}) — one pin must win")
        for key, words in (("repo", "repo"), ("license", "license"), ("rev", "pinned rev")):
            if want[key] is not None and entry[key] != want[key]:
                problems.append(f"node pack {name}: the catalog's {words} is {want[key]!r} "
                                f"but the registry's is {entry[key]!r} — the registry is "
                                "the shared pin; make them agree")
        if sorted(entry["workflows"]) != sorted(want["workflows"]):
            problems.append(f"node pack {name}: the registry says it is used by "
                            f"{', '.join(sorted(entry['workflows'])) or 'no workflow'} but the "
                            f"catalog declares it for {', '.join(sorted(want['workflows']))}")
    for name, want in sorted(declared.items()):
        if name not in registry:
            problems.append(f"node pack {name}: declared by workflow(s) "
                            f"{', '.join(want['workflows'])} in the catalog but missing "
                            "from nodes/packs.yaml — the registry is the shared pin; add it there")
    return problems


# ---- what is installed ----------------------------------------------------------


def _git_rev(folder: Path, runner) -> str | None:
    code, out = runner(["git", "-C", str(folder), "rev-parse", "HEAD"])
    return out.splitlines()[0].strip() if code == 0 and out.strip() else None


def _git_remote(folder: Path, runner) -> str | None:
    code, out = runner(["git", "-C", str(folder), "remote", "get-url", "origin"])
    return out.splitlines()[0].strip() if code == 0 and out.strip() else None


def installed_packs(custom_nodes: Path, runner=_run) -> dict[str, dict]:
    """The folders under custom_nodes/: {folder name: {rev, remote}}.
    rev is None when the folder is not a git checkout — installed, but
    its rev cannot be read, which the report names rather than guesses."""
    out: dict[str, dict] = {}
    if not custom_nodes.is_dir():
        return out
    for folder in sorted(custom_nodes.iterdir(), key=lambda p: p.name):
        if folder.is_dir() and not folder.name.startswith("."):
            out[folder.name] = {"rev": _git_rev(folder, runner),
                                "remote": _git_remote(folder, runner)}
    return out


# ---- the three-way read ---------------------------------------------------------


def status_rows(registry: dict[str, dict], declared: dict[str, dict],
                installed: dict[str, dict] | None) -> list[dict]:
    """One row per pack any source names, with its problems in plain
    words. `installed` is None when no ComfyUI root is named on this
    machine: the installed column then reads as not read, which is a
    note, not a disagreement — the declared/pinned half still reports."""
    rows: list[dict] = []
    names = sorted(set(registry) | set(declared) | set(installed or {}))
    for name in names:
        reg = registry.get(name)
        dec = declared.get(name)
        got = (installed or {}).get(name)
        row: dict = {"pack": name, "registry": reg, "declared": dec,
                     "installed": got, "installed_read": installed is not None,
                     "problems": [], "notes": []}
        pin = reg["rev"] if reg else None
        if reg is None and dec is not None:
            row["problems"].append(
                f"declared by workflow(s) {', '.join(dec['workflows'])} in the catalog "
                "but missing from nodes/packs.yaml — the registry is the shared pin; add it there")
        if dec is None and reg is not None:
            row["problems"].append(
                "pinned in the registry but no workflow's catalog entry declares it — "
                "declare it where it is used, or take it out of the registry")
        if reg is not None and dec is not None:
            if dec["pin_conflict"] is not None:
                key, first, second, wid = dec["pin_conflict"]
                row["problems"].append(
                    f"the catalog pins it two ways — {key} {first!r} and {second!r} "
                    f"(workflow {wid}) — one pin must win")
            for key, words in (("repo", "repo"), ("license", "license"), ("rev", "pinned rev")):
                if dec[key] is not None and reg[key] != dec[key]:
                    row["problems"].append(
                        f"the catalog's {words} is {dec[key]!r} but the registry's is "
                        f"{reg[key]!r} — the registry is the shared pin; make them agree")
            if sorted(reg["workflows"]) != sorted(dec["workflows"]):
                row["problems"].append(
                    f"the registry says it is used by {', '.join(sorted(reg['workflows'])) or 'no workflow'} "
                    f"but the catalog declares it for {', '.join(sorted(dec['workflows']))}")
        if reg is not None and reg["rev"] is None and not reg["path"]:
            row["problems"].append(
                "the registry records no pinned rev for it and it does not ship with "
                "DepthDriver — it cannot be installed until a rev is pinned")
        if installed is None:
            row["notes"].append("installed state not read — the host file names no ComfyUI root")
        elif reg is not None and reg["path"]:
            if got is None:
                row["problems"].append(
                    f"not installed — it ships with DepthDriver in {reg['path']}; "
                    "`dd nodes install` copies it into custom_nodes/")
            else:
                row["notes"].append(
                    f"ships with DepthDriver ({reg['path']}); the copy in custom_nodes/ is the install")
        elif got is None:
            if reg is not None or dec is not None:
                row["problems"].append("not installed in custom_nodes/")
        elif reg is None and dec is None:
            row["problems"].append(
                "installed in custom_nodes/ but neither declared in the catalog nor "
                "pinned in the registry — DepthDriver does not know this pack")
        elif pin is not None:
            if got["rev"] is None:
                row["problems"].append(
                    "installed, but its rev cannot be read — the folder in custom_nodes/ "
                    "is not a git checkout, so it cannot be compared with the pin")
            elif got["rev"] != pin:
                row["problems"].append(
                    f"installed at rev {got['rev']} but the pin is {pin} — "
                    "`dd nodes install` moves the checkout to the pinned rev")
        rows.append(row)
    return rows


def render_status(rows: list[dict], custom_nodes: Path | None) -> str:
    """The status report as printed: one block per pack, disagreements
    on the report's face, and the tally at the end."""
    lines = ["Node packs — declared (the workflows catalog) vs pinned "
             "(nodes/packs.yaml) vs installed (custom_nodes/)"]
    if custom_nodes is None:
        lines.append("Installed state: not read — the host file names no ComfyUI root "
                     "(set [comfy] root in the host file, or run `dd setup`).")
    else:
        lines.append(f"Installed state: read from {custom_nodes}")
    disagreements = 0
    for row in rows:
        reg, dec = row["registry"], row["declared"]
        source = reg or dec or {}
        used_by = (reg or dec)["workflows"] if (reg or dec) else []
        lines.append("")
        lines.append(f"{row['pack']}" + (f" — used by {', '.join(used_by)}" if used_by else ""))
        if source.get("repo"):
            lines.append(f"  repo: {source['repo']}")
        if source.get("license"):
            lines.append(f"  license: {source['license']}")
        if source.get("platform"):
            lines.append(f"  platform: {source['platform']} only")
        if reg is not None:
            lines.append(f"  pinned: {reg['rev'] or 'no rev pinned'}"
                         + (f" (ships in {reg['path']})" if reg["path"] else ""))
        if row["installed"] is not None:
            lines.append(f"  installed: rev {row['installed']['rev'] or 'not readable (not a git checkout)'}")
        elif row["installed_read"]:
            lines.append("  installed: no")
        for note in row["notes"]:
            lines.append(f"  note: {note}")
        for problem in row["problems"]:
            disagreements += 1
            lines.append(f"  DISAGREE: {problem}")
    lines.append("")
    lines.append("Everything agrees" if not disagreements else
                 f"{disagreements} disagreement(s) — each is named above")
    return "\n".join(lines)


# ---- installing -------------------------------------------------------------------


def plan_install(registry: dict[str, dict], installed: dict[str, dict],
                 custom_nodes: Path, workflow: str | None = None,
                 all_packs: bool = False) -> list[dict]:
    """The install plan, one step per selected pack: clone, checkout,
    copy, skip (already at the pin) or refuse (named, never silent).
    Selection is the registry's word: --workflow takes the packs the
    registry lists for that workflow, --all takes every pack."""
    if workflow is not None:
        names = sorted(n for n, e in registry.items() if workflow in e["workflows"])
        if not names:
            raise NodesError(f"no pack in the registry is listed for workflow {workflow!r} — "
                             "`dd nodes status` names the packs and their workflows")
    elif all_packs:
        names = sorted(registry)
    else:
        raise NodesError("name what to install: --workflow <id> or --all")
    steps: list[dict] = []
    for name in names:
        entry = registry[name]
        dest = custom_nodes / name
        got = installed.get(name)
        step: dict = {"pack": name, "dest": dest, "entry": entry}
        if entry["path"]:
            source = REPO_DIR / entry["path"]
            if got is not None:
                step.update(action="skip", detail="already in custom_nodes/ "
                            "(it ships with DepthDriver; the copy there is the install)")
            else:
                step.update(action="copy", source=source,
                            detail=f"copy {entry['path']} into custom_nodes/")
        elif entry["rev"] is None:
            step.update(action="refuse", detail="no pinned rev is recorded for it — "
                        "it cannot be installed until a rev is pinned in nodes/packs.yaml")
        elif got is not None and got["rev"] == entry["rev"]:
            step.update(action="skip", detail=f"already installed at the pinned rev {entry['rev']}")
        elif got is not None:
            if got["rev"] is None:
                step.update(action="refuse", detail="installed, but the folder is not a git "
                            "checkout, so it cannot be moved to the pinned rev — remove the "
                            "folder and install again, or move it by hand")
            elif got["remote"] is not None and got["remote"] != entry["repo"]:
                step.update(action="refuse", detail=f"installed from {got['remote']} but the "
                            f"registry's repo is {entry['repo']} — the checkout there is not "
                            "the pack the registry pins; move it by hand")
            else:
                step.update(action="checkout", detail=f"move the checkout from "
                            f"{got['rev']} to the pinned rev {entry['rev']}")
        else:
            step.update(action="clone", detail=f"clone {entry['repo']} and check out "
                        f"the pinned rev {entry['rev']}")
        steps.append(step)
    return steps


def render_plan(steps: list[dict], custom_nodes: Path) -> str:
    lines = [f"Install plan — into {custom_nodes}:"]
    for step in steps:
        lines.append(f"  {step['pack']}: {step['action']} — {step['detail']}")
    return "\n".join(lines)


def run_install(steps: list[dict], custom_nodes: Path, runner=_run, say=print) -> list[str]:
    """Execute a plan, reporting every step as it runs. Returns the
    problems met; a failed step stops the run (later steps may depend
    on the machine state the failure leaves)."""
    problems: list[str] = []
    for step in steps:
        name, action = step["pack"], step["action"]
        if action == "skip":
            say(f"{name}: skipped — {step['detail']}")
            continue
        if action == "refuse":
            problems.append(f"{name}: refused — {step['detail']}")
            say(f"{name}: REFUSED — {step['detail']}")
            continue
        dest: Path = step["dest"]
        if action == "copy":
            say(f"{name}: copying {step['source']} -> {dest}")
            try:
                shutil.copytree(step["source"], dest)
            except OSError as exc:
                problems.append(f"{name}: the copy failed: {exc}")
                say(f"{name}: FAILED — {exc}")
                break
        elif action == "clone":
            custom_nodes.mkdir(parents=True, exist_ok=True)
            say(f"{name}: cloning {step['entry']['repo']} -> {dest}")
            code, out = runner(["git", "clone", step["entry"]["repo"], str(dest)])
            if code != 0:
                problems.append(f"{name}: git clone failed: {out}")
                say(f"{name}: FAILED — git clone: {out}")
                break
            say(f"{name}: checking out the pinned rev {step['entry']['rev']}")
            code, out = runner(["git", "-C", str(dest), "checkout", step["entry"]["rev"]])
            if code != 0:
                problems.append(f"{name}: git checkout of the pinned rev failed: {out}")
                say(f"{name}: FAILED — git checkout: {out}")
                break
        elif action == "checkout":
            say(f"{name}: fetching {step['entry']['repo']}")
            code, out = runner(["git", "-C", str(dest), "fetch", "origin"])
            if code != 0:
                problems.append(f"{name}: git fetch failed: {out}")
                say(f"{name}: FAILED — git fetch: {out}")
                break
            say(f"{name}: checking out the pinned rev {step['entry']['rev']}")
            code, out = runner(["git", "-C", str(dest), "checkout", step["entry"]["rev"]])
            if code != 0:
                problems.append(f"{name}: git checkout of the pinned rev failed: {out}")
                say(f"{name}: FAILED — git checkout: {out}")
                break
        req = dest / "requirements.txt"
        if req.is_file():
            say(f"{name}: NOTE — this pack ships requirements.txt ({req}). DepthDriver does "
                "not run it: no host record names ComfyUI's Python. Install the requirements "
                f"with ComfyUI's Python: pip install -r {req}")
    return problems
