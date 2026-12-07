"""The `dd godot` commands: DepthDriver's setup steps for Godot projects."""
from __future__ import annotations

from pathlib import Path

from depthdriver.godot.deliver import DEFAULT_DEST, deliver


def cmd_testbed(args) -> int:
    try:
        report = deliver(Path(args.into or "."), args.dest, link=args.link, force=args.force)
    except ValueError as exc:
        print(f"dd godot testbed: {exc}")
        return 2
    for note in report["notes"]:
        print(f"  note: {note}")
    for rel in report["placed"]:
        print(f"  placed:  {rel}")
    for rel in report["updated"]:
        print(f"  updated: {rel}")
    for rel in report["removed"]:
        print(f"  removed: {rel}")
    if report["current"]:
        print(f"  already current: {len(report['current'])} file(s)")
    for rel in report["kept"]:
        print(f"  kept (not part of the testbed): {rel}")
    for line in report["refused"]:
        print(f"  REFUSED: {line}")
    print(f"The testbed is in {report['dest']}: {len(report['placed'])} placed, "
          f"{len(report['updated'])} updated, {len(report['current'])} already current, "
          f"{len(report['removed'])} removed, {len(report['refused'])} refused.")
    if report["refused"]:
        print("Nothing refused was touched. Re-run with --force to replace a refused file.")
        return 1
    print("Open the project in Godot, let it import, then run the testbed's "
          "self_check.tscn scene headless to prove it (see the testbed's README).")
    return 0


def add_parser(sub) -> None:
    p = sub.add_parser("godot", help="set up Godot projects (the portable testbed)")
    inner = p.add_subparsers(dest="godot_cmd", required=True)
    t = inner.add_parser("testbed", help="place the portable Godot testbed in a Godot project "
                                         "(copy or link; safe to re-run)")
    t.add_argument("--into", default=".", help="the Godot project's folder (default: here)")
    t.add_argument("--dest", default=DEFAULT_DEST,
                   help=f"folder name inside the project (default: {DEFAULT_DEST})")
    t.add_argument("--link", action="store_true",
                   help="link the files to DepthDriver's copies instead of copying them, "
                        "where this machine allows")
    t.add_argument("--force", action="store_true",
                   help="replace copies that were changed by hand (or remove refused leftovers)")
    t.set_defaults(fn=cmd_testbed)
