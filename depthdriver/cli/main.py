"""The `dd` command: init, check, doctor, migrate, types-drift, profiles, studio, build-list, skills, status, run, run-answer, keyset, img, clip, mesh, ops, data, mcp, scenarios, smoke, bench, sizes, golden, ingest, video, audio, glyphs, brand, godot, setup, nodes, telemetry, version."""
from __future__ import annotations

import argparse
import json
import importlib.util
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from depthdriver import CONFIG_NAME, NAME, PKG_DIR, REPO_DIR, __version__
from depthdriver.config.find import GameNotFound, find_game
from depthdriver.config.host import host_path, load_host, physical_file, who, write_template
from depthdriver.config.load import load_game
from depthdriver.config.uses import effective_uses
from depthdriver.config.schema import validate
from depthdriver.core import buildlist, catalog, profiles, skills as skills_mod
from depthdriver.core.check import run_check
from depthdriver.core.status import Status
from depthdriver.core.store import Layout, Store

TEMPLATE_DIR = PKG_DIR / "templates" / "project"


def _game(args) -> "object":
    try:
        root, how = find_game(getattr(args, "game", None))
    except GameNotFound as exc:
        raise SystemExit(f"{NAME}: {exc}") from None
    return load_game(root), how


# ---- init ---------------------------------------------------------------------------
def _yaml_block(lines: list[str], key: str) -> tuple[int, int] | None:
    """Where a top-level `key:` block ends in a block-style YAML text, and
    how deep its entries sit: (line index to insert at, entry indent).
    None when the key has no block of its own."""
    import re

    start = None
    for i, line in enumerate(lines):
        if re.fullmatch(rf"{re.escape(key)}:\s*(#.*)?", line):
            start = i
            break
    if start is None:
        return None
    indent = 2
    last = start
    for i in range(start + 1, len(lines)):
        line = lines[i]
        if not line.strip():
            continue
        if line[0].isspace() or line.startswith("#"):
            if last == start and line[0].isspace():
                indent = len(line) - len(line.lstrip())
            last = i
        else:
            break
    return last + 1, indent


def _yaml_fragment(entries: dict, indent: int) -> list[str]:
    """Starter entries as block-style YAML lines at the given indent, in
    the shape the shipped checks.yaml itself uses."""
    from depthdriver import yamlio

    pad = " " * indent
    out: list[str] = []
    for name, doc in entries.items():
        for line in yamlio.dumps({name: doc}).splitlines():
            out.append(pad + line if line.strip() else line)
    return out


def _starter_scenario_lines(game) -> list[str]:
    """Generate the game's starter scenarios from its configuration and
    say, in plain words, what was written and what was defaulted (issue
    #1935). One starter per type the game is set up to make, written into
    the game's own scenario tier; a file that already stands is the
    game's own and is never overwritten, so a re-run of setup fills in
    only the starters of types picked since. The style default is named
    whenever it is taken: no pack named in the config, or a named pack
    DepthDriver cannot find, leaves the starters written for any pack."""
    from depthdriver.catalog import scenarios as scenarios_mod

    report = scenarios_mod.write_starters(game)
    lines: list[str] = []
    for skip in report["skipped"]:
        for problem in skip["problems"]:
            lines.append(f"  problem: starter scenario {skip['id']!r} was not written: {problem}")
    if report["written"]:
        lines.append(f"Starter scenarios: wrote {len(report['written'])} "
                     f"({', '.join(report['written'])}) in depthdriver/scenarios/ — one for each "
                     "type this project is set up to make. They are yours: edit them freely; "
                     "setup never overwrites one that stands.")
        if report["pack"]:
            lines.append(f"They are written for the style pack your config names ({report['pack']}).")
        elif report["pack_missing"]:
            named = str((game.config.get("style") or {}).get("pack") or "")
            lines.append(f"Your config names the style pack {named!r}, which DepthDriver cannot "
                         "find, so the starters are written to work with any style pack.")
        else:
            lines.append("No style pack is named in your config, so the starters are written "
                         "to work with any style pack.")
    elif report["kept"] and not report["skipped"]:
        lines.append("Starter scenarios: every type this project is set up to make already has "
                     "one standing; nothing was overwritten.")
    return lines


def _add_missing_starter_checks(dest: Path) -> list[str]:
    """Bring an existing game's checklist file up to the starter's: the
    roles the starter ships that the game lacks are added to its
    style/checks.yaml, with any fix-library entries those roles name —
    and nothing the game already has is touched. This is the update
    path for a game made before a role landed (issue #950): its fill
    pipeline refuses until the role is there, and adding files alone
    never brought it, because the file itself already exists. The
    game's own text is preserved — the new entries are spliced into
    its blocks, and the result is parsed and validated before it is
    written; a file whose layout is not the starter's block style is
    left exactly as it was, with the gap named. Returns the lines to
    report; empty when the game is already current."""
    import yaml

    from depthdriver import yamlio
    from depthdriver.config.schema import validate

    rel = "depthdriver/style/checks.yaml"
    path = dest / "depthdriver" / "style" / "checks.yaml"
    starter_path = TEMPLATE_DIR / "depthdriver" / "style" / "checks.yaml"
    if not path.is_file() or not starter_path.is_file():
        return []
    game_doc = yamlio.load(path)
    starter_doc = yamlio.load(starter_path)
    if not isinstance(game_doc, dict) or not isinstance(starter_doc, dict):
        return []
    game_roles = game_doc.get("roles") or {}
    starter_roles = starter_doc.get("roles") or {}
    missing = {name: starter_roles[name] for name in starter_roles if name not in game_roles}
    if not missing:
        return []
    game_fixes = game_doc.get("fix_library") or {}
    starter_fixes = starter_doc.get("fix_library") or {}
    wanted = {row.get("id") for role in missing.values() for row in role.get("checks") or []}
    fixes = {fid: starter_fixes[fid] for fid in sorted(wanted)
             if fid not in game_fixes and fid in starter_fixes}

    lines = path.read_text(encoding="utf-8").split("\n")
    splices: list[tuple[int, list[str]]] = []
    for key, entries in (("fix_library", fixes), ("roles", missing)):
        if not entries:
            continue
        span = _yaml_block(lines, key)
        if span is None and game_doc.get(key):
            return [f"{rel}: its {key} section is not in the starter's block style, "
                    f"so the starter roles it is missing ({', '.join(missing)}) were "
                    f"not added — the file was left unchanged"]
        if span is None:
            at = len(lines) - 1 if lines and lines[-1] == "" else len(lines)
            splices.append((at, [key + ":"] + _yaml_fragment(entries, 2)))
        else:
            at, indent = span
            splices.append((at, _yaml_fragment(entries, indent)))
    for at, fragment in sorted(splices, key=lambda s: s[0], reverse=True):
        lines[at:at] = fragment
    doc = yaml.safe_load("\n".join(lines))
    kept = (isinstance(doc, dict)
            and all((doc.get("roles") or {}).get(name) == role
                    for name, role in game_roles.items())
            and all((doc.get("roles") or {}).get(name) == role
                    for name, role in missing.items())
            and all((doc.get("fix_library") or {}).get(fid) == entry
                    for fid, entry in fixes.items())
            and not validate(doc, "checks", path.name))
    if not kept:
        return [f"{rel}: the starter roles it is missing ({', '.join(missing)}) "
                f"could not be added without disturbing what it already holds — "
                f"the file was left unchanged"]
    path.write_text("\n".join(lines), encoding="utf-8")
    line = (f"Added the starter's checklist role(s) to {rel}: "
            f"{', '.join(missing)} (the project predates them; its own roles "
            f"and fixes were not touched)")
    if fixes:
        line += f"; with the fix-library entries they name: {', '.join(fixes)}"
    return [line]


def _blocks_of(text: str, marker: str) -> tuple[list[str], list[list[str]]]:
    """Split a template file into its head (everything before the first
    entry) and its entry blocks, each starting at a line with `marker`.
    Comment and blank lines travel with the block they follow, so a
    dropped block never eats the file's head or another entry's text."""
    head: list[str] = []
    blocks: list[list[str]] = []
    cur: list[str] | None = None
    for line in text.split("\n"):
        if line.startswith(marker):
            cur = [line]
            blocks.append(cur)
        elif cur is None:
            head.append(line)
        else:
            cur.append(line)
    return head, blocks


def _filter_relations(text: str, keep: set[str]) -> str:
    """Trim the starter relations to the types an init picked (issue
    #1776): each relation's from/to lists keep only the picked types,
    and a relation left with an empty side is dropped whole. Done as
    text surgery so the file's teaching comments survive."""
    head, blocks = _blocks_of(text, "- id: ")
    out = list(head)
    for block in blocks:
        new_block, sides = [], []
        for line in block:
            if line.startswith(("  from: [", "  to: [")):
                inner = line[line.index("[") + 1:line.rindex("]")]
                names = [n.strip() for n in inner.split(",") if n.strip() in keep]
                sides.append(names)
                new_block.append(line[:line.index("[") + 1] + ", ".join(names) + "]")
            else:
                new_block.append(line)
        if len(sides) == 2 and all(sides):
            out.extend(new_block)
    return "\n".join(out)


def _filter_streams(text: str, keep: set[str]) -> str:
    """Trim the starter streams to the types an init picked (issue
    #1776): each stream's homes keep only the picked types (plus the
    `all` homes, which name no type), and a stream left with no homes
    is dropped whole. Text surgery, as in _filter_relations."""
    import re

    entry = re.compile(r"^      ([a-z0-9_-]+):")
    head, blocks = _blocks_of(text, "  - id: ")
    out = list(head)
    for block in blocks:
        new_block, had_entry, kept_entry = [], False, False
        for line in block:
            m = entry.match(line)
            if m:
                had_entry = True
                if m.group(1) == "all" or m.group(1) in keep:
                    kept_entry = True
                    new_block.append(line)
            else:
                new_block.append(line)
        if kept_entry or not had_entry:
            out.extend(new_block)
    return "\n".join(out)


def _walk_answers(args) -> dict:
    """The given answers a walkthrough run stands on: the --answers
    file (a flat TOML table) under any --set overrides."""
    given: dict = {}
    if getattr(args, "answers", None):
        import tomllib
        with open(args.answers, "rb") as fh:
            given.update(tomllib.load(fh))
    for entry in getattr(args, "set_answers", None) or []:
        key, sep, raw = entry.partition("=")
        if not sep:
            from depthdriver.cli.init_walk import WalkError
            raise WalkError(f"--set takes <question>=<answer> (got {entry!r})")
        given[key.strip()] = raw
    return given


