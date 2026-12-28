"""``dd ops``: list the ops, show one, run one or a chain on pictures, make review views, check a game's recipes.

Same conventions as ``dd img`` (``--json``; new pictures go under ./dd-ops-out/ unless --out-dir says where; exit 1 =
a check failed, 2 = bad input, 3 = a needed program is missing).
"""
from __future__ import annotations

import argparse
from pathlib import Path

import yaml

from depthdriver.cli.runner import run_tool
from depthdriver.imaging import NeedsOpenCV, NeedsTesseract, imgio

from . import chains
from .core import Context, OpError

OUT_DIR = "dd-ops-out"


def _game(args):
    """The game this was run for, or None when there is none (ops work without one)."""
    from depthdriver.config.find import GameNotFound, find_game
    from depthdriver.config.load import load_game
    try:
        root, _how = find_game(getattr(args, "game", None))
    except GameNotFound as exc:
        if getattr(args, "game", None):
            raise ValueError(str(exc)) from None
        return None
    return load_game(root)


def _ctx(game) -> Context:
    return Context.for_game(game) if game is not None else Context()


def _ops(game, notes=None):
    return chains.available_ops(game, None, notes)


def _used_by(op_id: str, game=None) -> list[str]:
    from depthdriver import shipcatalog as catalog
    out = [f"action {a}" for a, spec in catalog.actions().items() if op_id in (spec.get("ops") or [])]
    if game is not None:
        for key, recipe in game.recipes.items():
            if any(s.get("op") == op_id for s in recipe.get("ops") or [] if isinstance(s, dict)):
                out.append(f"recipe {key}")
    presets = chains.presets_for(game)

    def preset_ops(pid: str, seen: frozenset) -> set:
        if pid in seen:
            return set()
        preset = presets.get(pid)
        if not isinstance(preset, dict):
            return set()
        found = set()
        for step in preset.get("ops") or []:
            if not isinstance(step, dict):
                continue
            if step.get("op"):
                found.add(step["op"])
            elif step.get("preset"):
                found |= preset_ops(step["preset"], seen | {pid})
        return found

    for pid in presets:
        if op_id in preset_ops(pid, frozenset()):
            out.append(f"filter preset {pid}")
    return out


def _settings(items) -> dict:
    out = {}
    for item in items or []:
        if "=" not in item:
            raise ValueError("--set is NAME=VALUE")
        k, v = item.split("=", 1)
        out[k.strip()] = yaml.safe_load(v.strip()) if v.strip() else ""
    return out


def _save(items, out_dir: Path, stem: str) -> list[str]:
    outs = []
    for i, it in enumerate(items):
        if hasattr(it, "save"):
            name = f"{stem}.png" if len(items) == 1 else f"{stem}-{i:02d}.png"
            outs.append(str(imgio.save(it, out_dir / name)))
        else:
            outs.append(str(it))
    return outs


def _row(op) -> dict:
    return {"id": op.id, "group": op.group, "takes": op.takes, "makes": op.makes, "needs": list(op.needs), "about": op.about, "source": op.source}


# ---------------------------------------------------------------- tools

def t_list(a):
    game = _game(a)
    notes: list[str] = []
    ops = _ops(game, notes)
    rows = [_row(o) for o in ops.values() if not a.group or a.group.lower() in o.group.lower()]
    res = {"count": len(rows), "ops": rows}
    if notes:
        res["notes"] = notes
    return res


def t_show(a):
    game = _game(a)
    ops = _ops(game)
    op = ops.get(a.op)
    if op is None:
        raise ValueError(f"no op called {a.op!r}; run `dd ops list`")
    return {**_row(op), "command": op.cli, "settings": [{"name": p.name, "kind": p.kind, "default": p.default, "required": p.required,
            "choices": list(p.choices), "help": p.help} for p in op.params], "used_by": _used_by(op.id, game)}


