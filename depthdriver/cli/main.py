"""The `dd` command: init, check, doctor, studio, version."""
from __future__ import annotations

import argparse
import importlib.util
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from depthdriver import CONFIG_NAME, MILESTONE, NAME, PKG_DIR, __version__
from depthdriver.config.find import GameNotFound, find_game
from depthdriver.config.host import host_path, load_host, write_template
from depthdriver.config.load import load_game
from depthdriver.config.schema import validate
from depthdriver.core import catalog

TEMPLATE_DIR = PKG_DIR / "templates" / "game"


def _game(args) -> "object":
    try:
        root, how = find_game(getattr(args, "game", None))
    except GameNotFound as exc:
        raise SystemExit(f"{NAME}: {exc}") from None
    return load_game(root), how


# ---- init ---------------------------------------------------------------------------
def cmd_init(args) -> int:
    dest = Path(args.path or ".").resolve()
    name = args.name or dest.name
    if args.types:
        args.types = [t for part in args.types for t in part.split(",") if t]
        unknown = sorted(set(args.types) - {f.stem for f in (TEMPLATE_DIR / "depthdriver" / "types").glob("*.yaml")})
        if unknown:
            print("No starter type called: " + ", ".join(unknown))
            return 2
    if (dest / CONFIG_NAME).exists() and not args.force:
        print(f"{dest / CONFIG_NAME} already exists. Nothing changed (use --force to add missing starter files).")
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
        if rel.as_posix() == CONFIG_NAME:
            text = text.replace("{name}", name)
            if args.types:
                import json
                import re
                text = re.sub(r"^order = .*$", "order = " + json.dumps(list(args.types)), text, count=1, flags=re.M)
                text = re.sub(r'\[style\.types\.([a-z0-9_-]+)\]\nmode = "extend"\nprompt = ".*?"\n\n',
                              lambda m: m.group(0) if m.group(1) in args.types else "", text)
        out.write_text(text, encoding="utf-8")
        made.append(rel.as_posix())
    print(f"Set up {name} in {dest}: {len(made)} files.")
    hp = host_path()
    if not hp.exists() and not args.no_host:
        write_template(hp)
        print(f"Wrote this machine's host file: {hp} (fill in the ComfyUI folder before real runs).")
    game = load_game(dest)
    for p in game.problems:
        print("  problem:", p)
    print("Next: dd studio --simulate   (practice mode, nothing real runs)")
    return 1 if game.problems else 0