def _cmd_init_walk(args, dest: Path) -> int | None:
    """The walkthrough form of `dd init` (issue #1783): resolve the
    tree over the given answers, then hand the resolved set to the
    ordinary scaffold with the patch standing on args. Returns None
    when no walkthrough flag stands — the flags-only form runs."""
    from depthdriver.cli import init_walk

    if not (getattr(args, "walk", False) or getattr(args, "answers", None)
            or getattr(args, "set_answers", None) or getattr(args, "ask", False)):
        return None
    try:
        given = _walk_answers(args)
        if getattr(args, "walk", False):
            def ask(q, default):
                shown = "" if default in (None, "", ()) else f" [{default}]"
                return input(f"{q.prompt}{shown}: ")
            resolved = init_walk.walk_interactive(ask)
        else:
            resolved = init_walk.resolve(given)
    except init_walk.WalkError as exc:
        print(f"dd init: {exc}")
        return 2
    except (OSError, EOFError) as exc:
        print(f"dd init: the walkthrough could not run: {exc}")
        return 2
    if getattr(args, "ask", False):
        open_qs = [q for q in init_walk.QUESTIONS
                   if resolved.how.get(q.id) == "defaulted"]
        for q in open_qs:
            print(f"open: {q.id} — {q.prompt} (default: {q.default!r})")
        if not open_qs:
            print("open: nothing — the given answers settle the whole tree")
        return 0
    answers = resolved.answers
    if answers.get("name"):
        args.name = answers["name"]
    if answers.get("types"):
        args.types = list(answers["types"])
    if answers.get("host") is False:
        args.no_host = True
    args.walk_resolved = resolved
    return None


def cmd_init(args) -> int:
    dest = Path(args.path or ".").resolve()
    walk_rc = _cmd_init_walk(args, dest)
    if walk_rc is not None:
        return walk_rc
    name = args.name or dest.name
    if args.types:
        args.types = [t for part in args.types for t in part.split(",") if t]
        unknown = sorted(set(args.types) - {f.stem for f in (TEMPLATE_DIR / "depthdriver" / "types").glob("*.yaml")})
        if unknown:
            print("No starter type called: " + ", ".join(unknown))
            return 2
    if (dest / CONFIG_NAME).exists() and not args.force:
        print(f"{dest / CONFIG_NAME} already exists. Nothing changed (use --force to add missing starter files and checklist roles).")
        return 1
    made = []
    for src in sorted(TEMPLATE_DIR.rglob("*")):
        if src.is_dir():
            continue
        rel = src.relative_to(TEMPLATE_DIR)
        if args.types and rel.parts[:2] == ("depthdriver", "types") and src.stem not in args.types:
            continue
        if args.types and rel.parts[:2] == ("depthdriver", "recipes") and rel.parts[2] not in args.types:
            continue
        out = dest / rel
        if out.exists():
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        text = src.read_text(encoding="utf-8")
        if args.types and rel.as_posix() == "depthdriver/relations.yaml":
            text = _filter_relations(text, set(args.types))
        if args.types and rel.as_posix() == "depthdriver/streams.yaml":
            text = _filter_streams(text, set(args.types))
        if rel.as_posix() == CONFIG_NAME:
            # The name lands inside a TOML string, so the quoted
            # placeholder is what gets replaced: json.dumps is a valid
            # TOML basic string, and a name carrying a quote, a backslash
            # or a newline can no longer break the file it names (issue
            # #1869). The placeholder stays quoted in the template, which
            # is itself read as a game and must parse as it ships.
            text = text.replace('"{name}"', json.dumps(name))
            # The project's fixed identity (#1959): minted here, at
            # setup, and written once — init never rewrites a file that
            # already stands, so the id a project is set up with is the
            # id it keeps. Records are stamped with this id, not the
            # display name, so a rename never moves a record to another
            # project. The random tail keeps two projects that share a
            # display name from sharing an identity.
            import re
            import secrets

            from depthdriver.core.store import slug

            try:
                stem = slug(name)
            except ValueError:
                stem = "game"  # a name with no ASCII letters to slug: the token alone carries the identity
            pid = f"{stem}-{secrets.token_hex(4)}"
            text, placed = re.subn(r"^name = .*$",
                                   lambda m: m.group(0) + f"\nid = {json.dumps(pid)}",
                                   text, count=1, flags=re.M)
            if not placed:  # the template's name line moved; the schema line is the anchor left
                text = re.sub(r"^schema = .*$",
                              lambda m: m.group(0) + f"\nid = {json.dumps(pid)}",
                              text, count=1, flags=re.M)
            if args.types:
                import re
                text = re.sub(r"^order = .*$", "order = " + json.dumps(list(args.types)), text, count=1, flags=re.M)
                # Drop the style sections of types this init did not pick,
                # whatever their shape (mode, prompt, negative, comments):
                # a section naming an absent type is a load problem.
                text = re.sub(r"\[style\.types\.([a-z0-9_-]+)\]\n(?:(?:[a-z_]+ = .*|#.*)\n)+\n",
                              lambda m: m.group(0) if m.group(1) in args.types else "", text)
            walk_resolved = getattr(args, "walk_resolved", None)
            if walk_resolved is not None:
                from depthdriver.cli.init_walk import apply_walkthrough
                text = apply_walkthrough(text, walk_resolved)
        out.write_text(text, encoding="utf-8")
        made.append(rel.as_posix())
    if CONFIG_NAME in made:
        # The written config must parse before init calls itself done:
        # a scaffold that only fails on the game's first `dd check`
        # sends its owner hunting a syntax error init made (issue #1869).
        import tomllib

        try:
            with open(dest / CONFIG_NAME, "rb") as fh:
                tomllib.load(fh)
        except (OSError, tomllib.TOMLDecodeError) as exc:
            print(f"{dest / CONFIG_NAME} does not parse: {exc}")
            return 1
    print(f"Set up {name} in {dest}: {len(made)} files.")
    walk_resolved = getattr(args, "walk_resolved", None)
    pack_answer = str((walk_resolved.answers.get("style_pack") if walk_resolved else "") or "").strip()
    if pack_answer.startswith("new:"):
        # The walk's create-a-pack answer (issue #1816): the pack file
        # stands in the project's own styles before the game loads, so
        # the load below resolves the [style] pack line against it.
        from depthdriver.style import packs as style_packs

        try:
            made_pack = style_packs.create_pack(dest, pack_answer[4:].strip())
        except ValueError as exc:
            print(f"dd init: {exc}")
            return 2
        print(f"Wrote the new style pack: depthdriver/styles/{made_pack['id']}/style.yaml "
              "(empty — fill in its prompt, references and look).")
    for line in _add_missing_starter_checks(dest):
        print(line)
    hp = host_path()
    if not hp.exists() and not args.no_host:
        write_template(hp)
        print(f"Wrote this machine's host file: {hp} (fill in the ComfyUI folder before real runs).")
    game = load_game(dest)
    for p in game.problems:
        print("  problem:", p)
    for line in _starter_scenario_lines(game):
        print(line)
    lay = Layout.real(game)
    if not game.problems and not lay.build.exists() and buildlist.write_if_changed(
            lay.build, buildlist.game_markdown(game, Status(game, Store(game, lay)).load())):
        print(f"Wrote the Build list: {Layout.real(game).build.relative_to(dest).as_posix()}")
    walk_resolved = getattr(args, "walk_resolved", None)
    if walk_resolved is not None:
        print("The walkthrough's answers (issue #1783):")
        for qid, value in walk_resolved.answers.items():
            print(f"  {qid}: {value!r} ({walk_resolved.how[qid]})")
    print("Next: dd studio --simulate   (practice mode, nothing real runs)")
    return 1 if game.problems else 0


# ---- check -------------------------------------------------------------------------
def _cmd_pin_compat(args) -> int:
    """`dd check --stores`: the pin-compat read (issue #1672) — the
    shipped schemas run over the stores on this machine, so a schema
    pin is checked against the stores it can break before it is called
    landed. With no store paths, the read covers the game this command
    finds — the store the studio would serve from here."""
    from depthdriver.core.compat import run_pin_compat

    roots: list[Path] = []
    for raw in args.stores:
        path = Path(raw).expanduser()
        if path.is_file() and path.name == CONFIG_NAME:
            path = path.parent
        roots.append(path)
    if not roots:
        try:
            root, _how = find_game(getattr(args, "game", None))
        except GameNotFound as exc:
            raise SystemExit(f"{NAME}: {exc}") from None
        roots.append(root)
    result = run_pin_compat(roots)
    for store in result["stores"]:
        print(f"{store['name']}: {store['root']}")
        for p in store["problems"]:
            print(f"  problem: {p}")
        print("  OK" if store["ok"] else f"  {len(store['problems'])} problem(s)")
    bad = sum(1 for s in result["stores"] if not s["ok"])
    print("OK" if not bad else
          f"{bad} of {len(result['stores'])} store(s) no longer fit the shipped schemas")
    return 0 if result["ok"] else 1


def cmd_check(args) -> int:
    if getattr(args, "stores", None) is not None:
        return _cmd_pin_compat(args)
    game, how = _game(args)
    result = run_check(game, how)
    print(f"{result['game']}: {result['root']} (found by {result['found_by']})")
    counts = result["counts"]
    print(f"  {counts['types']} types, {counts['recipes']} recipes, {counts['roles']} checklist roles")
    for entry in result["entries"]:
        print(f"  {entry['kind']}: {entry['text']}")
    for entry in result.get("notProven") or []:
        print(f"  not proven: {entry}")
    print("OK" if result["ok"] else f"{len(result['problems'])} problem(s)")
    return 0 if result["ok"] else 1


# ---- doctor ------------------------------------------------------------------------------
_FIX = [0]


def _line(ok: bool | None, text: str) -> None:
    _FIX[0] += ok is False
    mark = {True: "ok  ", False: "FIX ", None: "--  "}[ok]
    print(f"  {mark}{text}")


def _comfy_up(url: str) -> bool:
    try:
        with urlopen(url.rstrip("/") + "/system_stats", timeout=2) as resp:
            return resp.status == 200
    except (URLError, OSError, ValueError):
        return False


def _blender(path: str) -> str | None:
    if path and Path(path).is_file():
        return path
    found = shutil.which("blender")
    if found:
        return found
    for guess in (r"C:\Program Files\Blender Foundation", "/Applications/Blender.app/Contents/MacOS/Blender", "/usr/bin/blender"):
        g = Path(guess)
        if g.is_file():
            return str(g)
        if g.is_dir():
            hits = sorted(g.glob("*/blender.exe"))
            if hits:
                return str(hits[-1])
    return None


def _godot(path: str) -> str | None:
    if path and Path(path).is_file():
        return path
    found = shutil.which("godot")
    if found:
        return found
    for guess in (r"C:\Godot", r"C:\Program Files\Godot",
                  r"C:\Program Files (x86)\Steam\steamapps\common\Godot Engine",
                  r"C:\Program Files\Steam\steamapps\common\Godot Engine",
                  "/Applications/Godot.app/Contents/MacOS/Godot",
                  "/usr/bin/godot", str(Path.home() / ".local" / "share" / "godot")):
        g = Path(guess)
        if g.is_file():
            return str(g)
        if g.is_dir():
            hits = sorted(p for pat in ("Godot*.exe", "godot*.exe", "Godot_v*", "Godot-*", "godot")
                          for p in g.glob(pat)
                          if p.is_file() and (p.suffix == ".exe" or os.access(p, os.X_OK)))
            if hits:
                return str(hits[-1])
    return None