def t_run(a):
    game = _game(a)
    ctx = _ctx(game)
    ops = _ops(game)
    op = ops.get(a.op)
    if op is None:
        raise ValueError(f"no op called {a.op!r}; run `dd ops list`")
    paths = [Path(p) for p in a.inputs]
    items = paths if op.takes == "file" else [imgio.load(p) for p in paths]
    if op.takes != "none" and not items:
        raise ValueError(f"{op.id} needs {'a file' if op.takes == 'file' else 'at least one picture'}")
    given = _settings(a.set)
    r = chains.run_op(op, items, ctx, given)
    res = {"op": op.id, "data": r.data, "pictures": len([i for i in r.items if hasattr(i, "save")])}
    stem = paths[0].stem if paths else op.id
    if any(hasattr(i, "save") for i in r.items) and op.makes != "data":
        res["outputs"] = _save(r.items, Path(a.out_dir or OUT_DIR), f"{stem}-{op.id}")
    if not r.ok:
        res["fail"] = True
    return res


def _chain_doc(text: str, where: str):
    """Parse a chain. A syntax error is bad input, in plain words, not a traceback."""
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ValueError(f"the chain {where} is not valid YAML: {exc}") from None


def _chain_ops(doc, where: str) -> list:
    """The op list inside a chain document. An empty file, a mapping with no
    `ops` key, and anything that is not a list are refused in plain words."""
    if isinstance(doc, dict):
        if "ops" not in doc or doc.get("ops") is None:
            raise ValueError(f"the chain {where} has no ops list")
        doc = doc.get("ops")
    if doc is None:
        raise ValueError(f"the chain {where} is empty")
    if not isinstance(doc, list):
        raise ValueError(f"the chain {where} is not a list of ops")
    return list(doc)


def _chain_from(a, game) -> list:
    if a.recipe:
        if game is None:
            raise ValueError("--recipe needs a game (run from its folder or pass --game)")
        t, _, s = a.recipe.partition("/")
        if f"{t}/{s}" not in game.recipes:
            raise ValueError(f"no recipe {a.recipe}")
        return chains.recipe_chain(game, t, s)
    if a.preset:
        step = {"preset": a.preset}
        if a.set:
            step["set"] = _settings(a.set)
        return [step]
    if a.file:
        return _chain_ops(_chain_doc(Path(a.file).read_text(encoding="utf-8"), "file"), "file")
    if a.ops:
        return _chain_ops(_chain_doc(a.ops, "text"), "text")
    raise ValueError("give --recipe TYPE/STEP, --preset NAME, --file CHAIN.yaml or --ops '[{op: trim}]'")


def t_chain(a):
    game = _game(a)
    ctx = _ctx(game)
    ops = _ops(game)
    presets = chains.presets_for(game)
    chain = _chain_from(a, game)
    paths = [Path(p) for p in a.inputs]
    if not paths:
        raise ValueError("give at least one picture")
    problems = chains.validate_chain(chain, presets, ops, ctx)
    if problems:
        raise ValueError("; ".join(problems))
    flat = chains.expand(chain, presets, ops)
    takes = {op.takes for op, _given in flat}
    if takes == {"file"}:
        # A chain of file ops (the clip post operators, issue #2585):
        # the inputs are files and stay files — each op writes its
        # own output and hands its path to the next, so there is
        # nothing for the picture saver to save.
        r = chains.run_chain(chain, paths, ctx, presets, ops)
        res = {"steps": r.steps, "files": len(r.items),
               "outputs": [str(p) for p in r.items]}
        if not r.ok:
            res["fail"] = True
        return res
    if "file" in takes:
        raise ValueError("this chain mixes file ops with picture ops — a "
                         "chain runs over pictures or over files, not both; "
                         "split it at the boundary")
    r = chains.run_chain(chain, [imgio.load(p) for p in paths], ctx, presets, ops)
    res = {"steps": r.steps, "pictures": len(r.items)}
    res["outputs"] = _save(r.items, Path(a.out_dir or OUT_DIR), f"{paths[0].stem}-chain")
    if not r.ok:
        res["fail"] = True
    return res


