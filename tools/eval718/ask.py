"""Issue #718 evaluation: run review asks against the laptop's ComfyUI.

Usage (repo venv python, PYTHONPATH at this repo clone):

    python tools/eval718/ask.py --model gemma4 --rep sprite \
        --case workflow:hunyuan-2.1 --readings 3

Models (name -> CLIPLoader file + type):
    incumbent  qwen3vl_8b_int8_convrot.safetensors (the production pick)
    gemma4     gemma4_12b_int8_convrot.safetensors
    qwen35     qwen3.5_9b_int8_convrot.safetensors

Each reading replicates the production review_entry ask loop (issue
#716 contract): ask once; a reply with no readable answers that does
not open with an overall No is asked once more with the retry note.
Replies are parsed with the production parser (smoke.review) and the
full record — model, representation, case, reading, both raw replies,
answers, outcome — is appended to results.jsonl in EVAL718_HOME
(default C:\\Users\\Vira\\Muse\\eval-718). The ComfyUI graph is the
catalog's own review graph (workflows/api/qwen3-vl-int8.json) with
only the loader's file/type, the crop size, the prompt and the save
prefix changed.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
import uuid
from pathlib import Path

HOME = Path(os.environ.get("EVAL718_HOME", r"C:\Users\Vira\Muse\eval-718"))
COMFY = os.environ.get("COMFY_URL", "http://127.0.0.1:8188")
OUTPUT_DIR = Path(os.environ.get(
    "COMFY_OUTPUT_DIR",
    r"C:\Users\Vira\AppData\Local\Comfy-Desktop\ComfyUI-Shared\output"))

# The loader type is "stable_diffusion" for every file: this ComfyUI
# build's CLIPLoader type enum has no gemma4/qwen entry at all (probed
# via /object_info) — the shipped qwen3-vl graph loads its file under
# that type and the build detects the encoder from the file itself.
MODELS = {
    "incumbent": ("qwen3vl_8b_int8_convrot.safetensors", "stable_diffusion"),
    "gemma4": ("gemma4_12b_int8_convrot.safetensors", "stable_diffusion"),
    "qwen35": ("qwen3.5_9b_int8_convrot.safetensors", "stable_diffusion"),
}


def _post(url: str, data: bytes, ctype: str) -> dict:
    req = urllib.request.Request(url, data=data, headers={"Content-Type": ctype})
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read().decode("utf-8"))


def upload_image(path: Path) -> str:
    boundary = "----dd718" + uuid.uuid4().hex
    body = b""
    body += f"--{boundary}\r\n".encode()
    body += (f'Content-Disposition: form-data; name="image"; '
             f'filename="{path.name}"\r\n').encode()
    body += b"Content-Type: image/png\r\n\r\n" + path.read_bytes() + b"\r\n"
    body += f"--{boundary}\r\n".encode()
    body += b'Content-Disposition: form-data; name="overwrite"\r\n\r\ntrue\r\n'
    body += f"--{boundary}--\r\n".encode()
    out = _post(f"{COMFY}/upload/image", body, f"multipart/form-data; boundary={boundary}")
    return out["name"]


def history_text(outputs: dict, node_id: str) -> str:
    node = outputs.get(node_id) or {}
    texts = []
    for item in node.get("text") or []:
        if isinstance(item, dict):
            p = OUTPUT_DIR / (item.get("subfolder") or "") / item.get("filename", "")
            if p.is_file():
                texts.append(p.read_text(encoding="utf-8", errors="replace"))
        elif isinstance(item, str):
            texts.append(item)
    return "\n".join(texts)


def make_ask(model: str, template: dict):
    clip_file, clip_type = MODELS[model]

    def ask(picture: Path, text: str) -> str:
        from PIL import Image

        with Image.open(picture) as im:
            width, height = im.size
        name = upload_image(picture)
        graph = json.loads(json.dumps(template))
        graph["1"]["inputs"]["image"] = name
        graph["2"]["inputs"].update({"width": width, "height": height, "x": 0, "y": 0})
        graph["5"]["inputs"].update({"clip_name": clip_file, "type": clip_type})
        graph["6"]["inputs"]["prompt"] = text
        tag = f"dd/eval718/{model}-{uuid.uuid4().hex[:10]}"
        graph["7"]["inputs"]["filename_prefix"] = tag
        graph["8"]["inputs"]["filename_prefix"] = tag + "-thinking"
        client_id = uuid.uuid4().hex
        out = _post(f"{COMFY}/prompt",
                    json.dumps({"prompt": graph, "client_id": client_id}).encode(),
                    "application/json")
        prompt_id = out["prompt_id"]
        deadline = time.time() + 1800
        while time.time() < deadline:
            with urllib.request.urlopen(f"{COMFY}/history/{prompt_id}", timeout=60) as resp:
                hist = json.loads(resp.read().decode("utf-8"))
            item = hist.get(prompt_id)
            if item:
                status = (item.get("status") or {}).get("status_str")
                if status == "error":
                    raise RuntimeError(f"comfy execution error: {json.dumps(item.get('status'))[:400]}")
                if (item.get("status") or {}).get("completed"):
                    outputs = item.get("outputs") or {}
                    content = history_text(outputs, "7")
                    thinking = history_text(outputs, "8")
                    return content or thinking
            time.sleep(5)
        raise TimeoutError(f"comfy prompt {prompt_id} did not finish in 1800s")

    return ask


def one_reading(row: dict, ask) -> dict:
    from depthdriver.smoke import review as review_mod

    picture = Path(row["sheet"])
    prompt = row["prompt"]
    reply = ask(picture, prompt)
    answers, explanation = review_mod.parse_reply(reply)
    asks = 1
    replies = [reply]
    if answers is None and review_mod.summary_verdict(reply) is not False:
        reply = ask(picture, review_mod._retry_prompt(prompt))
        replies.append(reply)
        answers, explanation = review_mod.parse_reply(reply)
        asks = 2
    if answers is not None:
        outcome = "pass" if all(answers.values()) else "fail"
    elif review_mod.summary_verdict(reply) is False:
        outcome = "fail"
    else:
        outcome = "unparseable"
    return {"outcome": outcome, "answers": answers, "explanation": explanation,
            "asks": asks, "replies": replies}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True, choices=sorted(MODELS))
    ap.add_argument("--rep", required=True, choices=("old", "sprite", "comfy"))
    ap.add_argument("--case", required=True)
    ap.add_argument("--readings", type=int, default=3)
    args = ap.parse_args()

    manifest = json.loads((HOME / "manifest.json").read_text(encoding="utf-8"))
    rows = [r for r in manifest if r["case"] == args.case and r["rep"] == args.rep]
    if not rows:
        print("NO MANIFEST ROW for", args.case, args.rep, flush=True)
        return 2
    row = rows[0]
    repo = Path(__file__).resolve().parents[2]
    template = json.loads((repo / "workflows" / "api" / "qwen3-vl-int8.json")
                          .read_text(encoding="utf-8"))
    ask = make_ask(args.model, template)
    results_path = HOME / "results.jsonl"
    for i in range(args.readings):
        started = time.time()
        try:
            got = one_reading(row, ask)
        except Exception as exc:  # one bad reading must not sink the batch
            got = {"outcome": "error", "problem": f"{type(exc).__name__}: {exc}"}
        record = {"model": args.model, "rep": args.rep, "case": args.case,
                  "reading": i + 1, "machine_verdict": row.get("machine_verdict"),
                  "seconds": round(time.time() - started, 1), **got}
        with results_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        answers = got.get("answers")
        words = ("?".join("Y" if v else "N" for v in answers.values())
                 if answers else got["outcome"])
        print(f"RESULT {args.model} {args.rep} {args.case} #{i + 1}: "
              f"{got['outcome']} [{words}] asks={got.get('asks')} "
              f"{record['seconds']}s", flush=True)
        if got.get("explanation"):
            safe = got["explanation"].encode("ascii", "replace").decode()[:300]
            print("  why:", safe.replace("\n", " "), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