def _models_dir(host: dict) -> Path | None:
    if host["comfy"].get("models"):
        return Path(host["comfy"]["models"]).expanduser()
    if host["comfy"].get("root"):
        return Path(host["comfy"]["root"]).expanduser() / "models"
    return None


def _doctor_route(game):
    """The game's generation route, resolved by the run path's own
    resolver (issue #2392): the same read every run takes in
    `drivers.backends`, so the doctor's route verdict and the run's
    route can never disagree. Returns (backend, None), or
    (None, words) when the resolver refuses the declaration — the
    refusal is the doctor's to report, not to die on."""
    from depthdriver.drivers import backends

    try:
        return backends.for_game(game), None
    except backends.BackendError as exc:
        return None, str(exc)


def _route_is_local(route_read) -> bool:
    """Whether a route read leaves the local route's verdicts standing
    as fixes: no read at all (the machine half alone), or the read
    resolved to the local route itself. A refused declaration is not
    the local route either — the game declared something else, badly,
    and the route verdict carries that fix."""
    if route_read is None:
        return True
    backend, _error = route_read
    if backend is None:
        return False
    from depthdriver.drivers import backends

    return isinstance(backend, backends.ComfyBackend)


def _route_is_agent(route_read) -> bool:
    """Whether a route read resolved to the agent route (issue #2504):
    the project declared that its media work runs through an agent's
    tools, under the capabilities it names."""
    if route_read is None:
        return False
    backend, _error = route_read
    if backend is None:
        return False
    from depthdriver.drivers import backends

    return isinstance(backend, backends.AgentBackend)


def _doctor_route_verdict(route_read) -> None:
    """The declared generation route's own verdict (issue #2392),
    printed with the game's facts. The local route prints nothing:
    the machine half's ComfyUI lines are its verdict, as they have
    always been."""
    if route_read is None:
        return
    backend, error = route_read
    if error is not None:
        _line(False, f"generation route: {error}")
        return
    if backend is None or _route_is_local(route_read):
        return
    from depthdriver.drivers import backends

    if isinstance(backend, backends.AgentBackend):
        words = "generation route: the agent route"
        if backend.tool:
            words += f", tool {backend.tool}"
        if backend.capabilities:
            declared = [c for c in backends.CAPABILITIES
                        if c in backend.capabilities]
            _line(True, words + f" — declares {', '.join(declared)}")
        else:
            _line(None, words + " — no capabilities declared in the project's "
                                "[generation] section: each step names the "
                                "capability it needs at planning time")
        return
    _line(True, f"generation route: {backend.label}")


def _doctor_route_read(args):
    """The route read for the game `dd doctor` was pointed at, taken
    silently before the machine half prints (issue #2392): the
    machine half's local-route verdicts are scoped by it. Any failure
    — no game there, a game that will not load — returns None, and
    the standing flow in cmd_doctor reproduces it exactly, in its
    own order."""
    try:
        root, _how = find_game(args.game)
        return _doctor_route(load_game(root))
    except Exception:
        return None


def _doctor_uses_read(args, host):
    """The game's resolved [uses] (issue #1779), taken silently before
    the machine half prints, in _doctor_route_read's form: the machine
    half's Blender and model-file verdicts are scoped by it. Returns
    (game, uses), or None on any failure — no game there, a game that
    will not load — and the machine half then judges as it always has;
    the doctor's standing flow reproduces the load in its own
    order and reports its problems there."""
    try:
        root, _how = find_game(args.game)
        game = load_game(root)
        return game, effective_uses(game, profiles.active(host))
    except Exception:
        return None


def _uses_declare_blender(game) -> bool:
    """Whether the project's own [uses] — as written, not as the
    resolver defaults them — ask Blender for anything (issue #2504):
    a bodies value that carries 3D, or an animation list carrying
    rig3d, written in the config itself."""
    raw = game.config.get("uses") or {}
    bodies = raw.get("bodies")
    if bodies is not None and str(bodies) in ("3d", "both"):
        return True
    animation = raw.get("animation")
    return animation is not None and "rig3d" in animation


def _subjects_hold_a_body(game) -> bool:
    """Whether any subject in the store holds a 3D body (issue #2504):
    a mesh-family file standing on its record in a state that stands.
    A held body is work the project has already called for, whatever
    its [uses] say. A store that will not read answers True — the fix
    stands rather than hide behind a failed read; the doctor's game
    half names store problems on its own lines."""
    from depthdriver.core import pictures as picreg

    try:
        store = Store(game, Layout.real(game))
        for row in store.list_subjects():
            doc = store.load(row["id"])
            for entry in picreg.registry(doc).values():
                if not isinstance(entry, dict):
                    continue
                if entry.get("state") not in ("pending", "approved"):
                    continue
                standing = picreg.picture_file(entry)
                if standing and Path(str(standing)).suffix.lower() in (".glb", ".gltf", ".obj"):
                    return True
    except Exception:
        return True
    return False


def _blender_called_for(game) -> bool:
    """Whether the project calls for Blender's work under its own
    declarations (issue #2504): its [uses] as written ask for it, or
    a subject in its store already holds a 3D body to rig."""
    return _uses_declare_blender(game) or _subjects_hold_a_body(game)


def _doctor_machine(host, route_read=None, uses_read=None) -> dict | None:
    """The doctor's machine half: every check that needs no game folder.
    Returns the active hardware profile (the game half reads it).

    `route_read` is the game's generation-route read (issue #2392)
    when the caller holds one: the local route's verdicts below —
    the ComfyUI server and its model files — are fixes only for a
    game that runs on the local route, and read as notes for a game
    that declares another. No read (setup's no-game caller) judges
    the local route as it always has.

    `uses_read` is the game's resolved [uses] (issue #1779) when the
    caller holds one: the model-file leg judges only the kinds the
    project uses, and a missing Blender is a fix only for a project
    whose uses ask Blender for anything."""
    print("This machine")
    # The physical file, not the path string (issue #2738): on a host
    # with a packaged Python the one string lands on different files by
    # the reading interpreter's package identity, so the line names the
    # file this interpreter read — its resolved path, size and changed
    # time — and the interpreter that read it. Two interpreters on two
    # strata show two different lines. The read stands here, not in
    # load_host: load_host's source stands inside judge identities'
    # source closures (smoke/judgeid.py), so a line added to it would
    # stale every reviewed case's fingerprint for a diagnostic line.
    physical = physical_file()
    if host["_exists"]:
        _line(True, f"host file: {physical['resolved']} "
                    f"({physical['size']} bytes, changed {physical['changed']}, "
                    f"via {physical['via']}; read by {sys.executable})")
    else:
        _line(False, f"host file: {host['_path']}  (dd init writes one, or copy docs/CONFIG.md's example)")
    for problem in host.get("_problems") or []:
        _line(False, problem)
    if host["_exists"]:
        clean = {k: v for k, v in host.items() if not k.startswith("_")}
        for p in validate(clean, "host", "host file"):
            _line(False, p)
    for mod in ("yaml", "PIL"):
        ok = importlib.util.find_spec(mod) is not None
        _line(ok, f"Python package {mod}")
    up = _comfy_up(host["comfy"]["url"])
    local = _route_is_local(route_read)
    if local:
        _line(up, f"ComfyUI at {host['comfy']['url']}" + ("" if up else " is not answering (start ComfyUI for real runs; practice mode does not need it)"))
    else:
        _line(None, f"ComfyUI at {host['comfy']['url']}" + (" is answering" if up else " is not answering") + " — this project's generation route does not use it, so it is not a fix here")
    models = _models_dir(host)
    if models is None:
        _line(None, "ComfyUI models folder: not set in the host file")
    elif not local:
        _line(None, f"ComfyUI models folder: {models} — its files are not judged: this project's generation route does not use the local route's models")
    else:
        _line(models.is_dir(), f"ComfyUI models folder: {models}")
        if models.is_dir():
            names = {p.name for p in models.rglob("*") if p.is_file()}
            judged = catalog.workflows()
            if uses_read is not None:
                # The project's [uses] scope the leg (issue #1779):
                # the files of a kind the project does not use, routes
                # to an agent, or the active profile leaves out are
                # not judged — setup never fetches them either.
                game, uses = uses_read
                judged = [w for w in judged
                          if uses.kind_used(w["kind"], profiles.active(host), game.models)]
            for w in judged:
                spec = w.get("models") or {}
                downloads = spec.get("download") or {}
                for m in spec.get("files") or []:
                    # A file whose download entry names a folder is only
                    # present in that folder — the loader that reads it
                    # looks nowhere else (issue #1745). The any-folder
                    # base-name match is the fallback for files with no
                    # recorded folder.
                    folder = (downloads.get(Path(m).name) or {}).get("folder")
                    if folder:
                        have = (models / folder / Path(m).name).is_file()
                    else:
                        have = Path(m).name in names
                    _line(have, f"model file {m} (for {w['label']})")
    _doctor_optional()
    _doctor_ops_host(host)
    blender = _blender(host["blender"].get("path") or "")
    if blender is None and uses_read is not None and not uses_read[1].uses_blender():
        # The project's [uses] scope the verdict (issue #1779): a
        # project with no 3D bodies and no 3D rig animation never asks
        # Blender for anything, so its absence is a note, not a fix.
        _line(None, "Blender: not found — this project uses no 3D bodies or 3D rig "
                    "animation ([uses] bodies / animation), so it is not a fix here")
    elif (blender is None and uses_read is not None
          and not _blender_called_for(uses_read[0]) and _route_is_agent(route_read)):
        # The resolved [uses] ask Blender for something only through
        # the resolver's defaults (issue #2504): the project runs on
        # the agent route under the capabilities it declares, itself
        # declares no 3D bodies or 3D rig animation, and no subject
        # in its store holds a 3D body — a stills-only agent-route
        # project is the standing specimen. A machine capability the
        # project never exercises is a note, not a fix, in the form
        # issue #2392's cure established for ComfyUI. An unscoped
        # project on the local route keeps the fix: nothing it
        # declares bounds its work (issue #1779's standing read).
        _line(None, "Blender: not found — this project runs on the agent route, declares "
                    "no 3D bodies or 3D rig animation ([uses] bodies / animation stand "
                    "undeclared), and no subject holds a 3D body, so it is not a fix here")
    else:
        _line(bool(blender), f"Blender: {blender or 'not found (needed from M5: rigging and animation)'}")
    _doctor_rig(host, bool(blender))
    # The detected card is a fact the fit checks below compare against
    # (issue #1849): doctor used to print memory.total and never read
    # it, so the profile's word was the only one. The read is setup's
    # shared poll (issue #1950): ComfyUI's /system_stats or the vendor
    # tools — NVIDIA, AMD or Apple — and every card it sees is printed.
    from depthdriver.setup import core as setup_core
    gpu = setup_core.poll_gpu(runner=subprocess.run, comfy_url=host["comfy"]["url"])
    detected_gb = None
    if gpu is not None:
        _line(True, f"GPU: {gpu['name']}, {gpu['vram_mib']} MiB")
        for other in gpu.get("others") or []:
            _line(True, f"GPU: {other['name']}, {other['vram_mib']} MiB")
        detected_gb = gpu["vram_gb"]
    else:
        _line(None, "GPU: no supported GPU answered (NVIDIA, AMD or Apple)")
    port = int(host["studio"]["port"])
    with socket.socket() as s:
        free = s.connect_ex(("127.0.0.1", port)) != 0
    _line(free, f"studio port {port} " + ("is free" if free else "is in use (a studio may already be running)"))
    _line(None, "studio PIN " + ("is set" if host["studio"].get("pin") else "is off (anyone on this network can open the studio)"))
    prof = _doctor_profile(host, detected_gb)
    me = who(host)
    if me:
        _line(True, f"marks and notes will be signed as {me}")
    else:
        _line(None, "your name is not set in the host file ([me] name). Marks and notes will have no name until you add one.")
    return prof, detected_gb


