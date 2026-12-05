"""The per-machine host file: where ComfyUI, its outputs and Blender live, GPU size, studio network.

Machine paths never go in a game repo. Location: DD_HOST_FILE, else %APPDATA%\\DepthDriver\\host.toml on
Windows, else $XDG_CONFIG_HOME/depthdriver/host.toml (~/.config/depthdriver/host.toml).
Env vars override single values (see ENV).
"""
from __future__ import annotations

import copy
import os
import sys
import tomllib
from pathlib import Path

DEFAULTS: dict = {
    "comfy": {"url": "http://127.0.0.1:8188", "root": "", "output": "", "models": ""},
    "blender": {"path": ""},
    "rig": {"make_it_animatable": "", "skintokens": ""},
    "ollama": {"url": "http://127.0.0.1:11434"},
    "gpu": {"vram_gb": 16, "profile": "16gb"},
    "studio": {"host": "0.0.0.0", "port": 8189, "pin": ""},
    "me": {"name": ""},
    "ops": {"allow": [], "folder": False},
}

ENV = {
    "DD_COMFY_URL": ("comfy", "url"), "DD_COMFY_ROOT": ("comfy", "root"), "DD_COMFY_OUTPUT": ("comfy", "output"),
    "DD_COMFY_MODELS": ("comfy", "models"), "DD_BLENDER": ("blender", "path"), "DD_GPU_PROFILE": ("gpu", "profile"),
    "DD_STUDIO_HOST": ("studio", "host"), "DD_STUDIO_PORT": ("studio", "port"), "DD_STUDIO_PIN": ("studio", "pin"),
    "DD_ME_NAME": ("me", "name"),
}

TEMPLATE = """# DepthDriver host file: this machine only. Never commit it to a game repo.
[comfy]
url = "http://127.0.0.1:8188"
root = ""        # ComfyUI folder that holds models/ and custom_nodes/ (Comfy Desktop: its ComfyUI folder)
output = ""      # ComfyUI output folder, if it is not <root>/output
models = ""      # Only if models live outside <root>/models

[blender]
path = ""        # blender executable; empty means look on PATH and in the usual install folders

[rig]
make_it_animatable = ""   # optional: a Make-It-Animatable v2 checkout (dd checks it can run; it is not shipped)
skintokens = ""           # optional: a SkinTokens checkout

[gpu]
vram_gb = 16
profile = "16gb" # a file in DepthDriver's profiles/: 8gb, 12gb, 16gb (reference), 24gb. `dd profiles` lists them.

[studio]
host = "0.0.0.0" # LAN; use 127.0.0.1 for this PC only
port = 8189
pin = ""         # optional: phones must enter this once before the studio opens

[me]
name = ""        # your name, written on marks and notes you set in the studio

# Ops from outside DepthDriver are off. Both switches are here (not in a game repo), so a cloned
# repo cannot enable its own code. An op is Python that runs with your permissions.
# [ops]
# folder = true          # load this game's <content>/ops/*.py
# allow = ["my_op_id"]   # op ids an installed package (entry point group depthdriver.ops) may add
"""


def host_path(env: dict | None = None) -> Path:
    env = os.environ if env is None else env
    if env.get("DD_HOST_FILE"):
        return Path(env["DD_HOST_FILE"]).expanduser()
    if sys.platform == "win32" and env.get("APPDATA"):
        return Path(env["APPDATA"]) / "DepthDriver" / "host.toml"
    base = Path(env.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "depthdriver" / "host.toml"


def load_host(env: dict | None = None) -> dict:
    env = os.environ if env is None else env
    out = copy.deepcopy(DEFAULTS)
    path = host_path(env)
    out["_path"] = str(path)
    out["_exists"] = path.is_file()
    if path.is_file():
        with open(path, "rb") as fh:
            doc = tomllib.load(fh)
        for section, values in doc.items():
            if isinstance(values, dict):
                out.setdefault(section, {}).update(values)
    for var, (section, key) in ENV.items():
        if env.get(var) not in (None, ""):
            value: object = env[var]
            if isinstance(DEFAULTS[section].get(key), int):
                try:
                    value = int(value)  # type: ignore[arg-type]
                except ValueError:
                    pass
            out[section][key] = value
    return out


def write_template(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(TEMPLATE, encoding="utf-8")
    return path


def who(host: dict | None = None) -> str | None:
    """The name from [me] name (or DD_ME_NAME). None when it is unset, so marks omit `by`."""
    host = load_host() if host is None else host
    name = str((host.get("me") or {}).get("name") or "").strip()
    return name or None
