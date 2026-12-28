#!/usr/bin/env python3
"""Rerun the candidate workflows kept for future work (DD #3035, docs/macos-setup.md).

    python tools/candidateset.py --list
    python tools/candidateset.py --out FOLDER [--fetch] [--image PICTURE] [CASE ...]

Each case in tools/candidates/manifest.yaml is a saved ComfyUI workflow that takes DD:image and saves
through DD:save. The runner feeds it a picture, saves the output, checks that output
and records the time and, on macOS, the ComfyUI process's peak memory in results.jsonl.
Without --image it draws the manifest's subject with a catalog still workflow.
--fetch downloads missing model files into ComfyUI's models folder.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

REPO = Path(__file__).resolve().parents[1]
HERE = REPO / "tools" / "candidates"
sys.path.insert(0, str(REPO))

from PIL import Image, ImageChops, ImageStat  # noqa: E402

from depthdriver import yamlio  # noqa: E402
from depthdriver.comfy import variants  # noqa: E402
from depthdriver.comfy import workflows as W  # noqa: E402
from depthdriver.comfy.client import Client, ComfyError  # noqa: E402
from depthdriver.config.host import load_host  # noqa: E402
from depthdriver import shipcatalog as catalog  # noqa: E402
from depthdriver import hwprofiles as profiles  # noqa: E402
from depthdriver.setup import core, managed  # noqa: E402

INPUTS = ["DD:image", "DD:save"]
CHECKS = ("mask", "map", "upscale", "pose")
REQUIRED = ("id", "model", "does", "file", "model_file", "download", "input_px", "scale",
            "check", "mps_mib", "seconds", "future")


def load(folder: Path = HERE) -> dict:
    return yamlio.load(folder / "manifest.yaml")  # type: ignore[return-value]


def problems(doc: dict, folder: Path = HERE) -> list[str]:
    """What keeps a case from being rerun or adopted into the catalog."""
    out: list[str] = []
    profile = profiles.all_profiles().get(doc.get("profile"))
    if profile is None:
        return [f"no profile named {doc.get('profile')}"]
    subject = catalog.workflow((doc.get("subject") or {}).get("workflow", ""))
    if subject is None or subject["id"] not in profiles.installs(profile):
        out.append("the subject's workflow is not one the profile installs")
    seen: set[str] = set()
    for case in doc.get("cases") or []:
        cid = case.get("id", "?")
        missing = [k for k in REQUIRED if case.get(k) in (None, "")]
        if missing:
            out.append(f"{cid}: missing {', '.join(missing)}")
            continue
        if cid in seen:
            out.append(f"{cid}: named twice")
        seen.add(cid)
        if catalog.workflow(cid):
            out.append(f"{cid}: the catalog already has this workflow; remove the candidate")
        if case["check"] not in CHECKS:
            out.append(f"{cid}: unknown check {case['check']}")
        if profiles.fit(profile, case)["state"] == "too_big":
            out.append(f"{cid}: {case['mps_mib']} MiB is over the {profile['id']} budget")
        src = case["download"]
        for key in ("repo", "path", "folder", "size", "license", "page"):
            if not src.get(key):
                out.append(f"{cid}: download has no {key}")
        try:
            ui = W.load(folder / case["file"])
            api = variants.build_variant(ui)
        except (W.WorkflowError, ValueError, OSError) as exc:
            out.append(f"{cid}: {exc}")
            continue
        out += [f"{cid}: {p}" for p in W.problems(ui, expect=INPUTS)]
        out += variants.input_problems(cid, ui, api, INPUTS)
        loaders = [n["class_type"] for n in api.values() if case["model_file"] in n["inputs"].values()]
        if not loaders:
            out.append(f"{cid}: its workflow does not load {case['model_file']}")
        for cls in loaders:
            want = variants.LOADER_FOLDERS.get(cls)
            if want and want != src.get("folder"):
                out.append(f"{cid}: {cls} reads {want}, but download names {src.get('folder')}")
    return out


def judge(case: dict, source: Path, output: Path) -> list[str]:
    """Plain-words failures of one output: the wrong size, or an empty or flat result."""
    with Image.open(source) as a, Image.open(output) as b:
        src, got = a.convert("RGB"), b.convert("RGB")
    want = (src.width * case["scale"], src.height * case["scale"])
    if got.size != want:
        return [f"output is {got.width}x{got.height}, expected {want[0]}x{want[1]}"]
    grey = got.convert("L")
    hist = grey.histogram()
    total = got.width * got.height
    check = case["check"]
    if check == "mask":
        share = sum(hist[128:]) / total
        if not 0.02 < share < 0.95:
            return [f"the mask covers {share:.0%} of the picture"]
    elif check == "map":
        if max(ImageStat.Stat(got).stddev) < 5:
            return ["the map is flat"]
    elif check == "upscale":
        diff = ImageChops.difference(got.resize(src.size, Image.LANCZOS), src)
        drift = sum(ImageStat.Stat(diff).mean) / 3
        if drift > 30:
            return [f"the enlarged picture differs from its source by {drift:.0f} levels"]
    elif check == "pose":
        lit = sum(hist[32:]) / total
        if not 0.001 < lit < 0.3:
            return [f"the skeleton covers {lit:.1%} of the picture"]
    return []


def comfy_pid(url: str) -> int | None:
    port = urlparse(url).port or 8188
    done = subprocess.run(["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-t"],
                          capture_output=True, text=True)
    pids = done.stdout.split()
    return int(pids[0]) if pids else None


class Peak:
    """The highest memory footprint of a macOS process while the block runs."""

    def __init__(self, pid: int | None):
        self.pid, self.peak = pid, 0
        self.stop = threading.Event()

    def _watch(self) -> None:
        lib = ctypes.CDLL("/usr/lib/libproc.dylib")
        buf = (ctypes.c_uint64 * 64)()
        while not self.stop.is_set():
            if lib.proc_pid_rusage(self.pid, 4, buf) == 0:
                self.peak = max(self.peak, buf[9])  # ri_phys_footprint
            self.stop.wait(0.02)

    def __enter__(self) -> "Peak":
        if self.pid is not None:
            self.thread = threading.Thread(target=self._watch, daemon=True)
            self.thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self.stop.set()
        if self.pid is not None:
            self.thread.join()

    @property
    def mib(self) -> int | None:
        return round(self.peak / 2**20) if self.peak else None


def queue(client: Client, ui: dict, values: dict, dest: Path) -> Path:
    item = client.wait(client.queue(W.to_api(ui, values)), poll=0.1)
    client.save_first(item, dest)
    client.clear_outputs(item)
    return dest


def subject_picture(client: Client, spec: dict, out: Path) -> Path:
    dest = out / "subject.png"
    if dest.is_file():
        return dest
    ui = W.load(variants.workflows_dir() / catalog.workflow(spec["workflow"])["file"])
    values = {k: spec[k] for k in ("prompt", "negative", "seed")}
    return queue(client, ui, {**values, "save": "dd/candidate-subject"}, dest)


def run_case(client: Client, case: dict, picture: Path, out: Path, runs: int, pid: int | None) -> list[dict]:
    ui = W.load(HERE / case["file"])
    side = case["input_px"]
    with Image.open(picture) as im:
        base = im.convert("RGB").resize((side, side), Image.LANCZOS)
    rows = []
    for i in range(runs):
        # One changed pixel keeps ComfyUI from answering a repeat out of its cache.
        src = base.copy()
        r, g, b = src.getpixel((0, 0))
        src.putpixel((0, 0), ((r + i) % 256, g, b))
        source = out / f"{case['id']}-input.png"
        src.save(source)
        name = client.upload(source)
        output = out / f"{case['id']}-{i}.png"
        start = time.monotonic()
        with Peak(pid) as peak:
            try:
                queue(client, ui, {"image": name, "save": f"dd/{case['id']}"}, output)
                failures = judge(case, source, output)
            except ComfyError as exc:
                failures = [str(exc)]
        rows.append({"case": case["id"], "run": i, "ok": not failures, "failures": failures,
                     "seconds": round(time.monotonic() - start, 1), "mib": peak.mib,
                     "output": output.name})
        if failures:
            break
    return rows


def ensure_model(case: dict, models: Path, fetch: bool) -> str | None:
    """None when the case's model file stands, else why the case cannot run."""
    src = case["download"]
    dest = models / src["folder"] / case["model_file"]
    if dest.is_file():
        if dest.stat().st_size != src["size"]:
            return f"{dest} is not the recorded {src['size']} bytes"
        return None
    if not fetch:
        return f"{case['model_file']} is missing; pass --fetch to download it"
    print(f"Downloading {case['model_file']} ({src['size'] / 2**20:,.0f} MiB, {src['license']})", flush=True)
    try:
        core.fetch(src, dest, token=core.hf_token())
    except OSError as exc:
        return f"downloading {case['model_file']} failed ({exc})"
    return None


