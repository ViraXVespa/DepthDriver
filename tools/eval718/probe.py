"""Issue #718 evaluation probe: what the laptop's ComfyUI offers.

Prints the CLIPLoader type enum (which loader types this build knows),
whether TextGenerateV2 and the 3D nodes (Load3D, Load3DAnimation and
friends) exist, and the text-encoder files already on disk.
"""
from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path

COMFY = os.environ.get("COMFY_URL", "http://127.0.0.1:8188")
MODELS_DIR = Path(r"C:\Users\Vira\AppData\Local\Comfy-Desktop\ComfyUI-Shared\models")


def get(path: str) -> dict:
    with urllib.request.urlopen(f"{COMFY}{path}", timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    info = get("/object_info/CLIPLoader")
    node = info.get("CLIPLoader") or {}
    types = ((((node.get("input") or {}).get("required") or {}).get("type") or [[]])[0])
    print("CLIPLoader types:", types, flush=True)
    for name in ("TextGenerateV2", "Load3D", "Load3DAnimation", "Preview3D",
                 "Preview3DAnimation", "SaveGLB", "Load3DAdvanced"):
        got = get(f"/object_info/{name}")
        print(f"node {name}: {'present' if got else 'ABSENT'}", flush=True)
        if got and name.startswith("Load3D"):
            req = ((got[name].get("input") or {}).get("required") or {})
            print("   inputs:", {k: (v[0] if isinstance(v, list) and v and not isinstance(v[0], list) else type(v).__name__) for k, v in req.items()}, flush=True)
            print("   outputs:", got[name].get("output_name"), flush=True)
    enc = MODELS_DIR / "text_encoders"
    if enc.is_dir():
        for f in sorted(enc.iterdir()):
            if f.is_file():
                print("enc file:", f.name, f.stat().st_size, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