def t_prepare(a):
    game = _game(a)
    ctx = _ctx(game)
    ops = _ops(game)
    presets = chains.presets_for(game)
    pics = [imgio.load(p) for p in a.inputs]
    if a.preset:
        specs, original = list(a.preset), not a.no_original
    elif game is not None:
        t, _, s = (a.recipe or "").partition("/")
        specs, original = chains.resolve_prepare(game, a.role, t or None, s or None)
        original = original and not a.no_original
    else:
        raise ValueError("give --preset NAME (repeatable), or a game with --role / --recipe")
    views = chains.prepare_views(pics, specs, ctx, presets, ops)
    kept = pics if original else []
    out_dir = Path(a.out_dir or OUT_DIR)
    files = []
    for v in views:
        files.append({"view": v.name, "source": a.inputs[v.source], "file": str(imgio.save(v.image, out_dir / f"{Path(a.inputs[v.source]).stem}-{v.name}.png"))})
    send = []
    for i, _im in enumerate(kept):
        name = "original" if len(kept) == 1 else f"original-{i}"
        send.append({"name": name, "kind": "original", "source": a.inputs[i], "file": a.inputs[i]})
    for row in files:
        send.append({"name": row["view"], "kind": "view", "source": row["source"], "file": row["file"]})
    return {"send_original": original, "views": files, "send": send, "outputs": [f["file"] for f in files]}


def t_presets(a):
    game = _game(a)
    problems: list[str] = []
    chains._game_filters(game, problems)
    presets = chains.presets_for(game)
    mine = set(chains.game_preset_ids(game))
    res = {"count": len(presets), "presets": [{"id": k, "label": v.get("label", k), "about": v.get("about", ""),
            "from": "game" if k in mine else "shipped", "ops": v.get("ops")}
            for k, v in ((k, v if isinstance(v, dict) else {}) for k, v in presets.items())]}
    if problems:
        res["problems"] = problems
        res["fail"] = True
    return res


def t_check(a):
    game = _game(a)
    if game is None:
        raise ValueError("dd ops check needs a game (run it in the game's folder or pass --game)")
    notes: list[str] = []
    ops = _ops(game, notes)
    problems = chains.check_game(game, ops)
    res = {"game": game.name, "ops": len(ops), "problems": problems, "notes": notes}
    if problems:
        res["fail"] = True
    return res


# ---------------------------------------------------------------- parser

def _game_flag(p):
    p.add_argument("--project", "--game", dest="game", help="the project folder (default: found from here, or DD_PROJECT)")


def _s_list(p):
    p.add_argument("--group", help="only ops whose group contains this text")
    _game_flag(p)


def _s_show(p):
    p.add_argument("op", help="the op id")
    _game_flag(p)


def _s_run(p):
    p.add_argument("op", help="the op id (`dd ops list`)")
    p.add_argument("inputs", nargs="*", help="pictures (or the .glb file for glb-check); none for ops that make pictures from nothing")
    p.add_argument("--set", action="append", metavar="NAME=VALUE", help="a setting (repeatable); `dd ops show OP` lists them")
    p.add_argument("--out-dir", help=f"folder for new pictures (default ./{OUT_DIR})")
    _game_flag(p)


def _s_chain(p):
    p.add_argument("inputs", nargs="+", help="the pictures")
    p.add_argument("--recipe", metavar="TYPE/STEP", help="run that recipe's ops")
    p.add_argument("--preset", help="run a filter preset by name (`dd ops presets`)")
    p.add_argument("--set", action="append", metavar="NAME=VALUE", help="with --preset: change a setting on its ops (repeatable)")
    p.add_argument("--file", help="a YAML file holding the list of steps")
    p.add_argument("--ops", help="the steps inline, as YAML or JSON: '[{op: trim}, {op: fit, size: 128}]'")
    p.add_argument("--out-dir", help=f"folder for new pictures (default ./{OUT_DIR})")
    _game_flag(p)


def _s_prepare(p):
    p.add_argument("inputs", nargs="+", help="the pictures a review would look at")
    p.add_argument("--preset", action="append", help="a filter preset to make a view with (repeatable); otherwise the recipe's or role's `prepare`")
    p.add_argument("--role", help="the checklist role (style/checks.yaml) whose `prepare` to use")
    p.add_argument("--recipe", metavar="TYPE/STEP", help="the step recipe whose `prepare` to use (it wins over the role's)")
    p.add_argument("--no-original", action="store_true", help="report that the original is not sent with the views")
    p.add_argument("--out-dir", help=f"folder for the views (default ./{OUT_DIR})")
    _game_flag(p)


def _s_presets(p):
    _game_flag(p)


def _s_check(p):
    _game_flag(p)