def main(argv: list[str] | None = None) -> int:
    doc = load()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cases", nargs="*", help="case ids; every case when none is named")
    ap.add_argument("--list", action="store_true", help="list the cases and stop")
    ap.add_argument("--out", type=Path, help="folder for the outputs and results.jsonl")
    ap.add_argument("--image", type=Path, help="the picture to feed; default: draw the manifest's subject")
    ap.add_argument("--fetch", action="store_true", help="download missing model files")
    ap.add_argument("--runs", type=int, default=3, help="runs of each case (default 3)")
    ap.add_argument("--comfy-root", type=Path, help="ComfyUI folder; default: the host file's")
    args = ap.parse_args(argv)
    bad = problems(doc)
    if bad:
        print("\n".join(bad), file=sys.stderr)
        return 1
    cases = {c["id"]: c for c in doc["cases"]}
    if args.list:
        for c in cases.values():
            print(f"{c['id']}: {c['model']}, {c['mps_mib']:,} MiB, {c['download']['license']}. {c['does']}.")
        return 0
    unknown = [c for c in args.cases if c not in cases]
    if unknown:
        ap.error(f"no case named {', '.join(unknown)}")
    if args.out is None:
        ap.error("--out FOLDER is needed to run cases")
    host = load_host()
    comfy = host["comfy"]
    root = args.comfy_root or (Path(comfy["root"]).expanduser() if comfy.get("root") else managed.default_root())
    models = Path(comfy["models"]).expanduser() if comfy.get("models") and not args.comfy_root else root / "models"
    client = Client.from_host(host)
    if not core.comfy_up(client.url):
        print(f"ComfyUI is not answering at {client.url}; start it with tools/setup_macos.sh", file=sys.stderr)
        return 1
    args.out.mkdir(parents=True, exist_ok=True)
    pid = comfy_pid(client.url) if sys.platform == "darwin" else None
    picture = args.image or subject_picture(client, doc["subject"], args.out)
    failed = 0
    with open(args.out / "results.jsonl", "a", encoding="utf-8") as log:
        for cid in args.cases or list(cases):
            case = cases[cid]
            why = ensure_model(case, models, args.fetch)
            if why:
                rows = [{"case": cid, "run": 0, "ok": False, "failures": [why], "seconds": None, "mib": None}]
            else:
                client.free()
                time.sleep(4)
                rows = run_case(client, case, picture, args.out, args.runs, pid)
            for row in rows:
                log.write(json.dumps(row) + "\n")
            log.flush()
            fails = [f for row in rows for f in row["failures"]]
            failed += bool(fails)
            peak = max((row["mib"] or 0 for row in rows), default=0)
            memory = f", peak {peak:,} MiB (recorded {case['mps_mib']:,})" if peak else ""
            print(f"{cid}: {'FAIL ' + '; '.join(fails) if fails else 'ok'}{memory}", flush=True)
    client.free()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
