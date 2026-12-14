#!/usr/bin/env python3
"""Build the GitHub Pages demo of the studio in practice mode.

Assembles a static demo of the studio: the real frontend (depthdriver/studio/web/)
plus a JS demo shim (tools/pages_demo/demo-api.js) that answers the studio API
(/api/studio/...) from demo data in the browser, so the demo runs on static
hosting with no server. The demo game is the minigame fixture, run through the
real practice-mode backend once at build time; its answers are snapshotted
into demo-data.json, and the pictures jobs make come from a small pool of
generated placeholder files.

The demo is generated output: never edit the output dir by hand, and never
copy the shim into depthdriver/studio/web/ — the real studio must not change.
Why the generated tree is committed at all is a recorded decision:
docs/decisions.md, 2026-12-12 (issue #957).
The build also rewrites fileUrl in the *copied* api.js so pictures load as
plain static files (a <img> src is not a fetch call, so the shim cannot
intercept it); the real api.js is untouched.

    python tools/build_pages_demo.py [--out DIR] [--game DIR]
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from depthdriver.config.load import load_game  # noqa: E402
from depthdriver.core.jobs import Job, Registry  # noqa: E402
from depthdriver.studio import fakes  # noqa: E402
from depthdriver.studio.api import Api  # noqa: E402
from depthdriver.studio.sim import SimBackend  # noqa: E402

WEB_DIR = REPO / "depthdriver" / "studio" / "web"
SHIM = REPO / "tools" / "pages_demo" / "demo-api.js"
FIXTURE = REPO / "tests" / "fixtures" / "minigame"

FIXED_TIME = "2026-12-06T00:00"
TIME_KEYS = {"at", "created", "finished", "exported_at", "done_at", "reopened_at", "seen_at", "updated"}
# Keys that carry the builder's identity — the host file's [me] name, written
# onto whatever it touches: marks, notes and reports say `by`, a report marked
# seen says `seen_by`, the info payload says `me`, and data docs say
# `updated_by`. A nameless host writes None for the first three and omits
# `updated_by` entirely (data's _sign skips it), so the scrub mirrors that
# exactly: None where a nameless build writes None, dropped where it omits.
# Anything less leaks the builder's name into the committed demo on a local
# rebuild; a null `updated_by` would still differ from a nameless build byte
# for byte. Those keys are the ones the studio writes today. A snapshot
# field added later is not on the list, so scrub also clears any string
# whose whole value is the builder's name (issue #979).
IDENTITY_NONE_KEYS = {"by", "seen_by", "me"}
IDENTITY_DROP_KEYS = {"updated_by"}
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".glb", ".wav")

# The fileUrl line in depthdriver/studio/web/js/api.js, and what the demo's
# copy says instead: a plain relative path, so <img> and <audio> load the file
# from static hosting. The build fails loudly if the line is not found, so a
# change to api.js cannot silently leave the demo pointing at /api/studio/file.
FILEURL_REAL = 'return "/api/studio/file?path=" + encodeURIComponent(path) + (bust ? "&t=" + Math.round(bust) : "");'
FILEURL_DEMO = 'return path + (bust ? "?t=" + Math.round(bust) : ""); // demo build: static files, no server'


class DemoFiles:
    """Copies the snapshot's pictures into the output's files/ folder, one
    output name per source picture. The output name is the source's file
    name — unless a different source already took that name: picture file
    names are not unique across the game's folders, and two different
    pictures must not silently become one in the published demo (issue
    #1403), so a later distinct source gets a numbered name (pic-2.png).
    The same source always maps to the same name, and the numbering
    follows the snapshot's own order, so rebuilds are byte-identical."""

    def __init__(self, game_root: Path, files_dir: Path) -> None:
        self.game_root = game_root
        self.files_dir = files_dir
        self._by_source: dict[Path, str] = {}
        self._taken: set[str] = set()

    def put(self, rel: str) -> str | None:
        """The files/<name> path for one game-relative picture, copied into
        the output — or None when the source file is not there."""
        src = self.game_root / rel
        if not src.is_file():
            return None
        if src in self._by_source:
            return f"files/{self._by_source[src]}"
        name = src.name
        if name in self._taken:
            n = 2
            while f"{src.stem}-{n}{src.suffix}" in self._taken:
                n += 1
            name = f"{src.stem}-{n}{src.suffix}"
        self._taken.add(name)
        self._by_source[src] = name
        dest = self.files_dir / name
        if not dest.is_file():
            shutil.copy2(src, dest)
        return f"files/{name}"

    def reserve(self, name: str) -> Path:
        """A file the demo writes itself, not a copy of a game file.

        The picture pool is written after the snapshot copy. A snapshot
        picture that already took this name must not be overwritten by the
        placeholder: the snapshot would then serve the pool file under the
        picture's path (issue #1475)."""
        if name in self._taken:
            raise RuntimeError(
                f"pages demo: {name} is already a snapshot picture, so the pool cannot write it")
        self._taken.add(name)
        return self.files_dir / name


def scrub(value, identity: str | None = None):
    """Replace volatile values so rebuilds are stable: fixed timestamps, zero
    mtimes, no builder name. The demo data is made up; its dates do not matter.

    `identity` is the builder's name. None, the default, reads it from the
    host file — the call the demo build makes. A string is used as given,
    and "" applies only the known-key rules. Besides those keys, every
    string whose whole value is the builder's name is cleared, so a snapshot
    field the key list has not met yet cannot carry the name out (issue
    #979). A longer string that merely mentions the name is left alone.
    """
    if identity is None:
        from depthdriver.config.host import who

        identity = who() or ""
    return _scrub(value, identity.strip())


def _scrub(value, identity: str):
    if isinstance(value, dict):
        out = {}
        for key, val in value.items():
            if key in IDENTITY_DROP_KEYS:
                continue
            if key in TIME_KEYS:
                out[key] = FIXED_TIME if isinstance(val, str) else 0
            elif key == "mtime":
                out[key] = 0
            elif key in IDENTITY_NONE_KEYS:
                out[key] = None
            else:
                out[key] = _scrub(val, identity)
        return out
    if isinstance(value, list):
        return [_scrub(v, identity) for v in value]
    if isinstance(value, str) and identity and value.strip() == identity:
        return None
    return value


def build(out: Path, game_dir: Path) -> dict:
    tmp = Path(tempfile.mkdtemp(prefix="pages-demo-"))
    try:
        game_root = tmp / "game"
        shutil.copytree(game_dir, game_root)
        game = load_game(game_root)
        backend = SimBackend(game)
        registry = Registry(backend.layout.wip / "_studio" / "jobs.json")
        # The demo's Api carries a pinned substrate (issue #843): the
        # stamp is the build machine's own checkout, interpreter and
        # installed version, and none belongs in a committed snapshot
        # — the same leak class the identity scrub below exists for
        # (#666/#670). The version pin matters most: __version__ reads
        # the installed package metadata, so a machine whose install
        # is stale builds a snapshot CI (fresh install) calls stale.
        from depthdriver.studio.substrate import Substrate

        api = Api(backend, registry,
                  substrate=Substrate(stamp=lambda: None, interpreter=None,
                                      version=None))

        def call(method: str, path: str, body: dict | None = None) -> dict:
            status, data = api.handle(method, "/api/studio" + path, body or {})
            if status != 200:
                raise RuntimeError(f"{method} {path} -> {status}: {data}")
            return data

        # One lore subject for the shim to clone when the demo uploads lore,
        # one picture with a review on the hero, and two seeded reports so the
        # feedback list and the checker-miss card are not empty.
        backend.store.create("lore", "Demo Lore", "sim-lore")
        hero = backend._load("sim-hero")
        step = "body"
        job = Job("generate", "sim-hero", {}, gpu=False, simulated=True)
        job.id = "dead00000001"  # fixed, so rebuilds are stable
        job.step = step
        still = fakes.still_png(backend.wip() / "gen" / "sim-hero-sim-front.png",
                                label="Sim Hero", view="front", seed=11)
        backend.register("sim-hero", [still], job, extras=[{"seed": 11, "settings": {}}])
        checks = backend._checks("isolated")
        review = fakes.review(checks, seed=11)
        backend._write_review(backend.rel(still), "isolated", review)
        backend.file_feedback({"kind": "gap", "words": "Demo report: the hero's front picture is missing a sword.",
                               "location": {"subject_id": "sim-hero", "step_id": step}})
        backend.file_feedback({"kind": "checker-miss", "trait": "Exactly one subject", "checker_said": "passed",
                               "words": "Demo report: the checker passed this, but there are two figures in the picture.",
                               "location": {"subject_id": "sim-hero", "step_id": step, "image": backend.rel(still)}})
        setups = call("GET", "/info")["registry"]["setups"]
        first_setup = next(iter(setups))
        backend.set_mark({"scope": "workflows", "key": first_setup, "state": "working",
                          "note": "Demo mark: this setup works in practice mode."})
        # Pin the seeded mark's stamp to the fixed demo time (and drop its
        # author, like scrub does): the build list renders the note's date
        # inside its markdown, where scrub cannot reach it, so an unpinned
        # stamp would bake the builder's local date into the snapshot and a
        # rebuild in another timezone (or after midnight) would read stale.
        status_doc = backend.status.load()
        seeded = status_doc["workflows"][first_setup]
        seeded["at"] = FIXED_TIME
        seeded.pop("by", None)
        for entry in seeded.get("notes") or []:
            entry["at"] = FIXED_TIME
            entry.pop("by", None)
        backend.status.save(status_doc)
        backend.write_build()  # set_mark wrote BUILD.md with the live stamp; rewrite it pinned
        # Tags on the demo subjects, so the tag pool the adjust panel offers is not empty.
        from depthdriver.data import set_field as data_set

        data_set(backend.store, "hero", "sim-hero", "tags", ["hero", "tiny"])
        data_set(backend.store, "slime", "sim-slime", "tags", ["slime", "tiny"])
        data_set(backend.store, "coin", "sim-coin", "tags", ["coin", "shiny"])

        info = call("GET", "/info")
        # info carries the builder's name as `me`; scrub drops it (with every
        # other identity key) when the snapshot is written — no hand-guard here.
        subjects = call("GET", "/subjects")["subjects"]
        data = {
            "info": info,
            "subjects": subjects,
            "shows": {s["id"]: call("GET", f"/subjects/{s['id']}") for s in subjects},
            "coverage": call("GET", "/coverage"),
            "build": call("GET", "/build"),
            "verify": call("GET", "/verify"),
            "smoke": call("GET", "/smoke"),
            "bench": call("GET", "/bench"),
            "hardware": call("GET", "/hardware")["hardware"],
            "comfy": call("GET", "/comfy"),
            "prompts": call("GET", "/prompts"),
            "marks": call("GET", "/status")["marks"],
            "recipes": {f"{t}/{s}": call("GET", f"/recipes/{t}/{s}")["recipe"]
                        for t in game.type_ids() for s in game.steps(t)},
            "feedback": call("GET", "/feedback"),
            "tags": {s["id"]: call("GET", f"/data/{s['type']}/{s['id']}/tags") for s in subjects},
            "scenarios": {**call("GET", "/scenarios"),
                          "reports": {s["id"]: call("GET", f"/scenarios/{s['id']}")
                                      for s in call("GET", "/scenarios")["scenarios"]}},
        }
        data["status_build_file"] = call("GET", "/status")["build_file"]
        # Fixed report ids (the backend picks random ones); the demo must rebuild identically.
        for i, report in enumerate(data["feedback"]["reports"]):
            report["id"] = f"dead000{i + 1}"
        # Fixed picture ids (#1951): the registry mints a random id at
        # registration, and a subject's seed picture lands in the snapshot
        # (the registry on the doc, and the stills rows that copy its id) —
        # pin them in registry order, the report ids' way.
        pic_n = 0
        for show in data["shows"].values():
            doc = show.get("subject") or {}
            pics = doc.get("pictures")
            if not isinstance(pics, dict) or not pics:
                continue
            pinned = {}
            rebuilt = {}
            for old_id, entry in pics.items():
                pic_n += 1
                new_id = f"pic{pic_n:09d}"
                entry["id"] = new_id
                pinned[old_id] = new_id
                rebuilt[new_id] = entry
            doc["pictures"] = rebuilt
            for row in show.get("stills") or []:
                if row.get("id") in pinned:
                    row["id"] = pinned[row["id"]]

        if out.exists():
            shutil.rmtree(out)
        files_dir = out / "files"
        files_dir.mkdir(parents=True)

        demo_files = DemoFiles(game_root, files_dir)

        def rewrite(value):
            """A game-relative file the snapshot points at becomes files/<name>,
            copied into the output so the demo serves it as a static file."""
            if isinstance(value, dict):
                return {k: rewrite(v) for k, v in value.items()}
            if isinstance(value, list):
                return [rewrite(v) for v in value]
            if isinstance(value, str) and value.startswith("files/"):
                return value
            if isinstance(value, str) and value.lower().endswith(IMAGE_EXTS):
                return demo_files.put(value) or value
            return value

        data = rewrite(data)

        # The picture pool jobs draw from: one per demo subject, plus spares.
        pool = []
        for name, label, seed, view, sid in [
            ("hero-1", "Sim Hero", 21, "front", "sim-hero"),
            ("hero-2", "Sim Hero", 22, "front", "sim-hero"),
            ("hero-3", "Sim Hero", 23, "front", "sim-hero"),
            ("hero-side", "Sim Hero", 24, "left", "sim-hero"),
            ("slime-1", "Sim Slime", 31, "front", "sim-slime"),
            ("coin-1", "Sim Coin", 41, "front", "sim-coin"),
        ]:
            path = fakes.still_png(demo_files.reserve(f"{name}.png"), label=label, view=view, seed=seed)
            pool.append({"path": f"files/{name}.png", "label": label, "seed": seed,
                         "view": view, "subject": sid, "size": path.stat().st_size})
        fakes.tpose_glb(demo_files.reserve("body.glb"))
        fakes.silent_wav(demo_files.reserve("sound.wav"))
        fakes.wang_sheet(demo_files.reserve("wang-sheet.png"), kind="wang-corner-16", a="a", b="b", size=128, seed=51)
        fakes.wang_preview(demo_files.reserve("wang-preview.png"), kind="wang-corner-16", seed=51)
        data["files"] = {"stills": pool, "glb": "files/body.glb", "wav": "files/sound.wav",
                         "wang_sheet": "files/wang-sheet.png", "wang_preview": "files/wang-preview.png"}

        shutil.copytree(WEB_DIR, out, dirs_exist_ok=True)
        shutil.copy2(SHIM, out / "js" / "demo-api.js")
        (out / "demo-data.json").write_text(
            json.dumps(scrub(data), indent=2, sort_keys=True) + "\n", encoding="utf-8")
        index = out / "index.html"
        html = index.read_text(encoding="utf-8")
        tag = '<script type="module" src="js/app.js"></script>'
        if tag not in html:
            raise RuntimeError("index.html does not load js/app.js as expected")
        index.write_text(html.replace(tag, '<script src="js/demo-api.js"></script>\n  ' + tag),
                         encoding="utf-8")
        api_js = out / "js" / "api.js"
        api_text = api_js.read_text(encoding="utf-8")
        if FILEURL_REAL not in api_text:
            raise RuntimeError("js/api.js fileUrl line changed; update FILEURL_REAL in tools/build_pages_demo.py")
        api_js.write_text(api_text.replace(FILEURL_REAL, FILEURL_DEMO), encoding="utf-8")
        return {"out": str(out), "subjects": len(subjects),
                "files": len(list(files_dir.iterdir()))}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="dist/pages-demo", help="output directory for the demo")
    parser.add_argument("--game", default=str(FIXTURE), help="game to snapshot (default: the minigame fixture)")
    args = parser.parse_args()
    result = build(Path(args.out), Path(args.game))
    print(f"wrote {result['out']} ({result['subjects']} subjects, {result['files']} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
