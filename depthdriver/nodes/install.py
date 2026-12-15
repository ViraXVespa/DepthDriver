"""Installing the pinned packs: planned before it is done, reported
as it runs, never unpinned and never silent.

The plan (`plan_install`) is one step per selected pack: clone a
missing pack at its pinned rev, move a checkout that stands at the
wrong rev, copy a pack that ships in this repo, skip a pack already
at its pin, or refuse — by name — a pack that cannot be installed as
recorded (no pinned rev, a folder that is not a git checkout, a
checkout of a different repo). Execution (`run_install`) says every
step as it runs and stops at the first failure.

A pack's own requirements.txt is named, not run: no host record names
ComfyUI's Python, and guessing an interpreter to install into would
be worse than naming the step (the design's installing paragraph in
design/nodes-and-ops.md asks for the run; the record to run it with
does not exist yet).
"""
from __future__ import annotations

import shutil
from pathlib import Path

from depthdriver import REPO_DIR
from depthdriver.nodes.registry import NodesError, run_command


def plan_install(registry: dict[str, dict], installed: dict[str, dict],
                 custom_nodes: Path, workflow: str | None = None,
                 all_packs: bool = False) -> list[dict]:
    """The install plan, one step per selected pack. Selection is the
    registry's word: --workflow takes the packs the registry lists
    for that workflow, --all takes every pack."""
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
            if got is None and not source.is_dir():
                step.update(action="refuse", detail=f"it ships with the DepthDriver repo at "
                            f"{entry['path']}, which this install does not carry — install "
                            "from a DepthDriver checkout")
            elif got is not None:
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


def run_install(steps: list[dict], custom_nodes: Path, runner=run_command, say=print) -> list[str]:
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