def doctor_machine() -> int:
    """The doctor's machine half alone, for callers that cannot promise a
    game folder (setup's finishing check owes these checks even on a fresh
    machine, before any game exists). 1 when anything needs fixing."""
    _FIX[0] = 0
    host = load_host()
    print(f"{NAME} {__version__} on Python {sys.version.split()[0]}")
    prof, _detected = _doctor_machine(host)
    _doctor_nodes(host, None, prof)
    print("OK" if not _FIX[0] else f"{_FIX[0]} thing(s) to fix")
    return 1 if _FIX[0] else 0


def cmd_doctor(args) -> int:
    """Checks this machine and the project. Starts nothing and runs no model."""
    _FIX[0] = 0
    host = load_host()
    print(f"{NAME} {__version__} on Python {sys.version.split()[0]}")
    route_read = _doctor_route_read(args)
    uses_read = _doctor_uses_read(args, host)
    prof, detected_gb = _doctor_machine(host, route_read, uses_read)
    print("This project")
    try:
        root, how = find_game(args.game)
    except GameNotFound as exc:
        _line(False, str(exc))
        return 1
    game = load_game(root)
    _line(not game.problems, f"{game.name}: {root} (found by {how}), {len(game.type_ids())} types")
    for p in game.problems:
        _line(False, p)
    for label, path in (("content", game.content), ("scratch", game.wip), ("export", game.export_dir)):
        _line(path.is_dir() or None, f"{label} folder: {path}" + ("" if path.is_dir() else " (made on first use)"))
    from depthdriver.ops import plugins as ops_plugins
    if ops_plugins.game_folder_key(game):
        _line(None, ops_plugins.GAME_FOLDER_NOTE)
    if route_read is None:
        route_read = _doctor_route(game)
    _doctor_route_verdict(route_read)
    # The [uses] clamps, in the resolver's plain words (issue #1779):
    # a toggle the agent's declared capabilities turn off in effect is
    # a note here, never a fix — the declaration is the project's own.
    for clamp in effective_uses(game, prof).clamps:
        _line(None, clamp)
    _doctor_picks(game, prof, detected_gb)
    _doctor_pack(game, host)
    _doctor_nodes(host, game, prof, route_read)
    _doctor_bricks(game)
    missing = [w["label"] for w in catalog.workflows() if catalog.workflow_file_state(w) == "missing"]
    _line(None, f"{len(missing)} of {len(catalog.workflows())} saved workflows are not in {NAME} yet (they arrive with later milestones)")
    print("OK" if not _FIX[0] else f"{_FIX[0]} thing(s) to fix")
    return 1 if _FIX[0] else 0


def _doctor_rig(host: dict, blender_found: bool) -> None:
    """Rig readiness as one answer: the built-in rig step (Rig the 3D body)
    runs on Blender alone and needs no [rig] entries; the [rig] keys name
    only the optional external auto-riggers, whose probe verdict rides
    along. A note, never a fix — when Blender is missing, the Blender line
    above already carries that fix."""
    from depthdriver.drivers import rig as rig_driver

    probe = rig_driver.probe_host(host)
    built_in = ("the built-in rig step (Rig the 3D body) can run" if blender_found
                else "the built-in rig step (Rig the 3D body) cannot run — it needs Blender")
    _line(None, f"rig step: {built_in}; external auto-riggers: {probe['status']} — {probe['reason']}")


def _doctor_ops_host(host: dict) -> None:
    """Project-folder ops are a host-file switch (never a project-repo one). A note, never a fix."""
    on = bool(((host or {}).get("ops") or {}).get("folder"))
    _line(None, "project-folder ops: " + (
        "on (this machine loads the current project's <content>/ops/*.py)"
        if on else
        "off (set [ops] folder = true in the host file to load a project's ops/*.py; a project repo cannot turn this on)"
    ))


def _doctor_optional() -> None:
    """The optional helpers behind some image and clip tools. Never a fix: each only unlocks a few tools."""
    from depthdriver.clip import have_ffmpeg
    from depthdriver.imaging import HAVE_CV2
    from depthdriver.imaging.ocr import have_tesseract
    _line(None, "OpenCV (optional extra: dd img find, edges, sharpness, rim; a better keyer): " + ("installed" if HAVE_CV2 else 'not installed (pip install "depthdriver[cv]")'))
    _line(None, "Studio server (optional extra: dd studio): " + ("installed" if not _missing_studio_packages() else 'not installed (pip install "depthdriver[studio]")'))
    _line(None, "ffmpeg (optional: dd clip): " + ("found" if have_ffmpeg() else "not found (install ffmpeg, or set DD_FFMPEG)"))
    _line(None, "Tesseract (optional: dd img ocr): " + ("found" if have_tesseract() else "not found (install tesseract, or set DD_TESSERACT)"))


def _doctor_profile(host: dict, detected_gb: float | None = None) -> dict | None:
    """The hardware profile line: which profile the host file picks and whether it ships."""
    pid = profiles.active_id(host)
    prof = profiles.active(host)
    if prof is None:
        have = ", ".join(profiles.all_profiles())
        _line(False, f"hardware profile {pid!r} is not in profiles/ (set [gpu] profile to one of: {have})")
        return None
    _line(True, f"hardware profile {pid}: {prof['label']}, {prof['ram_gb']} GB RAM ({'[gpu] profile' if host['_exists'] else 'default'})")
    measured = prof.get("measured_on") or []
    if measured:
        _line(None, f"profile {pid} was measured on: {', '.join(measured)}")
    if prof["status"] != "reference":
        _line(None, f"profile {pid} is a community recommendation, untested: the official baseline is 16 GB. Your peaks are wanted (CONTRIBUTING.md).")
    card = (host.get("gpu") or {}).get("vram_gb")
    if isinstance(card, int) and card < int(prof["vram_gb"]):
        _line(False, f"[gpu] vram_gb = {card} is smaller than profile {pid} ({prof['vram_gb']} GB). Pick a smaller profile.")
    # The detected card outranks both written figures (issue #1849): a
    # profile or a host-file number bigger than the card in the machine
    # is a fix, named here, instead of fit lines that promise this PC
    # what it does not have.
    if detected_gb is not None:
        shown = f"{detected_gb:g}"
        if int(prof["vram_gb"]) > detected_gb:
            _line(False, f"profile {pid} is sized for {prof['vram_gb']} GB, but the detected card has {shown} GB. Pick a smaller profile, or the first big run will run out of memory.")
        if isinstance(card, int) and card > detected_gb:
            _line(False, f"[gpu] vram_gb = {card} is bigger than the detected card ({shown} GB). `dd setup` writes the polled figure.")
    return prof


def _doctor_picks(game, prof: dict | None, detected_gb: float | None = None) -> None:
    """Which workflow each kind uses here, down the pick ladder (issue
    #1820): the game's [models] pick, then the style pack's declared
    setup, then the profile's pick, then the catalog — and whether the
    pick fits. Where a [models] pick stands over a pack setup that names
    another workflow for the kind, the line names it: the standing-over
    is the project's own word, never a silent one."""
    if prof is None:
        return
    hint = (game.config.get("gpu") or {}).get("profile")
    if hint and hint != prof["id"]:
        _line(None, f"the project's [gpu] profile is {hint!r} (the size its [models] picks were tuned on); this machine uses {prof['id']!r}")
    # The fit is judged against the card when one was detected (issue
    # #1849): the smaller of the profile and the card is the truth the
    # first run meets. The words stay the shared FIT_WORDS either way —
    # the studio picker speaks them too, and the doctor's machine
    # section above names the detected card on its own line.
    fit_prof = prof
    if detected_gb is not None and int(detected_gb) < int(prof["vram_gb"]):
        fit_prof = {**prof, "vram_gb": int(detected_gb)}
    kinds = sorted({w["kind"] for w in catalog.workflows()}, key=profiles.KINDS.index)
    uses = effective_uses(game, prof)
    for kind in kinds:
        if not uses.gate_open(kind):
            # The project's [uses] scope the leg (issue #1779): a kind
            # the project does not use is a note naming the setting,
            # never a fit verdict for a workflow it will not run.
            _line(None, f"{kind}: {uses.gate_why(kind)}")
            continue
        from depthdriver.style import packs as packs_mod

        setup = packs_mod.setup_for(game.pack, kind)
        tiers = [("game", game.models.get(kind)), ("pack", (setup or {}).get("workflow"))]
        wid, by = profiles.pick_tiered(kind, tiers, prof, game.models)
        w = catalog.workflow(wid) if wid else None
        if w is None:
            why = profiles.left_out(kind, game.models, prof)
            if why is not None:
                _line(None, f"{kind}: no setup — your {prof['id']} hardware profile leaves {kind} out: {why}")
            continue
        f = profiles.fit(fit_prof, w)
        ok = True if f["state"] in ("fits", "tight") else None
        peak = f", {f['peak_mib']:,} MiB {f['source']}" if f["peak_mib"] else ""
        words = profiles.FIT_WORDS[f["state"]]
        _line(ok, f"{kind}: {w['id']} ({by} pick): {words}{peak}")
        if by == "game" and setup and setup.get("workflow") and setup["workflow"] != wid:
            _line(None, f"{kind}: the project's [models] pick stands over the style pack's "
                        f"setup ({setup['workflow']}) — the project's word wins")


def _doctor_bricks(game) -> None:
    """Included bricks whose `requires` this machine has not met
    (bricks.md §1.2): the Build list's "Bricks not set up" read, spoken
    here — each unmet brick is a thing to fix, named with what it still
    needs and the types that include it. Silent when the game includes
    no bricks at all."""
    from depthdriver.catalog import bricks as bricks_mod

    rows = bricks_mod.setup_rows(game)
    for row in rows:
        _line(False, f"brick {row['id']!r} ({row['label']}) is not set up yet: "
                     + "; ".join(m["words"] for m in row["missing"])
                     + f" — included by {', '.join(row['types'])}")
    if game.brick_uses and not rows:
        _line(True, "bricks: every included brick's requires are set up")


