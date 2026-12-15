"""``dd nodes status`` / ``dd nodes install``: the node-pack report
and the pinned install.

`status` is read-only and reports by default: what each workflow
declares, what the shared registry pins, what is installed under the
host's ComfyUI `custom_nodes/` — and where the three disagree, named
on the report's face. Exit codes: 0 when everything agrees, 1 when
the report names a disagreement, 2 when the report itself cannot be
made (the registry cannot be read).

`install` prints its plan and asks before it touches anything
(--yes answers for it, --dry-run prints the plan and does nothing).
It clones the registry's pinned revs — never unpinned, never silent.
"""
from __future__ import annotations

from pathlib import Path

from depthdriver import NAME
from depthdriver.config.host import load_host
from depthdriver.nodes import core


def _custom_nodes() -> Path | None:
    """The host's ComfyUI custom_nodes/ folder, or None when the host
    file names no ComfyUI root — the installed column then reads as
    not read rather than as empty."""
    root = (load_host().get("comfy") or {}).get("root")
    return Path(root).expanduser() / "custom_nodes" if root else None


def _ask(prompt: str) -> str:
    try:
        return input(prompt).strip()
    except EOFError:
        return ""


def cmd_status(args) -> int:
    try:
        registry = core.load_registry()
    except core.NodesError as exc:
        print(f"{NAME} nodes: {exc}")
        return 2
    custom = _custom_nodes()
    installed = core.installed_packs(custom) if custom is not None else None
    rows = core.status_rows(registry, core.declared_packs(), installed)
    print(core.render_status(rows, custom))
    return 1 if any(row["problems"] for row in rows) else 0


def cmd_install(args) -> int:
    try:
        registry = core.load_registry()
    except core.NodesError as exc:
        print(f"{NAME} nodes: {exc}")
        return 2
    custom = _custom_nodes()
    if custom is None:
        print(f"{NAME} nodes: the host file names no ComfyUI root, so there is no "
              "custom_nodes/ to install into (set [comfy] root in the host file, "
              "or run `dd setup`).")
        return 2
    installed = core.installed_packs(custom)
    try:
        steps = core.plan_install(registry, installed, custom,
                                  workflow=args.workflow, all_packs=args.all)
    except core.NodesError as exc:
        print(f"{NAME} nodes: {exc}")
        return 2
    print(core.render_plan(steps, custom))
    if args.dry_run:
        print("Dry run: nothing was installed.")
        return 0
    if not args.yes and _ask("Install these? [y/N] ").lower() not in ("y", "yes"):
        print("Not installed — the plan above is what `dd nodes install` would do.")
        return 0
    problems = core.run_install(steps, custom)
    for problem in problems:
        print(f"problem: {problem}")
    print("Install finished" if not problems else
          f"Install stopped with {len(problems)} problem(s) — each is named above")
    return 1 if problems else 0


def add_parser(sub) -> None:
    s = sub.add_parser("nodes", help="the ComfyUI node packs: what the workflows declare, "
                                     "what the registry pins, what is installed — and installing the pinned revs")
    ns = s.add_subparsers(dest="nodes_cmd", required=True)
    st = ns.add_parser("status", help="report declared vs pinned vs installed node packs (read only)")
    st.set_defaults(fn=cmd_status)
    ins = ns.add_parser("install", help="clone the registry's pinned revs into ComfyUI's "
                                        "custom_nodes/ (prints the plan and asks first)")
    ins.add_argument("--workflow", help="install the packs this catalog workflow uses")
    ins.add_argument("--all", action="store_true", help="install every pack in the registry")
    ins.add_argument("--yes", action="store_true", help="answer yes to the confirmation")
    ins.add_argument("--dry-run", action="store_true", help="print the plan and do nothing")
    ins.set_defaults(fn=cmd_install)