# ---- check -------------------------------------------------------------------------
def cmd_check(args) -> int:
    game, how = _game(args)
    print(f"{game.name}: {game.root} (found by {how})")
    print(f"  {len(game.type_ids())} types, {len(game.recipes)} recipes, {len(game.checks.get('roles') or {})} checklist roles")
    for p in game.problems:
        print("  problem:", p)
    problems = list(game.problems)
    for name, doc in (("actions", {"schema": "dd.actions/1", "actions": catalog.actions()}),
                      ("workflows", {"schema": "dd.workflows/1", "workflows": catalog.workflows()})):
        for p in validate(doc, name, f"{NAME} {name} catalog"):
            print("  problem:", p)
            problems.append(p)
    print("OK" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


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


def _models_dir(host: dict) -> Path | None:
    if host["comfy"].get("models"):
        return Path(host["comfy"]["models"]).expanduser()
    if host["comfy"].get("root"):
        return Path(host["comfy"]["root"]).expanduser() / "models"
    return None


def cmd_doctor(args) -> int:
    """Checks this machine and the game. Starts nothing and runs no model."""
    _FIX[0] = 0
    host = load_host()
    print(f"{NAME} {__version__} ({MILESTONE}) on Python {sys.version.split()[0]}")
    print("This machine")
    _line(host["_exists"], f"host file: {host['_path']}" + ("" if host["_exists"] else "  (dd init writes one, or copy docs/CONFIG.md's example)"))
    if host["_exists"]:
        clean = {k: v for k, v in host.items() if not k.startswith("_")}
        for p in validate(clean, "host", "host file"):
            _line(False, p)
    for mod in ("yaml", "PIL"):
        ok = importlib.util.find_spec(mod) is not None
        _line(ok, f"Python package {mod}")
    up = _comfy_up(host["comfy"]["url"])
    _line(up, f"ComfyUI at {host['comfy']['url']}" + ("" if up else " is not answering (start ComfyUI for real runs; practice mode does not need it)"))
    models = _models_dir(host)
    if models is None:
        _line(None, "ComfyUI models folder: not set in the host file")
    else:
        _line(models.is_dir(), f"ComfyUI models folder: {models}")
        if models.is_dir():
            names = {p.name for p in models.rglob("*") if p.is_file()}
            for w in catalog.workflows():
                for m in (w.get("models") or {}).get("files") or []:
                    have = Path(m).name in names
                    _line(have, f"model file {m} (for {w['label']})")
    blender = _blender(host["blender"].get("path") or "")
    _line(bool(blender), f"Blender: {blender or 'not found (needed from M5: rigging and animation)'}")
    smi = shutil.which("nvidia-smi")
    if smi:
        try:
            out = subprocess.run([smi, "--query-gpu=name,memory.total", "--format=csv,noheader"], capture_output=True, text=True, timeout=5).stdout.strip()
            _line(True, f"GPU: {out}")
        except (OSError, subprocess.SubprocessError):
            _line(False, "GPU: nvidia-smi did not answer")
    else:
        _line(None, "GPU: nvidia-smi not found")
    port = int(host["studio"]["port"])
    with socket.socket() as s:
        free = s.connect_ex(("127.0.0.1", port)) != 0
    _line(free, f"studio port {port} " + ("is free" if free else "is in use (a studio may already be running)"))
    _line(None, "studio PIN " + ("is set" if host["studio"].get("pin") else "is off (anyone on this network can open the studio)"))
    print("This game")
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
    missing = [w["label"] for w in catalog.workflows() if catalog.workflow_state(w) == "missing"]
    _line(None, f"{len(missing)} of {len(catalog.workflows())} saved workflows are not in {NAME} yet (they arrive with later milestones)")
    print("OK" if not _FIX[0] else f"{_FIX[0]} thing(s) to fix")
    return 1 if _FIX[0] else 0


# ---- studio --------------------------------------------------------------------------------
def cmd_studio(args) -> int:
    from depthdriver.studio.server import make_server, simulate_on

    game, how = _game(args)
    if game.problems:
        for p in game.problems:
            print("problem:", p)
        print("Fix these first (dd check lists them).")
        return 1
    host = load_host()
    simulate = bool(args.simulate) or simulate_on()
    bind = args.host or host["studio"]["host"]
    port = int(args.port or host["studio"]["port"])
    pin = args.pin if args.pin is not None else str(host["studio"].get("pin") or "")
    server = make_server(game, host=bind, port=port, simulate=simulate, pin=pin)
    mode = "practice mode (nothing real runs)" if simulate else "real mode"
    print(f"{NAME} studio for {game.name}, {mode}: http://{'<this-pc>' if bind == '0.0.0.0' else bind}:{port}/", flush=True)
    if bind == "0.0.0.0":
        print("Open it from a phone on the same network." + (" PIN is on." if pin else " No PIN: anyone on this network can open it."), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def cmd_version(args) -> int:
    print(f"{NAME} {__version__} ({MILESTONE})")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="dd", description=f"{NAME}: a phone studio and pipeline for game art made with ComfyUI.")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("init", help="set up a game: depthdriver.toml and starter types")
    s.add_argument("path", nargs="?")
    s.add_argument("--name")
    s.add_argument("--types", nargs="*", help="only these starter types")
    s.add_argument("--force", action="store_true", help="add missing starter files to an existing setup")
    s.add_argument("--no-host", action="store_true", help="do not write this machine's host file")
    s.set_defaults(fn=cmd_init)
    for name, fn, text in (("check", cmd_check, "validate the game's config, types, recipes and lists (offline)"),
                           ("doctor", cmd_doctor, "check this machine and the game; runs nothing")):
        s = sub.add_parser(name, help=text)
        s.add_argument("--game")
        s.set_defaults(fn=fn)
    s = sub.add_parser("studio", help="start the phone studio")
    s.add_argument("--game")
    s.add_argument("--simulate", action="store_true", help="practice mode: separate store, fake jobs, no GPU")
    s.add_argument("--host")
    s.add_argument("--port", type=int)
    s.add_argument("--pin")
    s.set_defaults(fn=cmd_studio)
    s = sub.add_parser("version", help="print the version")
    s.set_defaults(fn=cmd_version)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.fn(args) or 0)


if __name__ == "__main__":
    sys.exit(main())
