#!/usr/bin/env python3
"""Retake the README screenshots in docs/media/ (practice mode, a made-up game, phone size).

    python tools/readme_shots.py [--chrome /usr/bin/google-chrome] [--out docs/media]

Makes a fresh starter game called "Lantern Hollow" in a temp folder, adds a few subjects through the studio
API, runs practice jobs (placeholder pictures, nothing is generated), and shoots the studio at Pixel 7 size.
Each picture is reduced to a small palette PNG so it stays under the release check's docs/media limit.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
os.environ.setdefault("DD_SIM_DELAY", "0.1")

from PIL import Image  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

from tests.e2e.e2e import Run, start  # noqa: E402
from tests.walk import sample  # noqa: E402

GAME = "Lantern Hollow"
WORDS = {
    "summary": {
        "enemy": "A slow stone guardian, overgrown with moss that glows when it wakes.",
        "item": "A small brass lantern that never runs out of ember oil.",
        "character": "The lamplighter who walks the hollow at dusk, keeping the dark back.",
        "area": "A flooded library where lanterns float between the shelves.",
    },
    "look": "Rounded mossy stones, two amber eyes, chunky readable silhouette.",
    "palette": "Moss green, slate grey, amber glow",
}


def fill(r: Run, sid: str, type_id: str, step: str) -> None:
    row = next(s for s in r.subj(sid)["steps"] if s["id"] == step)
    data = {}
    for f in row["fields"]:
        if f["key"] == "summary":
            data[f["key"]] = WORDS["summary"].get(type_id) or sample(f)
        elif f["key"] in WORDS and f["kind"] in ("text", "long"):
            data[f["key"]] = WORDS[f["key"]]
        else:
            data[f["key"]] = sample(f)
    st, out = r.api(f"/subjects/{sid}/sections/{step}", {"data": data})
    assert st == 200, out


def subject(r: Run, type_id: str, name: str) -> str:
    st, out = r.api("/subjects", {"type": type_id, "name": name})
    assert st == 200, out
    sid = out["subject"]["id"]
    r.make(sid, "start")
    fill(r, sid, type_id, "details")
    r.api(f"/subjects/{sid}/steps/details", {"action": "finish"})
    return sid


def shrink(src: Path, dest: Path) -> int:
    img = Image.open(src).convert("RGB")
    img = img.resize((img.width * 3 // 4, img.height * 3 // 4), Image.LANCZOS)
    img.quantize(colors=96, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(dest, optimize=True)
    return dest.stat().st_size


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome")
    ap.add_argument("--out", default=str(REPO / "docs" / "media"))
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="dd-shots-"))
    os.environ["DD_HOST_FILE"] = str(tmp / "host.toml")
    game = tmp / "lantern-hollow"
    subprocess.run([sys.executable, str(REPO / "dd.py"), "init", str(game), "--name", GAME, "--no-host"], check=True, capture_output=True)
    server, base = start(game)
    r = Run(base, tmp / "raw", "readme")
    raw = tmp / "raw"

    golem = subject(r, "enemy", "Moss Golem")
    fill(r, golem, "enemy", "description")
    r.job(golem, "generate", "description", {"count": 4})
    lantern = subject(r, "item", "Ember Lantern")
    r.walk_to(lantern, None)
    wren = subject(r, "character", "Wren the Lamplighter")
    subject(r, "area", "Sunken Library")
    r.api("/status", {"scope": "workflows", "key": "qwen-int8", "state": "working", "note": "Clean silhouettes at 256 px."})
    r.api("/status", {"scope": "actions", "key": "character/body/smooth", "state": "broken", "note": "Hands come out melted on the side view."})

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=args.chrome) if args.chrome else p.chromium.launch()
        ctx = browser.new_context(**{**p.devices["Pixel 7"], "device_scale_factor": 2})
        pg = ctx.new_page()
        pg.set_default_timeout(15000)

        def go(h: str, wait: str) -> None:
            pg.goto(base + "/#" + h)
            pg.wait_for_selector(wait)
            pg.wait_for_timeout(500)

        def shot(name: str) -> None:
            pg.screenshot(path=str(raw / f"{name}.png"))

        go("/", ".attn-head")
        shot("home")
        go(f"/s/{golem}", ".step-row")
        shot("steps")
        go(f"/s/{golem}/step/description", "button.primary:has-text('Review pictures')")
        pg.evaluate("document.querySelector('.grid, .pics, .thumbs')?.scrollIntoView({block: 'center'})")
        pg.wait_for_timeout(300)
        shot("pictures")
        pg.click("button.primary:has-text('Review pictures')")
        pg.wait_for_url("**/pic?**")
        pg.wait_for_timeout(600)
        shot("review")
        jid = pg.evaluate("""async ([sid]) => { const jobs = await import('/js/jobs.js');
            const job = await jobs.start('generate', sid, { count: 2 }, { step: 'description', ackSoft: true });
            return job && job.id; }""", [golem])
        job = r.wait_job(jid)
        # "Did that work?" is a card on the job screen now, asked once the
        # run's pictures all carry a verdict — judge them through the same
        # API the picture screen posts to, then open the job screen.
        for pic in job.get("pictures") or []:
            if pic.get("state") == "pending":
                st, resp = r.api(f"/subjects/{golem}/stills", {"path": pic["path"], "state": "approved"})
                assert st == 200, resp
        go(f"/job/{jid}", ".ask-card")
        pg.wait_for_timeout(400)
        shot("did-that-work")
        pg.click(".ask-card button.good:has-text('It worked')")
        pg.wait_for_timeout(3500)  # let the toast go
        go("/coverage?show=build", ".build-sec")
        shot("build-list")
        # Hardware profiles moved to their own page (#/hardware); its top
        # card is this PC, which is what this shot has always shown.
        go("/hardware", "section.card:has-text('Hardware profiles')")
        pg.wait_for_timeout(400)
        shot("this-pc")
        browser.close()
    server.shutdown()
    total = 0
    for src in sorted(raw.glob("*.png")):
        size = shrink(src, out / src.name)
        total += size
        print(f"{out / src.name}: {size // 1024} KB")
    print(f"{total // 1024} KB in all; wren={wren}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