TOOLS = [
    ("list", "list the ops (the image tools as pipeline steps)", t_list, _s_list),
    ("show", "one op: what it does, its settings, which actions use it", t_show, _s_show),
    ("run", "run one op on pictures", t_run, _s_run),
    ("chain", "run a chain of ops (a recipe's, a preset, or your own) on pictures", t_chain, _s_chain),
    ("prepare", "make the filtered views a vision-model review would receive (edges, silhouette, ...)", t_prepare, _s_prepare),
    ("presets", "list the filter presets (shipped plus the game's style/filters.yaml)", t_presets, _s_presets),
    ("check", "check every ops chain and prepare list in a game's recipes, checklists and presets", t_check, _s_check),
]


def _epilog() -> str:
    out = ["tools:"] + [f"    {n:9} {h}" for n, h, _r, _s in TOOLS]
    out.append("\nAn op is marked Working or Broken through the actions that use it. Ops from a game folder or a package are off by default (docs/TOOLS.md).")
    out.append("Every tool takes --json for machine-readable output. Run `dd ops TOOL --help` for its options.")
    return "\n".join(out)


def add_parser(sub) -> None:
    p = sub.add_parser("ops", help="pipeline ops: the image tools as named steps; recipes and reviews use them (dd ops --help)",
                       description="Pipeline ops.", epilog=_epilog(), formatter_class=argparse.RawDescriptionHelpFormatter)
    osub = p.add_subparsers(dest="tool", metavar="TOOL", title=None)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="print the result as JSON")
    for name, help_, run, setup in TOOLS:
        s = osub.add_parser(name, description=help_[0].upper() + help_[1:] + ".", parents=[common])
        setup(s)
        s.set_defaults(ops_run=run)
    p.set_defaults(fn=_main)


def render(tool: str, res: dict) -> str | None:
    """Plain-text forms of the list-like results."""
    if tool == "list":
        lines, group = [], None
        for o in sorted(res["ops"], key=lambda o: (o["group"], o["id"])):
            if o["group"] != group:
                group = o["group"]
                lines.append(f"\n{group}")
            need = f"  (needs {', '.join(o['needs'])})" if o["needs"] else ""
            src = "" if o["source"] == "built-in" else f"  [{o['source']}]"
            lines.append(f"  {o['id']:16} {o['about']}{need}{src}")
        lines += [f"note: {n}" for n in res.get("notes", [])]
        return "\n".join(lines).strip() + f"\n\n{res['count']} ops. `dd ops show OP` lists an op's settings."
    if tool == "show":
        lines = [f"{res['id']}: {res['about']}", f"group: {res['group']}   takes: {res['takes']}   makes: {res['makes']}"
                 + (f"   needs: {', '.join(res['needs'])}" if res["needs"] else ""), f"command: {res['command']}", "settings:"]
        for s in res["settings"]:
            extra = (" (required)" if s["required"] else f", default {s['default']!r}") + (f", one of {', '.join(map(str, s['choices']))}" if s["choices"] else "")
            lines.append(f"  {s['name']:12} {s['kind']}{extra}: {s['help']}")
        if not res["settings"]:
            lines.append("  none")
        lines.append("used by: " + (", ".join(res["used_by"]) or "no action or recipe yet"))
        return "\n".join(lines)
    if tool == "presets":
        lines = [f"{p['id']:14} {p['about']}" + ("" if p["from"] == "shipped" else "  [game]") for p in res["presets"]]
        lines += [f"problem: {p}" for p in res.get("problems", [])]
        return "\n".join(lines)
    if tool == "check":
        lines = [f"{res['game']}: {res['ops']} ops available"] + [f"  problem: {p}" for p in res["problems"]] + [f"  note: {n}" for n in res["notes"]]
        lines.append("OK" if not res["problems"] else f"{len(res['problems'])} problem(s)")
        return "\n".join(lines)
    return None


def _main(args) -> int:
    run = getattr(args, "ops_run", None)
    if run is None:
        print(_epilog())
        return 0
    from depthdriver.clip import NeedsFFmpeg
    return run_tool(args, run, missing={NeedsOpenCV: "needs_opencv", NeedsTesseract: "needs_tesseract", NeedsFFmpeg: "needs_ffmpeg"},
                    bad=(OpError,), bad_kinds=("PIL",), render=render)