def _doctor_pack(game, host: dict) -> None:
    """The active pack's declared local setup, read for presence
    (issue #1820): per kind the setup names, the workflow standing and
    its model files' state on this machine (judged the way `dd setup`
    judges them), and the pack's declared LoRAs present in the models
    folder's loras. A missing LoRA is a fix line — the run would name it
    unapplied only after planning around its absence. A pack with no
    setup reads as one note: its suggestions stand and the profile's
    picks rule, exactly as before the setup existed."""
    from depthdriver.setup import core as setup_core
    from depthdriver.setup.cli import _models_dir
    from depthdriver.style import packs as packs_mod

    pack = game.pack
    if not pack:
        return
    setup = pack.get("setup") or {}
    if not setup:
        _line(None, f"style pack {pack['id']}: no declared setup — its suggestions stand, "
                    f"the profile's picks rule")
        return
    print(f"Style pack {pack['id']} — its declared local setup")
    models_dir = _models_dir(host)
    for kind in sorted(setup):
        entry = packs_mod.setup_for(pack, kind) or {}
        wid = entry.get("workflow")
        if wid:
            w = catalog.workflow(str(wid))
            state = catalog.workflow_file_state(w) if w else "unknown"
            rows = setup_core.plan_files([str(wid)], models_dir) if models_dir else []
            absent = [r["file"] for r in rows if r["state"] != "ready"]
            files = (f"model files: {', '.join(absent)} not in place" if absent
                     else "model files in place") if rows else "no model files recorded"
            _line(state == "saved", f"  {kind}: {wid} ({state}) — {files}")
        for lora in entry.get("loras") or []:
            name = str(lora["name"])
            present = bool(models_dir) and (
                (models_dir / "loras" / name).is_file() or any(
                    (models_dir / "loras" / name).with_suffix(suffix).is_file()
                    for suffix in (".safetensors", ".ckpt", ".pt", ".bin")))
            _line(present, f"  {kind}: LoRA {name}" + ("" if present else
                  " — not in the models folder's loras; download it by hand and put it there"))


def _doctor_nodes(host: dict, game, prof: dict | None, route_read=None) -> None:
    """The picked workflows' node classes against the running server
    (issue #1747): when ComfyUI answers, its /object_info names every
    class it can run, and a picked workflow whose class is absent fails
    at queue time unless the pack that provides it is installed. Each
    missing class is a fix line naming the pack and its pinned source;
    a server that is not answering is a note, never a fix — the class
    check simply was not made. A game whose generation route is not
    the local route (issue #2392) never calls the server at all, so
    the check is not made for it either, and reads as the same kind
    of note."""
    if not _route_is_local(route_read):
        _line(None, "node packs: not checked — this project's generation route does not use ComfyUI's node packs")
        return
    if prof is None:
        return
    from depthdriver.comfy.client import Client, ComfyError

    try:
        info = Client.from_host(host).object_info()
    except ComfyError:
        _line(None, "node packs: ComfyUI is not answering, so the picked workflows' node classes were not checked")
        return
    kinds = sorted({w["kind"] for w in catalog.workflows()}, key=profiles.KINDS.index)
    uses = effective_uses(game, prof) if game is not None else None
    seen: set[str] = set()
    missing = 0
    for kind in kinds:
        if uses is not None and not uses.gate_open(kind):
            continue  # a kind the project does not use (issue #1779): its packs are not judged
        wid, _by = profiles.pick(kind, game.models if game is not None else {}, prof)
        w = catalog.workflow(wid) if wid else None
        if w is None or wid in seen:
            continue
        seen.add(wid)
        for cls, pack in catalog.missing_node_classes(w, info):
            missing += 1
            if pack is not None and pack.get("path"):
                _line(False, f"{kind}: {wid} needs node {cls}, which is not installed — it ships "
                             f"with {NAME} in {pack['path']}; copy that pack into ComfyUI's custom_nodes/")
            elif pack is not None and pack.get("pack"):
                platform = f" ({pack['platform']} only)" if pack.get("platform") else ""
                _line(False, f"{kind}: {wid} needs node {cls}, which is not installed — install "
                             f"{pack['pack']} from {pack.get('repo')} (pinned at {pack.get('rev')}){platform}")
            else:
                _line(False, f"{kind}: {wid} needs node {cls}, which is not installed, and its "
                             f"catalog entry declares no pack for it")
    if not missing:
        _line(True, "node packs: every picked workflow's node classes are installed")


def cmd_profiles(args) -> int:
    """List the shipped hardware profiles and what each picks. With --check, validate them."""
    bad = profiles.problems()
    if args.check:
        for p in bad:
            print("problem:", p)
        print("OK" if not bad else f"{len(bad)} problem(s)")
        return 1 if bad else 0
    host = load_host()
    here = profiles.active_id(host)
    for pid, prof in profiles.all_profiles().items():
        star = "*" if pid == here else " "
        print(f"{star} {pid:6} {prof['label']:12} {prof['status']:9} {prof.get('about', '')}")
        for kind, wid in (prof.get("models") or {}).items():
            f = profiles.fit(prof, catalog.workflow(wid))
            print(f"      {kind:16} {wid:22} {f['words']}")
    print("* this machine ([gpu] profile in the host file)")
    # List mode fails on the same problems --check prints. Say which, or the
    # exit is a bare 1 (cmd_check and cmd_doctor both name what failed).
    for p in bad:
        print("problem:", p)
    return 1 if bad else 0


# ---- studio --------------------------------------------------------------------------------
# The [studio] extra's packages (pyproject.toml, issue #1782): the
# serving shell's own dependencies, kept out of the core install so a
# CLI-only or agent-only install carries no server.
STUDIO_PACKAGES = ("fastapi", "uvicorn", "websockets")


def _missing_studio_packages() -> list[str]:
    """Which of the [studio] extra's packages this install does not have."""
    return [name for name in STUDIO_PACKAGES
            if importlib.util.find_spec(name) is None]


def _studio_status(args) -> int:
    """`dd studio --status`: the liveness read (issue #1241) — is the
    studio answering, what checkout does it serve, and if it is down,
    what does its record say about the exit? A pure read: it needs no
    game and starts nothing. 0 when the studio is serving, else 1."""
    from depthdriver.studio import liveness_read

    host = load_host()
    bind = args.host or host["studio"]["host"]
    port = int(args.port or host["studio"]["port"])
    pin = args.pin if args.pin is not None else str(host["studio"].get("pin") or "")
    return liveness_read.status_report(bind, port, pin)


def cmd_studio(args) -> int:
    from depthdriver.studio.server import demo_name_on, demo_on, simulate_on

    if getattr(args, "status", False):
        return _studio_status(args)
    # Without the [studio] extra the studio cannot serve at all, so that
    # is the first fact to name — in plain words on stderr, like every
    # startup refusal (issue #1672), never an import traceback (#1782).
    # --status above is a pure read and needs no server packages.
    missing = _missing_studio_packages()
    if missing:
        print("The studio cannot start: its server packages are not "
              f"installed (missing: {', '.join(missing)}). They are the "
              '[studio] extra — install them with: pip install '
              '"depthdriver[studio]"', file=sys.stderr)
        return 1
    game, how = _game(args)
    if game.problems:
        # A startup refusal goes to stderr, never stdout (issue #1672):
        # the launcher redirects the two streams to separate logs and
        # reads the error log for the cause, so a refusal printed to
        # stdout left a failed deploy with no readable cause anywhere.
        for p in game.problems:
            print("problem:", p, file=sys.stderr)
        print("Fix these first (dd check lists them).", file=sys.stderr)
        return 1
    host = load_host()
    simulate = bool(args.simulate) or simulate_on()
    demo = bool(getattr(args, "demo", False)) or demo_on()
    demo_name = str(getattr(args, "demo_name", "") or demo_name_on()).strip()
    if demo_name and not demo:
        print("The studio cannot start: --demo-name names the public "
              "address of a demo serve, and this serve is not a demo. "
              "Drop --demo-name (and DD_DEMO_NAME), or serve the demo "
              "with --demo.", file=sys.stderr)
        return 1
    bind = args.host or host["studio"]["host"]
    port = int(args.port or host["studio"]["port"])
    pin = args.pin if args.pin is not None else str(host["studio"].get("pin") or "")
    if demo:
        # The demo's refusals, each in plain words on stderr like every
        # startup refusal: demo mode is the real studio over a populated
        # demo store with job submissions routed to simulation (issue
        # #2456) — three shapes contradict it, and each is named before
        # anything is copied or served.
        if simulate:
            print("The studio cannot start: --demo already routes job "
                  "submissions to simulation over the populated demo store; "
                  "--simulate would swap in the practice store instead. "
                  "Drop --simulate (and DD_SIMULATE) to serve the demo.",
                  file=sys.stderr)
            return 1
        if pin:
            print("The studio cannot start: the demo is public, so it "
                  "cannot sit behind a studio PIN. Clear the PIN (the "
                  "--pin argument or the host file's [studio] pin) to "
                  "serve the demo.", file=sys.stderr)
            return 1
        from depthdriver.studio.demo import population_marker

        if population_marker(game.root) is None:
            print(f"The studio cannot start: {game.root} is not a "
                  "populated demo game (it carries no demo-population.json "
                  "marker). Build one first: python tools/build_demo.py "
                  "--out <folder>, then serve that folder with --demo.",
                  file=sys.stderr)
            return 1
        # The serve works on a copy of the populated folder, remade at
        # every start: visitor writes land in the copy, the population
        # itself is never written, and a restart resets the demo — the
        # served form of the static demo's fresh copy per visitor.
        live_root = game.root.parent / (game.root.name + ".live")
        if live_root.exists():
            shutil.rmtree(live_root)
        shutil.copytree(game.root, live_root)
        game = load_game(live_root)
        if game.problems:
            for p in game.problems:
                print("problem:", p, file=sys.stderr)
            print("Fix these first (dd check lists them).", file=sys.stderr)
            return 1
    # The serving migration (#712) completed at the #756 cutover: the
    # FastAPI + uvicorn shell is the studio's only serving path, and the
    # StudioServer task launches this same command.
    from depthdriver.studio.fastapi_server import make_fastapi_server

    server = make_fastapi_server(game, host=bind, port=port, simulate=simulate, pin=pin,
                                 demo=demo, demo_name=demo_name)
    mode = ("demo mode (the real studio over the populated demo store; "
            "job submissions run simulated)" if demo else
            "practice mode (nothing real runs)" if simulate else "real mode")
    print(f"{NAME} studio for {game.name}, {mode}: http://{'<this-pc>' if bind == '0.0.0.0' else bind}:{port}/", flush=True)
    # The substrate line (issue #843): the code this process serves,
    # named in the startup output — the same stamp /info carries.
    print(server.api.substrate.startup_line(), flush=True)
    if bind == "0.0.0.0":
        print("Open it from a phone on the same network." + (" PIN is on." if pin else " No PIN: anyone on this network can open it."), flush=True)
    # The liveness record (issue #1241): this process's start and exit
    # on the record beside the host file, so a silent exit has a cause
    # and `dd studio --status` has something to read. The record is a
    # witness, never a gate: a record that cannot be written is named
    # in the output and the studio serves anyway.
    from depthdriver.studio import liveness

    ring = liveness.LogRing()
    liveness.attach_ring(ring)
    substrate = server.api.substrate
    start = {"pid": os.getpid(), "command": sys.argv,
             "checkout": substrate.checkout,
             "interpreter": substrate.interpreter,
             "version": substrate.version,
             "host": bind, "port": port, "game": game.name}
    # The record is one per machine because the studio is one per
    # machine; a demo serve is a second studio on the machine, so it
    # keeps its own record beside the studio's rather than overwriting
    # it (issue #2456).
    record_path = liveness.liveness_path()
    if demo:
        record_path = record_path.with_name("demo-liveness.json")
    watch = liveness.supervised(record_path, start=start, ring=ring)
    try:
        with watch:
            if watch.unwatched is not None:
                print(f"studio liveness: the record could not be written "
                      f"({watch.unwatched}); serving unwatched (issue #1241).",
                      flush=True)
            try:
                server.serve_forever()
            finally:
                server.server_close()
    except KeyboardInterrupt:
        pass
    finally:
        liveness.detach_ring(ring)
    return 0


