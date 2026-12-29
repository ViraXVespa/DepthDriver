"""The `dd godot` commands: DepthDriver's setup steps for Godot projects."""
from __future__ import annotations

from pathlib import Path

from depthdriver.godot.deliver import DEFAULT_DEST, deliver
from depthdriver.godot.trial import DEFAULT_DEST as TRIAL_DEST
from depthdriver.godot.trial import build_trial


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


def _print_deliver(report: dict, label: str) -> None:
    for rel in report["placed"]:
        print(f"  placed:  {rel}")
    for rel in report["updated"]:
        print(f"  updated: {rel}")
    for rel in report["removed"]:
        print(f"  removed: {rel}")
    if report["current"]:
        print(f"  {label}: {len(report['current'])} file(s) already current")
    if report["kept"]:
        print(f"  kept ({len(report['kept'])} file(s) that are not {label}'s, left alone)")


def cmd_trial(args) -> int:
    try:
        report = build_trial(Path(args.into or "."), args.dest, link=args.link, force=args.force)
    except ValueError as exc:
        print(f"dd godot trial: {exc}")
        return 2
    dest = args.dest
    for note in report["notes"]:
        print(f"  note: {note}")
    _print_deliver(report["testbed"], "the testbed")
    _print_deliver(report["kit"], "the trial kit")
    for line in report["refused"]:
        print(f"  REFUSED: {line}")
    if report["game_built"]:
        print(f"  built the trial game in {dest}/game (a small DepthDriver game, yours to experiment on)")
    else:
        print(f"  the trial game in {dest}/game was already there — left as it is; "
              "its export and art were refreshed")
    print(f"  exported subjects: {', '.join(report['subjects']) or 'none'}")
    print(f"  art laid out: {len(report['art'])} file(s) under {dest}/art")
    print(f"The trial is in {report['dest']}.")
    if report["refused"]:
        print("Nothing refused was touched. Re-run with --force to replace a refused file.")
        return 1
    print("Open the project in Godot, let it import, then run "
          f"res://{dest}/trial.tscn — or prove it headless with "
          f"res://{dest}/trial_check.tscn (see {dest}/TRIAL.md).")
    print(f"Make it yours: dd studio --game {dest}/game, then re-run this command to refresh.")
    print(f"Remove the trial by deleting the {dest} folder — nothing outside it was touched.")
    return 0


def cmd_import(args) -> int:
    from depthdriver.config.find import GameNotFound, find_game
    from depthdriver.config.load import load_game
    try:
        root, _how = find_game(args.game)
        from depthdriver.studio.backend import Backend

        report = Backend(load_game(root)).godot_import(Path(args.into), args.dest)
    except (GameNotFound, ValueError) as exc:
        print(f"dd godot import: {exc}")
        return 2
    for note in report["notes"]:
        print(f"  note: {note}")
    print(f"Imported {len(report['subjects'])} subject(s), {len(report['files'])} file(s), into {report['dest']}.")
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
    t = inner.add_parser("trial", help="build the self-contained trial in a Godot project: "
                                       "testbed + a small trial game, exported, with its art "
                                       "laid out (safe to re-run; delete the folder to remove it)")
    t.add_argument("--into", default=".", help="the Godot project's folder (default: here)")
    t.add_argument("--dest", default=TRIAL_DEST,
                   help=f"folder name inside the project (default: {TRIAL_DEST})")
    t.add_argument("--link", action="store_true",
                   help="link the placed files to DepthDriver's copies instead of copying them, "
                        "where this machine allows")
    t.add_argument("--force", action="store_true",
                   help="replace copies that were changed by hand (or remove refused leftovers)")
    t.set_defaults(fn=cmd_trial)
    t = inner.add_parser("import", help="copy a project's export and approved files into a Godot project "
                                        "(safe to re-run)")
    t.add_argument("--project", "--game", dest="game")
    t.add_argument("--into", default=".", help="the Godot project's folder (default: here)")
    t.add_argument("--dest", default="dd_content", help="folder name inside the project (default: dd_content)")
    t.set_defaults(fn=cmd_import)
