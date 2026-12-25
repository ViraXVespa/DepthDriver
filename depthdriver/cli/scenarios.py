"""`dd scenarios`: list, show, find and apply scenario routes.

The same layer as the studio JSON API and the MCP tools
(`depthdriver.catalog.scenarios`): one resolve report behind every surface,
so what the command line prints is what the studio card says.
"""
from __future__ import annotations

import argparse
import json

from depthdriver import NAME
from depthdriver.catalog import scenarios as scenarios_mod
from depthdriver.config.find import GameNotFound, find_game
from depthdriver.config.host import load_host
from depthdriver.config.load import load_game
from depthdriver.core import profiles
from depthdriver.core.store import Layout, Store


def _game(args):
    try:
        root, _how = find_game(getattr(args, "game", None))
    except GameNotFound as exc:
        raise SystemExit(f"{NAME}: {exc}") from None
    return load_game(root)


def _profile():
    return profiles.active(load_host())


def _report_lines(report: dict) -> list[str]:
    lines = [f"{report['scenario']['id']}@{report['scenario']['version']}: {report['label']}"]
    lines.append(f"  {report['makes_words']}")
    for title, rows in (("You have this", report["have"]), ("Would add", report["would_add"]),
                        ("Different version", report["conflicts"]), ("Not available", report["not_available"])):
        for row in rows:
            lines.append(f"  {title}: {row['words']}")
    for kind in report["kinds"]:
        lines.append(f"  {kind['words']}")
    if report["styles"]:
        lines.append(f"  {report['styles']}")
    lines.append(f"  {report['fits']}")
    if report["route_label"]:
        lines.append(f"  {report['route_label']}")
    for problem in report["problems"]:
        lines.append(f"  Problem: {problem}")
    for note in report["notes"]:
        lines.append(f"  Anecdotal: {note.get('text', '')}")
    return lines


def cmd_list(args) -> int:
    game = _game(args)
    found = scenarios_mod.list_scenarios(game.root)
    if getattr(args, "json", False):
        print(json.dumps({"scenarios": [scenarios_mod.scenario_summary(s) for s in found["scenarios"]],
                          "broken": found["broken"]}, indent=1))
        return 0
    for s in found["scenarios"]:
        print(f"{s['id']}@{s['version']} ({s['_source']}): {s['label']}")
    for b in found["broken"]:
        print(f"{b['path']}: {b['problem']}")
    if not found["scenarios"] and not found["broken"]:
        print("No scenarios yet. Scenarios are contributed as files; the shipped catalog is empty for now.")
    return 0


def cmd_show(args) -> int:
    game = _game(args)
    scenario = scenarios_mod.get_scenario(game.root, args.id)
    if scenario is None:
        print(f"{NAME}: no scenario {args.id!r} — see the scenarios DepthDriver can list")
        return 1
    report = scenarios_mod.resolve_scenario(game, scenario, profile=_profile())
    if args.json:
        print(json.dumps({**report, "scenario": scenarios_mod.public_scenario(scenario)}, indent=1))
        return 0
    for line in _report_lines(report):
        print(line)
    return 0


def cmd_find(args) -> int:
    game = _game(args)
    matches = scenarios_mod.find_scenarios(game, args.words, profile=_profile())
    if args.json:
        print(json.dumps({"matches": matches}, indent=1))
        return 0
    if not matches:
        print("No scenario matches those words. Try the words on a scenario card, or start from a type.")
        return 0
    for report in matches:
        for line in _report_lines(report):
            print(line)
    return 0


def cmd_apply(args) -> int:
    game = _game(args)
    scenario = scenarios_mod.get_scenario(game.root, args.id)
    if scenario is None:
        print(f"{NAME}: no scenario {args.id!r} — see the scenarios DepthDriver can list")
        return 1
    if not (args.name or "").strip():
        print(f"{NAME}: say a name for the new subject (--name)")
        return 1
    plan = scenarios_mod.plan_apply(game, scenario, args.name, keep_mine=bool(args.keep_mine))
    if args.dry_run:
        if args.json:
            print(json.dumps(plan, indent=1))
            return 0
        print(f"Would apply {plan['scenario']['id']}@{plan['scenario']['version']}:")
        for f in plan["files"]:
            print(f"  {f['path']}: {f['words']}")
        for c in plan["conflicts"]:
            print(f"  Different version: {c['words']} (keep yours with --keep-mine, or the route is relabelled)")
        for na in plan["not_available"]:
            print(f"  Not available: {na['words']}")
        for row in plan["links_not_made"]:
            print(f"  Link not made: {row['as']} {row['rel']} {row['to']} — {row['reason']}")
        return 0
    store = Store(game, Layout.real(game))
    try:
        result = scenarios_mod.apply_scenario(game, store, scenario, args.name, keep_mine=bool(args.keep_mine))
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.json:
        print(json.dumps(result, indent=1))
        return 0
    print(f"Applied {result['scenario']['id']}@{result['scenario']['version']}:")
    for path in result["files_written"]:
        print(f"  wrote {path}")
    for created in result["created"]:
        print(f"  made {created['type']}/{created['id']}: {created['name']} (from scenario {created['scenario']})")
    for skipped in result["skipped"]:
        print(f"  skipped {skipped['type']}: {skipped['reason']}")
    for row in result["links_not_made"]:
        print(f"  link not made: {row['as']} {row['rel']} {row['to']} — {row['reason']}")
    return 0


def add_parser(sub) -> None:
    p = sub.add_parser("scenarios", help="list, show, find and apply scenario routes")
    p.add_argument("--project", "--game", dest="game")
    inner = p.add_subparsers(dest="scenarios_cmd")
    for name, fn, text in (("list", cmd_list, "list the catalog (the game's tier first, broken files included)"),
                           ("show", cmd_show, "one scenario with its resolve report for this game"),
                           ("find", cmd_find, "up to three matches for the words, with resolve reports"),
                           ("apply", cmd_apply, "apply a scenario: add what is missing, create the subjects")):
        s = inner.add_parser(name, help=text)
        s.add_argument("--project", "--game", dest="game", default=argparse.SUPPRESS)
        s.add_argument("--json", action="store_true", help="print JSON")
        s.set_defaults(fn=fn)
        if name in ("show", "apply"):
            s.add_argument("id", help="the scenario id")
        if name == "find":
            s.add_argument("words", help="the words to match, in quotes")
        if name == "apply":
            s.add_argument("--name", help="name for the first new subject")
            s.add_argument("--dry-run", action="store_true", help="print the files it would write; write nothing")
            s.add_argument("--keep-mine", action="store_true",
                           help="keep this game's differing versions; the route is labelled untested together")
    p.set_defaults(fn=cmd_list)