# ---- build list -------------------------------------------------------------------------
def _write_or_check(path: Path, text: str, check: bool) -> int:
    if check:
        if not path.is_file() or path.read_text(encoding="utf-8") != text:
            print(f"{path} is stale. Run `dd build-list` and commit it.")
            return 1
        print(f"{path} is current")
        return 0
    changed = buildlist.write_if_changed(path, text)
    print(f"{'wrote' if changed else 'unchanged'} {path}")
    return 0


def cmd_build_list(args) -> int:
    game, _ = _game(args)
    lay = Layout.real(game)
    try:
        marks = Status(game, Store(game, lay)).load()
    except ValueError as exc:
        raise SystemExit(f"{NAME}: {exc}") from None
    text = buildlist.game_markdown(game, marks)
    if args.print:
        sys.stdout.write(text)
        return 0
    return _write_or_check(lay.build, text, args.check)


# ---- agent skills (issue #1802) ------------------------------------------------------------

def cmd_skills(args) -> int:
    game, _ = _game(args)
    lay = Layout.real(game)
    text = skills_mod.skills_markdown(game)
    if args.print:
        sys.stdout.write(text)
        return 0
    path = lay.skills
    if args.check:
        if not path.is_file() or path.read_text(encoding="utf-8") != text:
            print(f"{path} is stale. Run `dd skills` and commit it.")
            return 1
        print(f"{path} is current")
        return 0
    changed = buildlist.write_if_changed(path, text)
    print(f"{'wrote' if changed else 'unchanged'} {path}")
    return 0


def cmd_status(args) -> int:
    game, _ = _game(args)
    lay = Layout.real(game)
    marks = Status(game, Store(game, lay)).load()
    rows = 0
    for scope in ("workflows", "actions", "steps", "kinds", "instances"):
        for key, row in marks.get(scope, {}).items():
            rows += 1
            state = {"working": "working", "broken": "broken"}.get(row.get("state") or "", "not marked")
            print(f"{scope[:-1]:8} {key:40} {state:10} {len(row.get('notes') or [])} note(s)")
    if not rows:
        print("No marks or notes yet. Nothing has been marked.")
    return 0


def _show_type_drift(report: dict) -> None:
    """The type-drift report in words: each shipped type's standing,
    with a drifted copy's missing declarations named one by one."""
    print(f"{report['game']}: type copies measured against the shipped starter template")
    for row in report["rows"]:
        if row.get("own"):
            print(f"  {row['type']}: the game's own type — no shipped template to measure against")
        elif not row["carried"]:
            print(f"  {row['type']}: no copy stands in this game (not carried)")
        elif row["drift"]:
            print(f"  {row['type']}: DRIFTED")
            for word in row["drift"]:
                print(f"    - {word}")
        else:
            print(f"  {row['type']}: holds")
    print(report["message"])


def cmd_types_drift(args) -> int:
    """Measure the game's type copies against the shipped starter
    template (#2893): every template declaration a copy does not
    carry, named. A read only — bringing a copy forward is a file
    act on the game; exits 1 when a carried copy has drifted."""
    from depthdriver.core.typedrift import type_drift

    game, _how = _game(args)
    report = type_drift(game)
    if args.json:
        print(json.dumps(report, indent=1))
    else:
        _show_type_drift(report)
    return 1 if report["fail"] else 0


def cmd_migrate(args) -> int:
    """Upgrade the project's versioned documents through the migration
    registry (#1948: computed whole before anything is written, backed
    up first; --dry-run lists the upgrades and changes nothing), move a
    pre-unification status.json's marks into the store, move old
    type/step/pixel action marks to the pixelate kind mark (S3), remove
    the mirrored link copies the old store wrote (the data layer stores a
    link once and computes the inverse when reading), and rewrite
    map-shaped lists as key arrays (the #1417 pin's old shape, #1672).
    The one-off moves are not version upgrades and are not previewed by
    --dry-run."""
    from depthdriver.core import migrations
    from depthdriver.core.compat import rewrite_dict_lists
    from depthdriver.core.status import migrate_pixel_marks
    from depthdriver.data import migrate_mirrored_links

    game, _ = _game(args)
    store = Store(game, Layout.real(game))
    report = migrations.apply_upgrades(game, store, dry_run=args.dry_run)
    for line in report.lines:
        print(line)
    if report.refused:
        return 1
    if args.dry_run:
        print("The one-off moves (marks into the store, old marks to their new homes, "
              "mirrored links, map-shaped lists) are not version upgrades and are not "
              "previewed; run dd migrate without --dry-run to apply everything.")
        return 0
    moved = store.migrate_marks()
    moved += migrate_pixel_marks(game, store)
    moved += migrate_mirrored_links(store)
    moved += rewrite_dict_lists(game)
    if not moved and not report.applied:
        print("Nothing to migrate: no schema upgrades waiting, no marks to move into the store, no type/step/pixel marks, no mirrored links and no map-shaped lists left.")
        return 0
    for line in moved:
        print(line)
    return 0


# ---- run ----------------------------------------------------------------------------
def _set_widgets(rows: list[str] | None) -> dict:
    out: dict[str, dict] = {}
    for row in rows or []:
        key, _, raw = row.partition("=")
        title, _, widget = key.rpartition(".")
        if not title or not widget or not _:
            raise SystemExit(f"{NAME}: --set wants 'Node title.setting=value', got {row!r}")
        try:
            value: object = json.loads(raw)
        except ValueError:
            value = raw
        out.setdefault(title, {})[widget] = value
    return out


def cmd_run(args) -> int:
    from depthdriver.comfy.client import ComfyError
    from depthdriver.comfy.workflows import WorkflowError, strip_meta
    from depthdriver.drivers import run as runner

    game, _how = _game(args)
    exclude = [part.strip() for raw in args.exclude_streams or []
               for part in str(raw).split(",") if part.strip()]
    pick = [part.strip() for raw in args.pick or []
            for part in str(raw).split(",") if part.strip()]
    drop = [part.strip() for raw in args.drop or []
            for part in str(raw).split(",") if part.strip()]
    if (pick or drop) and not args.subject:
        raise SystemExit(f"{NAME}: --pick and --drop name references from a subject's pool; "
                         "give --subject to name the subject")
    if getattr(args, "panel", None) and not args.subject:
        raise SystemExit(f"{NAME}: --panel names a panel row of a subject's panels step; "
                         "give --subject to name the subject")
    fields: dict = {}
    if args.subject:
        try:
            # Through the Store: Layout has no record read of its own, and
            # this line called one anyway — `dd run --subject` died with an
            # AttributeError on main until this slice (issue #744).
            doc = Store(game, Layout.real(game)).load(args.subject)
            if exclude:
                # The run reads the projected record (issue #744): the fields
                # are picked from the copy with the named streams left out.
                # The stored record is never altered.
                from depthdriver.data import project_record

                doc = project_record(game, doc, exclude)
            data = ((doc.get("sections") or {}).get(args.step) or {}).get("data")
            fields = data if isinstance(data, dict) else {}
            args.type = args.type or doc.get("type")
        except (FileNotFoundError, KeyError, ValueError) as exc:
            raise SystemExit(f"{NAME}: {exc}") from None
    elif exclude:
        raise SystemExit(f"{NAME}: --exclude-streams leaves streams out of a subject's record; "
                         "give --subject to name the subject")
    if not args.type:
        raise SystemExit(f"{NAME}: say which type (--type) or which subject (--subject)")
    # A typo'd type or step is refused here, before any plan is built:
    # the runner used to take both on faith and quietly fall back to the
    # game-wide base prompt, so a misspelt run spent real generation on
    # the wrong picture and reported success (issue #1871). The wording
    # follows Status.check_key's, the house's standing refusal shape.
    if args.type not in game.types:
        print(f"{NAME}: no type called {args.type!r}; known types: {', '.join(game.type_ids())}")
        return 1
    if args.step:
        from depthdriver.core import flow

        step_ids = [row["id"] for row in flow.plan(game, args.type)]
        if args.step not in step_ids:
            print(f"{NAME}: {args.type} has no step called {args.step!r}; its steps: {', '.join(step_ids)}")
            return 1
    size = None
    if args.size:
        w, _, h = args.size.lower().partition("x")
        try:
            size = (int(w), int(h or w))
        except ValueError:
            raise SystemExit(f"{NAME}: --size wants pixels as 512 or 512x768, got {args.size!r}") from None
    settings = {}
    if args.steps is not None:
        settings["steps"] = args.steps
    if args.strength is not None:
        settings["strength"] = args.strength
    if args.denoise is not None:
        settings["denoise"] = args.denoise
    kw = dict(type_id=args.type, step=args.step, subject=args.subject, fields=fields,
              images=[Path(p) for p in args.image or []], mesh=Path(args.mesh) if args.mesh else None,
              mask=Path(args.mask) if args.mask else None, seed=args.seed,
              workflow=args.workflow, adjust=args.adjust or "", prompt=args.prompt, negative=args.negative,
              set_widgets=_set_widgets(args.set), passes=tuple(args.passes.split(",")) if args.passes else None,
              seconds=args.seconds, size=size, settings=settings or None, host=load_host(),
              exclude_streams=exclude or None, pick=pick or None, drop=drop or None,
              panel=getattr(args, "panel", None),
              store=Store(game, Layout.real(game)))
    # The seam (issue #1808): a backend named per run, or the game's own
    # [generation] declaration, routes the run through a registered
    # execution backend as a job of record (drivers/execute.py). No
    # backend named anywhere: the run below, the local route as always.
    backend_name = getattr(args, "backend", None) or (game.generation.get("backend") or None)
    if backend_name:
        return _run_via_backend(args, game, kw, backend_name)
    try:
        plan = runner.run(game, args.kind, dry=args.dry_run, dest=Path(args.out) if args.out else None, **kw)
    except (runner.RunError, WorkflowError, ComfyError) as exc:
        print(f"{NAME}: {exc}")
        return 1
    for warning in plan.warnings:  # stderr, so a dry run's JSON on stdout stays readable as JSON
        print(f"{NAME}: {warning}", file=sys.stderr)
    w = plan.workflow
    if args.dry_run:
        out = {"workflow": w["id"], "prompt": plan.sent.get("prompt", plan.composed["prompt"]),
               "negative": plan.sent.get("negative", plan.composed["negative"]),
               "uploads": [str(p) for p in plan.uploads], "api": strip_meta(plan.api)}
        if plan.panel:
            out["panel"] = plan.panel
        if plan.streams_excluded:
            out["streams_excluded"] = plan.streams_excluded
        if plan.composed.get("scoped"):
            out["scoped"] = plan.composed["scoped"]
        if plan.composed.get("cues"):
            out["cues"] = plan.composed["cues"]
        if plan.refs_used:
            out["refs"] = plan.refs_used
        if plan.refs_dropped:
            out["refs_dropped"] = plan.refs_dropped
        print(json.dumps(out, indent=1))
        return 0
    print(f"{w['label']}: saved {plan.dest}")
    return 0


