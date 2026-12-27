"""Tool discovery: finding the machine's Blender and Godot (issue #1794).

Setup-side machinery, shared by the doctor and the drivers that run
the tools: a tool is found from the host file's recorded path, then
PATH, then the usual install folders. Nothing here runs a tool.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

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
