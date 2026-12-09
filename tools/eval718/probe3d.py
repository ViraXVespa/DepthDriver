"""Issue #718: can ComfyUI's native Load3D render a mesh headlessly?

The review step is an API client — it has no browser viewport. The
Load3D node's rendered-image output may be produced by the frontend's
3D widget (its `image` input is a LOAD_3D bundle), in which case an
API-only run cannot use it. This probe settles it empirically: copy
the pinned GLB into ComfyUI's input folder, queue a minimal
Load3D -> SaveImage graph, and report what comes back — an execution
error, no image, a blank image, or an actual render (pixel variance
and colour count say which).
"""
from __future__ import annotations

import json
import os
import shutil
import time
import urllib.request
import uuid
from pathlib import Path

COMFY = os.environ.get("COMFY_URL", "http://127.0.0.1:8188")
INPUT_DIR = Path(r"C:\Users\Vira\AppData\Local\Comfy-Desktop\ComfyUI-Shared\input")
OUTPUT_DIR = Path(r"C:\Users\Vira\AppData\Local\Comfy-Desktop\ComfyUI-Shared\output")
GLB = Path(r"C:\Users\Vira\Muse\queue\proof-709\smoke-artifacts"
           r"\workflow--hunyuan-2.1\latest\item-art_00311_.glb")


def post(url: str, payload: dict) -> dict:
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    target = INPUT_DIR / GLB.name
    shutil.copyfile(GLB, target)
    print("copied glb to input:", target, target.stat().st_size, flush=True)
    graph = {
        "1": {"class_type": "Load3D",
              "inputs": {"model_file": GLB.name, "width": 512, "height": 512}},
        "2": {"class_type": "SaveImage",
              "inputs": {"images": ["1", 0], "filename_prefix": "dd/eval718/load3d"}},
        "3": {"class_type": "SaveImage",
              "inputs": {"images": ["1", 3], "filename_prefix": "dd/eval718/load3d-normal"}},
    }
    try:
        out = post(f"{COMFY}/prompt", {"prompt": graph, "client_id": uuid.uuid4().hex})
    except urllib.error.HTTPError as exc:
        print("prompt HTTP error:", exc.code, exc.read().decode("utf-8", "replace")[:800], flush=True)
        return 1
    print("prompt reply:", json.dumps(out)[:600], flush=True)
    if out.get("node_errors"):
        print("NODE ERRORS — Load3D cannot run from the API as shaped.", flush=True)
        return 0
    prompt_id = out["prompt_id"]
    deadline = time.time() + 600
    while time.time() < deadline:
        with urllib.request.urlopen(f"{COMFY}/history/{prompt_id}", timeout=60) as resp:
            hist = json.loads(resp.read().decode("utf-8"))
        item = hist.get(prompt_id)
        if item and (item.get("status") or {}).get("completed"):
            print("status:", json.dumps(item.get("status"))[:400], flush=True)
            from PIL import Image

            for nid, node in (item.get("outputs") or {}).items():
                for img in node.get("images") or []:
                    p = OUTPUT_DIR / (img.get("subfolder") or "") / img["filename"]
                    if not p.is_file():
                        print("output listed but missing:", p, flush=True)
                        continue
                    with Image.open(p) as im:
                        rgb = im.convert("RGB")
                        colours = len(set(rgb.resize((64, 64)).getdata()))
                    print(f"node {nid} image {p.name}: size={im.size} colours64={colours}",
                          flush=True)
            return 0
        time.sleep(4)
    print("TIMEOUT waiting for Load3D prompt", flush=True)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