def _run_via_backend(args, game, kw: dict, backend_name: str) -> int:
    """`dd run` on a registered backend (issue #1808): the run as a job
    of record, through drivers/execute.py. A dry run prints the step
    request the backend would receive — the route-neutral packet — and
    the planning-time capability refusal fires there too. A live agent
    route prints its request as it waits, so the agent driving this
    command sees the exact ask (the no-tool fallback: read the request,
    make the artifact, answer with `dd run-answer`)."""
    from depthdriver.comfy.workflows import WorkflowError
    from depthdriver.drivers import backends, execute

    try:
        backend = backends.for_game(game, backend_name)
    except backends.BackendError as exc:
        print(f"{NAME}: {exc}")
        return 1
    if args.dry_run:
        from depthdriver.drivers import run as runner
        try:
            plan = runner.run(game, args.kind, dry=True, **kw)
        except (runner.RunError, WorkflowError) as exc:
            print(f"{NAME}: {exc}")
            return 1
        missing = backend.missing(plan)
        if missing:
            print(f"{NAME}: {backend.refusal(plan, missing)}")
            return 1
        request = backends.request_from_plan(
            plan, type_id=args.type, step=args.step, subject=args.subject,
            mesh=kw.get("mesh"), mask=kw.get("mask"))
        print(json.dumps({"backend": backend.id, "request": request}, indent=1))
        return 0
    store = kw.pop("store")
    job = execute.start_run(game, store, args.kind, backend_name=backend_name,
                            dest=Path(args.out) if args.out else None, **kw)
    seen = 0
    from depthdriver.core.jobs import ACTIVE
    while job.status in ACTIVE:
        for event in job.events[seen:]:
            seen += 1
            if event.get("kind") == "request":
                print(f"{NAME}: the {backend.id} route waits in {event.get('session')}",
                      file=sys.stderr)
                print(json.dumps(event.get("request") or {}, indent=1), file=sys.stderr)
            elif event.get("kind") == "log":
                print(f"{NAME}: {event.get('msg')}", file=sys.stderr)
        import time as _time
        _time.sleep(0.1)
    if job.status != "done":
        print(f"{NAME}: {job.error or 'the run did not finish'}")
        return 1
    result = job.result or {}
    for out in result.get("outs") or []:
        print(f"{backend.id}: saved {out}")
    print(f"{NAME}: job {job.id} done on the {backend.id} route; "
          f"{len(result.get('added') or [])} artifact(s) registered")
    return 0


def cmd_run_answer(args) -> int:
    """Answer one agent-route session (issue #1808): the artifacts an
    agent made with its own tools, filed against the standing request
    — or the refusal (issue #2715), when the answering side's tools
    declined the request: the refusal's kind and its own message,
    carried back as the panel's standing state."""
    from depthdriver.drivers import backends, execute

    game, _how = _game(args)
    session = Path(args.session)
    if not session.is_dir():
        session = execute.session_dir(game, args.session)
    try:
        if getattr(args, "refuse", None):
            path = backends.refuse_answer(session, kind=args.refuse,
                                          message=args.message or "",
                                          panel=getattr(args, "panel", None))
        elif not args.file:
            raise backends.BackendError(
                "the answer names nothing: give --file per artifact you "
                "made, or --refuse KIND --message TEXT when your tools "
                "declined the request")
        else:
            path = backends.write_answer(session, [Path(f) for f in args.file or []],
                                         tool=args.tool, cost=args.cost,
                                         panel=getattr(args, "panel", None))
    except backends.BackendError as exc:
        print(f"{NAME}: {exc}")
        return 1
    print(f"answered: {path}")
    return 0


# ---- keyset ---------------------------------------------------------------------------
def cmd_keyset(args) -> int:
    """Generate a subject's pose keys as one set against a master key's
    skeleton (drivers/keyset.py): every pose's guide is conditioned on
    the master, every drawing is measured inside the loop, and the set
    is written out with its report whether it held or not — the exit
    code carries the verdict, the report carries the numbers."""
    from PIL import Image

    from depthdriver.drivers import keyset
    from depthdriver.imaging.cli import _features

    game, _how = _game(args)
    try:
        doc = Store(game, Layout.real(game)).load(args.subject)
    except (FileNotFoundError, KeyError, ValueError) as exc:
        raise SystemExit(f"{NAME}: {exc}") from None
    data = ((doc.get("sections") or {}).get(args.step) or {}).get("data")
    fields = data if isinstance(data, dict) else {}
    try:
        with Image.open(args.master) as im:
            master = im.convert("RGBA")
            master.load()
        poses = []
        for raw in args.guide or []:
            name, _, path = raw.partition("=")
            if not name.strip() or not path:
                raise SystemExit(f"{NAME}: --guide wants name=path, got {raw!r}")
            with Image.open(path) as im:
                guide = im.convert("RGBA")
                guide.load()
            poses.append({"name": name.strip(), "guide": guide})
    except OSError as exc:
        print(f"{NAME}: {exc}")
        return 1
    out = Path(args.out) if args.out else (game.wip / "gen" / f"{args.subject}-{args.step}-keyset")
    out.mkdir(parents=True, exist_ok=True)
    generate = keyset.guide_redraw_generator(
        game, folder=out / "runs", type_id=doc.get("type"), step=args.step,
        subject=args.subject, fields=fields, store=Store(game, Layout.real(game)),
        prompt=args.prompt, negative=args.negative)
    try:
        res = keyset.generate_keyset(poses, master=master, generate=generate,
                                     attempts=args.attempts, seed=args.seed,
                                     features=_features(args), checkpoint=out)
    except ValueError as exc:
        print(f"{NAME}: {exc}")
        return 1
    for pose, key in zip(res["poses"], res["keys"]):
        key.save(out / f"{pose['name']}.png")
    report = {k: res[k] for k in ("ok", "message", "problems", "band", "master",
                                  "poses", "landmarks", "notProven", "checkpoint")}
    report["set_ok"] = res["set_check"]["ok"]
    (out / "keyset-report.json").write_text(json.dumps(report, indent=1, default=str))
    print(res["message"])
    carried = (res.get("checkpoint") or {}).get("resumed") or []
    if carried:
        print(f"resumed {len(carried)} kept pose(s) from the checkpoint in "
              f"{out}: {', '.join(carried)}")
    for ignored in (res.get("checkpoint") or {}).get("ignored") or []:
        print(f"checkpoint not carried: {ignored['why']}")
    print(f"keys and keyset-report.json in {out}")
    return 0 if res["ok"] else 1


def cmd_telemetry(args) -> int:
    """Opt-in anonymous telemetry: status, preview what would be sent, send it, or drop it."""
    from depthdriver import telemetry

    cfg = telemetry.settings()
    action = args.action or "status"
    if action == "status":
        state = "on" if cfg["enabled"] else "off"
        print(f"telemetry is {state} (host file [telemetry] enabled)")
        print(f"endpoint: {cfg['endpoint']}")
        print(f"pending reports: {len(telemetry.pending())} in {telemetry.spool_path()}")
        if not cfg["enabled"]:
            print("nothing is sent while telemetry is off; reports are only spooled after you turn it on")
        return 0
    if action == "preview":
        bodies = telemetry.pending()
        if not bodies:
            print("no pending reports")
            return 0
        for body in bodies:
            print(json.dumps(body, indent=1))
        print(f"{len(bodies)} report(s) above — exactly what a send would post")
        return 0
    if action == "send":
        if not cfg["enabled"]:
            print("telemetry is off; turn it on in the host file ([telemetry] enabled = true) to send")
            return 1
        sent, kept = telemetry.flush()
        print(f"sent {sent} report(s); {kept} still pending")
        return 0
    if action == "clear":
        print(f"dropped {telemetry.clear()} pending report(s), unsent")
        return 0
    if action == "test":
        if not cfg["enabled"]:
            print("telemetry is off; turn it on in the host file ([telemetry] enabled = true) to send a test report")
            return 1
        telemetry.report("test", {"marked": "dd telemetry test"}, kick=False)
        sent, kept = telemetry.flush()
        print(f"test report sent: {sent == 1 and kept == 0}" + ("" if sent else " (it stays pending; the endpoint did not answer 204)"))
        return 0 if sent else 1
    return 1


def cmd_version(args) -> int:
    print(f"{NAME} {__version__}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    # StartupParser speaks an MCP startup failure on the protocol stream.
    # Every other command keeps argparse's own error (issue #2572).
    from depthdriver.mcp.cli import StartupParser
    p = StartupParser(prog="dd", description=f"{NAME}: a phone studio and pipeline for media made from subject data with ComfyUI.")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("init", help="set up a project: depthdriver.toml, starter types, and a generated starter scenario per type")
    s.add_argument("path", nargs="?")
    s.add_argument("--name")
    s.add_argument("--types", nargs="*", help="only these starter types")
    s.add_argument("--force", action="store_true", help="add missing starter files and checklist roles to an existing setup")
    s.add_argument("--no-host", action="store_true", help="do not write this machine's host file")
    s.add_argument("--walk", action="store_true", help="ask the setup questions in order (issue #1783); an empty answer takes the default")
    s.add_argument("--answers", metavar="FILE", help="take the setup questions' answers from a flat TOML file instead of asking (issue #1783)")
    s.add_argument("--set", dest="set_answers", action="append", metavar="QUESTION=ANSWER", help="one setup answer, over --answers; repeatable (issue #1783)")
    s.add_argument("--ask", action="store_true", help="print what the given answers leave open and write nothing (issue #1783)")
    s.set_defaults(fn=cmd_init)
    s = sub.add_parser("check", help="validate the project's config, types, recipes and lists (offline)")
    s.add_argument("--project", "--game", dest="game")
    s.add_argument("--stores", nargs="*", metavar="STORE", default=None,
                   help="pin-compat mode: run the shipped schemas over these project folders "
                        "(with no folders, the project this command finds) and fail if a store "
                        "no longer fits them — the read a schema pin owes the stores on "
                        "this machine (issue #1672)")
    s.set_defaults(fn=cmd_check)
    s = sub.add_parser("doctor", help="check this machine and the project; runs nothing")
    s.add_argument("--project", "--game", dest="game")
    s.set_defaults(fn=cmd_doctor)
    s = sub.add_parser("migrate", help="upgrade the project's versioned documents through the migration registry (list them first with --dry-run), move pre-unification marks into the store, move old marks to their new homes, remove mirrored link copies and rewrite map-shaped lists as key arrays")
    s.add_argument("--project", "--game", dest="game")
    s.add_argument("--dry-run", action="store_true",
                   help="list the schema upgrades the project needs and change nothing")
    s.set_defaults(fn=cmd_migrate)
    s = sub.add_parser("types-drift", help="measure the game's type copies against the shipped starter template: every template declaration a copy does not carry, named; exits 1 when a carried copy has drifted (read only)")
    s.add_argument("--project", "--game", dest="game")
    s.add_argument("--json", action="store_true", help="print the report as JSON")
    s.set_defaults(fn=cmd_types_drift)
    s = sub.add_parser("profiles", help="list the hardware profiles and what each one runs")
    s.add_argument("--check", action="store_true", help="validate every profile file and exit")
    s.set_defaults(fn=cmd_profiles)
    s = sub.add_parser("studio", help="start the phone studio")
    s.add_argument("--project", "--game", dest="game")
    s.add_argument("--simulate", action="store_true", help="practice mode: separate store, fake jobs, no GPU")
    s.add_argument("--demo", action="store_true", help="public demo mode: the real studio over a populated demo game (built by tools/build_demo.py), with job submissions run simulated (also DD_DEMO=1)")
    s.add_argument("--demo-name", help="demo mode only: the public name the demo is served under (its public door's name), which the serve answers to beside the machine's own names (also DD_DEMO_NAME)")
    s.add_argument("--host")
    s.add_argument("--port", type=int)
    s.add_argument("--pin")
    s.add_argument("--status", action="store_true", help="read the studio's liveness (answering? its checkout? its last exit?) and exit, starting nothing")
    s.set_defaults(fn=cmd_studio)
    s = sub.add_parser("build-list", help="write the project's depthdriver/BUILD.md")
    s.add_argument("--project", "--game", dest="game")
    s.add_argument("--check", action="store_true", help="fail when the file is stale instead of writing it")
    s.add_argument("--print", action="store_true", help="print the list instead of writing it")
    s.set_defaults(fn=cmd_build_list)
    s = sub.add_parser("skills", help="write the game's depthdriver/SKILLS.md — the project-aware agent skills, generated from its setup")
    s.add_argument("--game")
    s.add_argument("--check", action="store_true", help="fail when the file is stale instead of writing it")
    s.add_argument("--print", action="store_true", help="print the skills instead of writing them")
    s.set_defaults(fn=cmd_skills)
    s = sub.add_parser("status", help="list the game's Working / Broken marks and notes (read only)")
    s.add_argument("--project", "--game", dest="game")
    s.set_defaults(fn=cmd_status)
    s = sub.add_parser("run", help="run one workflow for a subject step on its route (the local ComfyUI route needs ComfyUI; --dry-run does not; --backend runs it as a job of record)")
    s.add_argument("kind", help="still, edit, review, mesh, refine, tile, audio, ... (a workflow kind)")
    s.add_argument("--project", "--game", dest="game")
    s.add_argument("--type", help="subject type (or give --subject)")
    s.add_argument("--step", required=True, help="the step whose recipe gives the prompt")
    s.add_argument("--subject", help="subject id: its fields for that step join the prompt; [[protect]] applies")
    s.add_argument("--image", action="append", help="input picture, repeat for more (filled in DD:image, DD:image2, ...)")
    s.add_argument("--mesh", help="input 3D model (DD:mesh)")
    s.add_argument("--mask", help="mask picture (DD:mask)")
    s.add_argument("--workflow", help="catalog id; default: the recipe's model, the game's [models], the profile's pick")
    s.add_argument("--seed", type=int)
    s.add_argument("--adjust", help="extra words after the recipe (the studio's adjust panel)")
    s.add_argument("--prompt", help="replace the recipe prompt (the style lock still applies)")
    s.add_argument("--negative", help="replace the recipe avoid-list")
    s.add_argument("--passes", help="refine passes to keep, for example 512,1024")
    s.add_argument("--seconds", type=float, help="sound length")
    s.add_argument("--size", help="WxH for workflows that take DD:width / DD:height")
    s.add_argument("--steps", type=int, help="sampler steps (workflows that take DD:steps)")
    s.add_argument("--strength", type=float, help="edit strength 0-1 (workflows that take DD:strength)")
    s.add_argument("--denoise", type=float, help="how far a start-from-a-picture draw may drift 0-1 (workflows that take DD:denoise)")
    s.add_argument("--set", action="append", help="'Node title.setting=value' for one run (repeat)")
    s.add_argument("--exclude-streams", action="append",
                   help="stream names (the game's streams.yaml) to leave out of this run's subject "
                        "(repeat, or comma-join); the run's record names them")
    s.add_argument("--pick", action="append",
                   help="a reference from the subject's pool to feed this run, by its path or "
                        "file name (repeat, or comma-join); the pick leads the run's references "
                        "and is spent with the run")
    s.add_argument("--drop", action="append",
                   help="a reference to leave out of this run, by its path or file name "
                        "(repeat, or comma-join); the pool itself is untouched")
    s.add_argument("--panel",
                   help="the panel row this run makes, on a step that makes one picture per "
                        "panel row (a story scene's panels step): the run is planned from "
                        "that row — its words, its cast's lent pictures")
    s.add_argument("--out", help="folder for the outputs (default <wip>/gen/<subject>-<step>)")
    s.add_argument("--backend", help="run on a registered generation backend (issue #1808: comfyui, agent) "
                                     "as a job of record, instead of the plain local route; the game's "
                                     "[generation] section can declare the route instead")
    s.add_argument("--dry-run", action="store_true", help="print the filled workflow; contacts nothing")
    s.set_defaults(fn=cmd_run)
    s = sub.add_parser("run-answer", help="answer an agent-route run's request with the artifacts you made (issue #1808), or with your route's refusal when your tools declined it (issue #2715)")
    s.add_argument("session", help="the session folder the run waits in, or its job id")
    s.add_argument("--project", "--game", dest="game")
    s.add_argument("--file", action="append", help="one artifact file you made (repeat per file)")
    s.add_argument("--refuse", metavar="KIND", help="answer a refusal instead of artifacts: the refusal's error kind, in your route's own vocabulary (issue #2715); --message carries its words")
    s.add_argument("--message", help="the refusal's own message, with --refuse")
    s.add_argument("--tool", help="the tool that made them (the step record names it; the game's declaration is the fallback)")
    s.add_argument("--cost", help="what the run cost, in your route's own terms, when it carries a cost")
    s.add_argument("--panel", help="the panel row this answer is for, when the run's step request names one (a panels step's run): the artifact files against that row")
    s.set_defaults(fn=cmd_run_answer)
    s = sub.add_parser("keyset", help="generate a subject's pose keys as one set against a master key's skeleton (needs ComfyUI)")
    s.add_argument("--project", "--game", dest="game")
    s.add_argument("--subject", required=True, help="subject id: its type and the step's fields drive the redraw runs")
    s.add_argument("--step", required=True, help="the step whose recipe gives the prompt")
    s.add_argument("--master", required=True, help="the master key picture: its skeleton conditions every guide and gates every drawing")
    s.add_argument("--guide", action="append", required=True, help="one pose's guide render as name=path (repeat per pose); the guide carries the pose")
    s.add_argument("--attempts", type=int, default=3, help="drawings tried per pose before the best is kept and the miss named (default 3)")
    s.add_argument("--seed", type=int, help="base seed: the attempts' seeds derive from it, so a run can be repeated")
    s.add_argument("--prompt", help="replace the recipe prompt for every pose")
    s.add_argument("--negative", help="replace the recipe avoid-list")
    s.add_argument("--out", help="folder for the keys and keyset-report.json (default <wip>/gen/<subject>-<step>-keyset)")
    from depthdriver.imaging.cli import _feature_args as _keyset_feature_args
    _keyset_feature_args(s)  # the --feature-* flags, shared with dd img (issue #1304)
    s.set_defaults(fn=cmd_keyset)
    from depthdriver.imaging.cli import add_parser as add_img_parser
    add_img_parser(sub)
    from depthdriver.clip.cli import add_parser as add_clip_parser
    add_clip_parser(sub)
    from depthdriver.mesh.cli import add_parser as add_mesh_parser
    add_mesh_parser(sub)
    from depthdriver.ops.cli import add_parser as add_ops_parser
    add_ops_parser(sub)
    from depthdriver.data.cli import add_parser as add_data_parser
    add_data_parser(sub)
    from depthdriver.mcp.cli import add_parser as add_mcp_parser
    add_mcp_parser(sub)
    from depthdriver.cli.scenarios import add_parser as add_scenarios_parser
    add_scenarios_parser(sub)
    from depthdriver.smoke.cli import add_parser as add_smoke_parser
    add_smoke_parser(sub)
    from depthdriver.bench.cli import add_parser as add_bench_parser
    add_bench_parser(sub)
    from depthdriver.sizes.cli import add_parser as add_sizes_parser
    add_sizes_parser(sub)
    from depthdriver.golden.cli import add_parser as add_golden_parser
    add_golden_parser(sub)
    from depthdriver.ingest import add_parser as add_ingest_parser
    add_ingest_parser(sub)
    from depthdriver.video_ingest import add_parser as add_video_parser
    add_video_parser(sub)
    from depthdriver.audio_ingest import add_parser as add_audio_parser
    add_audio_parser(sub)
    from depthdriver.glyphs import add_parser as add_glyphs_parser
    add_glyphs_parser(sub)
    from depthdriver.brand import add_parser as add_brand_parser
    add_brand_parser(sub)
    from depthdriver.godot.cli import add_parser as add_godot_parser
    add_godot_parser(sub)
    from depthdriver.setup.cli import add_parser as add_setup_parser
    add_setup_parser(sub)
    from depthdriver.nodes.cli import add_parser as add_nodes_parser
    add_nodes_parser(sub)
    s = sub.add_parser("telemetry", help="opt-in anonymous telemetry: status, preview, send, drop or test pending reports")
    s.add_argument("action", nargs="?", choices=["status", "preview", "send", "clear", "test"],
                   help="status (default), preview, send, clear, or test (send one marked test report)")
    s.set_defaults(fn=cmd_telemetry)
    s = sub.add_parser("version", help="print the version")
    s.set_defaults(fn=cmd_version)
    StartupParser.commands = set(sub.choices)
    return p


def main(argv: list[str] | None = None) -> int:
    # The argv stays visible to the parser so an MCP session that dies
    # in argument parsing can name itself (issue #2572).
    from depthdriver.mcp.cli import bound_argv
    with bound_argv(argv):
        args = build_parser().parse_args(argv)
    return int(args.fn(args) or 0)


if __name__ == "__main__":
    sys.exit(main())
