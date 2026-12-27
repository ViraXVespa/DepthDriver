import json
import os
import shutil
import tempfile
import threading
import time
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest import mock

from depthdriver.config.load import load_game
from depthdriver.studio import fakes, fastapi_server
from depthdriver.studio.backend import Backend
from depthdriver.studio.fastapi_server import _LoginThrottle, _wait_words, make_fastapi_server
from depthdriver.studio.server import APP_DIST_DIR, make_api, simulate_on
from tests.helpers import (GameCase, LoadedGameCase, REPO, RootCase,
                         cleanup, derived_cases, fresh_game)
from tests.walk import Walk


def _tower_glb(path):
    """A one-body strip mesh that passes the mesh checks (the _strip_glb shape)."""
    import numpy as np

    from depthdriver.mesh import glb

    pts = []
    for i in range(10):
        pts.append((0.0, (i + 0.5) / 10, 0.0))
        pts.append((0.1, (i + 0.5) / 10, 0.0))
    faces = []
    for i in range(9):
        a, b, c, d = 2 * i, 2 * i + 1, 2 * i + 2, 2 * i + 3
        faces.append((a, b, c))
        faces.append((b, d, c))
    glb.write_glb(path, np.array(pts, dtype=np.float32), np.array(faces, dtype=np.uint64))


class FakeComfy:
    """A ComfyUI server that answers at once and writes one small PNG per run."""

    def __init__(self):
        self.queued: list[dict] = []
        self.uploaded: list[str] = []
        self.runs = 0

    def upload(self, path):
        self.uploaded.append(Path(path).name)
        return Path(path).name

    def queue(self, graph):
        self.queued.append(graph)
        return f"prompt-{len(self.queued)}"

    def wait(self, prompt_id, timeout=1200, poll=5, cancelled=None):
        return {"prompt_id": prompt_id, "outputs": {}}

    def save_all(self, item, folder, keys=("images",)):
        from PIL import Image

        folder.mkdir(parents=True, exist_ok=True)
        self.runs += 1
        path = folder / f"fake-{self.runs}.png"
        Image.new("RGBA", (64, 64), (40, 160, 200, 255)).save(path)
        return [path]


class MeshFakeComfy(FakeComfy):
    """FakeComfy plus the mesh runs: a mesh or refine save writes a real one-body .glb,
    a still save writes a figure standing on the flat magenta plate (the shape a real
    still run returns — a solid square has no figure for the body build to cut out),
    and a review run answers with a passing checklist, so body, edit and smooth can run
    end to end without a GPU."""

    def queue(self, graph):
        self.graph = graph
        return super().queue(graph)

    def wait(self, prompt_id, timeout=1200, poll=5, cancelled=None):
        graph = getattr(self, "graph", {}) or {}
        # Queued graphs arrive with their titles stripped; the review save node is the
        # SaveText fed from the generator's first (reply) output, not its thinking output.
        save = next((nid for nid, n in graph.items()
                     if n.get("class_type") == "SaveText"
                     and isinstance((n.get("inputs") or {}).get("text"), list)
                     and (n["inputs"]["text"] or [None, 1])[1] == 0), None)
        if save is not None:
            import re

            prompt = next((str((n.get("inputs") or {}).get("prompt") or "")
                           for n in graph.values() if n.get("class_type") == "TextGenerateV2"), "")
            asked = re.findall(r"(?m)^- ([a-z0-9_-]+):", prompt)
            checks = [{"id": c, "pass": True} for c in asked or
                      ("one_thing", "magenta", "no_text", "no_border", "facing", "scale", "attachment")]
            return {"prompt_id": prompt_id, "outputs": {save: {"text": [json.dumps({"checks": checks})]}}}
        return {"prompt_id": prompt_id, "outputs": {}}

    def save_all(self, item, folder, keys=("images",)):
        if "3d" in keys:
            folder.mkdir(parents=True, exist_ok=True)
            self.runs += 1
            path = folder / f"fake-{self.runs}.glb"
            _tower_glb(path)
            return [path]
        if "images" in keys:
            from PIL import Image

            folder.mkdir(parents=True, exist_ok=True)
            self.runs += 1
            path = folder / f"fake-{self.runs}.png"
            im = Image.new("RGB", (64, 64), (255, 0, 255))
            im.paste((40, 160, 200), (24, 8, 40, 56))  # the figure on its plate
            im.save(path)
            return [path]
        return super().save_all(item, folder, keys)


class SheetComfy(FakeComfy):
    """FakeComfy whose still save is a 2x2 turnaround sheet: four flat
    quadrant colours in SHEET_GRID order (front top-left, back top-right,
    left bottom-left, right bottom-right), so a split can be checked
    cell by cell."""

    QUADRANTS = {(0, 0): (220, 40, 40), (1, 0): (40, 200, 80),
                 (0, 1): (50, 80, 230), (1, 1): (240, 200, 40)}

    def save_all(self, item, folder, keys=("images",)):
        from PIL import Image

        folder.mkdir(parents=True, exist_ok=True)
        self.runs += 1
        path = folder / f"fake-{self.runs}.png"
        im = Image.new("RGB", (64, 64))
        for (col, row), colour in self.QUADRANTS.items():
            im.paste(colour, (col * 32, row * 32, col * 32 + 32, row * 32 + 32))
        im.save(path)
        return [path]


class AudioFakeComfy(FakeComfy):
    """FakeComfy plus the audio runs: an audio save writes a real WAV (a low
    sine tone), so the sound action can run end to end without a GPU."""

    def save_all(self, item, folder, keys=("images",)):
        if "audio" in keys:
            from tests.unit.test_smoke import _tone_wav

            folder.mkdir(parents=True, exist_ok=True)
            self.runs += 1
            return [_tone_wav(folder / f"fake-{self.runs}.wav")]
        return super().save_all(item, folder, keys)


class LongAudioFakeComfy(AudioFakeComfy):
    """An audio fake whose saved sound runs long: three seconds of the
    same low sine, so a cue whose class states a shorter length range
    can be caught by the range read (issue #2702)."""

    def save_all(self, item, folder, keys=("images",)):
        if "audio" in keys:
            import math
            import wave

            folder.mkdir(parents=True, exist_ok=True)
            self.runs += 1
            path = folder / f"fake-long-{self.runs}.wav"
            rate = 22050
            with wave.open(str(path), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(rate)
                w.writeframes(b"".join(
                    int(12000 * math.sin(2 * math.pi * 220 * i / rate)).to_bytes(2, "little", signed=True)
                    for i in range(rate * 3)))
            return [path]
        return super().save_all(item, folder, keys)


class GuideComfy(FakeComfy):
    """Answers guide-redraw runs with drawings of the guide checker's test figure:
    `failures` displaced-limb drawings first (the checker refuses those), then the
    figure itself, which keeps its guide. A run whose number is in `blanks` comes
    back as a flat background plate instead — a model that returned just the
    background, which the checker reads as empty: no silhouette, no score."""

    def __init__(self, failures=0, blanks=()):
        super().__init__()
        self.failures = failures
        self.blanks = set(blanks)

    def save_all(self, item, folder, keys=("images",)):
        from PIL import Image

        from tests.unit.test_guidecheck import _figure

        folder.mkdir(parents=True, exist_ok=True)
        self.runs += 1
        path = folder / f"fake-{self.runs}.png"
        if self.runs in self.blanks:
            Image.new("RGB", (128, 128), (128, 128, 128)).save(path)
        else:
            _figure(128, limb_dy=40 if self.runs <= self.failures else 0).save(path)
        return [path]


class EchoComfy(FakeComfy):
    """Answers a run by handing back the very picture it was fed — the
    repaint that changed nothing, which the variant's detection floor
    exists to catch and name."""

    def upload(self, path):
        self.fed = Path(path)
        return super().upload(path)

    def save_all(self, item, folder, keys=("images",)):
        folder.mkdir(parents=True, exist_ok=True)
        self.runs += 1
        path = folder / f"fake-{self.runs}.png"
        shutil.copyfile(self.fed, path)
        return [path]


class StripComfy(FakeComfy):
    """Answers a frames run with one wide strip at the graph's latent size: `bands`
    blocks, one inside each of the strip's even cells, each sitting on a different
    baseline, so slicing the strip and aligning the frames have something to do.
    `bands` is the number of figures the run asked for — the strip a frames run
    answers with carries one figure per frame asked (the grid gate of issue #1014
    refuses any other count), so a caller asking for a frame count other than the
    default six says so here."""

    def __init__(self, bands=6):
        super().__init__()
        self.bands = bands

    def save_all(self, item, folder, keys=("images",)):
        from PIL import Image

        graph = self.queued[-1]
        latent = next(n["inputs"] for n in graph.values() if n.get("class_type") == "EmptySD3LatentImage")
        w, h = int(latent["width"]), int(latent["height"])
        bands = self.bands
        cell = w // bands
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        for i in range(bands):
            lift = (i % 3) * 8
            im.paste((30 + i * 30, 90, 200, 255), (i * cell + 8, h - 40 - lift, (i + 1) * cell - 8, h - lift))
        folder.mkdir(parents=True, exist_ok=True)
        self.runs += 1
        path = folder / f"fake-{self.runs}.png"
        im.save(path)
        return [path]


class OffGridStripComfy(StripComfy):
    """Answers a frames run with a strip whose figures do not sit on the
    grid it will be sliced by: five blocks for six asked frames, spaced
    wider than the cells (the seed-7501 shape from issue #1014)."""

    def save_all(self, item, folder, keys=("images",)):
        from PIL import Image

        graph = self.queued[-1]
        latent = next(n["inputs"] for n in graph.values() if n.get("class_type") == "EmptySD3LatentImage")
        w, h = int(latent["width"]), int(latent["height"])
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        for i in range(5):
            cx = round((i + 0.5) * w / 5)
            im.paste((220, 120, 30, 255), (cx - 45, h // 4, cx + 45, h - 16))
        folder.mkdir(parents=True, exist_ok=True)
        self.runs += 1
        path = folder / f"fake-{self.runs}.png"
        im.save(path)
        return [path]


class CutoutComfy(FakeComfy):
    """Answers the cutout driver's two runs. A graph with SAM3_Detect is a
    segmentation: the mask is wherever the source picture holds the colour the
    test assigned to the part the prompt names. Any other graph is the edit
    run: each row of the canvas that holds part of the part is filled across
    the whole width in that row's colour — a completion, in the only direction
    a fake can invent."""

    PART_COLOURS = {"head": (220, 60, 60), "torso": (60, 200, 60), "legs": (60, 60, 220)}

    def __init__(self):
        super().__init__()
        self.paths: dict[str, Path] = {}

    def upload(self, path):
        name = super().upload(path)
        self.paths[name] = Path(path)
        return name

    def save_all(self, item, folder, keys=("images",)):
        import numpy as np
        from PIL import Image

        graph = self.queued[-1]
        classes = {n.get("class_type") for n in graph.values()}
        src = next(self.paths[(n.get("inputs") or {}).get("image")] for n in graph.values()
                   if n.get("class_type") == "LoadImage")
        folder.mkdir(parents=True, exist_ok=True)
        self.runs += 1
        path = folder / f"fake-{self.runs}.png"
        with Image.open(src) as im:
            arr = np.asarray(im.convert("RGB")).astype(int)
        if "SAM3_Detect" in classes:
            prompt = next(str((n.get("inputs") or {}).get("text") or "") for n in graph.values()
                          if n.get("class_type") == "CLIPTextEncode")
            # The ask names the part inside a sentence (issue #2954):
            # the fake segments the part the ask names.
            named = [name for name in self.PART_COLOURS if name in prompt.lower()]
            colour = np.array(self.PART_COLOURS[named[0]])
            mask = (np.abs(arr - colour).max(axis=2) <= 30).astype(np.uint8) * 255
            Image.fromarray(mask, "L").save(path)
            return [path]
        magenta = np.array((255, 0, 255))
        out = np.zeros_like(arr) + magenta
        for y in range(arr.shape[0]):
            solid = arr[y][np.abs(arr[y] - magenta).max(axis=1) > 30]
            if len(solid):
                out[y, :] = solid[0]
        Image.fromarray(out.astype(np.uint8), "RGB").save(path)
        return [path]


class SlowComfy(FakeComfy):
    """A run that never finishes on its own: its wait polls the cancelled callback, like
    Client.wait does, and raises ComfyCancelled (after noting the interrupt) when it turns true."""

    def __init__(self):
        super().__init__()
        self.waiting = threading.Event()
        self.interrupts = 0

    def wait(self, prompt_id, timeout=1200, poll=5, cancelled=None):
        from depthdriver.comfy.client import ComfyCancelled

        self.waiting.set()
        end = time.time() + 30
        while time.time() < end:
            if cancelled is not None and cancelled():
                self.interrupts += 1
                raise ComfyCancelled("Cancelled")
            time.sleep(0.02)
        raise AssertionError("nobody cancelled the slow run")


def _queued_prompt(graph):
    # The filled prompt lands in the input named "prompt" on some encoders
    # (Qwen's) and "text" on others (Flux's CLIPTextEncode); the positive
    # encode is the first of its kind in the graph.
    for key in ("prompt", "text"):
        for n in graph.values():
            if isinstance(n, dict) and key in (n.get("inputs") or {}):
                return n["inputs"][key]
    raise AssertionError("no prompt input in the queued graph")


def figure(path, shift=0):
    """A plain figure on the flat magenta field the checklists ask for: head, torso,
    two legs. `shift` moves the whole figure right, for source-match drift."""
    from PIL import Image

    im = Image.new("RGB", (200, 300), (199, 30, 191))
    px = im.load()

    def box(x0, x1, y0, y1):
        for x in range(x0 + shift, x1 + shift):
            for y in range(y0, y1):
                px[x, y] = (235, 200, 180)

    box(88, 112, 20, 60)
    box(75, 125, 60, 150)
    box(80, 95, 150, 290)
    box(105, 120, 150, 290)
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return path


class ReviewComfy(FakeComfy):
    """A ComfyUI fake that answers vision asks. It reads the check ids out of the
    queued review graph's prompt and passes them all, except the ids `fail` maps
    to a marker in the asked picture's name. A describe ask gets a description.
    Any other run (an edit) saves a silhouette shifted right, so a tune's turns
    drift from their source picture."""

    def __init__(self):
        super().__init__()
        self.fail: dict[str, set[str]] = {}

    def wait(self, prompt_id, timeout=1200, poll=5, cancelled=None):
        graph = self.queued[int(prompt_id.rsplit("-", 1)[1]) - 1]
        by_class = {}
        for nid, node in graph.items():
            if isinstance(node, dict):
                by_class.setdefault(node.get("class_type"), (nid, node))
        ask_node = by_class.get("TextGenerateV2")
        if ask_node is None:
            return {"outputs": {}}
        text = str(ask_node[1].get("inputs", {}).get("prompt") or "")
        save_id = by_class["SaveText"][0]
        if "description is one sentence" in text:
            reply = json.dumps({"description": "One figure, full body, facing the camera.",
                                "body": ["upright, arms at its sides"], "traits": ["dark hair"]})
            return {"outputs": {save_id: {"text": [reply]}}}
        image = str((by_class.get("LoadImage") or (None, {}))[1].get("inputs", {}).get("image") or "")
        fail = set()
        for marker, ids in self.fail.items():
            if marker in image:
                fail |= ids
        ids = [line[2:].split(":", 1)[0].strip() for line in text.splitlines()
               if line.startswith("- ") and ": Fail if:" in line]
        checks = [{"id": cid, "pass": cid not in fail, "reason": "fake miss" if cid in fail else ""}
                  for cid in ids]
        reply = json.dumps({"verdict": "fail" if fail else "pass", "checks": checks})
        return {"outputs": {save_id: {"text": [reply]}}}

    def save_all(self, item, folder, keys=("images",)):
        folder.mkdir(parents=True, exist_ok=True)
        self.runs += 1
        return [figure(folder / f"fake-edit-{self.runs}.png", shift=30)]


class PracticeWalk(GameCase):
    def test_every_type_reaches_the_game(self):
        w = Walk(make_api(load_game(self.root), True), "minigame")
        made = w.every_type()
        self.assertEqual(w.bad, [])
        self.assertEqual(len(made), 4)
        sim_export = self.root / "depthdriver/wip/_sim/export"
        for sid, t in zip(made, ("hero", "slime", "coin", "lore")):
            self.assertTrue((sim_export / t / f"{sid}.json").is_file())
        self.assertFalse((self.root / "export").exists(), "practice mode wrote to the real export folder")

    def test_fresh_practice_store_has_no_flags(self):
        from depthdriver.studio.sim import SimBackend
        store = SimBackend(load_game(self.root)).store
        subjects = store.list_subjects()
        self.assertGreaterEqual(len(subjects), 2)
        for row in subjects:
            doc = store.load(row["id"])
            self.assertEqual(doc["dirty"], {"hard": [], "soft": []}, row["id"])
        self.assertTrue(any(store.load(r["id"])["links"] for r in subjects))

    def test_seeded_subjects_start_with_a_picture(self):
        # The first frame of a practice run (and of the public demo, which is
        # snapshotted from one) must not open on black cards: every seeded
        # subject starts with a picture, waiting for an OK like any other.
        from depthdriver.studio.sim import SimBackend
        backend = SimBackend(load_game(self.root))
        subjects = backend.store.list_subjects()
        self.assertTrue(subjects)
        for row in subjects:
            stills = backend.stills(backend.store.load(row["id"]))
            self.assertTrue(stills, f"{row['id']} starts with no picture")
            self.assertEqual(stills[0]["view"], "front")
            self.assertEqual(stills[0]["state"], "pending")

    def test_practice_generate_records_the_seed_on_job_and_result(self):
        w = Walk(make_api(load_game(self.root), True), "sim")
        w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
        w.finish("gold", "start")
        w.fill("gold", w.row("gold", "art"))
        job = w.run("gold", "generate", "art", {"count": 2})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(w.bad, [])
        used = job["result"]["used"]
        self.assertEqual(len(used), 2)
        seeds = [u["seed"] for u in used]
        self.assertTrue(all(isinstance(s, int) for s in seeds))
        self.assertNotEqual(seeds[0], seeds[1])  # each picture in a run rolls its own seed
        stills = [s for s in w.subject("gold")["stills"] if s.get("step") == "art"]
        self.assertEqual(sorted(u["path"] for u in used), sorted(s["path"] for s in stills))
        self.assertEqual(sorted(s["seed"] for s in stills), sorted(seeds))

    def test_practice_generate_uses_the_saved_seed(self):
        w = Walk(make_api(load_game(self.root), True), "sim")
        w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
        w.finish("gold", "start")
        w.fill("gold", w.row("gold", "art"))
        code, out = w.call("POST", "/subjects/gold/overrides",
                           {"step": "art", "settings": {"seed": 42, "steps": 9}})
        self.assertEqual(code, 200, out)
        job = w.run("gold", "generate", "art", {"count": 1})
        self.assertEqual(job["status"], "done", job)
        # The settings carry the lock's LoRA too: the Klein still takes
        # it since issue #2745, so the run records it.
        self.assertEqual(job["result"]["used"],
                         [{"path": job["result"]["added"][0]["path"], "seed": 42,
                           "settings": {"steps": 9, "lora": "tiny-test-style.safetensors",
                                        "lora_strength": 0.7}}])
        stills = [s for s in w.subject("gold")["stills"] if s.get("step") == "art"]
        self.assertEqual([(s["seed"], s["settings"]) for s in stills],
                         [(42, {"steps": 9, "lora": "tiny-test-style.safetensors",
                                "lora_strength": 0.7})])

    def test_practice_generate_with_run_words_marks_the_record_and_keeps_the_step_words(self):
        w = Walk(make_api(load_game(self.root), True), "sim")
        w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
        w.finish("gold", "start")
        w.fill("gold", w.row("gold", "art"))
        code, out = w.call("POST", "/subjects/gold/overrides",
                           {"step": "art", "prompt": "the step's own words"})
        self.assertEqual(code, 200, out)
        job = w.run("gold", "generate", "art", {"count": 1, "prompt": "words for this run only"})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(job["result"]["used"][0].get("words"), "run")
        stills = [s for s in w.subject("gold")["stills"] if s.get("step") == "art"]
        self.assertEqual([s.get("words") for s in stills], ["run"])
        # The run never wrote the step's saved words: they stand as they were.
        self.assertEqual(w.subject("gold")["overrides"]["art"]["prompt"], "the step's own words")
        self.assertEqual(w.bad, [])

    def test_practice_tune_re_runs_with_the_recorded_seed(self):
        w = Walk(make_api(load_game(self.root), True), "sim")
        w.call("POST", "/subjects", {"type": "hero", "name": "Hero"})
        w.finish("hero", "start")
        w.fill("hero", w.row("hero", "details"))
        w.finish("hero", "details")
        w.fill("hero", w.row("hero", "body"))
        gen = w.run("hero", "generate", "body", {"count": 1})
        self.assertEqual(gen["status"], "done", gen)
        pic = gen["result"]["added"][0]["path"]
        seed = gen["result"]["used"][0]["seed"]
        # A tune run stops early when a turn passes, and the fake review's luck is
        # seeded from the job's random id, so whether turn 1 passes is chance:
        # with this game's four checks it passes about one time in three, and five
        # retries still fail about three runs in a thousand. Make turn 1 fail by
        # construction instead: stub the fake review so its first call fails
        # (fail_rate 1.0 fails every check, in the real review shape). The sim
        # force-passes turn 2, so the run always takes both turns and the seed
        # progression below is always what is exercised.
        real_review = fakes.review
        calls = {"n": 0}

        def first_turn_fails(checks, **kwargs):
            calls["n"] += 1
            if calls["n"] == 1:
                return real_review(checks, seed=0, fail_rate=1.0)
            return real_review(checks, **kwargs)

        with mock.patch.object(fakes, "review", first_turn_fails):
            job = w.run("hero", "tune", "body", {"image": pic, "role": "isolated", "turns": 2})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(len(job["result"]["used"]), 2, job)
        self.assertEqual(w.bad, [])
        self.assertEqual(job["result"]["seed"], seed)
        self.assertEqual([u["seed"] for u in job["result"]["used"]], [seed, seed + 1])
        by_path = {s["path"]: s for s in w.subject("hero")["stills"]}
        self.assertEqual([by_path[u["path"]]["seed"] for u in job["result"]["used"]], [seed, seed + 1])

    def test_template_game_walks(self):
        tmpl = fresh_game(REPO / "depthdriver" / "templates" / "project")
        try:
            cfg = tmpl / "depthdriver.toml"
            cfg.write_text(cfg.read_text().replace("{name}", "T"))
            w = Walk(make_api(load_game(tmpl), True), "template")
            w.every_type()
            self.assertEqual(w.bad, [])
        finally:
            cleanup(tmpl)

    def test_template_narrative_boss_walks_without_stats(self):
        # #725: a boss who is story, not a fight, walks the whole studio
        # in practice mode — generating its pictures, smoothing its
        # mesh, animating its clips — and finishes its stats step on
        # the strength of its writing alone: the stats section stays
        # empty from creation to export, and no placeholder number is
        # ever invented for it. Before the fix the stats finish was
        # refused ("Fill in: Health, Damage") and the animation and
        # export steps stayed blocked behind it.
        tmpl = fresh_game(REPO / "depthdriver" / "templates" / "project")
        try:
            cfg = tmpl / "depthdriver.toml"
            cfg.write_text(cfg.read_text().replace("{name}", "T"))
            w = Walk(make_api(load_game(tmpl), True), "template")
            code, out = w.call("POST", "/subjects",
                               {"type": "boss", "name": "Officer Jenkins", "id": "jenkins"})
            self.assertEqual(code, 200, out)
            lines = [{"key": "meet", "text": "Stop right there.", "once": True, "when": ""}]
            for path, value in (("lore.description", "An unkillable officer."),
                                ("lore.lore", "The story needs him alive."),
                                ("sections.dialog.lines", lines)):
                code, out = w.call("POST", "/data/boss/jenkins", {"path": path, "value": value})
                self.assertEqual(code, 200, out)
            for sid in ("start", "details", "description", "model", "phases"):
                row = w.row("jenkins", sid)
                data = w.fill("jenkins", row) if row["fields"] else {}
                w.make("jenkins", w.row("jenkins", sid), data)
            w.finish("jenkins", "stats")
            self.assertEqual(w.row("jenkins", "stats")["status"], "done")
            # The dialog step stands between stats and animation
            # (issue #1952 gave boss one); its lines are already
            # written above, so finishing it is all the walk owes.
            w.finish("jenkins", "dialog")
            self.assertEqual(w.row("jenkins", "dialog")["status"], "done")
            row = w.row("jenkins", "animation")
            data = w.fill("jenkins", row)
            w.make("jenkins", w.row("jenkins", "animation"), data)
            w.run("jenkins", "export", "export", {})
            self.assertEqual(w.row("jenkins", "export")["status"], "done")
            self.assertEqual(w.bad, [])
            code, got = w.call("GET", "/data/boss/jenkins")
            self.assertEqual(code, 200, got)
            self.assertEqual(got["subject"]["sections"]["stats"]["data"], {})
            self.assertEqual(got["subject"]["facets"]["lore"]["lore"], "The story needs him alive.")
        finally:
            cleanup(tmpl)

    def test_info_reads_config(self):
        w = Walk(make_api(load_game(self.root), True))
        info = w.info
        self.assertEqual(info["game"], "Minigame")
        self.assertEqual(info["types"], ["hero", "slime", "coin", "lore"])
        self.assertEqual(info["type_meta"]["slime"]["note"], "Look, then versions in any order")
        self.assertEqual(info["protect"], {"keeper": ["edit", "body", "smooth"]})
        self.assertEqual(info["reserved"], ["keeper"])
        self.assertTrue(info["simulated"])
        prompts = w.call("GET", "/prompts")[1]
        self.assertEqual(prompts["types"]["coin"], "One shiny coin.")

    def test_run_plan_resolves_recipe_model_size_and_settings(self):
        # The pre-flight card's setup line reads the resolved run record:
        # a recipe naming its own model and size wins over the registry,
        # and the step's saved settings override the size per side.
        recipe = self.root / "depthdriver/recipes/coin/art.yaml"
        recipe.write_text(
            recipe.read_text(encoding="utf-8").replace("model: null", "model: zimage-turbo")
            + "size: 256x256\n", encoding="utf-8")
        w = Walk(make_api(load_game(self.root), True), "sim")
        w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
        w.finish("gold", "start")
        code, out = w.call("GET", "/subjects/gold/run-plan?step=art&cmd=generate")
        self.assertEqual(code, 200, out)
        plan = out["plan"]
        self.assertIsNotNone(plan, out)
        self.assertEqual(plan["workflow"], "zimage-turbo")
        self.assertEqual(plan["model"], "Z-Image Turbo int8")
        self.assertEqual((plan["width"], plan["height"]), (256, 256))
        w.call("POST", "/subjects/gold/overrides", {"step": "art", "settings": {"width": 512}})
        code, out = w.call("GET", "/subjects/gold/run-plan?step=art&cmd=generate")
        self.assertEqual((out["plan"]["width"], out["plan"]["height"]), (512, 256))
        code, out = w.call("GET", "/subjects/gold/run-plan?step=art&cmd=bogus")
        self.assertIsNone(out["plan"])
        self.assertEqual(w.bad, [])


class StepSettingsReachTheJob(GameCase):
    """DD #1896: a step's saved settings are the base of the job that runs the step.

    Practice mode: a params edit on a step changes the next job's recorded
    settings; the step's effective settings (after links) sit under the job's
    explicit args, which win for that run only."""

    def _edits(self, w: Walk, sid: str, edits: list) -> None:
        code, out = w.call("POST", f"/subjects/{sid}/chain", {"edits": edits})
        self.assertEqual(code, 200, out)

    def _insert_pixel(self, w: Walk, sid: str, size: int) -> list:
        steps = w.subject(sid)["steps"]
        anchor = next(s["id"] for s in steps if s["id"] not in ("start", "export", "pixel-a"))
        return [{"op": "insert", "step": "pixel-a", "kind": "pixelate", "to": anchor,
                 "params": {"to": size}}]

    def test_a_params_edit_changes_the_jobs_recorded_settings(self):
        w = Walk(make_api(load_game(self.root), True), "params")
        w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
        w.finish("gold", "start")
        self._edits(w, "gold", self._insert_pixel(w, "gold", 32))
        job = w.run("gold", "pixel", "pixel-a", {"image": "x.png"})
        self.assertEqual(job["args"].get("to"), 32, job)
        self._edits(w, "gold", self._insert_pixel(w, "gold", 32)
                    + [{"op": "params", "step": "pixel-a", "params": {"to": 48}}])
        job = w.run("gold", "pixel", "pixel-a", {"image": "x.png"})
        self.assertEqual(job["args"].get("to"), 48, job)
        job = w.run("gold", "pixel", "pixel-a", {"image": "x.png", "to": 64})
        self.assertEqual(job["args"].get("to"), 64, job)
        job = w.run("gold", "pixel", "pixel-a", {"image": "x.png"})
        self.assertEqual(job["args"].get("to"), 48, job)
        self.assertEqual(w.bad, [])

    def test_a_linked_step_runs_with_its_sources_settings(self):
        from depthdriver.studio.sim import SimBackend
        backend = SimBackend(load_game(self.root))
        doc = backend.store.create("coin", "Gold")
        backend.set_chain(doc["id"], {"edits": [
            {"op": "insert", "step": "pixel-a", "kind": "pixelate", "params": {"to": 32}},
            {"op": "insert", "step": "pixel-b", "kind": "pixelate", "params": {"to": 99}},
            {"op": "link", "step": "pixel-b", "with": "pixel-a"},
        ]})
        self.assertEqual(backend.step_args(doc["id"], "pixel-b", {}), {"to": 32})
        self.assertEqual(backend.step_args(doc["id"], "pixel-b", {"to": 64}), {"to": 64})
        self.assertEqual(backend.step_args(doc["id"], "pixel-a", {}), {"to": 32})


class MarkContract(GameCase):
    """Issue #1840: the mark endpoint's error paths answer in contract.

    `StepsMixin.mark` raised ApiError without importing it, so the
    "reason is required" path crashed with a NameError and the client
    got a bare 500. The tests exercise the error paths, not only the
    happy one: that is the defect class — an error path that itself
    errors. The neighbouring step endpoints' error paths stand here
    too, so the sweep that found one missing import keeps its proof.
    """

    def walk(self) -> Walk:
        w = Walk(make_api(load_game(self.root), True), "mark")
        w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
        return w

    def test_mark_with_a_reason_records_the_hard_flag(self):
        w = self.walk()
        code, out = w.call("POST", "/subjects/gold/mark", {"reason": "wrong metal"})
        self.assertEqual(code, 200, out)
        self.assertEqual(out["subject"]["dirty"]["hard"], ["wrong metal"])
        # The mark stands on the record, not only in the answer.
        code, out = w.call("POST", "/subjects/gold/mark", {"reason": "too shiny"})
        self.assertEqual(code, 200, out)
        self.assertEqual(out["subject"]["dirty"]["hard"], ["wrong metal", "too shiny"])

    def test_mark_without_a_reason_is_a_400_in_plain_words(self):
        w = self.walk()
        for body in ({}, {"reason": None}, {"reason": "   "}):
            code, out = w.call("POST", "/subjects/gold/mark", body)
            self.assertEqual(code, 400, (body, out))
            self.assertEqual(out["error"], "reason is required")

    def test_mark_on_an_unknown_subject_is_a_400_in_plain_words(self):
        w = self.walk()
        code, out = w.call("POST", "/subjects/nope/mark", {"reason": "wrong metal"})
        self.assertEqual(code, 400, out)
        self.assertEqual(out["error"], "no subject nope")

    def test_neighbouring_step_error_paths_answer_in_contract(self):
        w = self.walk()
        code, out = w.call("POST", "/subjects/gold/clear", {"kind": "bogus"})
        self.assertEqual((code, out["error"]), (400, "kind is hard or soft"), out)
        code, out = w.call("POST", "/subjects/nope/clear", {"kind": "hard"})
        self.assertEqual((code, out["error"]), (400, "no subject nope"), out)
        code, out = w.call("POST", "/subjects/gold/links", {"rel": "", "to": "gold"})
        self.assertEqual((code, out["error"]),
                         (400, "say which relation to link with, for example drops"), out)
        code, out = w.call("POST", "/subjects/gold/links", {"rel": "near", "to": "nope"})
        self.assertEqual((code, out["error"]), (400, "no subject nope"), out)
        code, out = w.call("POST", "/subjects/gold/steps/bogus", {"action": "finish"})
        self.assertEqual((code, out["error"]), (404, "no step bogus on a coin"), out)
        code, out = w.call("POST", "/subjects/gold/sections/bogus", {"data": {}})
        self.assertEqual((code, out["error"]), (404, "no section bogus"), out)


class StillOwnership(GameCase):
    """Issue #1953: a picture belongs to the subject it was made for.
    The scratch scan's name reading settles a file on the longest
    subject id it carries, and the picture registry (#1951) outranks
    the name entirely — so `mara` never lists, and can never approve,
    `mara-vell`'s pictures."""

    def setUp(self):
        super().setUp()
        self.b = Backend(load_game(self.root))
        self.b.create({"type": "hero", "name": "Mara", "id": "mara"})
        self.b.create({"type": "hero", "name": "Mara Vell", "id": "mara-vell"})

    def _drop(self, name):
        from PIL import Image
        gen = self.b.wip() / "gen"
        gen.mkdir(parents=True, exist_ok=True)
        p = gen / name
        Image.new("RGBA", (32, 32), (200, 40, 40, 255)).save(p)
        return p

    def _paths(self, sid):
        return [s["path"] for s in self.b.stills(self.b.store.load(sid))]

    def _walk_to_body(self, sid):
        from tests.walk import sample
        doc = self.b.store.load(sid)
        for row in self.b.step_states(doc):
            if row["id"] == "body":
                break
            if row["status"] == "done":
                continue
            if row["fields"]:
                self.b.save_section(sid, row["id"],
                                    {"data": {fd["key"]: sample(fd) for fd in row["fields"]}})
            self.b.set_step(sid, row["id"], {"action": "finish"})

    def test_a_prefix_colliding_file_lists_only_on_its_own_subject(self):
        rel = self.b.rel(self._drop("mara-vell-front.png"))
        self.assertNotIn(rel, self._paths("mara"))
        self.assertIn(rel, self._paths("mara-vell"))

    def test_a_legacy_file_still_lists_on_the_subject_it_names(self):
        rel = self.b.rel(self._drop("mara-front.png"))
        self.assertIn(rel, self._paths("mara"))
        self.assertNotIn(rel, self._paths("mara-vell"))

    def test_approving_a_prefix_colliding_file_on_the_wrong_subject_is_refused(self):
        from depthdriver.core import pictures as picreg
        from depthdriver.studio.backend import ApiError
        rel = self.b.rel(self._drop("mara-vell-front.png"))
        # Both subjects are walked to the body step, so nothing but
        # ownership can refuse mara's approval.
        self._walk_to_body("mara")
        self._walk_to_body("mara-vell")
        with self.assertRaises(ApiError):
            self.b.set_still_state("mara", {"path": rel, "state": "approved"})
        self.assertEqual(picreg.registry(self.b.store.load("mara")), {},
                         "the refused approval registered nothing on mara")
        out = self.b.set_still_state("mara-vell", {"path": rel, "state": "approved"})
        self.assertEqual(out["state"], "approved")
        self.assertTrue(out["kept"].startswith("depthdriver/subjects/hero/mara-vell/"), out)

    def test_a_registered_picture_is_never_the_wrong_subjects_candidate(self):
        # Registered to mara-vell under a name that reads as mara's:
        # the registry, not the name, says whose it is.
        from depthdriver.core.jobs import Job
        from depthdriver.studio.backend import ApiError
        p = self._drop("mara-side.png")
        rel = self.b.rel(p)
        self.b.register("mara-vell", [p],
                        Job("generate", "mara-vell", {}, gpu=True, simulated=True))
        self.assertNotIn(rel, self._paths("mara"))
        self.assertIn(rel, self._paths("mara-vell"))
        self._walk_to_body("mara")
        self._walk_to_body("mara-vell")
        with self.assertRaises(ApiError) as caught:
            self.b.set_still_state("mara", {"path": rel, "state": "approved"})
        self.assertIn("belongs to mara-vell", str(caught.exception))
        out = self.b.set_still_state("mara-vell", {"path": rel, "state": "approved"})
        self.assertEqual(out["state"], "approved")


class ListOneScan(GameCase):
    """Issue #1961: the subject list reads every subject's pending
    count, and each subject's stills used to rescan the whole scratch
    folders — the list was quadratic in store size (27.7 s at 800
    subjects). The list now opens a one-scan scope: the folders are
    listed once and bucketed by owner, the registry's owners are read
    in one pass, and the rows are the standing rows exactly,
    including the prefix-colliding and registry-owned cases #1953
    pinned."""

    def setUp(self):
        super().setUp()
        self.b = Backend(load_game(self.root))
        self.b.create({"type": "hero", "name": "Mara", "id": "mara"})
        self.b.create({"type": "hero", "name": "Mara Vell", "id": "mara-vell"})
        for i in range(10):
            self.b.create({"type": "hero", "name": f"Subject {i}", "id": f"subj-{i:02d}"})

    def _drop(self, name, folder="gen"):
        base = self.b.wip() / folder
        base.mkdir(parents=True, exist_ok=True)
        p = base / name
        p.write_bytes(b"\x89PNG\r\n\x1a\n")
        return p

    def _populate(self):
        for i in range(10):
            for j in range(3):
                self._drop(f"subj-{i:02d}-pic{j}.png")
        self._drop("mara-vell-front.png")
        self._drop("mara-front.png")
        self._drop("mara_vell_side.png")
        self._drop("subj-03-check.png", folder="review")
        ref = self.b.wip() / "ref" / "subj-04"
        ref.mkdir(parents=True, exist_ok=True)
        (ref / "guide.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        # Registered to mara-vell under a name that reads as mara's:
        # the registry, not the name, settles the candidate (#1953).
        from depthdriver.core.jobs import Job
        p = self._drop("mara-side.png")
        self.b.register("mara-vell", [p],
                        Job("generate", "mara-vell", {}, gpu=True, simulated=True))

    def test_the_folders_are_listed_once_for_the_whole_list(self):
        self._populate()
        counts = {"gen": 0, "review": 0}
        real_iterdir = Path.iterdir

        def counting(path):
            if path.name in counts and path.parent.name == "wip":
                counts[path.name] += 1
            return real_iterdir(path)

        Path.iterdir = counting
        try:
            rows = self.b.list_subjects()
        finally:
            Path.iterdir = real_iterdir
        self.assertEqual(len(rows), 12)
        self.assertEqual(counts, {"gen": 1, "review": 1},
                         "one listing of each picture folder serves the whole list")

    def test_the_rows_are_the_standing_rows(self):
        self._populate()
        # The standing rows, built the pre-#1961 way: each subject's
        # pending count from its own stills read, no scan shared.
        expected = {}
        for row in self.b.store.list_subjects():
            doc = self.b.store.load(row["id"])
            expected[row["id"]] = {
                **row, "hard": len(doc["dirty"]["hard"]),
                "soft": len(doc["dirty"]["soft"]),
                "exported_at": doc.get("exported_at"),
                "pending": self.b._pending(doc)}
        rows = {row["id"]: row for row in self.b.list_subjects()}
        self.assertEqual(rows, expected)
        self.assertEqual(rows["mara"]["pending"], 2,
                         "mara-front and mara_vell_side are mara's; the vell "
                         "file and the registered one are not")
        self.assertEqual(rows["mara-vell"]["pending"], 2,
                         "its front picture and the picture registered to it")
        self.assertEqual(rows["subj-03"]["pending"], 4,
                         "three gen pictures and the review one")
        self.assertEqual(rows["subj-04"]["pending"], 4,
                         "three gen pictures and the ref folder's guide")

    def test_the_shared_scan_settles_each_subject_as_the_single_scan_does(self):
        self._populate()
        ids = [row["id"] for row in self.b.store.list_subjects()]
        standing = {sid: [self.b.rel(p) for p in self.b._scan(sid)] for sid in ids}
        with self.b._one_scan():
            shared = {sid: [self.b.rel(p) for p in self.b._scan(sid)] for sid in ids}
        self.assertEqual(shared, standing)

    def test_show_rides_the_scope_and_reads_the_same_stills(self):
        self._populate()
        doc = self.b.store.load("mara-vell")
        standing = [s["path"] for s in self.b.stills(doc)]
        shown = [s["path"] for s in self.b.show("mara-vell")["stills"]]
        self.assertEqual(shown, standing)


class ApprovalActor(GameCase):
    """Issue #1946: an approval records who made it. Step finish and
    reopen stamp the standing name on the step's mark, picture approve
    and reject stamp it on the picture's registry entry, and the
    reading surfaces (the step rows, the stills list) carry the name.
    A record written before approvers were recorded carries no name
    and reads as approver unknown — None on the row, never a guessed
    name."""

    def setUp(self):
        super().setUp()
        self.b = Backend(load_game(self.root))
        self.b.create({"type": "hero", "name": "Mara", "id": "mara"})

    def _named(self, name):
        return mock.patch("depthdriver.studio.backend.who", lambda: name)

    def _step_row(self, step):
        doc = self.b.store.load("mara")
        return next(s for s in self.b.step_states(doc) if s["id"] == step)

    def _drop(self, name):
        from PIL import Image
        gen = self.b.wip() / "gen"
        gen.mkdir(parents=True, exist_ok=True)
        p = gen / name
        Image.new("RGBA", (32, 32), (200, 40, 40, 255)).save(p)
        return p

    def _walk_to_body(self):
        from tests.walk import sample
        doc = self.b.store.load("mara")
        for row in self.b.step_states(doc):
            if row["id"] == "body":
                break
            if row["status"] == "done":
                continue
            if row["fields"]:
                self.b.save_section("mara", row["id"],
                                    {"data": {fd["key"]: sample(fd) for fd in row["fields"]}})
            self.b.set_step("mara", row["id"], {"action": "finish"})

    def test_finish_records_who_finished_on_the_mark_and_the_row(self):
        with self._named("Vira"):
            self.b.set_step("mara", "start", {"action": "finish"})
        row = self._step_row("start")
        self.assertEqual(row["status"], "done")
        self.assertEqual(row["done_by"], "Vira")
        mark = self.b.store.load("mara")["studio"]["steps"]["start"]
        self.assertEqual(mark["done_by"], "Vira")
        self.assertTrue(mark["done_at"])

    def test_reopen_records_who_reopened_and_clears_the_finisher(self):
        with self._named("Vira"):
            self.b.set_step("mara", "start", {"action": "finish"})
        with self._named("Marty"):
            self.b.set_step("mara", "start", {"action": "reopen"})
        row = self._step_row("start")
        self.assertEqual(row["reopened_by"], "Marty")
        self.assertIsNone(row["done_by"])
        mark = self.b.store.load("mara")["studio"]["steps"]["start"]
        self.assertNotIn("done_by", mark)
        self.assertEqual(mark["reopened_by"], "Marty")

    def test_a_step_finished_before_approvers_were_recorded_reads_unknown(self):
        doc = self.b.store.load("mara")
        doc.setdefault("studio", {}).setdefault("steps", {})["start"] = \
            {"done_at": "2026-12-01T00:00:00"}
        self.b.store.save(doc)
        row = self._step_row("start")
        self.assertEqual(row["status"], "done")
        self.assertIsNone(row["done_by"])

    def test_finish_with_no_name_standing_records_no_approver(self):
        with self._named(None):
            self.b.set_step("mara", "start", {"action": "finish"})
        row = self._step_row("start")
        self.assertEqual(row["status"], "done")
        self.assertIsNone(row["done_by"])
        mark = self.b.store.load("mara")["studio"]["steps"]["start"]
        self.assertNotIn("done_by", mark)

    def test_picture_approval_records_who_approved_on_the_entry_and_the_row(self):
        from depthdriver.core import pictures as picreg
        rel = self.b.rel(self._drop("mara-front.png"))
        self._walk_to_body()
        with self._named("Vira"):
            out = self.b.set_still_state("mara", {"path": rel, "state": "approved"})
        self.assertEqual(out["state_by"], "Vira")
        doc = self.b.store.load("mara")
        self.assertEqual(picreg.find_by_file(doc, rel)["state_by"], "Vira")
        row = next(s for s in self.b.stills(doc) if s["path"] == rel)
        self.assertEqual(row["state_by"], "Vira")

    def test_a_rejection_by_another_name_replaces_the_approver(self):
        rel = self.b.rel(self._drop("mara-front.png"))
        self._walk_to_body()
        with self._named("Vira"):
            self.b.set_still_state("mara", {"path": rel, "state": "approved"})
        with self._named("Marty"):
            out = self.b.set_still_state("mara", {"path": rel, "state": "rejected"})
        self.assertEqual(out["state_by"], "Marty")
        doc = self.b.store.load("mara")
        row = next(s for s in self.b.stills(doc) if s["path"] == rel)
        self.assertEqual(row["state"], "rejected")
        self.assertEqual(row["state_by"], "Marty")

    def test_a_picture_judged_before_approvers_were_recorded_reads_unknown(self):
        from depthdriver.core import pictures as picreg
        rel = self.b.rel(self._drop("mara-front.png"))
        self._walk_to_body()
        with self._named("Vira"):
            self.b.set_still_state("mara", {"path": rel, "state": "approved"})
        doc = self.b.store.load("mara")
        picreg.find_by_file(doc, rel).pop("state_by", None)
        self.b.store.save(doc)
        doc = self.b.store.load("mara")
        row = next(s for s in self.b.stills(doc) if s.get("state") == "approved")
        self.assertIsNone(row.get("state_by"))


class Gates(GameCase):
    def setUp(self):
        super().setUp()
        self.api = make_api(load_game(self.root), True)
        row = self.api.b.store.list_subjects()[0]
        self.doc = self.api.b.store.load(row["id"])

    def test_the_mesh_gate_is_computed_from_the_subjects_models(self):
        # #1332: the mesh gate shipped hard-coded satisfied, so the "Check
        # the 3D model" action was never gated even for a subject with no
        # model at all. It reads the subject's stills like the body gate
        # reads them for its front picture: an approved mesh satisfies it,
        # anything less does not.
        b = self.api.b
        none = b.gates(self.doc, [])
        self.assertEqual(none["mesh"], {"ok": False, "needed": ["mesh"], "missing": ["mesh"]})
        self.assertEqual(none["body"], {"ok": False, "needed": ["front"], "missing": ["front"]})
        pending = b.gates(self.doc, [{"kind": "mesh", "state": "pending"}])
        self.assertFalse(pending["mesh"]["ok"])
        picture = b.gates(self.doc, [{"kind": "still", "state": "approved", "view": "front"}])
        self.assertTrue(picture["body"]["ok"])
        self.assertFalse(picture["mesh"]["ok"], "an approved picture is not a model")
        approved = b.gates(self.doc, [{"kind": "mesh", "state": "approved"}])
        self.assertEqual(approved["mesh"], {"ok": True, "needed": ["mesh"], "missing": []})


class RunRefsLoadFailure(GameCase):
    def setUp(self):
        super().setUp()
        self.api = make_api(load_game(self.root), True)
        row = self.api.b.store.list_subjects()[0]
        self.doc = self.api.b.store.load(row["id"])

    def test_a_workflow_that_fails_to_load_is_an_error_not_no_references(self):
        # #1334: run_refs returned None both for "the workflow takes no
        # reference pictures at all" and for "the workflow file could not
        # be read", so the pre-flight card showed nothing wrong for a
        # broken file. The load failure now rides the error shape the
        # card already renders, in the loader's own words.
        from depthdriver.studio.run_refs import run_refs

        b = self.api.b
        broken = run_refs(b, self.doc, "art",
                          {"id": "bogus", "kind": "edit", "file": "no-such-workflow.json"},
                          [], [], 0)
        self.assertIsNotNone(broken)
        self.assertIn("workflow file is missing", broken["error"])
        self.assertIn("pool", broken)
        unsaved = run_refs(b, self.doc, "art",
                           {"id": "bogus", "kind": "edit", "file": None}, [], [], 0)
        self.assertIn("no file saved yet", unsaved["error"])
        takes_none = run_refs(b, self.doc, "art",
                              {"id": "bogus", "kind": "sound", "file": "no-such-workflow.json"},
                              [], [], 0)
        self.assertIsNone(takes_none, "a kind that takes no pictures at all is still None")


class RunRefsPreview(GameCase):
    """Issue #766: the pre-flight card's refs line reads the same assembly
    the run will use — run-plan carries what a run would be fed, who chose
    each ref, and the pool the card can offer for this run."""

    def setUp(self):
        super().setUp()
        self.w = Walk(make_api(load_game(self.root), True), "refs")
        w = self.w
        w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
        w.finish("gold", "start")
        import base64

        def up(name, family, slot):
            code, out = w.call("POST", "/subjects/gold/refs/upload",
                               {"filename": name, "data": base64.b64encode(b"pic").decode(),
                                "family": family, "slot": slot})
            self.assertEqual(code, 200, out)

        up("front.png", "identity", "front")
        up("side.png", "identity", "side")
        up("grin.png", "detail", "face")
        self.assertEqual(w.bad, [])

    def refs(self, query=""):
        code, out = self.w.call("GET", f"/subjects/gold/run-plan?step=art&cmd=generate{query}")
        self.assertEqual(code, 200, out)
        return out["plan"]["refs"]

    def test_the_preview_feeds_the_identity_refs_by_default(self):
        refs = self.refs()
        self.assertEqual([(e["name"], e["chose"]) for e in refs["fed"]],
                         [("front.png", "default"), ("side.png", "default")])
        self.assertEqual(refs["dropped"], [])
        self.assertEqual([e["name"] for e in refs["pool"]],
                         ["front.png", "side.png", "grin.png"])
        self.assertTrue(all(e["file"] for e in refs["fed"]))

    def test_a_pick_leads_the_preview_and_a_drop_leaves_one_out(self):
        refs = self.refs("&pick=grin.png")
        self.assertEqual([(e["name"], e["chose"]) for e in refs["fed"]],
                         [("grin.png", "pick"), ("front.png", "default"), ("side.png", "default")])
        refs = self.refs("&drop=side.png")
        self.assertEqual([e["name"] for e in refs["fed"]], ["front.png"])

    def test_a_pick_nothing_carries_is_the_previews_error_in_plain_words(self):
        refs = self.refs("&pick=nope.png")
        self.assertIn("no ref 'nope.png'", refs["error"])
        self.assertEqual([e["name"] for e in refs["pool"]],
                         ["front.png", "side.png", "grin.png"])


class RunRefsRecord(GameCase):
    """Issue #766: a made picture's record names the references it was fed
    and who chose each — the answer to "was it even shown the right refs?"
    stands on the run's own record, not in anyone's memory."""

    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.api = make_api(self.game, False)
        self.fake = FakeComfy()
        self.api.b.comfy_client = self.fake
        self.w = Walk(self.api, "refs-record")
        w = self.w
        w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
        w.finish("gold", "start")
        from depthdriver.data import add_ref

        scratch = self.root.parent / "record-pics"
        scratch.mkdir(exist_ok=True)
        for name, family, slot in (("front.png", "identity", "front"),
                                   ("side.png", "identity", "side"),
                                   ("grin.png", "detail", "face")):
            path = scratch / name
            path.write_bytes(b"pic")
            add_ref(self.api.b.store, "coin", "gold", path, family, slot)
        self.assertEqual(w.bad, [])

    def test_a_generate_records_what_it_was_fed_and_who_chose_it(self):
        code, job = self.w.call("POST", "/jobs", {"cmd": "generate", "subject": "gold",
                                                  "step": "art", "ack_soft": True,
                                                  "args": {"count": 1, "pick_refs": ["grin.png"]}})
        self.assertEqual(code, 200, job)
        end = time.time() + 30
        while time.time() < end:
            job = self.w.call("GET", f"/jobs/{job['id']}")[1]
            if job.get("status") not in ("queued", "running"):
                break
            time.sleep(0.02)
        self.assertEqual(job["status"], "done", job)
        used = job["result"]["used"][0]
        self.assertEqual([(r["name"], r["chose"]) for r in used["refs"]],
                         [("grin.png", "pick"), ("front.png", "default"), ("side.png", "default")])
        # The uploads the fake server received are the same pictures, in
        # the same order: the record is what the run was actually fed.
        self.assertEqual(self.fake.uploaded, ["grin.png", "front.png", "side.png"])


class PerRunWords(RootCase):
    """Issue #492: a generate job may carry its own words — the run form's
    'For this run only' scope (§7.4). Each of the job's prompt/negative wins
    over the step's saved adjustments for that run alone; the saved
    adjustments are never written by the run, and the run's record — and
    the picture's own record — says the words were adjusted for this run."""

    def setUp(self):
        self.root = fresh_game(REPO / "depthdriver" / "templates" / "project")
        cfg = self.root / "depthdriver.toml"
        cfg.write_text(cfg.read_text().replace("{name}", "PerRun"))
        self.game = load_game(self.root)
        self.api = make_api(self.game, False)
        self.fake = FakeComfy()
        self.api.b.comfy_client = self.fake
        self.w = Walk(self.api, "perrun")

    def _job(self, sid, cmd, step, args):
        w = self.w
        code, job = w.call("POST", "/jobs", {"cmd": cmd, "subject": sid, "step": step,
                                             "args": args, "ack_soft": True})
        self.assertEqual(code, 200, job)
        end = time.time() + 30
        while time.time() < end:
            job = w.call("GET", f"/jobs/{job['id']}")[1]
            if job.get("status") not in ("queued", "running"):
                break
            time.sleep(0.02)
        return job

    def _subject_with_step_words(self):
        w = self.w
        code, out = w.call("POST", "/subjects", {"type": "npc", "name": "Guild Receptionist",
                                                 "id": "guild-receptionist"})
        self.assertEqual(code, 200, out)
        w.finish("guild-receptionist", "start")
        code, out = w.call("POST", "/subjects/guild-receptionist/sections/details",
                           {"data": {"summary": "A stern guild receptionist, silver-streaked dark hair in a tight bun, green tabard.",
                                     "role": "quest giver", "stationary": True}})
        self.assertEqual(code, 200, out)
        w.finish("guild-receptionist", "details")
        code, out = w.call("POST", "/subjects/guild-receptionist/overrides",
                           {"step": "body", "prompt": "STEP-SCOPED WORDS", "negative": "STEP-SCOPED AVOID"})
        self.assertEqual(code, 200, out)
        self.assertEqual(w.bad, [])
        return "guild-receptionist"

    def _graph_strings(self, graph):
        out = []

        def walk(v):
            if isinstance(v, str):
                out.append(v)
            elif isinstance(v, dict):
                for x in v.values():
                    walk(x)
            elif isinstance(v, list):
                for x in v:
                    walk(x)

        walk(graph)
        return out

    def test_run_words_win_over_the_step_words_and_leave_them_untouched(self):
        sid = self._subject_with_step_words()
        job = self._job(sid, "generate", "body",
                        {"count": 1, "prompt": "RUN-SCOPED WORDS", "negative": "RUN-SCOPED AVOID"})
        self.assertEqual(job["status"], "done", job)
        used = job["result"]["used"][0]
        self.assertEqual(used.get("words"), "run")
        self.assertIn("RUN-SCOPED WORDS", used["prompt"])
        self.assertNotIn("STEP-SCOPED WORDS", used["prompt"])
        self.assertIn("RUN-SCOPED AVOID", used["negative"])
        self.assertNotIn("STEP-SCOPED AVOID", used["negative"])
        # The words that actually reached the workflow are the run's.
        sent = "\n".join(self._graph_strings(self.fake.queued[-1]))
        self.assertIn("RUN-SCOPED WORDS", sent)
        self.assertNotIn("STEP-SCOPED WORDS", sent)
        # The picture's own record carries the mark, for its provenance line.
        stills = [s for s in self.w.subject(sid)["stills"] if s.get("step") == "body"]
        self.assertEqual([s.get("words") for s in stills], ["run"])
        # The step's saved words stand exactly as they were: the run
        # borrowed the resolution, it did not write the store.
        over = self.w.subject(sid)["overrides"]["body"]
        self.assertEqual(over["prompt"], "STEP-SCOPED WORDS")
        self.assertEqual(over["negative"], "STEP-SCOPED AVOID")
        self.assertEqual(self.w.bad, [])

    def test_step_words_alone_carry_no_run_mark(self):
        sid = self._subject_with_step_words()
        job = self._job(sid, "generate", "body", {"count": 1})
        self.assertEqual(job["status"], "done", job)
        used = job["result"]["used"][0]
        self.assertNotIn("words", used)
        self.assertIn("STEP-SCOPED WORDS", used["prompt"])
        stills = [s for s in self.w.subject(sid)["stills"] if s.get("step") == "body"]
        self.assertEqual([s.get("words") for s in stills], [None])

    def test_each_word_resolves_on_its_own(self):
        sid = self._subject_with_step_words()
        job = self._job(sid, "generate", "body", {"count": 1, "negative": "RUN-SCOPED AVOID"})
        self.assertEqual(job["status"], "done", job)
        used = job["result"]["used"][0]
        self.assertEqual(used.get("words"), "run")
        self.assertIn("STEP-SCOPED WORDS", used["prompt"])   # no run prompt: the step's stands
        self.assertIn("RUN-SCOPED AVOID", used["negative"])  # the run's negative wins
        self.assertNotIn("STEP-SCOPED AVOID", used["negative"])


class PanelArt(RootCase):
    """Story-scene panel art (issue #228, docs/design/story-scenes.md): the
    panels step makes one picture per panel row — the row's words as the
    prompt's core, the recipe's cinematic size, the type's replace-mode lock —
    and the step finishes only when every panel holds an approved picture."""

    PANELS = [
        {"id": "bins", "description": "A figure crouched by the refuse bins at dawn.",
         "cast": [], "player": "from-behind", "framing": "wide establishing shot"},
        {"id": "caught", "description": "The receptionist, arms folded, looking down.",
         "cast": ["guild-receptionist"], "player": "over-shoulder", "framing": "close two-shot"},
    ]

    def setUp(self):
        self.root = fresh_game(REPO / "depthdriver" / "templates" / "project")
        cfg = self.root / "depthdriver.toml"
        cfg.write_text(cfg.read_text().replace("{name}", "Panels"))
        self.game = load_game(self.root)
        self.api = make_api(self.game, False)
        self.fake = FakeComfy()
        self.api.b.comfy_client = self.fake
        self.w = Walk(self.api, "panels")

    def _job(self, sid, cmd, step, args, w=None):
        w = w or self.w
        code, job = w.call("POST", "/jobs", {"cmd": cmd, "subject": sid, "step": step,
                                             "args": args, "ack_soft": True})
        self.assertEqual(code, 200, job)
        end = time.time() + 30
        while time.time() < end:
            job = w.call("GET", f"/jobs/{job['id']}")[1]
            if job.get("status") not in ("queued", "running"):
                break
            time.sleep(0.02)
        return job

    def _scene(self, panels, sid="caught-at-the-bins", w=None):
        w = w or self.w
        code, out = w.call("POST", "/subjects", {"type": "npc", "name": "Guild Receptionist",
                                                 "id": "guild-receptionist"})
        self.assertEqual(code, 200, out)
        w.finish("guild-receptionist", "start")
        code, out = w.call("POST", "/subjects/guild-receptionist/sections/details",
                           {"data": {"summary": "A stern guild receptionist, silver-streaked dark hair in a tight bun, green tabard.",
                                     "role": "quest giver", "stationary": True}})
        self.assertEqual(code, 200, out)
        code, out = w.call("POST", "/subjects", {"type": "story-scene", "name": "Caught at the Bins", "id": sid})
        self.assertEqual(code, 200, out)
        w.finish(sid, "start")
        w.call("POST", f"/subjects/{sid}/sections/details",
               {"data": {"summary": "Caught at the bins and talked into delving.",
                         "plays_once": True, "skippable": True, "trigger": "after_creation"}})
        w.finish(sid, "details")
        w.call("POST", f"/subjects/{sid}/sections/cast", {"data": {"player_character": True}})
        w.finish(sid, "cast")
        w.call("POST", f"/subjects/{sid}/sections/panels", {"data": {"panels": panels}})
        self.assertEqual(w.bad, [])
        return sid

    def _panel_stills(self, sid):
        return [s for s in self.w.subject(sid)["stills"] if s.get("step") == "panels"]

    def test_generate_makes_the_panel_at_cinematic_size_under_the_replace_lock(self):
        sid = self._scene(self.PANELS)
        job = self._job(sid, "generate", "panels", {"panel": "bins", "count": 1})
        self.assertEqual(job["status"], "done", job)
        prompt = _queued_prompt(self.fake.queued[-1])
        import tomllib
        cfg = tomllib.loads((self.root / "depthdriver.toml").read_text(encoding="utf-8"))
        # the type's replace-mode lock, in the words the fixture itself states
        self.assertIn(cfg["style"]["types"]["story-scene"]["prompt"], prompt)
        self.assertNotIn(cfg["style"]["prompt"], prompt)  # the game lock it replaces
        self.assertIn("wide establishing shot", prompt)          # the row's framing
        self.assertIn("refuse bins at dawn", prompt)             # the row's description, the core
        self.assertIn("seen from behind", prompt)                # the player framing, in words
        sizes = {(n["inputs"]["width"], n["inputs"]["height"]) for n in self.fake.queued[-1].values()
                 if isinstance(n, dict) and "width" in (n.get("inputs") or {}) and "height" in (n.get("inputs") or {})}
        self.assertIn((1280, 720), sizes)                        # the recipe's cinematic size
        stills = self._panel_stills(sid)
        self.assertEqual(len(stills), 1)
        self.assertEqual(stills[0]["panel"], "bins")
        self.assertEqual(stills[0]["state"], "pending")

    def test_cast_words_reach_the_prompt(self):
        sid = self._scene(self.PANELS)
        job = self._job(sid, "generate", "panels", {"panel": "caught", "count": 1})
        self.assertEqual(job["status"], "done", job)
        prompt = _queued_prompt(self.fake.queued[-1])
        self.assertIn("close two-shot", prompt)
        self.assertIn("silver-streaked dark hair", prompt)  # the cast subject's own words
        self.assertNotIn("quest giver", prompt)             # a role choice is data, not prose
        self.assertIn("over a cast member's shoulder", prompt)

    def _cast_scene(self, w, panels, cast, sid="caught-at-the-bins"):
        """A scene whose cast are characters (their body step is wired, so
        they can hold approved pictures): `cast` is (id, name, summary)
        triples. Mirrors _scene's scene half."""
        for cid, name, summary in cast:
            code, out = w.call("POST", "/subjects", {"type": "character", "name": name, "id": cid})
            self.assertEqual(code, 200, out)
            w.finish(cid, "start")
            code, out = w.call("POST", f"/subjects/{cid}/sections/details",
                               {"data": {"summary": summary, "body_type": "default"}})
            self.assertEqual(code, 200, out)
        code, out = w.call("POST", "/subjects", {"type": "story-scene", "name": "Caught at the Bins", "id": sid})
        self.assertEqual(code, 200, out)
        w.finish(sid, "start")
        w.call("POST", f"/subjects/{sid}/sections/details",
               {"data": {"summary": "Caught at the bins and talked into delving.",
                         "plays_once": True, "skippable": True, "trigger": "after_creation"}})
        w.finish(sid, "details")
        w.call("POST", f"/subjects/{sid}/sections/cast", {"data": {"player_character": True}})
        w.finish(sid, "cast")
        w.call("POST", f"/subjects/{sid}/sections/panels", {"data": {"panels": panels}})
        self.assertEqual(w.bad, [])
        return sid

    RECEPTIONIST = ("guild-receptionist", "Guild Receptionist",
                    "A stern guild receptionist, silver-streaked dark hair in a tight bun, green tabard.")

    def _approved_picture(self, w, sid):
        """Give a subject an approved picture (made on its body step): the
        identity picture a panel borrows as its reference. Returns the
        picture's file name."""
        w.finish(sid, "details")
        job = self._job(sid, "generate", "body", {"count": 1}, w=w)
        self.assertEqual(job["status"], "done", job)
        still = next(s for s in w.subject(sid)["stills"] if s.get("step") == "body")
        self.assertEqual(w.judge(sid, still["path"], "approved"), 200)
        row = next(s for s in w.subject(sid)["stills"] if s.get("state") == "approved")
        return Path(row.get("kept") or row["path"]).name

    def _pinned_game(self, wid):
        """A template game whose stills are pinned to one workflow, so a
        test can choose how many reference pictures a panel run may take."""
        root = fresh_game(REPO / "depthdriver" / "templates" / "project")
        cfg = root / "depthdriver.toml"
        cfg.write_text(cfg.read_text().replace("{name}", "Panels") + f"\n[models]\nstill = \"{wid}\"\n")
        api = make_api(load_game(root), False)
        fake = FakeComfy()
        api.b.comfy_client = fake
        return root, Walk(api, "panels"), fake

    def _image_inputs(self, graph):
        return {v for n in graph.values() if isinstance(n, dict)
                for k, v in (n.get("inputs") or {}).items()
                if k.startswith("image") and isinstance(v, str)}

    def test_cast_approved_picture_feeds_the_panel_run(self):
        sid = self._cast_scene(self.w, self.PANELS, [self.RECEPTIONIST])
        portrait = self._approved_picture(self.w, "guild-receptionist")
        before = len(self.fake.uploaded)
        job = self._job(sid, "generate", "panels", {"panel": "caught", "count": 1})
        self.assertEqual(job["status"], "done", job)
        self.assertIn(portrait, self.fake.uploaded[before:])       # the run uploaded it
        self.assertIn(portrait, self._image_inputs(self.fake.queued[-1]))
        used = job["result"]["used"][0]
        self.assertIn("guild-receptionist", used["note"])          # the record says so
        self.assertIn("reference picture", used["note"])
        logs = [e["msg"] for e in job["events"] if e["kind"] == "log"]
        self.assertTrue(any("reference picture" in m for m in logs), logs)
        # A panel with no cast borrows nothing.
        before = len(self.fake.uploaded)
        job = self._job(sid, "generate", "panels", {"panel": "bins", "count": 1})
        self.assertEqual(job["status"], "done", job)
        self.assertNotIn(portrait, self.fake.uploaded[before:])
        self.assertNotIn("note", job["result"]["used"][0])

    def test_cast_feed_lends_the_newest_approved_picture(self):
        """With two approved pictures, the panel borrows the newest one —
        the subject's current identity picture (in the pipeline, the
        portrait approved after the body sheet) — not the first picture
        they ever approved (issue #229: the pick read the stills list
        backwards, so the feed lent the oldest approved picture)."""
        import os
        sid = self._cast_scene(self.w, self.PANELS, [self.RECEPTIONIST])
        first = self._approved_picture(self.w, "guild-receptionist")
        first_row = next(s for s in self.w.subject("guild-receptionist")["stills"]
                         if s.get("state") == "approved")
        job = self._job("guild-receptionist", "generate", "body", {"count": 1})
        self.assertEqual(job["status"], "done", job)
        newer = next(s for s in self.w.subject("guild-receptionist")["stills"]
                     if s.get("state") == "pending")
        self.assertEqual(self.w.judge("guild-receptionist", newer["path"], "approved"), 200)
        newer_row = next(s for s in self.w.subject("guild-receptionist")["stills"]
                         if s["path"] == newer["path"])
        second = Path(newer_row.get("kept") or newer_row["path"]).name
        self.assertNotEqual(first, second)
        # Make the ordering the stills list sorts by unmistakable.
        old = self.root / first_row["path"]
        os.utime(old, (1_000_000_000, 1_000_000_000))
        before = len(self.fake.uploaded)
        job = self._job(sid, "generate", "panels", {"panel": "caught", "count": 1})
        self.assertEqual(job["status"], "done", job)
        fed = self.fake.uploaded[before:]
        self.assertIn(second, fed)        # the newest approved picture goes in
        self.assertNotIn(first, fed)      # not the first one they ever approved

    def test_cast_feed_prefers_the_portrait_over_a_newer_body_picture(self):
        """The borrowed picture is the cast member's portrait when they
        have one approved — even when a body picture was approved after
        it (issue #229's live proof: a design sheet fed to a panel
        redraws the sheet; the portrait steers the person)."""
        import os
        sid = self._cast_scene(self.w, self.PANELS, [self.RECEPTIONIST])
        body_first = self._approved_picture(self.w, "guild-receptionist")
        # A portrait picture arrives (a copy of the body picture's file
        # under a portrait name, the way a made picture lands in the gen
        # folder) and is approved. The approval is recorded straight into
        # the subject's record, in the shape the judge endpoint writes:
        # judging it through the endpoint would refuse — the portrait
        # step is gated behind a finished body step, and finishing that
        # is the mesh pipeline, not what this test is about. In the real
        # pipeline the portrait is approved after the body is finished,
        # which is the state recorded here.
        row = next(s for s in self.w.subject("guild-receptionist")["stills"]
                   if s.get("state") == "approved")
        portrait_rel = "depthdriver/wip/gen/guild-receptionist-portrait_00001_.png"
        (self.root / portrait_rel).write_bytes((self.root / row["path"]).read_bytes())
        doc = self.api.b.store.load("guild-receptionist")
        doc.setdefault("studio", {}).setdefault("approvals", {})[portrait_rel] = {
            "state": "approved", "step": "portrait"}
        self.api.b.store.save(doc)
        prow = next(s for s in self.w.subject("guild-receptionist")["stills"]
                    if s["path"] == portrait_rel)
        self.assertEqual(prow.get("step"), "portrait")
        self.assertEqual(prow.get("state"), "approved")
        portrait_name = Path(prow.get("kept") or prow["path"]).name
        # A newer body picture is approved after the portrait.
        job = self._job("guild-receptionist", "generate", "body", {"count": 1})
        self.assertEqual(job["status"], "done", job)
        newer = next(s for s in self.w.subject("guild-receptionist")["stills"]
                     if s.get("state") == "pending")
        self.assertEqual(self.w.judge("guild-receptionist", newer["path"], "approved"), 200)
        nrow = next(s for s in self.w.subject("guild-receptionist")["stills"]
                    if s["path"] == newer["path"])
        newer_name = Path(nrow.get("kept") or nrow["path"]).name
        # Make the ordering the stills list sorts by unmistakable: the
        # portrait's file sits between the two body pictures in time.
        os.utime(self.root / row["path"], (1_000_000_000, 1_000_000_000))
        os.utime(self.root / portrait_rel, (1_100_000_000, 1_100_000_000))
        os.utime(self.root / newer["path"], (1_200_000_000, 1_200_000_000))
        before = len(self.fake.uploaded)
        job = self._job(sid, "generate", "panels", {"panel": "caught", "count": 1})
        self.assertEqual(job["status"], "done", job)
        fed = self.fake.uploaded[before:]
        self.assertIn(portrait_name, fed)     # the portrait goes in
        self.assertNotIn(newer_name, fed)     # not the newer body picture
        self.assertNotIn(body_first, fed)     # and not the first one either

    def test_cast_without_an_approved_picture_lends_nothing(self):
        sid = self._cast_scene(self.w, self.PANELS, [self.RECEPTIONIST])  # words but no picture yet
        before = len(self.fake.uploaded)
        job = self._job(sid, "generate", "panels", {"panel": "caught", "count": 1})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(self.fake.uploaded[before:], [])
        self.assertNotIn("note", job["result"]["used"][0])
        logs = [e["msg"] for e in job["events"] if e["kind"] == "log"]
        self.assertTrue(any("no approved picture yet" in m for m in logs), logs)
        prompt = _queued_prompt(self.fake.queued[-1])
        self.assertIn("silver-streaked dark hair", prompt)  # her words still carry her

    def test_cast_feed_fills_one_slot_and_names_the_rest(self):
        root, w, fake = self._pinned_game("sdxl")  # one reference slot (IPAdapter)
        try:
            panels = [{"id": "caught", "description": "The receptionist and the porter, arms folded.",
                       "cast": ["guild-receptionist", "night-porter"], "player": "over-shoulder",
                       "framing": "close two-shot"}]
            porter = ("night-porter", "Night Porter",
                      "A gaunt night porter with a lantern jaw and a grey cap.")
            sid = self._cast_scene(w, panels, [self.RECEPTIONIST, porter])
            first = self._approved_picture(w, "guild-receptionist")
            second = self._approved_picture(w, "night-porter")
            before = len(fake.uploaded)
            job = self._job(sid, "generate", "panels", {"panel": "caught", "count": 1}, w=w)
            self.assertEqual(job["status"], "done", job)
            fed = fake.uploaded[before:]
            self.assertIn(first, fed)          # cast order: the first member goes in
            self.assertNotIn(second, fed)      # the one slot is spent
            self.assertIn("guild-receptionist", job["result"]["used"][0]["note"])
            self.assertNotIn("night-porter", job["result"]["used"][0]["note"])
            logs = [e["msg"] for e in job["events"] if e["kind"] == "log"]
            self.assertTrue(any("night-porter" in m and "words alone" in m for m in logs), logs)
        finally:
            cleanup(root)

    def test_cast_feed_words_only_when_the_model_takes_no_pictures(self):
        root, w, fake = self._pinned_game("flux3-klein")  # a still with no picture slots
        try:
            sid = self._cast_scene(w, self.PANELS, [self.RECEPTIONIST])
            portrait = self._approved_picture(w, "guild-receptionist")
            before = len(fake.uploaded)
            job = self._job(sid, "generate", "panels", {"panel": "caught", "count": 1}, w=w)
            self.assertEqual(job["status"], "done", job)
            self.assertNotIn(portrait, fake.uploaded[before:])
            self.assertNotIn("note", job["result"]["used"][0])
            logs = [e["msg"] for e in job["events"] if e["kind"] == "log"]
            self.assertTrue(any("takes no reference pictures" in m for m in logs), logs)
            prompt = job["result"]["used"][0]["prompt"]  # the composed prompt, verbatim
            self.assertIn("silver-streaked dark hair", prompt)  # words alone, as the log said
        finally:
            cleanup(root)

    def test_generate_refusals_are_plain_words(self):
        sid = self._scene(self.PANELS + [
            {"id": "ghost", "description": "A stranger watches.", "cast": ["no-such-person"],
             "player": "absent", "framing": "medium shot"},
        ])
        job = self._job(sid, "generate", "panels", {"count": 1})
        self.assertEqual(job["status"], "error", job)
        self.assertIn("Pick a panel first", job["error"])
        job = self._job(sid, "generate", "panels", {"panel": "nope", "count": 1})
        self.assertEqual(job["status"], "error", job)
        self.assertIn("no panel called nope", job["error"])
        job = self._job(sid, "generate", "panels", {"panel": "ghost", "count": 1})
        self.assertEqual(job["status"], "error", job)
        self.assertIn("no subject with that id", job["error"])

    def test_step_finishes_only_when_every_panel_is_approved(self):
        sid = self._scene(self.PANELS)
        job = self._job(sid, "generate", "panels", {"panel": "bins", "count": 1})
        self.assertEqual(job["status"], "done", job)
        bins = self._panel_stills(sid)[0]
        self.assertEqual(self.w.judge(sid, bins["path"], "approved"), 200)
        code, out = self.w.call("POST", f"/subjects/{sid}/steps/panels", {"action": "finish"})
        self.assertEqual(code, 409, out)
        self.assertEqual(out["missing"], ["caught"])
        self.assertIn("Approve a picture for: caught.", out["error"])
        job = self._job(sid, "generate", "panels", {"panel": "caught", "count": 1})
        self.assertEqual(job["status"], "done", job)
        caught = next(s for s in self._panel_stills(sid) if s["panel"] == "caught")
        self.assertEqual(self.w.judge(sid, caught["path"], "approved"), 200)
        self.w.finish(sid, "panels")
        self.assertEqual(self.w.bad, [])
        self.assertEqual(self.w.row(sid, "panels")["status"], "done")

    def test_variant_keeps_the_panel(self):
        sid = self._scene(self.PANELS)
        job = self._job(sid, "generate", "panels", {"panel": "bins", "count": 1})
        self.assertEqual(job["status"], "done", job)
        src = self._panel_stills(sid)[0]
        job = self._job(sid, "variant", "panels", {"image": src["path"], "text": "colder dawn light"})
        self.assertEqual(job["status"], "done", job)
        panels = {s["path"]: s.get("panel") for s in self._panel_stills(sid)}
        self.assertEqual(sorted(set(panels.values())), ["bins"])
        self.assertEqual(len(panels), 2)

    def test_export_carries_the_scene_and_its_panel_art(self):
        sid = self._scene(self.PANELS)
        for panel in ("bins", "caught"):
            job = self._job(sid, "generate", "panels", {"panel": panel, "count": 1})
            self.assertEqual(job["status"], "done", job)
            row = next(s for s in self._panel_stills(sid) if s["panel"] == panel)
            self.assertEqual(self.w.judge(sid, row["path"], "approved"), 200)
        self.w.finish(sid, "panels")
        self.w.call("POST", f"/subjects/{sid}/sections/script",
                    {"data": {"beats": [{"panel": "bins", "speaker": "", "player": False,
                                         "lines": ["scene.bins.1"], "variant": ""}]}})
        self.w.finish(sid, "script")
        self.w.call("POST", f"/subjects/{sid}/sections/variants",
                    {"data": {"variants": [{"name": "with-bread", "when": "has_bread",
                                            "panels": ["bins", "caught"]}]}})
        self.w.finish(sid, "variants")
        job = self._job(sid, "export", "export", {})
        self.assertEqual(job["status"], "done", job)
        doc_path = self.root / "depthdriver" / "export" / "story-scene" / f"{sid}.json"
        self.assertTrue(doc_path.is_file())
        exported = json.loads(doc_path.read_text())
        self.assertEqual([p["id"] for p in exported["sections"]["panels"]["data"]["panels"]],
                         ["bins", "caught"])
        kept = {s["panel"]: s["kept"] for s in self._panel_stills(sid) if s["state"] == "approved"}
        self.assertEqual(sorted(kept), ["bins", "caught"])
        for panel, path in kept.items():
            self.assertTrue((self.root / path).is_file(), f"panel {panel} art kept at {path}")


class PanelSlotArt(RootCase):
    """Character-slot panels (issue #230, docs/design/story-scenes.md): a
    panel framed `slot` is made in full-canvas layers (behind, front, mask)
    around a named slot, each layer approved on its own; the step finishes
    only when the slot's placement is filled in and its behind and mask
    layers are approved; and the export carries the slot's placement and
    layer files for the game's composite."""

    BINS = {"id": "bins", "description": "A figure crouched by the refuse bins at dawn.",
            "cast": [], "player": "from-behind", "framing": "wide establishing shot"}
    ARRIVAL = {"id": "arrival", "description": "The newcomer steps into the hall doorway, in full view.",
               "cast": ["guild-receptionist"], "player": "slot", "framing": "medium shot",
               "slot": "newcomer", "slot_x": 640, "slot_y": 690, "slot_scale": 0.9}
    PANELS = [BINS, ARRIVAL]

    def setUp(self):
        self.root = fresh_game(REPO / "depthdriver" / "templates" / "project")
        cfg = self.root / "depthdriver.toml"
        cfg.write_text(cfg.read_text().replace("{name}", "Panels"))
        self.game = load_game(self.root)
        self.api = make_api(self.game, False)
        self.fake = FakeComfy()
        self.api.b.comfy_client = self.fake
        self.w = Walk(self.api, "panels")

    def _job(self, sid, cmd, step, args):
        code, job = self.w.call("POST", "/jobs", {"cmd": cmd, "subject": sid, "step": step,
                                                  "args": args, "ack_soft": True})
        self.assertEqual(code, 200, job)
        end = time.time() + 30
        while time.time() < end:
            job = self.w.call("GET", f"/jobs/{job['id']}")[1]
            if job.get("status") not in ("queued", "running"):
                break
            time.sleep(0.02)
        return job

    def _scene(self, panels, sid="caught-at-the-bins"):
        w = self.w
        code, out = w.call("POST", "/subjects", {"type": "npc", "name": "Guild Receptionist",
                                                 "id": "guild-receptionist"})
        self.assertEqual(code, 200, out)
        w.finish("guild-receptionist", "start")
        code, out = w.call("POST", "/subjects/guild-receptionist/sections/details",
                           {"data": {"summary": "A stern guild receptionist, silver-streaked dark hair in a tight bun, green tabard.",
                                     "role": "quest giver", "stationary": True}})
        self.assertEqual(code, 200, out)
        code, out = w.call("POST", "/subjects", {"type": "story-scene", "name": "Caught at the Bins", "id": sid})
        self.assertEqual(code, 200, out)
        w.finish(sid, "start")
        w.call("POST", f"/subjects/{sid}/sections/details",
               {"data": {"summary": "Caught at the bins and talked into delving.",
                         "plays_once": True, "skippable": True, "trigger": "after_creation"}})
        w.finish(sid, "details")
        w.call("POST", f"/subjects/{sid}/sections/cast", {"data": {"player_character": True}})
        w.finish(sid, "cast")
        w.call("POST", f"/subjects/{sid}/sections/panels", {"data": {"panels": panels}})
        self.assertEqual(w.bad, [])
        return sid

    def _panel_stills(self, sid):
        return [s for s in self.w.subject(sid)["stills"] if s.get("step") == "panels"]

    def _make(self, sid, panel, layer=None):
        args = {"panel": panel, "count": 1}
        if layer:
            args["layer"] = layer
        job = self._job(sid, "generate", "panels", args)
        self.assertEqual(job["status"], "done", job)
        row = next(s for s in self._panel_stills(sid)
                   if s["panel"] == panel and s.get("layer") == layer and s["state"] == "pending")
        return row

    def _approve(self, sid, panel, layer=None):
        row = self._make(sid, panel, layer)
        self.assertEqual(self.w.judge(sid, row["path"], "approved"), 200)
        return next(s for s in self._panel_stills(sid) if s["path"] == row["path"])

    def test_behind_is_the_default_layer_and_carries_its_own_words(self):
        sid = self._scene(self.PANELS)
        job = self._job(sid, "generate", "panels", {"panel": "arrival", "count": 1})
        self.assertEqual(job["status"], "done", job)
        prompt = _queued_prompt(self.fake.queued[-1])
        self.assertIn("medium shot", prompt)                       # the row's framing
        self.assertIn("steps into the hall doorway", prompt)       # the row's description
        from depthdriver.style.panels import PANEL_LAYER_WORDS
        self.assertIn(PANEL_LAYER_WORDS["behind"], prompt)         # the behind layer's words
        self.assertIn("silver-streaked dark hair", prompt)         # the cast subject's words
        stills = self._panel_stills(sid)
        self.assertEqual(len(stills), 1)
        self.assertEqual(stills[0]["panel"], "arrival")
        self.assertEqual(stills[0]["layer"], "behind")

    def test_each_layer_is_made_and_tagged(self):
        sid = self._scene(self.PANELS)
        self._make(sid, "arrival", "front")
        self._make(sid, "arrival", "mask")
        prompt = _queued_prompt(self.fake.queued[-1])
        self.assertIn("plain black and white mask", prompt)
        layers = sorted(s["layer"] for s in self._panel_stills(sid))
        self.assertEqual(layers, ["front", "mask"])

    def test_layer_refusals_are_plain_words(self):
        sid = self._scene(self.PANELS)
        job = self._job(sid, "generate", "panels", {"panel": "arrival", "layer": "middle", "count": 1})
        self.assertEqual(job["status"], "error", job)
        self.assertIn("no layer called middle", job["error"])
        job = self._job(sid, "generate", "panels", {"panel": "bins", "layer": "behind", "count": 1})
        self.assertEqual(job["status"], "error", job)
        self.assertIn("not a character-slot panel", job["error"])

    def test_variant_keeps_the_layer_it_changes(self):
        sid = self._scene(self.PANELS)
        mask = self._make(sid, "arrival", "mask")
        job = self._job(sid, "variant", "panels", {"image": mask["path"], "text": "a wider stance"})
        self.assertEqual(job["status"], "done", job)
        layers = sorted(s.get("layer") for s in self._panel_stills(sid))
        self.assertEqual(layers, ["mask", "mask"])

    def test_finish_gate_wants_the_behind_and_mask_layers(self):
        sid = self._scene(self.PANELS)
        self._approve(sid, "bins")
        code, out = self.w.call("POST", f"/subjects/{sid}/steps/panels", {"action": "finish"})
        self.assertEqual(code, 409, out)
        self.assertEqual(out["missing"], ["arrival"])
        self.assertIn("behind picture and the mask", out["error"])
        self._approve(sid, "arrival", "behind")
        code, out = self.w.call("POST", f"/subjects/{sid}/steps/panels", {"action": "finish"})
        self.assertEqual(code, 409, out)
        self.assertEqual(out["missing"], ["arrival"])
        self._approve(sid, "arrival", "mask")
        self.w.finish(sid, "panels")
        self.assertEqual(self.w.bad, [])
        self.assertEqual(self.w.row(sid, "panels")["status"], "done")

    def test_finish_gate_wants_the_slot_placement(self):
        unplaced = {k: v for k, v in self.ARRIVAL.items() if not k.startswith("slot_")}
        sid = self._scene([self.BINS, unplaced])
        self._approve(sid, "bins")
        self._approve(sid, "arrival", "behind")
        self._approve(sid, "arrival", "mask")
        code, out = self.w.call("POST", f"/subjects/{sid}/steps/panels", {"action": "finish"})
        self.assertEqual(code, 409, out)
        self.assertEqual(out["missing"], ["arrival"])
        self.assertIn("slot placement", out["error"])
        self.w.call("POST", f"/subjects/{sid}/sections/panels", {"data": {"panels": self.PANELS}})
        self.w.finish(sid, "panels")
        self.assertEqual(self.w.bad, [])
        self.assertEqual(self.w.row(sid, "panels")["status"], "done")

    def test_export_carries_the_slot_and_its_layers(self):
        sid = self._scene(self.PANELS)
        bins = self._approve(sid, "bins")
        behind = self._approve(sid, "arrival", "behind")
        mask = self._approve(sid, "arrival", "mask")
        self.w.finish(sid, "panels")
        self.w.call("POST", f"/subjects/{sid}/sections/script",
                    {"data": {"beats": [{"panel": "arrival", "speaker": "", "player": True,
                                         "lines": ["scene.arrival.1"], "variant": ""}]}})
        self.w.finish(sid, "script")
        self.w.call("POST", f"/subjects/{sid}/sections/variants",
                    {"data": {"variants": [{"name": "with-bread", "when": "has_bread",
                                            "panels": ["bins", "arrival"]}]}})
        self.w.finish(sid, "variants")
        job = self._job(sid, "export", "export", {})
        self.assertEqual(job["status"], "done", job)
        doc_path = self.root / "depthdriver" / "export" / "story-scene" / f"{sid}.json"
        exported = json.loads(doc_path.read_text())
        by_id = {p["id"]: p for p in exported["panels"]}
        from pathlib import Path as _P
        self.assertEqual(by_id["bins"], {"id": "bins", "picture": _P(bins["kept"]).name})
        self.assertEqual(by_id["arrival"], {
            "id": "arrival",
            "slot": {"name": "newcomer", "x": 640, "y": 690, "scale": 0.9,
                     "behind": _P(behind["kept"]).name, "mask": _P(mask["kept"]).name}})
        for row in (bins, behind, mask):
            self.assertTrue((self.root / row["kept"]).is_file(), f"layer art kept at {row['kept']}")


class PanelSlotPractice(RootCase):
    """The same slot story in practice mode: layers are faked under the same
    rules, so a practice scene can finish a slot panel exactly as far as a
    real one can — and its refusals match."""

    PANELS = PanelSlotArt.PANELS

    def setUp(self):
        self.root = fresh_game(REPO / "depthdriver" / "templates" / "project")
        cfg = self.root / "depthdriver.toml"
        cfg.write_text(cfg.read_text().replace("{name}", "Panels"))
        self.game = load_game(self.root)
        self.api = make_api(self.game, True)
        self.w = Walk(self.api, "panels")

    def _job(self, sid, cmd, step, args):
        code, job = self.w.call("POST", "/jobs", {"cmd": cmd, "subject": sid, "step": step,
                                                  "args": args, "ack_soft": True})
        self.assertEqual(code, 200, job)
        end = time.time() + 30
        while time.time() < end:
            job = self.w.call("GET", f"/jobs/{job['id']}")[1]
            if job.get("status") not in ("queued", "running"):
                break
            time.sleep(0.02)
        return job

    def test_practice_makes_and_finishes_slot_layers(self):
        w = self.w
        code, out = w.call("POST", "/subjects", {"type": "npc", "name": "Guild Receptionist",
                                                 "id": "guild-receptionist"})
        self.assertEqual(code, 200, out)
        code, out = w.call("POST", "/subjects", {"type": "story-scene", "name": "Caught at the Bins",
                                                 "id": "caught-at-the-bins"})
        self.assertEqual(code, 200, out)
        sid = "caught-at-the-bins"
        w.finish(sid, "start")
        w.call("POST", f"/subjects/{sid}/sections/details",
               {"data": {"summary": "Caught at the bins.", "plays_once": True,
                         "skippable": True, "trigger": "after_creation"}})
        w.finish(sid, "details")
        w.call("POST", f"/subjects/{sid}/sections/cast", {"data": {"player_character": True}})
        w.finish(sid, "cast")
        w.call("POST", f"/subjects/{sid}/sections/panels", {"data": {"panels": self.PANELS}})
        job = self._job(sid, "generate", "panels", {"panel": "arrival", "layer": "middle", "count": 1})
        self.assertEqual(job["status"], "error", job)
        self.assertIn("no layer called middle", job["error"])
        for panel, layer in (("bins", None), ("arrival", None), ("arrival", "mask")):
            args = {"panel": panel, "count": 1}
            if layer:
                args["layer"] = layer
            job = self._job(sid, "generate", "panels", args)
            self.assertEqual(job["status"], "done", job)
        stills = [s for s in w.subject(sid)["stills"] if s.get("step") == "panels"]
        self.assertEqual(sorted((s["panel"], s.get("layer")) for s in stills),
                         [("arrival", "behind"), ("arrival", "mask"), ("bins", None)])
        for s in stills:
            self.assertEqual(w.judge(sid, s["path"], "approved"), 200)
        w.finish(sid, "panels")
        self.assertEqual(w.bad, [])
        self.assertEqual(w.row(sid, "panels")["status"], "done")


class TraitsAndPieces(RootCase):
    """Issue #323: the character's traits step (renamed from looks) declares
    what the player can change and which subject supplies each category; the
    piece art itself is generated on the customization subject's piece step,
    authored once and offered to every character."""

    def setUp(self):
        self.root = fresh_game(REPO / "depthdriver" / "templates" / "project")
        cfg = self.root / "depthdriver.toml"
        cfg.write_text(cfg.read_text().replace("{name}", "Traits"))
        self.game = load_game(self.root)
        self.api = make_api(self.game, False)
        self.api.b.comfy_client = FakeComfy()
        self.w = Walk(self.api, "traits")

    def _job(self, sid, cmd, step, args):
        w = self.w
        code, job = w.call("POST", "/jobs", {"cmd": cmd, "subject": sid, "step": step,
                                             "args": args, "ack_soft": True})
        self.assertEqual(code, 200, job)
        end = time.time() + 30
        while time.time() < end:
            job = w.call("GET", f"/jobs/{job['id']}")[1]
            if job.get("status") not in ("queued", "running"):
                break
            time.sleep(0.02)
        return job

    def test_piece_art_is_made_on_the_customization_subject(self):
        w = self.w
        code, out = w.call("POST", "/subjects", {"type": "customization", "name": "Proof Nose",
                                                 "id": "proof-nose"})
        self.assertEqual(code, 200, out)
        w.finish("proof-nose", "start")
        code, out = w.call("POST", "/subjects/proof-nose/sections/details",
                           {"data": {"summary": "A straight nose, medium bridge.", "kind": "nose"}})
        self.assertEqual(code, 200, out)
        w.finish("proof-nose", "details")
        code, out = w.call("POST", "/subjects/proof-nose/sections/piece",
                           {"data": {"notes": "Drawn to sit on the face's front view."}})
        self.assertEqual(code, 200, out)
        job = self._job("proof-nose", "generate", "piece", {"count": 1})
        self.assertEqual(job.get("status"), "done", job)
        pics = [s for s in w.subject("proof-nose")["stills"] if s.get("step") == "piece"]
        self.assertTrue(pics, "the piece step made no pictures")
        for s in pics:
            if s["state"] == "pending":
                self.assertEqual(w.judge("proof-nose", s["path"], "approved"), 200)
        w.finish("proof-nose", "piece")
        self.assertEqual(w.row("proof-nose", "piece")["status"], "done")
        self.assertEqual(w.bad, [])

    def test_traits_declares_the_supplier_and_check_is_clean(self):
        from depthdriver.core.check import run_check
        from depthdriver.core.store import Layout, Store
        from depthdriver.data import write_data_export

        store = Store(self.game, Layout.real(self.game))
        nose = store.create("customization", "Proof Nose", "proof-nose")
        nose["sections"]["details"]["data"] = {"summary": "A straight nose, medium bridge.",
                                               "kind": "nose"}
        store.save(nose)
        hero = store.create("character", "Proof Hero", "proof-hero")
        hero["sections"]["traits"]["data"] = {
            "categories": [{"category": "nose", "control": "picker", "options": "Proof Nose",
                            "subject": "proof-nose", "on": True, "x": 0.5, "y": 0.4}],
            "palette": ["#c9a189"]}
        store.save(hero)
        saved = store.load("proof-hero")["sections"]["traits"]["data"]
        self.assertEqual(saved["categories"][0]["subject"], "proof-nose")
        write_data_export(store)
        result = run_check(self.game)
        self.assertEqual(result["problems"], [])
        self.assertTrue(result["ok"])


class Guards(LoadedGameCase):
    def test_protected_subject(self):
        api = make_api(self.game, True)
        api.b.store.save(api.b.store.blank("hero", "keeper", "Keeper"), propagate=False)
        code, out = api.handle("POST", "/api/studio/jobs", {"cmd": "body", "subject": "keeper", "step": "body", "args": {}})
        self.assertEqual(code, 403, out)

    def test_reserved_id(self):
        api = make_api(self.game, True)
        code, out = api.handle("POST", "/api/studio/subjects", {"type": "hero", "name": "Keeper"})
        self.assertEqual(code, 400)
        self.assertIn("reserved", out["error"])

    def test_lore_upload_show_and_typed_link(self):
        import base64
        api = make_api(self.game, True)
        text = "# The Fall\n\nAsh covered the city."
        code, out = api.handle("POST", "/api/studio/data/lore/upload",
                               {"filename": "fall.md", "data": base64.b64encode(text.encode()).decode()})
        self.assertEqual(code, 200, out)
        lid = out["subject"]["id"]
        self.assertEqual(lid, "the-fall")
        code, out = api.handle("GET", f"/api/studio/subjects/{lid}", {})
        self.assertEqual(code, 200, out)
        self.assertEqual([f["id"] for f in out["facets"]], ["lore", "tags"])
        self.assertEqual([r["id"] for r in out["relations"]], ["describes", "related"])
        self.assertEqual(out["source_file"], "depthdriver/wip/_sim/subjects/lore/the-fall.md")
        # The typed link form posts to the data layer, not the old mirrored links.
        api.handle("POST", "/api/studio/subjects", {"type": "hero", "name": "Hero"})
        code, out = api.handle("POST", f"/api/studio/data/lore/{lid}/links",
                               {"rel": "describes", "target": "hero/hero"})
        self.assertEqual(code, 200, out)
        self.assertEqual(out["subject"]["links"], [{"rel": "describes", "id": "hero"}])
        code, out = api.handle("GET", "/api/studio/data/hero/hero/graph", {})
        self.assertIn(("described_by", lid, "in"),
                      [(n["rel"], n["id"], n["direction"]) for n in out["neighbours"]])

    def test_subject_page_shows_links_in_under_the_inverse_name(self):
        # A link is stored once, on the record that made it; the subject page
        # shows both directions, links in under the inverse relation's name.
        api = make_api(self.game, True)
        api.handle("POST", "/api/studio/subjects", {"type": "slime", "name": "Green Slime"})
        api.handle("POST", "/api/studio/subjects", {"type": "coin", "name": "Gold"})
        code, out = api.handle("POST", "/api/studio/data/slime/green-slime/links",
                               {"rel": "drops", "target": "coin/gold", "props": {"chance": 0.25}})
        self.assertEqual(code, 200, out)
        code, out = api.handle("GET", "/api/studio/subjects/gold", {})
        self.assertEqual(code, 200, out)
        self.assertEqual([(l["rel"], l["id"], l["missing"]) for l in out["links"]],
                         [("dropped_by", "green-slime", False)])
        code, out = api.handle("GET", "/api/studio/subjects/green-slime", {})
        self.assertEqual(code, 200, out)
        self.assertEqual([(l["rel"], l["id"], l.get("chance")) for l in out["links"]],
                         [("drops", "gold", 0.25)])

    def test_steps_gate(self):
        api = make_api(self.game, True)
        api.handle("POST", "/api/studio/subjects", {"type": "hero", "name": "Hero"})
        code, out = api.handle("POST", "/api/studio/jobs", {"cmd": "generate", "subject": "hero", "step": "body", "args": {}})
        self.assertEqual((code, out.get("gate"), out.get("blocked_by")), (409, "steps", "start"))

    def test_real_mode_actions_wired_and_export_works(self):
        api = make_api(self.game, False)
        w = Walk(api, "real")
        w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
        # Reference is wired in real mode (M4): the job starts and refuses plainly
        # because this subject has no picture yet — no "Not set up yet".
        code, out = w.call("POST", "/jobs", {"cmd": "reference", "subject": "gold", "step": "start", "args": {}})
        self.assertEqual(code, 400)
        self.assertIn("needs a picture", out["error"])
        unwired = [k for k, a in w.info["registry"]["actions"].items() if not a["wired"]]
        self.assertNotIn("reference", unwired)
        self.assertNotIn("export", unwired)
        self.assertNotIn("tile", unwired)
        self.assertNotIn("wang", unwired)
        self.assertNotIn("guide-redraw", unwired)
        self.assertNotIn("sound", unwired)
        self.assertNotIn("preview", unwired)
        # Export is real in M1: with every step approved it writes the game contract.
        w.finish("gold", "start")
        w.fill("gold", w.row("gold", "art"))
        doc = api.b.store.load("gold")
        doc["sections"]["stats"]["data"] = {"value": 3}
        doc.setdefault("studio", {}).setdefault("steps", {})["art"] = {"done_at": "2026-01-01T00:00:00"}
        api.b.store.save(doc, propagate=False)
        # Sound is wired in real mode now (M8): a job for it passes the
        # "Not set up yet" gate and is refused plainly by the field check
        # instead — the cue is required and this call gives none.
        code, out = w.call("POST", "/jobs", {"cmd": "sound", "subject": "gold", "step": "stats", "args": {}})
        self.assertEqual(code, 400)
        self.assertIn("Cue is required", out["error"])
        # Preview was the last action ported (M8): the unwired list is
        # empty — no action answers "Not set up yet" any more — and its
        # dispatch answers with a job body like every other action's (the
        # WiredActions guard holds the dispatch and the catalog together).
        self.assertEqual(unwired, [])
        self.assertTrue(callable(api.b.body_for("preview", "gold", {})))
        doc = api.b.store.load("gold")
        doc.setdefault("studio", {}).setdefault("steps", {})["stats"] = {"done_at": "2026-01-01T00:00:00"}
        api.b.store.save(doc, propagate=False)
        job = w.run("gold", "export", "export", {})
        self.assertEqual(job["status"], "done", job)
        self.assertTrue((self.root / "export/coin/gold.json").is_file())

    def _pixel_picture(self, api, name, size):
        from PIL import Image

        gen = api.b.wip() / "gen"
        gen.mkdir(parents=True, exist_ok=True)
        path = gen / name
        im = Image.new("RGBA", (size, size), (200, 40, 30, 255))
        for x in range(size // 4, size // 2):
            for y in range(size // 4, size // 2):
                im.putpixel((x, y), (40, 160, 200, 255))
        im.save(path)
        return api.b.rel(path)

    def test_real_mode_actions_are_wired_and_finish(self):
        """Issue #1857: the nine real-mode actions share one wiring shape —
        the action stands listed as wired, its step's row does not hold it
        back, and a run finishes clean. That shape stands here once, as a
        table; each action's own output assertions stay in its own test."""

        def prep_pixel():
            api = make_api(self.game, False)
            w = Walk(api, "real")
            w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
            w.finish("gold", "start")
            rel = self._pixel_picture(api, "gold-128.png", 128)
            return w, "gold", {"image": rel}

        def prep_frame():
            api = make_api(self.game, False)
            w = Walk(api, "real")
            w.call("POST", "/subjects", {"type": "hero", "name": "Hero"})
            w.finish("hero", "start")
            w.fill("hero", w.row("hero", "details"))
            w.finish("hero", "details")
            rel = self._frame_picture(api, "hero-loose.png")
            return w, "hero", {"image": rel, "out": "depthdriver/wip/gen/hero-framed.png"}

        def prep_mesh():
            api = make_api(self.game, False)
            w = Walk(api, "real")
            self._hero_body_open(api, w)
            rel = self._strip_glb(api, "hero-mesh.glb")
            return w, "hero", {"glb": rel}

        def prep_keyframes():
            api = make_api(self.game, False)
            w = Walk(api, "real")
            self._hero_animation_open(api, w)
            self._clip_frames(api, "walk")
            return w, "hero", {"clip": "walk"}

        def prep_rig():
            api = make_api(self.game, False)
            api.b.host = {"rig": {"make_it_animatable": "", "skintokens": ""}}
            w = Walk(api, "real")
            self._hero_animation_open(api, w)
            return w, "hero", {}

        def prep_sheet():
            api = make_api(self.game, False)
            w = Walk(api, "real")
            self._hero_animation_open(api, w)
            self._clip_frames(api, "walk")
            self._approved_clip(api, w, "walk")
            return w, "hero", {}

        def prep_generate():
            api, _fake = self._fake_api()
            w = Walk(api, "real")
            w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
            w.finish("gold", "start")
            w.fill("gold", w.row("gold", "art"))
            return w, "gold", {"count": 2}

        def prep_variant():
            api, _fake = self._fake_api()
            w = Walk(api, "real")
            w.call("POST", "/subjects", {"type": "slime", "name": "Slime"})
            w.finish("slime", "start")
            w.fill("slime", w.row("slime", "details"))
            w.finish("slime", "details")
            rel = self._pixel_picture(api, "slime-start.png", 128)
            return w, "slime", {"image": rel, "text": "taller"}

        def prep_icon():
            api, _fake = self._fake_api()
            w = Walk(api, "real")
            w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
            w.finish("gold", "start")
            return w, "gold", {}

        cases = [
            ("pixel", "art", prep_pixel),
            ("frame", "body", prep_frame),
            ("mesh", "body", prep_mesh),
            ("keyframes", "animation", prep_keyframes),
            ("rig", "animation", prep_rig),
            ("sheet", "animation", prep_sheet),
            ("generate", "art", prep_generate),
            ("variant", "look", prep_variant),
            ("icon", "art", prep_icon),
        ]
        for action, step, prep in cases:
            with self.subTest(action=action):
                # Each action walks its own fresh game, the way its own
                # test's setUp stood one up: the subjects the walk creates
                # are that action's alone.
                root = fresh_game()
                self.addCleanup(cleanup, root)
                game, self.game = self.game, load_game(root)
                try:
                    w, subject, args = prep()
                    self.assertNotIn(action, [k for k, a in w.info["registry"]["actions"].items()
                                              if not a["wired"]])
                    self.assertNotIn(action, w.row(subject, step)["not_ready"])
                    job = w.run(subject, action, step, args)
                    self.assertEqual(job["status"], "done", job)
                    self.assertEqual(w.bad, [])
                finally:
                    self.game = game

    def test_pixel_runs_in_real_mode(self):
        api = make_api(self.game, False)
        w = Walk(api, "real")
        w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
        w.finish("gold", "start")
        rel = self._pixel_picture(api, "gold-128.png", 128)
        job = w.run("gold", "pixel", "art", {"image": rel})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(w.bad, [])
        out = self.root / job["result"]["out"]
        self.assertTrue(out.is_file(), job)
        from PIL import Image

        with Image.open(out) as im:
            self.assertEqual(im.size, (64, 64), "minigame canvas is 64")
        stills = [s for s in w.subject("gold")["stills"] if s.get("step") == "art"]
        self.assertEqual([s["path"] for s in stills], [job["result"]["out"]])

    def test_frame_runs_in_real_mode(self):
        api = make_api(self.game, False)
        w = Walk(api, "real")
        w.call("POST", "/subjects", {"type": "hero", "name": "Hero"})
        w.finish("hero", "start")
        w.fill("hero", w.row("hero", "details"))
        w.finish("hero", "details")
        rel = self._frame_picture(api, "hero-loose.png")
        job = w.run("hero", "frame", "body", {"image": rel, "out": "depthdriver/wip/gen/hero-framed.png"})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(w.bad, [])
        self.assertEqual(job["result"]["out"], "depthdriver/wip/gen/hero-framed.png")
        out = self.root / job["result"]["out"]
        self.assertTrue(out.is_file(), job)
        from PIL import Image

        with Image.open(out) as im:
            self.assertEqual(im.size, (64, 64), "minigame canvas is 64")
            px = im.load()
            # A wide subject is centred: its colour fills the middle rows, the top stays clear.
            self.assertEqual(px[32, 32][:3], (40, 160, 200))
            self.assertEqual(px[32, 2][3], 0)
            # The stray speck is gone: its colour appears nowhere in the framed picture.
            self.assertNotIn((255, 0, 255, 255), [px[x, y] for x in range(64) for y in range(64)])
        stills = [s for s in w.subject("hero")["stills"] if s.get("step") == "body"]
        self.assertEqual([s["path"] for s in stills], [job["result"]["out"]])

    def _frame_picture(self, api, name):
        from PIL import Image

        gen = api.b.wip() / "gen"
        gen.mkdir(parents=True, exist_ok=True)
        path = gen / name
        im = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
        # A wide subject, off-centre, with empty edges around it.
        for x in range(80, 112):
            for y in range(8, 24):
                im.putpixel((x, y), (40, 160, 200, 255))
        # A stray speck far from the subject.
        for x in range(4, 6):
            for y in range(120, 122):
                im.putpixel((x, y), (255, 0, 255, 255))
        im.save(path)
        return api.b.rel(path)

    def test_frame_rejects_a_file_that_is_not_a_picture(self):
        import time

        api = make_api(self.game, False)
        w = Walk(api, "real")
        w.call("POST", "/subjects", {"type": "hero", "name": "Hero"})
        w.finish("hero", "start")
        w.fill("hero", w.row("hero", "details"))
        w.finish("hero", "details")
        gen = api.b.wip() / "gen"
        gen.mkdir(parents=True, exist_ok=True)
        bad = gen / "not-a-picture.txt"
        bad.write_text("this is not a picture")
        code, job = w.call("POST", "/jobs", {"cmd": "frame", "subject": "hero", "step": "body",
                                             "args": {"image": api.b.rel(bad), "out": "depthdriver/wip/gen/hero-framed.png"}})
        self.assertEqual(code, 200, job)
        end = time.time() + 30
        while time.time() < end:
            job = w.call("GET", f"/jobs/{job['id']}")[1]
            if job.get("status") not in ("queued", "running"):
                break
            time.sleep(0.02)
        self.assertEqual(job["status"], "error", job)
        self.assertIn("not a picture", job["error"])

    def test_pixel_rejects_a_picture_that_is_not_a_multiple(self):
        import time

        api = make_api(self.game, False)
        w = Walk(api, "real")
        w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
        w.finish("gold", "start")
        rel = self._pixel_picture(api, "gold-100.png", 100)
        code, job = w.call("POST", "/jobs", {"cmd": "pixel", "subject": "gold", "step": "art", "args": {"image": rel}})
        self.assertEqual(code, 200, job)
        end = time.time() + 30
        while time.time() < end:
            job = w.call("GET", f"/jobs/{job['id']}")[1]
            if job.get("status") not in ("queued", "running"):
                break
            time.sleep(0.02)
        self.assertEqual(job["status"], "error", job)
        self.assertIn("not an integer multiple", job["error"])

    # ---- the five non-generative actions, wired in real mode -----------------------
    def _strip_glb(self, api, name):
        """A one-piece mesh whose vertices span every height band, so the mesh check passes.
        Heights sit mid-band: float32 rounding of exact tenths (0.7 lands in band 6) would
        leave a band empty."""
        import numpy as np

        from depthdriver.mesh import glb

        gen = api.b.wip() / "gen"
        gen.mkdir(parents=True, exist_ok=True)
        path = gen / name
        pts = []
        for i in range(10):
            pts.append((0.0, (i + 0.5) / 10, 0.0))
            pts.append((0.1, (i + 0.5) / 10, 0.0))
        faces = []
        for i in range(9):
            a, b, c, d = 2 * i, 2 * i + 1, 2 * i + 2, 2 * i + 3
            faces.append((a, b, c))
            faces.append((b, d, c))
        glb.write_glb(path, np.array(pts, dtype=np.float32), np.array(faces, dtype=np.uint64))
        return api.b.rel(path)

    def _silhouette_picture(self, api, name):
        """A front silhouette: a 12 px head, a 24 px torso, two legs — wide enough to measure."""
        from PIL import Image

        gen = api.b.wip() / "gen"
        gen.mkdir(parents=True, exist_ok=True)
        path = gen / name
        im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        for x in range(26, 38):
            for y in range(4, 15):
                im.putpixel((x, y), (40, 160, 200, 255))
        for x in range(20, 44):
            for y in range(14, 40):
                im.putpixel((x, y), (40, 160, 200, 255))
        for x in list(range(22, 30)) + list(range(34, 42)):
            for y in range(40, 61):
                im.putpixel((x, y), (40, 160, 200, 255))
        im.save(path)
        return api.b.rel(path)

    def _hero_body_open(self, api, w):
        w.call("POST", "/subjects", {"type": "hero", "name": "Hero"})
        w.finish("hero", "start")
        w.fill("hero", w.row("hero", "details"))
        w.finish("hero", "details")

    def _hero_animation_open(self, api, w):
        self._hero_body_open(api, w)
        doc = api.b.store.load("hero")
        doc.setdefault("studio", {}).setdefault("steps", {})["body"] = {"done_at": "2026-01-01T00:00:00"}
        api.b.store.save(doc, propagate=False)

    def _set_measures(self, api, measures):
        doc = api.b.store.load("hero")
        doc["sections"]["body"]["data"] = {"measures": measures}
        api.b.store.save(doc, propagate=False)

    def _job_status(self, w, cmd, sid, step, args, want):
        """Post a job, wait for it to leave queued/running, assert it ends with `want`."""
        import time

        code, job = w.call("POST", "/jobs", {"cmd": cmd, "subject": sid, "step": step, "args": args})
        self.assertEqual(code, 200, job)
        end = time.time() + 30
        while time.time() < end:
            job = w.call("GET", f"/jobs/{job['id']}")[1]
            if job.get("status") not in ("queued", "running"):
                break
            time.sleep(0.02)
        self.assertEqual(job["status"], want, job)
        return job

    def _job_error(self, w, cmd, sid, step, args):
        return self._job_status(w, cmd, sid, step, args, "error")

    def test_mesh_runs_in_real_mode(self):
        api = make_api(self.game, False)
        w = Walk(api, "real")
        self._hero_body_open(api, w)
        rel = self._strip_glb(api, "hero-mesh.glb")
        job = w.run("hero", "mesh", "body", {"glb": rel})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(w.bad, [])
        self.assertTrue(job["result"]["ok"], job)
        self.assertEqual((job["result"]["verts"], job["result"]["pieces"], job["result"]["share"]), (20, 1, 1.0))

    def test_mesh_refuses_a_file_that_is_not_a_mesh(self):
        api = make_api(self.game, False)
        w = Walk(api, "real")
        self._hero_body_open(api, w)
        gen = api.b.wip() / "gen"
        gen.mkdir(parents=True, exist_ok=True)
        bad = gen / "not-a-mesh.txt"
        bad.write_text("this is not a mesh")
        job = self._job_error(w, "mesh", "hero", "body", {"glb": api.b.rel(bad)})
        self.assertIn("glb", job["error"].lower())

    def test_proportion_measures_a_picture_in_real_mode(self):
        api = make_api(self.game, False)
        w = Walk(api, "real")
        self._hero_body_open(api, w)
        self._set_measures(api, [{"id": "head", "view": "front", "min": 0.1, "max": 5},
                                 {"id": "thigh", "view": "front", "min": 0.1, "max": 5},
                                 {"id": "calf", "view": "front", "max": 5},
                                 {"id": "aspect", "view": "front", "min": 0.1, "max": 5}])
        rel = self._silhouette_picture(api, "hero-figure.png")
        self.assertNotIn("proportion", [k for k, a in w.info["registry"]["actions"].items() if not a["wired"]])
        self.assertNotIn("proportion", w.row("hero", "body")["not_ready"])
        job = w.run("hero", "proportion", "body", {"image": rel, "role": "isolated"})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(w.bad, [])
        self.assertTrue(job["result"]["ok"], job)
        self.assertEqual(job["result"]["view"], "front")
        self.assertIn("head", job["result"]["reason"])

    def test_proportion_reads_measures_picked_in_the_form(self):
        # The form stores the picked names plus a bands group — never the
        # authored rows the recipe shape uses. The gates reader must read
        # that shape too: it is what every real subject carries, and the
        # smoke body case's scratch subject is filled the same way.
        api = make_api(self.game, False)
        w = Walk(api, "real")
        self._hero_body_open(api, w)
        doc = api.b.store.load("hero")
        doc["sections"]["body"]["data"] = {
            "measures": ["head", "thigh", "calf"],
            "bands": {"front_head_min": 0.1, "front_head_max": 5,
                      "front_thigh_min": 0.1, "front_thigh_max": 5,
                      "front_calf_max": 5}}
        api.b.store.save(doc, propagate=False)
        rel = self._silhouette_picture(api, "hero-figure.png")
        job = w.run("hero", "proportion", "body", {"image": rel, "role": "isolated"})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(w.bad, [])
        self.assertTrue(job["result"]["ok"], job)
        self.assertIn("head", job["result"]["reason"])

    def test_proportion_fails_a_measure_outside_its_range(self):
        api = make_api(self.game, False)
        w = Walk(api, "real")
        self._hero_body_open(api, w)
        self._set_measures(api, [{"id": "head", "view": "front", "min": 0.1, "max": 0.1}])
        rel = self._silhouette_picture(api, "hero-figure.png")
        # A check that fails ends the job as failed (with the "Did that work?" ask), not as an error.
        job = self._job_status(w, "proportion", "hero", "body", {"image": rel, "role": "isolated"}, "failed")
        self.assertFalse(job["result"]["ok"], job)
        self.assertIn("head_wide", job["result"]["failed"])

    def test_proportion_refuses_without_measures(self):
        api = make_api(self.game, False)
        w = Walk(api, "real")
        self._hero_body_open(api, w)
        rel = self._silhouette_picture(api, "hero-figure.png")
        job = self._job_error(w, "proportion", "hero", "body", {"image": rel})
        self.assertIn("no measures", job["error"])

    def test_proportion_measures_a_mesh_in_real_mode(self):
        api = make_api(self.game, False)
        w = Walk(api, "real")
        self._hero_body_open(api, w)
        self._set_measures(api, [{"id": "head", "view": "front", "min": 0.1, "max": 5},
                                 {"id": "aspect", "view": "front", "min": 0.1, "max": 5}])
        rel = self._strip_glb(api, "hero-mesh.glb")
        job = w.run("hero", "proportion", "body", {"glb": rel})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(w.bad, [])
        self.assertTrue(job["result"]["ok"], job)

    def _approved_picture(self, api, w, name):
        rel = self._silhouette_picture(api, name)
        self.assertEqual(w.judge("hero", rel, "approved"), 200)
        return rel

    def test_body_builds_a_mesh_from_the_approved_front_picture(self):
        api = make_api(self.game, False)
        api.b.comfy_client = MeshFakeComfy()
        w = Walk(api, "real")
        self._hero_body_open(api, w)
        self._approved_picture(api, w, "hero-front.png")
        self.assertNotIn("body", [k for k, a in w.info["registry"]["actions"].items() if not a["wired"]])
        self.assertNotIn("body", w.row("hero", "body")["not_ready"])
        job = w.run("hero", "body", "body", {"mesh": "hunyuan"})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(w.bad, [])
        self.assertTrue(job["result"]["ok"], job)
        self.assertTrue(job["result"]["glb"].endswith("hero-body.glb"), job)
        self.assertIn("mesh", {s["kind"] for s in w.pics("hero", "body")})

    def test_body_refuses_without_an_approved_front_picture(self):
        api = make_api(self.game, False)
        api.b.comfy_client = MeshFakeComfy()
        w = Walk(api, "real")
        self._hero_body_open(api, w)
        code, out = w.call("POST", "/jobs", {"cmd": "body", "subject": "hero", "step": "body",
                                             "args": {"mesh": "hunyuan"}})
        self.assertEqual(code, 409, out)
        self.assertIn("front picture", out["error"])

    def test_body_multi_view_uses_the_four_pictures_it_is_given(self):
        api = make_api(self.game, False)
        api.b.comfy_client = MeshFakeComfy()
        w = Walk(api, "real")
        self._hero_body_open(api, w)
        args = {"mesh": "hunyuan-mv"}
        for view in ("front", "left", "back", "right"):
            args[view] = self._silhouette_picture(api, f"hero-{view}.png")
        job = w.run("hero", "body", "body", args)
        self.assertEqual(job["status"], "done", job)
        self.assertTrue(job["result"]["ok"], job)
        self.assertTrue(job["result"]["glb"].endswith("hero-body.glb"), job)

    def test_edit_draws_the_change_and_refines_the_mesh(self):
        api = make_api(self.game, False)
        api.b.comfy_client = MeshFakeComfy()
        w = Walk(api, "real")
        self._hero_body_open(api, w)
        self._approved_picture(api, w, "hero-front.png")
        rel = self._strip_glb(api, "hero-body.glb")
        self.assertEqual(w.judge("hero", rel, "approved"), 200)
        self.assertNotIn("edit", [k for k, a in w.info["registry"]["actions"].items() if not a["wired"]])
        job = w.run("hero", "edit", "body", {"text": "A red hat."})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(w.bad, [])
        self.assertTrue(job["result"]["ok"], job)
        self.assertTrue(job["result"]["still"].endswith(".png"), job)
        self.assertTrue(job["result"]["glb"].endswith("hero-body-next.glb"), job)

    def test_edit_records_the_prompt_it_sent(self):
        """The edit result carries the drawn picture's used entry
        (issue #2050): the prompt the edit plan actually sent — whose
        final component is the requested change — so the smoke runner
        can record it as the run's request and the review can see the
        change it is judging. Before, the handler returned no used
        entries at all and the review's prompt slot fell to the
        no-prompt stand-in."""
        api = make_api(self.game, False)
        api.b.comfy_client = MeshFakeComfy()
        w = Walk(api, "real")
        self._hero_body_open(api, w)
        self._approved_picture(api, w, "hero-front.png")
        rel = self._strip_glb(api, "hero-body.glb")
        self.assertEqual(w.judge("hero", rel, "approved"), 200)
        job = w.run("hero", "edit", "body", {"text": "A red hat."})
        self.assertEqual(job["status"], "done", job)
        self.assertTrue(job["result"]["ok"], job)
        used = job["result"].get("used") or []
        self.assertEqual(len(used), 1, job["result"])
        self.assertEqual(used[0]["path"], job["result"]["still"])
        self.assertIn("A red hat.", used[0]["prompt"])

    def test_edit_can_refine_with_direct3d(self):
        api = make_api(self.game, False)
        api.b.comfy_client = MeshFakeComfy()
        w = Walk(api, "real")
        self._hero_body_open(api, w)
        self._approved_picture(api, w, "hero-front.png")
        rel = self._strip_glb(api, "hero-body.glb")
        self.assertEqual(w.judge("hero", rel, "approved"), 200)
        job = w.run("hero", "edit", "body", {"text": "A red hat.", "refiner": "direct3d"})
        self.assertEqual(job["status"], "done", job)
        self.assertTrue(job["result"]["ok"], job)
        self.assertTrue(job["result"]["glb"].endswith("hero-body-next.glb"), job)

    def test_smooth_makes_and_tunes_the_four_views_then_builds(self):
        recipe = self.root / "depthdriver" / "recipes" / "hero"
        recipe.mkdir(parents=True, exist_ok=True)
        (recipe / "body.yaml").write_text(
            "schema: dd.recipe/1\nrole: isolated\nprompt: A hero in a plain stance.\nnegative: extra people\n"
            "views:\n"
            "  front: {prompt: 'Facing the camera.', role: isolated}\n"
            "  left: {prompt: 'The left side.', role: isolated}\n"
            "  right: {prompt: 'The right side.', role: isolated}\n"
            "  back: {prompt: 'Back to the camera.', role: isolated}\n", encoding="utf-8")
        api = make_api(load_game(self.root), False)
        api.b.comfy_client = MeshFakeComfy()
        w = Walk(api, "real")
        self._hero_body_open(api, w)
        self.assertNotIn("smooth", [k for k, a in w.info["registry"]["actions"].items() if not a["wired"]])
        job = w.run("hero", "smooth", "body", {})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(w.bad, [])
        self.assertTrue(job["result"]["ok"], job)
        self.assertEqual(job["result"]["tuned"],
                         {"front": "pass", "left": "pass", "right": "pass", "back": "pass"}, job)
        self.assertTrue(job["result"]["glb"].endswith("hero-body.glb"), job)

    def _clip_frames(self, api, clip, count=4):
        from PIL import Image

        folder = api.b.wip() / "review" / f"hero-{clip}"
        folder.mkdir(parents=True, exist_ok=True)
        for i in range(count):
            im = Image.new("RGBA", (64, 64), ((i * 60) % 256, 40, 200, 255))
            for x in range(20, 44):
                for y in range(8, 56):
                    im.putpixel((x, y), (200 - i * 40, 40 + i * 40, 30, 255))
            im.save(folder / f"down-{i:02d}.png")
        return folder

    def test_keyframes_runs_in_real_mode(self):
        api = make_api(self.game, False)
        w = Walk(api, "real")
        self._hero_animation_open(api, w)
        self._clip_frames(api, "walk")
        job = w.run("hero", "keyframes", "animation", {"clip": "walk"})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(w.bad, [])
        self.assertEqual(len(job["result"]["added"]), 3)
        self.assertEqual(job["result"]["picked"][0], 0)
        for row in job["result"]["added"]:
            self.assertTrue((self.root / row["path"]).is_file(), job)
        stills = [s for s in w.subject("hero")["stills"] if s.get("step") == "animation"]
        self.assertEqual(len(stills), 3)

    def test_keyframes_never_picks_the_sheet(self):
        # Issue #465: render_clip leaves the packed down-sheet.png in the clip
        # folder beside the frames. The keyframes run must not read it as a
        # frame: no pick may be the sheet itself.
        from PIL import Image

        from depthdriver.drivers import finish

        api = make_api(self.game, False)
        w = Walk(api, "real")
        self._hero_animation_open(api, w)
        folder = self._clip_frames(api, "walk")
        frames = []
        for i in range(4):
            with Image.open(folder / f"down-{i:02d}.png") as im:
                frames.append(im.convert("RGBA"))
        sheet, _spec = finish.strip(frames)
        sheet.save(folder / "down-sheet.png")
        job = w.run("hero", "keyframes", "animation", {"clip": "walk"})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(w.bad, [])
        self.assertEqual(len(job["result"]["added"]), 3)
        self.assertTrue(all(0 <= i < 4 for i in job["result"]["picked"]), job)
        sheet_bytes = (folder / "down-sheet.png").read_bytes()
        for row in job["result"]["added"]:
            self.assertNotEqual((self.root / row["path"]).read_bytes(), sheet_bytes, job)
            with Image.open(self.root / row["path"]) as im:
                self.assertEqual(im.size, (64, 64), job)

    def test_keyframes_refuses_without_frames(self):
        api = make_api(self.game, False)
        w = Walk(api, "real")
        self._hero_animation_open(api, w)
        job = self._job_error(w, "keyframes", "hero", "animation", {"clip": "walk"})
        self.assertIn("no clip frames yet", job["error"])

    def test_rig_reports_in_real_mode(self):
        api = make_api(self.game, False)
        api.b.host = {"rig": {"make_it_animatable": "", "skintokens": ""}}
        w = Walk(api, "real")
        self._hero_animation_open(api, w)
        job = w.run("hero", "rig", "animation", {})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(w.bad, [])
        self.assertEqual(job["result"]["status"], "blocked")
        self.assertIn("is not set in the host file", job["result"]["reason"])
        # The build leg rides along: this hero has no kept body, so it reports
        # there is nothing to rig — in plain words, not as a failed run.
        self.assertEqual(job["result"]["build"]["status"], "no body")
        self.assertIn("Build the 3D body first", job["result"]["build"]["reason"])
        self.assertIsNone(job["result"]["blend"])
        self.assertEqual(job["result"]["added"], [])

    def test_rig_reports_ready_when_a_rigger_is_on_disk(self):
        api = make_api(self.game, False)
        mia = self.root / "fake-mia"
        (mia / "output").mkdir(parents=True, exist_ok=True)
        (mia / "data" / "Mixamo").mkdir(parents=True, exist_ok=True)
        (mia / "app_v2.py").write_text("x")
        (mia / "output" / "best.safetensors").write_bytes(b"weights")
        (mia / "data" / "Mixamo" / "bones.fbx").write_bytes(b"bones")
        api.b.host = {"rig": {"make_it_animatable": str(mia), "skintokens": ""}}
        w = Walk(api, "real")
        self._hero_animation_open(api, w)
        job = w.run("hero", "rig", "animation", {})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(job["result"]["status"], "ready")
        self.assertIn("can run", job["result"]["reason"])
        self.assertEqual(job["result"]["build"]["status"], "no body")

    def _rig_result(self, simulate):
        """The hero's rig run in one mode: the same walk either way, so
        the two results stand side by side."""
        api = make_api(self.game, simulate)
        if not simulate:
            api.b.comfy_client = FakeComfy()
            api.b.host = {"rig": {"make_it_animatable": "", "skintokens": ""}}
        w = Walk(api, "practice" if simulate else "real")
        self._hero_animation_open(api, w)
        job = w.run("hero", "rig", "animation", {})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(w.bad, [])
        return job["result"]

    def test_rig_practice_result_shape_matches_the_real_result(self):
        real = self._rig_result(False)
        sim = self._rig_result(True)
        self.assertEqual(set(sim), set(real) | {"simulated"})
        for key, value in real.items():
            self.assertIs(type(sim[key]), type(value), f"{key}: practice {type(sim[key])} != real {type(value)}")

    def test_rig_reports_in_practice_mode(self):
        """Issue #1642: the practice stub used to return the bare
        {"summary": "not-run"} shape, which the repaired report judge
        (#1073) fails for not answering. The practice report now
        answers the way a real one does — the probe blocked on no
        rigger facts (practice starts no riggers), the build leg
        naming the state it found — and the judge passes it."""
        from depthdriver.smoke import verdicts

        result = self._rig_result(True)
        self.assertTrue(result["simulated"], result)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual((result["mia"], result["skin"], result["bones"]), (False, False, False))
        self.assertEqual(result["build"]["status"], "no body")
        self.assertTrue(result["build"]["reason"])
        self.assertIsNone(result["blend"])
        self.assertEqual(result["added"], [])
        got = verdicts.judge_report(result)
        self.assertEqual(got["verdict"], "pass", got)
        self.assertEqual(got["measurements"]["status"], "blocked")
        self.assertEqual(got["measurements"]["build"], "no body")

    def test_rig_practice_report_without_a_subject_names_no_subject(self):
        # No subject picked: the build leg names that state instead,
        # the real handler's other honest answer, and the judge passes
        # it too. Driven through the job body directly, the way the
        # preview practice refusal test drives its own.
        from depthdriver.core.jobs import Job
        from depthdriver.smoke import verdicts

        api = make_api(self.game, True)
        body = api.b.body_for("rig", None, {})
        result = body(Job("rig", None, {}, gpu=False, simulated=True))
        self.assertEqual(result["build"]["status"], "no subject")
        self.assertEqual(verdicts.judge_report(result)["verdict"], "pass")

    def _approved_clip(self, api, w, clip):
        from PIL import Image

        from depthdriver.core.jobs import Job

        strip = api.b.wip() / "gen" / f"hero-anim-{clip}-strip.png"
        strip.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGBA", (64, 64), (40, 160, 200, 255)).save(strip)
        api.b.register("hero", [strip], Job("animate", "hero", {"clip": clip}, gpu=False, simulated=False),
                       {"clip": clip})
        code, out = w.call("POST", "/subjects/hero/stills",
                           {"path": api.b.rel(strip), "state": "approved", "view": "front"})
        self.assertEqual(code, 200, out)

    def test_sheet_runs_in_real_mode(self):
        api = make_api(self.game, False)
        w = Walk(api, "real")
        self._hero_animation_open(api, w)
        self._clip_frames(api, "walk")
        self._approved_clip(api, w, "walk")
        job = w.run("hero", "sheet", "animation", {})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(w.bad, [])
        self.assertEqual(job["result"]["sheets"], {"walk": "depthdriver/wip/gen/hero-sheet-walk.png"})
        self.assertEqual(job["result"]["frames"]["walk"]["count"], 4)
        self.assertTrue((self.root / job["result"]["sheets"]["walk"]).is_file(), job)
        self.assertEqual(len(job["result"]["added"]), 1)

    def test_sheet_packs_the_frames_not_the_facing_strip(self):
        # The clip folder render_clip and flatanim write holds the frames
        # AND the facing's packed strip (down-sheet.png) side by side. The
        # sheet action must pack the frames only: when the strip was taken
        # for a frame, its width set the packer's cell and the sheet came
        # out as one irregular strip — the real frames spread at the
        # strip's pitch, the strip itself embedded as the last cell (#468).
        from PIL import Image

        from depthdriver.imaging import stack

        api = make_api(self.game, False)
        w = Walk(api, "real")
        self._hero_animation_open(api, w)
        folder = self._clip_frames(api, "walk")
        strip = Image.new("RGBA", (256, 64), (0, 0, 0, 0))
        for i in range(4):
            with Image.open(folder / f"down-{i:02d}.png") as frame:
                strip.paste(frame.convert("RGBA"), (i * 64, 0))
        strip.save(folder / "down-sheet.png")
        self._approved_clip(api, w, "walk")
        self.assertEqual([p.name for p in api.b._clip_frames("hero", "walk")],
                         [f"down-{i:02d}.png" for i in range(4)])
        job = w.run("hero", "sheet", "animation", {})
        self.assertEqual(job["status"], "done", job)
        frames = job["result"]["frames"]["walk"]
        self.assertEqual(frames["count"], 4)
        self.assertEqual(frames["columns"], 4)
        self.assertEqual((frames["w"], frames["h"]), (64, 64))
        sheet_path = self.root / job["result"]["sheets"]["walk"]
        with Image.open(sheet_path) as sheet:
            self.assertEqual(sheet.size, (256, 64))
            back = stack.unpack_sheet(sheet.convert("RGBA"), 4, 1)
        for i, frame in enumerate(back):
            with Image.open(folder / f"down-{i:02d}.png") as src:
                self.assertEqual(frame.tobytes(), src.convert("RGBA").tobytes(),
                                 f"cell {i} is frame {i}, whole and unaltered")

    def test_sheet_refuses_without_approved_clips(self):
        # The cable check refuses it at job start now (S4), instead of starting
        # a job that finds no clips and fails.
        api = make_api(self.game, False)
        w = Walk(api, "real")
        self._hero_animation_open(api, w)
        code, out = w.call("POST", "/jobs", {"cmd": "sheet", "subject": "hero", "step": "animation", "args": {}})
        self.assertEqual(code, 400, out)
        self.assertIn("clip", out["error"])

    def _fake_api(self):
        api = make_api(self.game, False)
        fake = FakeComfy()
        api.b.comfy_client = fake
        return api, fake

    def test_generate_runs_in_real_mode(self):
        api, fake = self._fake_api()
        w = Walk(api, "real")
        w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
        w.finish("gold", "start")
        w.fill("gold", w.row("gold", "art"))
        job = w.run("gold", "generate", "art", {"count": 2})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(w.bad, [])
        self.assertEqual(len(job["result"]["outs"]), 2)
        for rel in job["result"]["outs"]:
            self.assertTrue((self.root / rel).is_file(), job)
        self.assertEqual(len(fake.queued), 2)
        prompt = _queued_prompt(fake.queued[0])
        self.assertIn("One coin, centered.", prompt)
        self.assertIn("One shiny coin.", prompt)
        stills = [s for s in w.subject("gold")["stills"] if s.get("step") == "art"]
        self.assertEqual(sorted(s["path"] for s in stills), sorted(job["result"]["outs"]))

    def test_cancel_interrupts_a_running_generate(self):
        api = make_api(self.game, False)
        fake = SlowComfy()
        api.b.comfy_client = fake
        w = Walk(api, "real")
        w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
        w.finish("gold", "start")
        w.fill("gold", w.row("gold", "art"))
        code, job = w.call("POST", "/jobs", {"cmd": "generate", "subject": "gold", "step": "art", "args": {"count": 1}})
        self.assertEqual(code, 200, job)
        self.assertTrue(fake.waiting.wait(10), "the run never reached the wait")
        code, out = w.call("POST", f"/jobs/{job['id']}/cancel", {})
        self.assertEqual(code, 200, out)
        end = time.time() + 30
        while time.time() < end:
            job = w.call("GET", f"/jobs/{job['id']}")[1]
            if job.get("status") not in ("queued", "running"):
                break
            time.sleep(0.02)
        self.assertEqual(job["status"], "cancelled", job)
        self.assertEqual(fake.interrupts, 1, "the cancel never reached the run's wait")
        self.assertEqual(fake.runs, 0, "a cancelled run saved a picture")
        self.assertEqual(w.pics("gold", "art"), [], "a cancelled run registered a picture")
        self.assertEqual(w.bad, [])

    def test_cancel_during_pixel_keeps_the_result_unregistered(self):
        """A local job (no ComfyUI wait to interrupt) still honours a cancel asked while it
        works: the body checks the flag before registering, so the job ends cancelled and
        the finished picture is never adopted."""
        from PIL import Image

        api = make_api(self.game, False)
        w = Walk(api, "real")
        w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
        w.finish("gold", "start")
        rel = self._pixel_picture(api, "gold-128.png", 128)
        started, release = threading.Event(), threading.Event()

        def slow_pixel(im, size, palette=None):
            started.set()
            release.wait(30)
            return Image.new("RGBA", (8, 8), (10, 20, 30, 255))

        with mock.patch("depthdriver.drivers.finish.pixel", side_effect=slow_pixel):
            code, job = w.call("POST", "/jobs", {"cmd": "pixel", "subject": "gold", "step": "art",
                                                 "args": {"image": rel}})
            self.assertEqual(code, 200, job)
            self.assertTrue(started.wait(10), "the pixel work never started")
            code, out = w.call("POST", f"/jobs/{job['id']}/cancel", {})
            self.assertEqual(code, 200, out)
            release.set()
            end = time.time() + 30
            while time.time() < end:
                job = w.call("GET", f"/jobs/{job['id']}")[1]
                if job.get("status") not in ("queued", "running"):
                    break
                time.sleep(0.02)
        self.assertEqual(job["status"], "cancelled", job)
        self.assertEqual(w.pics("gold", "art"), [], "a cancelled pixel job registered its picture")
        self.assertEqual(w.bad, [])

    def test_generate_uses_adjusted_settings(self):
        api, fake = self._fake_api()
        w = Walk(api, "real")
        w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
        w.finish("gold", "start")
        w.fill("gold", w.row("gold", "art"))
        code, out = w.call("POST", "/subjects/gold/overrides",
                           {"step": "art", "settings": {"seed": 42, "steps": 9}})
        self.assertEqual(code, 200, out)
        job = w.run("gold", "generate", "art", {"count": 1})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(job["result"]["adjusted"]["settings"], {"seed": 42, "steps": 9})
        self.assertEqual(len(fake.queued), 1)
        # Wherever the sampler family keeps them (KSampler seed/steps, or Flux's
        # RandomNoise noise_seed + scheduler steps), the adjusted values landed.
        inputs = [n["inputs"] for n in fake.queued[0].values() if isinstance(n, dict)]
        seed = next(i[k] for i in inputs for k in ("seed", "noise_seed") if k in i)
        steps = next(i["steps"] for i in inputs if "steps" in i)
        self.assertEqual((seed, steps), (42, 9))
        # The seed and the settings that reached the workflow are on the job and on the
        # result — and so is what was asked: the composed prompt and negative, verbatim,
        # with the workflow that ran (the smoke runner records exactly this). The
        # settings carry width/height too: no size was asked for, so the run went
        # at Klein's native pool (#616) and the record says so. They carry the
        # lock's LoRA as well: the Klein still takes it since issue #2745.
        self.assertEqual(job["result"]["used"],
                         [{"path": job["result"]["outs"][0], "seed": 42,
                           "settings": {"steps": 9, "width": 1024, "height": 1024,
                                        "lora": "tiny-test-style.safetensors",
                                        "lora_strength": 0.7},
                           "prompt": "One shiny coin. One coin, centered. Look sample",
                           "negative": "text, extra coins", "workflow": "klein-base-4b"}])
        stills = [s for s in w.subject("gold")["stills"] if s.get("step") == "art"]
        self.assertEqual([(s["seed"], s["settings"]) for s in stills],
                         [(42, {"steps": 9, "width": 1024, "height": 1024,
                                "lora": "tiny-test-style.safetensors",
                                "lora_strength": 0.7})])

    def test_generate_records_a_rolled_seed(self):
        api, fake = self._fake_api()
        w = Walk(api, "real")
        w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
        w.finish("gold", "start")
        w.fill("gold", w.row("gold", "art"))
        job = w.run("gold", "generate", "art", {"count": 2})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(w.bad, [])
        used = job["result"]["used"]
        self.assertEqual(len(used), 2)
        seeds = [u["seed"] for u in used]
        self.assertTrue(all(isinstance(s, int) for s in seeds))
        self.assertNotEqual(seeds[0], seeds[1])  # each picture in a run rolls its own seed
        self.assertEqual(sorted(u["path"] for u in used), sorted(job["result"]["outs"]))
        stills = [s for s in w.subject("gold")["stills"] if s.get("step") == "art"]
        self.assertEqual(sorted(s["seed"] for s in stills), sorted(seeds))

    def test_variant_runs_in_real_mode(self):
        api, fake = self._fake_api()
        w = Walk(api, "real")
        w.call("POST", "/subjects", {"type": "slime", "name": "Slime"})
        w.finish("slime", "start")
        w.fill("slime", w.row("slime", "details"))
        w.finish("slime", "details")
        rel = self._pixel_picture(api, "slime-start.png", 128)
        job = w.run("slime", "variant", "look", {"image": rel, "text": "taller"})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(w.bad, [])
        self.assertEqual(len(job["result"]["outs"]), 1)
        self.assertTrue((self.root / job["result"]["outs"][0]).is_file(), job)
        self.assertEqual(fake.uploaded, ["slime-start.png"])
        graph = fake.queued[0]
        self.assertIn("slime-start.png", [n["inputs"].get("image") for n in graph.values()
                                          if isinstance(n, dict) and "image" in (n.get("inputs") or {})])
        self.assertIn("taller", _queued_prompt(graph))
        stills = [s for s in w.subject("slime")["stills"] if s.get("step") == "look"]
        self.assertEqual([s["path"] for s in stills], job["result"]["outs"])

    def _card_start(self, api):
        from depthdriver.smoke import fixtures

        gen = api.b.wip() / "gen"
        gen.mkdir(parents=True, exist_ok=True)
        return api.b.rel(fixtures.card(gen / "card-start.png", 256))

    def test_variant_colour_change_is_made_exactly_on_an_sd_repaint(self):
        # The edit pick steered to an SD repaint workflow: a pure colour
        # change never reaches the model (the repaint cannot make it) —
        # the action makes it exactly and the used entry says so.
        from PIL import Image

        from depthdriver.smoke import verdicts

        api, fake = self._fake_api()
        self.game.config["models"] = {"edit": "sdxl-edit"}
        w = Walk(api, "real")
        w.call("POST", "/subjects", {"type": "slime", "name": "Slime"})
        w.finish("slime", "start")
        w.fill("slime", w.row("slime", "details"))
        w.finish("slime", "details")
        job = w.run("slime", "variant", "look",
                    {"image": self._card_start(api),
                     "text": "Change the blue circle to a yellow circle."})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(w.bad, [])
        self.assertEqual(fake.queued, [])
        used = job["result"]["used"]
        self.assertEqual(len(used), 1)
        self.assertEqual(used[0]["workflow"], "sdxl-edit")
        self.assertIsNone(used[0]["seed"])
        self.assertIn("without a model run", used[0]["note"])
        with Image.open(self.root / used[0]["path"]) as im:
            rgb = im.convert("RGB")
            at = lambda fx, fy: rgb.getpixel((int(fx * rgb.width), int(fy * rgb.height)))
            self.assertEqual(verdicts._colour_name(at(0.732, 0.303)), "yellow")
            self.assertEqual(verdicts._colour_name(at(0.246, 0.246)), "red")
            self.assertEqual(verdicts._colour_name(at(0.5, 0.5)), "green")

    def test_variant_that_comes_back_unchanged_says_so(self):
        # The detection floor: the ask names one colour only, so it keeps
        # the model path — and the echo fake hands the start picture
        # straight back, so the result must say the change does not show.
        api = make_api(self.game, False)
        api.b.comfy_client = EchoComfy()
        self.game.config["models"] = {"edit": "sdxl-edit"}
        w = Walk(api, "real")
        w.call("POST", "/subjects", {"type": "slime", "name": "Slime"})
        w.finish("slime", "start")
        w.fill("slime", w.row("slime", "details"))
        w.finish("slime", "details")
        job = w.run("slime", "variant", "look",
                    {"image": self._card_start(api), "text": "Make the circle yellow."})
        self.assertEqual(job["status"], "done", job)
        self.assertIn("does not show in its colours", job["result"]["used"][0]["note"])
        # And a variant whose words name no colour stays silent.
        job = w.run("slime", "variant", "look",
                    {"image": self._card_start(api), "text": "Make it taller."})
        self.assertEqual(job["status"], "done", job)
        self.assertNotIn("note", job["result"]["used"][0])

    def test_icon_runs_in_real_mode(self):
        api, fake = self._fake_api()
        w = Walk(api, "real")
        w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
        w.finish("gold", "start")
        job = w.run("gold", "icon", "art", {})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(w.bad, [])
        self.assertEqual(len(job["result"]["outs"]), 1)
        self.assertTrue((self.root / job["result"]["outs"][0]).is_file(), job)
        self.assertEqual(len(fake.queued), 1)
        stills = [s for s in w.subject("gold")["stills"] if s.get("step") == "art"]
        self.assertEqual([s["path"] for s in stills], job["result"]["outs"])

    def test_generate_missing_workflow_is_not_set_up_yet(self):
        import tempfile
        import time

        from depthdriver.drivers import run as runner

        api, fake = self._fake_api()
        self.game.recipes["coin/art"]["model"] = "frames-2d"
        w = Walk(api, "real")
        w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
        w.finish("gold", "start")
        # Every shipped workflow is saved now, so the not-saved refusal is exercised
        # with the shared workflows folder pointed at an empty one for the job's run.
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(runner, "shared", lambda name: Path(tmp)):
            code, job = w.call("POST", "/jobs", {"cmd": "generate", "subject": "gold", "step": "art", "args": {"count": 1}})
            self.assertEqual(code, 200, job)
            end = time.time() + 30
            while time.time() < end:
                job = w.call("GET", f"/jobs/{job['id']}")[1]
                if job.get("status") not in ("queued", "running"):
                    break
                time.sleep(0.02)
        self.assertEqual(job["status"], "error", job)
        self.assertIn("not set up yet", job["error"])
        self.assertEqual(fake.queued, [])

    def test_hidden_files_never_listed(self):
        api = make_api(self.game, True)
        api.handle("POST", "/api/studio/subjects", {"type": "coin", "name": "Gold"})
        gen = api.b.wip() / "gen"
        gen.mkdir(parents=True, exist_ok=True)
        from PIL import Image
        Image.new("RGB", (4, 4), (200, 160, 40)).save(gen / "gold-ok.png")
        shutil.copy(gen / "gold-ok.png", gen / "gold-deadbeef.png")
        stills = api.handle("GET", "/api/studio/subjects/gold", {})[1]["stills"]
        self.assertEqual([Path(s["path"]).name for s in stills], ["gold-ok.png"])

    def test_hidden_file_gate_judges_case_the_way_the_host_does(self):
        # Issue #1859: the gate tested the name as the client typed it,
        # case-sensitively, so on a case-insensitive host a differently
        # cased spelling of a hidden name opened the hidden file. The
        # gate now follows the host's case rules; both rules are judged
        # here by simulating each host in turn.
        from depthdriver.config import load as load_mod
        from depthdriver.studio.backend import ApiError, Backend

        backend = Backend(self.game)
        wip = backend.wip()
        wip.mkdir(parents=True, exist_ok=True)
        (wip / "secret.png").write_bytes(b"hidden")
        (wip / "Secret.png").write_bytes(b"visible twin")
        exact = backend.rel(wip / "secret.png")
        variant = backend.rel(wip / "Secret.png")

        with mock.patch.object(load_mod, "host_folds_name_case", lambda: False):
            # An exact host: the hidden name is refused, as it always
            # was, and the case-variant is the different, visible file
            # it is there — it is served.
            with self.assertRaises(ApiError) as caught:
                backend.resolve_file(exact)
            self.assertEqual(caught.exception.status, 404)
            self.assertEqual(backend.resolve_file(variant), (wip / "Secret.png").resolve())

        with mock.patch.object(load_mod, "host_folds_name_case", lambda: True):
            # A folding host: the variant spelling names the same file
            # as the hidden one, so it is refused too — and a spelling
            # that exists nowhere on disk is refused on the name alone,
            # the way the filesystem would have served the hidden file.
            with self.assertRaises(ApiError) as caught:
                backend.resolve_file(variant)
            self.assertEqual(caught.exception.status, 404)
            shouted = str(Path(exact).with_name("SECRET.PNG"))
            with self.assertRaises(ApiError) as caught:
                backend.resolve_file(shouted)
            self.assertEqual(caught.exception.status, 404)

    def test_simulate_env_alias(self):
        self.assertTrue(simulate_on({"DD_SIMULATE": "1"}))
        self.assertTrue(simulate_on({"WDB_PIPELINE_SIMULATE": "yes"}))  # release-check: allow
        self.assertFalse(simulate_on({}))


class WiredActions(LoadedGameCase):
    """The exhaustive wired guard (single-source audit, Finding 9).

    "Is this action wired?" is written three times: the catalog's `wired`
    flag (depthdriver/catalog/actions.yaml), the dispatch chain in
    Backend.body_for, and the pinned list in
    test_config.py::test_wired_actions_are_the_ported_ones. The pinned test
    holds the list against the catalog; this one holds the catalog against
    the real dispatch, for every action: body_for must hand back a handler
    exactly when the catalog says wired, and raise NotWired exactly when it
    does not. The handlers are only constructed here, never run — so the
    next action to land cannot flip one copy and forget the other.
    """

    def test_every_action_reaches_a_handler_iff_the_catalog_says_wired(self):
        from depthdriver.core import catalog
        from depthdriver.studio.backend import NotWired

        backend = Backend(self.game)
        actions = catalog.actions()
        self.assertTrue(actions)
        for action_id, spec in sorted(actions.items()):
            with self.subTest(action=action_id):
                try:
                    handler = backend.body_for(action_id, None, {})
                except NotWired:
                    handler = None
                if spec.get("wired"):
                    self.assertTrue(
                        callable(handler),
                        f"{action_id}: the catalog says wired but body_for has no handler for it")
                else:
                    self.assertIsNone(
                        handler,
                        f"{action_id}: body_for has a handler but the catalog does not say wired")


class Sound(LoadedGameCase):
    """M8 in real mode: the sound action runs the audio workflow for one cue and
    the file that comes back is registered on the subject as its sound."""

    def _stats_open(self, api, w):
        """A coin walked to its stats step (art made and approved), with the
        stats fields filled — the fill samples the sounds table, so the step
        holds one cue: 'Cue sample', described as 'What it sounds like sample'."""
        w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
        w.finish("gold", "start")
        w.fill("gold", w.row("gold", "art"))
        w.make("gold", w.row("gold", "art"), {})
        w.fill("gold", w.row("gold", "stats"))

    def test_sound_runs_the_audio_workflow_and_registers_the_sound(self):
        api = make_api(self.game, False)
        fake = AudioFakeComfy()
        api.b.comfy_client = fake
        w = Walk(api, "real")
        self._stats_open(api, w)
        self.assertNotIn("sound", [k for k, a in w.info["registry"]["actions"].items() if not a["wired"]])
        self.assertNotIn("sound", w.row("gold", "stats")["not_ready"])
        job = w.run("gold", "sound", "stats", {"cue": "pickup", "text": "A bright coin chime."})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(w.bad, [])
        result = job["result"]
        self.assertTrue(result["ok"], job)
        self.assertEqual(result["cue"], "pickup")
        self.assertTrue(result["outs"][0].endswith(".wav"), result)
        # The sheet's description reached the workflow, inside the graph itself.
        self.assertIn("A bright coin chime.", json.dumps(fake.queued))
        sounds = [s for s in w.pics("gold", "stats") if s["kind"] == "sound"]
        self.assertEqual(len(sounds), 1, w.pics("gold", "stats"))
        self.assertEqual(sounds[0]["path"], result["outs"][0])

    def test_a_sound_waits_for_an_ok_and_approving_it_keeps_the_file(self):
        api = make_api(self.game, False)
        api.b.comfy_client = AudioFakeComfy()
        w = Walk(api, "real")
        self._stats_open(api, w)
        job = w.run("gold", "sound", "stats", {"cue": "pickup", "text": "A bright coin chime."})
        self.assertEqual(job["status"], "done", job)
        sound = next(s for s in w.pics("gold", "stats") if s["kind"] == "sound")
        self.assertEqual(sound["state"], "pending")
        # The step cannot finish over an unreviewed sound, and the refusal
        # names the medium that is waiting.
        out = w.finish("gold", "stats", want=409)
        self.assertIn("Some sounds on", out["error"])
        # The review round trip: reject, undo, then approve — approving keeps
        # the file in the subject's own folder, like a picture.
        self.assertEqual(w.judge("gold", sound["path"], "rejected"), 200)
        self.assertEqual(w.judge("gold", sound["path"], "pending"), 200)
        self.assertEqual(w.judge("gold", sound["path"], "approved"), 200)
        kept = next(s for s in w.pics("gold", "stats") if s["kind"] == "sound")
        self.assertEqual(kept["state"], "approved")
        self.assertTrue(kept["kept"], kept)
        self.assertTrue((self.root / kept["kept"]).is_file())
        w.finish("gold", "stats")
        self.assertEqual(w.bad, [])

    def test_an_unsorted_sound_can_be_placed_on_its_sounds_step(self):
        api = make_api(self.game, False)
        api.b.comfy_client = AudioFakeComfy()
        w = Walk(api, "real")
        self._stats_open(api, w)
        gen = api.b.wip() / "gen"
        gen.mkdir(parents=True, exist_ok=True)
        (gen / "gold-loose.wav").write_bytes(b"RIFF")
        from PIL import Image
        Image.new("RGB", (8, 8)).save(gen / "gold-loose.png")
        loose = {s["path"].rsplit(".", 1)[-1]: s for s in w.subject("gold")["stills"] if "loose" in s["path"]}
        self.assertEqual(loose["wav"]["kind"], "sound")
        self.assertFalse(loose["wav"]["step"], loose)
        # The sounds step holds the sound; it still refuses a picture, and a
        # step that holds neither refuses the sound in its own words.
        code, out = w.call("POST", "/subjects/gold/stills", {"path": loose["wav"]["path"], "state": "pending", "step": "stats"})
        self.assertEqual(code, 200, out)
        placed = next(s for s in w.subject("gold")["stills"] if s["path"] == loose["wav"]["path"])
        self.assertEqual(placed["step"], "stats")
        code, out = w.call("POST", "/subjects/gold/stills", {"path": loose["png"]["path"], "state": "pending", "step": "stats"})
        self.assertEqual(code, 400, out)
        self.assertIn("does not hold pictures", out["error"])
        code, out = w.call("POST", "/subjects/gold/stills", {"path": loose["wav"]["path"], "state": "pending", "step": "export"})
        self.assertEqual(code, 400, out)
        self.assertIn("does not hold sounds", out["error"])

    def _queued_seconds(self, fake):
        """The lengths inside the graph the fake was actually queued."""
        return [n["inputs"].get("seconds") or n["inputs"].get("seconds_total")
                for graph in fake.queued for n in graph.values()
                if "seconds" in (n.get("inputs") or {}) or "seconds_total" in (n.get("inputs") or {})]

    def test_a_cue_sound_carries_the_declared_default_length(self):
        """#610: the handler set no length at all, so the workflow graph's
        saved default decided and a short cue came back as an ~8-second,
        mostly silent file. The run now carries the sound action's
        declared default (2 seconds, the workflow case's proved length)
        into the graph, and the job's record of what was used carries it
        too — that record is what a smoke request is built from."""
        api = make_api(self.game, False)
        fake = AudioFakeComfy()
        api.b.comfy_client = fake
        w = Walk(api, "real")
        self._stats_open(api, w)
        job = w.run("gold", "sound", "stats", {"cue": "pickup", "text": "A bright coin chime."})
        self.assertEqual(job["status"], "done", job)
        self.assertTrue(self._queued_seconds(fake))
        self.assertEqual(set(self._queued_seconds(fake)), {2.0})
        self.assertEqual(job["result"]["used"][0]["settings"].get("seconds"), 2.0)

    def test_a_cue_sound_honours_an_asked_for_length(self):
        api = make_api(self.game, False)
        fake = AudioFakeComfy()
        api.b.comfy_client = fake
        w = Walk(api, "real")
        self._stats_open(api, w)
        job = w.run("gold", "sound", "stats",
                    {"cue": "pickup", "text": "A bright coin chime.", "seconds": 3.5})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(set(self._queued_seconds(fake)), {3.5})
        self.assertEqual(job["result"]["used"][0]["settings"].get("seconds"), 3.5)

    def test_a_cue_sound_refuses_a_nonsense_length(self):
        api = make_api(self.game, False)
        api.b.comfy_client = AudioFakeComfy()
        w = Walk(api, "real")
        self._stats_open(api, w)
        job = w.run("gold", "sound", "stats",
                    {"cue": "pickup", "text": "A bright coin chime.", "seconds": 0})
        self.assertEqual(job["status"], "error", job)
        self.assertIn("more than zero seconds", job["error"])

    def _set_cue_class(self, api, class_key):
        """State a class on the stats step's sampled cue row, the way a
        person filling the sounds table would."""
        doc = api.b.store.load("gold")
        doc["sections"]["stats"]["data"]["sounds"][0]["class"] = class_key
        api.b.store.save(doc)

    def test_a_cues_class_rides_the_run_and_the_registered_sound(self):
        """#2702: the class the cue's row names is the class the run
        records — on the run's own record and on the registered sound's
        record — and a length inside the class's range names no defect."""
        api = make_api(self.game, False)
        api.b.comfy_client = AudioFakeComfy()
        w = Walk(api, "real")
        self._stats_open(api, w)
        self._set_cue_class(api, "mechanism")
        job = w.run("gold", "sound", "stats", {"cue": "Cue sample"})
        self.assertEqual(job["status"], "done", job)
        sound = job["result"]["used"][0]["sound"]
        self.assertEqual(sound["class"], "mechanism")
        self.assertEqual(sound["seconds"], 0.5)
        self.assertEqual(sound["defects"], [])
        registered = [s for s in w.pics("gold", "stats") if s["kind"] == "sound"]
        self.assertEqual(len(registered), 1, w.pics("gold", "stats"))
        self.assertEqual(registered[0]["sound"]["class"], "mechanism")

    def test_a_sound_outside_its_classs_length_range_names_the_defect(self):
        """#2702, #610's shape made checkable: the made file runs three
        seconds for a step cue, whose class states a one-second ceiling.
        The generation stands, and the defect stands named on its
        record — not a surprise, and not a silent pass."""
        api = make_api(self.game, False)
        api.b.comfy_client = LongAudioFakeComfy()
        w = Walk(api, "real")
        self._stats_open(api, w)
        self._set_cue_class(api, "step")
        job = w.run("gold", "sound", "stats", {"cue": "Cue sample"})
        self.assertEqual(job["status"], "done", job)
        sound = job["result"]["used"][0]["sound"]
        self.assertEqual(sound["class"], "step")
        self.assertEqual(sound["seconds"], 3.0)
        self.assertEqual(len(sound["defects"]), 1, sound)
        self.assertIn("outside the step class's length range", sound["defects"][0])
        registered = [s for s in w.pics("gold", "stats") if s["kind"] == "sound"]
        self.assertEqual(registered[0]["sound"]["defects"], sound["defects"])

    def test_a_generated_sound_is_finished_to_its_classs_target(self):
        """#2703: the made sound does not ship at the loudness the fake
        happened to give it (its tone measures about −12.6 LUFS). The
        finishing pass levels it to the mechanism class's target with
        the ingest side's own instruments, and the delivered loudness
        and true peak stand on the sound's record — the run's and the
        registered sound's alike."""
        from depthdriver import clip
        if not clip.have_ffmpeg():
            self.skipTest("ffmpeg not installed")
        api = make_api(self.game, False)
        api.b.comfy_client = AudioFakeComfy()
        w = Walk(api, "real")
        self._stats_open(api, w)
        self._set_cue_class(api, "mechanism")
        job = w.run("gold", "sound", "stats", {"cue": "Cue sample"})
        self.assertEqual(job["status"], "done", job)
        sound = job["result"]["used"][0]["sound"]
        self.assertEqual(sound["target_lufs"], -18.0)
        self.assertAlmostEqual(sound["loudness_lufs"], -18.0, delta=0.75)
        self.assertLessEqual(sound["true_peak_dbtp"], -1.0 + 0.15)
        self.assertLess(sound["gain_db"], 0)  # the tone stood louder than the target
        self.assertEqual(sound["defects"], [])
        registered = [s for s in w.pics("gold", "stats") if s["kind"] == "sound"]
        self.assertEqual(registered[0]["sound"]["loudness_lufs"], sound["loudness_lufs"])
        self.assertEqual(registered[0]["sound"]["true_peak_dbtp"], sound["true_peak_dbtp"])

    def test_an_unknown_sound_class_is_refused_in_plain_words(self):
        api = make_api(self.game, False)
        api.b.comfy_client = AudioFakeComfy()
        w = Walk(api, "real")
        self._stats_open(api, w)
        job = w.run("gold", "sound", "stats",
                    {"cue": "pickup", "text": "A bright coin chime.", "class": "arcane"})
        self.assertEqual(job["status"], "error", job)
        self.assertIn("not a class DepthDriver ships", job["error"])

    def test_sound_without_sheet_words_uses_the_cues_table_description(self):
        api = make_api(self.game, False)
        fake = AudioFakeComfy()
        api.b.comfy_client = fake
        w = Walk(api, "real")
        self._stats_open(api, w)
        job = w.run("gold", "sound", "stats", {"cue": "Cue sample"})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(w.bad, [])
        self.assertIn("What it sounds like sample", json.dumps(fake.queued))

    def test_sound_with_no_description_anywhere_refuses_in_plain_words(self):
        api = make_api(self.game, False)
        api.b.comfy_client = AudioFakeComfy()
        w = Walk(api, "real")
        self._stats_open(api, w)
        job = w.run("gold", "sound", "stats", {"cue": "mystery"})
        self.assertEqual(job["status"], "error", job)
        self.assertIn("description", job["error"])


class Preview(LoadedGameCase):
    """M8 in real mode: the preview action pairs the picture waiting for an
    OK with the one approved for its slot before it, composes the pair into
    a before/after sheet and registers the sheet on the subject."""

    def _coin_with_pair(self, api, w):
        """A coin walked to its export step holding two approved art
        pictures, made by one generate run: the older and the newer."""
        w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
        w.finish("gold", "start")
        w.fill("gold", w.row("gold", "art"))
        job = w.run("gold", "generate", "art", {"count": 2})
        self.assertEqual(job["status"], "done", job)
        made = [a["path"] for a in job["result"]["added"]]
        self.assertEqual(len(made), 2, job)
        for path in made:
            self.assertEqual(w.judge("gold", path, "approved"), 200)
        w.finish("gold", "art")
        w.fill("gold", w.row("gold", "stats"))
        w.finish("gold", "stats")
        return made

    def test_preview_pairs_the_newest_picture_with_the_one_before_it(self):
        api = make_api(self.game, False)
        api.b.comfy_client = FakeComfy()
        w = Walk(api, "real")
        made = self._coin_with_pair(api, w)
        self.assertNotIn("preview", [k for k, a in w.info["registry"]["actions"].items() if not a["wired"]])
        self.assertNotIn("preview", w.row("gold", "export")["not_ready"])
        job = w.run("gold", "preview", "export", {})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(w.bad, [])
        result = job["result"]
        self.assertTrue(result["ok"], job)
        self.assertEqual(result["after"], made[1])
        self.assertEqual(result["before"], made[0])
        # The sheet is the montage of the pair: two 64px cells in one row,
        # a caption band over them, the montage's own gaps around and between.
        from PIL import Image

        with Image.open(self.root / result["out"]) as im:
            self.assertEqual(im.size, (2 * 64 + 3 * 8, 64 + 14 + 2 * 8))
        sheets = [s for s in w.subject("gold")["stills"] if s.get("cmd") == "preview"]
        self.assertEqual([s["path"] for s in sheets], [result["out"]])

    def test_preview_prefers_a_picture_still_waiting_for_an_ok(self):
        api = make_api(self.game, False)
        api.b.comfy_client = FakeComfy()
        w = Walk(api, "real")
        made = self._coin_with_pair(api, w)
        # A picture a run left behind in the scratch folder without
        # registering — still waiting for an OK, belonging to no step.
        # It is the changed picture.
        from PIL import Image

        leftover = self.root / "depthdriver" / "wip" / "gen" / "gold-leftover.png"
        Image.new("RGBA", (32, 32), (200, 40, 40, 255)).save(leftover)
        job = w.run("gold", "preview", "export", {})
        self.assertEqual(job["status"], "done", job)
        result = job["result"]
        self.assertTrue(result["ok"], job)
        self.assertEqual(result["after"], "depthdriver/wip/gen/gold-leftover.png")
        # Nothing approved shares its (no) step and view: no before side.
        self.assertIsNone(result["before"])

    def test_preview_with_a_picked_picture_pairs_it_with_the_other_approved_one(self):
        api = make_api(self.game, False)
        api.b.comfy_client = FakeComfy()
        w = Walk(api, "real")
        made = self._coin_with_pair(api, w)
        job = w.run("gold", "preview", "export", {"image": made[0]})
        self.assertEqual(job["status"], "done", job)
        result = job["result"]
        self.assertTrue(result["ok"], job)
        self.assertEqual(result["after"], made[0])
        self.assertEqual(result["before"], made[1])
        self.assertTrue((self.root / result["out"]).is_file())

    def test_preview_refuses_a_picture_that_is_not_the_subjects(self):
        api = make_api(self.game, False)
        api.b.comfy_client = FakeComfy()
        w = Walk(api, "real")
        self._coin_with_pair(api, w)
        w.call("POST", "/subjects", {"type": "coin", "name": "Silver"})
        w.finish("silver", "start")
        w.fill("silver", w.row("silver", "art"))
        job = w.run("silver", "generate", "art", {"count": 1})
        self.assertEqual(job["status"], "done", job)
        foreign = job["result"]["added"][0]["path"]
        job = w.run("gold", "preview", "export", {"image": foreign})
        self.assertEqual(job["status"], "error", job)
        self.assertIn("not one of this subject's pictures", job["error"])


class PreviewPractice(LoadedGameCase):
    """M8 in practice mode: the preview action's simulator returns the
    real result's shape — the same keys, the same value kinds, plus
    `simulated` — and pairs pictures the shared way, so a practice run
    reads to every consumer (the smoke preview judge among them) exactly
    as a real one does. Issue #407: the simulator used to return only
    {ok, added, simulated} over a fabricated still."""

    def _coin_with_pair(self, api, w):
        """The Preview class's walk, in whichever mode `api` runs: a coin
        at its export step holding two approved art pictures."""
        w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
        w.finish("gold", "start")
        w.fill("gold", w.row("gold", "art"))
        job = w.run("gold", "generate", "art", {"count": 2})
        self.assertEqual(job["status"], "done", job)
        made = [a["path"] for a in job["result"]["added"]]
        self.assertEqual(len(made), 2, job)
        for path in made:
            self.assertEqual(w.judge("gold", path, "approved"), 200)
        w.finish("gold", "art")
        w.fill("gold", w.row("gold", "stats"))
        w.finish("gold", "stats")
        return made

    def _pair_result(self, simulate):
        api = make_api(self.game, simulate)
        if not simulate:
            api.b.comfy_client = FakeComfy()
        w = Walk(api, "practice" if simulate else "real")
        made = self._coin_with_pair(api, w)
        job = w.run("gold", "preview", "export", {})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(w.bad, [])
        return made, job["result"], w

    def test_practice_preview_pairs_the_newest_picture_with_the_one_before_it(self):
        made, result, w = self._pair_result(True)
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["simulated"], result)
        self.assertEqual(result["after"], made[1])
        self.assertEqual(result["before"], made[0])
        # The sheet is the montage of the pair: two cells of the after
        # picture's size in one row, the caption band over them, the
        # montage's own gaps around and between.
        from PIL import Image

        with Image.open(self.root / made[1]) as im:
            w_px, h_px = im.size
        with Image.open(self.root / result["out"]) as im:
            self.assertEqual(im.size, (2 * w_px + 3 * 8, h_px + 14 + 2 * 8))
        sheets = [s for s in w.subject("gold")["stills"] if s.get("cmd") == "preview"]
        self.assertEqual([s["path"] for s in sheets], [result["out"]])

    def test_practice_preview_result_shape_matches_the_real_result(self):
        _, real, _ = self._pair_result(False)
        _, sim, _ = self._pair_result(True)
        self.assertEqual(set(sim), set(real) | {"simulated"})
        for key, value in real.items():
            self.assertIs(type(sim[key]), type(value), f"{key}: practice {type(sim[key])} != real {type(value)}")

    def test_practice_preview_with_nothing_else_approved_has_an_empty_before(self):
        api = make_api(self.game, True)
        w = Walk(api, "practice")
        w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
        w.finish("gold", "start")
        w.fill("gold", w.row("gold", "art"))
        job = w.run("gold", "generate", "art", {"count": 1})
        self.assertEqual(job["status"], "done", job)
        only = job["result"]["added"][0]["path"]
        self.assertEqual(w.judge("gold", only, "approved"), 200)
        w.finish("gold", "art")
        w.fill("gold", w.row("gold", "stats"))
        w.finish("gold", "stats")
        job = w.run("gold", "preview", "export", {})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(job["result"]["after"], only)
        self.assertIsNone(job["result"]["before"])

    def test_practice_preview_refuses_a_subject_with_no_pictures(self):
        # Through the API the step gates keep a picture-less subject from
        # ever reaching the export step, so drive the job body directly:
        # the shared pick refuses in the same plain words as a real run
        # (the old simulator fabricated a still and answered ok instead).
        from depthdriver.core.jobs import Job
        from depthdriver.studio.backend import ApiError

        api = make_api(self.game, True)
        w = Walk(api, "practice")
        w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
        body = api.b.body_for("preview", "gold", {})
        job = Job("preview", "gold", {}, gpu=False, simulated=True)
        with self.assertRaises(ApiError) as caught:
            body(job)
        self.assertIn("no pictures yet", caught.exception.message)


class PreviewRun(LoadedGameCase):
    """M8 in real mode: the preview run packs the changed picture — picked
    the same way the Preview sheet picks it — into a copy of the game,
    films it there, and registers the film on the subject. The driver is
    stubbed here (its own tests drive it against a stand-in Godot); what
    is pinned is the studio half: the pick, the registration as a video,
    and the plain-words refusals."""

    def _coin_with_pair(self, api, w):
        w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
        w.finish("gold", "start")
        w.fill("gold", w.row("gold", "art"))
        job = w.run("gold", "generate", "art", {"count": 2})
        self.assertEqual(job["status"], "done", job)
        made = [a["path"] for a in job["result"]["added"]]
        for path in made:
            self.assertEqual(w.judge("gold", path, "approved"), 200)
        w.finish("gold", "art")
        w.fill("gold", w.row("gold", "stats"))
        w.finish("gold", "stats")
        return made

    def _fake_driver(self, calls):
        def fake(game_root, subject_id, picture, view, dest, *, host=None, note=lambda msg: None):
            calls.append({"game_root": game_root, "subject": subject_id, "picture": picture,
                          "view": view, "dest": dest})
            Path(dest).parent.mkdir(parents=True, exist_ok=True)
            Path(dest).write_bytes(b"\x00" * 2048)
            return {"video": Path(dest), "seconds": 5.0, "width": 1152, "height": 648}
        return fake

    def test_preview_run_films_the_newest_picture_and_registers_a_video(self):
        from depthdriver.drivers import preview_run as driver

        api = make_api(self.game, False)
        api.b.comfy_client = FakeComfy()
        w = Walk(api, "real")
        made = self._coin_with_pair(api, w)
        self.assertNotIn("preview-run", [k for k, a in w.info["registry"]["actions"].items() if not a["wired"]])
        self.assertNotIn("preview-run", w.row("gold", "export")["not_ready"])
        calls = []
        with mock.patch.object(driver, "run_preview", self._fake_driver(calls)):
            job = w.run("gold", "preview-run", "export", {})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(w.bad, [])
        result = job["result"]
        self.assertTrue(result["ok"], job)
        self.assertEqual(result["after"], made[1])
        self.assertEqual(result["view"], "front")
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["picture"], self.root / made[1])
        self.assertEqual(calls[0]["game_root"], self.root)
        films = [s for s in w.subject("gold")["stills"] if s.get("cmd") == "preview-run"]
        self.assertEqual([s["path"] for s in films], [result["video"]])
        self.assertEqual(films[0]["kind"], "video")
        self.assertTrue((self.root / result["video"]).is_file())

    def test_preview_run_with_a_picked_picture_films_that_one(self):
        from depthdriver.drivers import preview_run as driver

        api = make_api(self.game, False)
        api.b.comfy_client = FakeComfy()
        w = Walk(api, "real")
        made = self._coin_with_pair(api, w)
        calls = []
        with mock.patch.object(driver, "run_preview", self._fake_driver(calls)):
            job = w.run("gold", "preview-run", "export", {"image": made[0]})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(job["result"]["after"], made[0])
        self.assertEqual(calls[0]["picture"], self.root / made[0])

    def test_preview_run_refuses_a_picture_that_is_not_the_subjects(self):
        api = make_api(self.game, False)
        api.b.comfy_client = FakeComfy()
        w = Walk(api, "real")
        self._coin_with_pair(api, w)
        w.call("POST", "/subjects", {"type": "coin", "name": "Silver"})
        w.finish("silver", "start")
        w.fill("silver", w.row("silver", "art"))
        job = w.run("silver", "generate", "art", {"count": 1})
        foreign = job["result"]["added"][0]["path"]
        job = w.run("gold", "preview-run", "export", {"image": foreign})
        self.assertEqual(job["status"], "error", job)
        self.assertIn("not one of this subject's pictures", job["error"])

    def test_preview_run_driver_refusal_surfaces_and_registers_nothing(self):
        from depthdriver.drivers import preview_run as driver

        api = make_api(self.game, False)
        api.b.comfy_client = FakeComfy()
        w = Walk(api, "real")
        self._coin_with_pair(api, w)

        def refusing(*a, **kw):
            raise driver.PreviewRunError("Godot is not set up: set [godot] path in the host file")

        with mock.patch.object(driver, "run_preview", refusing):
            job = w.run("gold", "preview-run", "export", {})
        self.assertEqual(job["status"], "error", job)
        self.assertIn("Godot is not set up", job["error"])
        self.assertEqual([s for s in w.subject("gold")["stills"] if s.get("cmd") == "preview-run"], [])


class Tiles(LoadedGameCase):
    """M6 in real mode: the tile action runs the tile workflow and measures the seam; the
    wang action paints one masked-edit tile per mask from two approved materials and packs
    the sheet (plus the Godot TileSet for the terrain layouts)."""

    def _coin_art_open(self, api, w):
        w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
        w.finish("gold", "start")
        w.fill("gold", w.row("gold", "art"))

    def _set_tiles_table(self, api, rows):
        doc = api.b.store.load("gold")
        doc["sections"]["art"]["data"]["tiles"] = rows
        api.b.store.save(doc, propagate=False)

    def _approved_material(self, api, w, piece):
        job = w.run("gold", "tile", "art", {"kind": piece})
        self.assertEqual(job["status"], "done", job)
        rel = job["result"]["added"][0]["path"]
        self.assertEqual(w.judge("gold", rel, "approved"), 200)
        return rel

    def test_tile_runs_in_real_mode_and_reports_its_seam(self):
        api = make_api(self.game, False)
        api.b.comfy_client = FakeComfy()
        w = Walk(api, "real")
        self._coin_art_open(api, w)
        self.assertNotIn("tile", [k for k, a in w.info["registry"]["actions"].items() if not a["wired"]])
        self.assertNotIn("tile", w.row("gold", "art")["not_ready"])
        job = w.run("gold", "tile", "art", {"kind": "floor"})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(w.bad, [])
        self.assertTrue(job["result"]["ok"], job)
        # The fake's flat picture wraps perfectly, and the verdict rides in the result.
        self.assertEqual(job["result"]["seam"]["verdict"], "ok", job)
        classes = {n.get("class_type") for n in api.b.comfy_client.queued[0].values()}
        self.assertIn("DDSeamlessTileModel", classes)
        stills = [s for s in w.subject("gold")["stills"] if s.get("step") == "art"]
        self.assertEqual([s["path"] for s in stills], [job["result"]["added"][0]["path"]])

    def test_tile_records_the_material_name_the_table_gives_its_piece(self):
        api = make_api(self.game, False)
        api.b.comfy_client = FakeComfy()
        w = Walk(api, "real")
        self._coin_art_open(api, w)
        self._set_tiles_table(api, [{"piece": "floor", "name": "grass", "seamless": True}])
        job = w.run("gold", "tile", "art", {"kind": "floor"})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(job["result"]["added"][0]["material"], "grass", job)

    def test_wang_paints_every_tile_and_packs_the_sheet_and_tileset(self):
        api = make_api(self.game, False)
        fake = FakeComfy()
        api.b.comfy_client = fake
        w = Walk(api, "real")
        self._coin_art_open(api, w)
        self._set_tiles_table(api, [{"piece": "floor", "name": "grass", "seamless": True},
                                    {"piece": "path", "name": "stone", "seamless": True}])
        self._approved_material(api, w, "floor")
        self._approved_material(api, w, "path")
        self.assertNotIn("wang", [k for k, a in w.info["registry"]["actions"].items() if not a["wired"]])
        runs_before = len(fake.queued)
        job = w.run("gold", "wang", "art", {"kind": "wang-corner-16", "from": "grass", "to": "stone",
                                            "size": "64", "layout": "both"})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(w.bad, [])
        self.assertEqual((job["result"]["tiles"], job["result"]["columns"]), (16, 4), job)
        # One masked-edit run per tile of the set, each carrying its mask and both materials.
        wang_graphs = fake.queued[runs_before:]
        self.assertEqual(len(wang_graphs), 16)
        for graph in wang_graphs:
            classes = {n.get("class_type") for n in graph.values()}
            self.assertIn("SetLatentNoiseMask", classes)
        self.assertEqual(sum(1 for name in fake.uploaded if name.startswith("mask-")), 16)
        sheet = self.root / job["result"]["added"][0]["path"]
        self.assertTrue(sheet.is_file(), job)
        from PIL import Image

        with Image.open(sheet) as im:
            self.assertEqual(im.size, (4 * 64, 4 * 64))
        tres = self.root / job["result"]["tileset"]
        self.assertTrue(tres.is_file(), job)
        self.assertIn("terrain_set_0/mode = 1", tres.read_text(encoding="utf-8"))

    def test_wang_writes_through_the_export_modules_packaged_path(self):
        # Issue #1394: the studio hand-rolled tileset.write()'s steps inline,
        # so the export module's packaged path had no production caller.
        from depthdriver.export.godot import tileset as export_tileset

        api = make_api(self.game, False)
        api.b.comfy_client = FakeComfy()
        w = Walk(api, "real")
        self._coin_art_open(api, w)
        self._set_tiles_table(api, [{"piece": "floor", "name": "grass", "seamless": True},
                                    {"piece": "path", "name": "stone", "seamless": True}])
        self._approved_material(api, w, "floor")
        self._approved_material(api, w, "path")
        with mock.patch.object(export_tileset, "write", wraps=export_tileset.write) as spy:
            job = w.run("gold", "wang", "art", {"kind": "wang-corner-16", "from": "grass", "to": "stone",
                                                "size": "64", "layout": "both"})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(spy.call_count, 1, job)
        # The tres carries the packaged path's own texture composition:
        # the sheet's res:// path, composed by write() from the folder's.
        sheet_rel = job["result"]["added"][0]["path"]
        tres = self.root / job["result"]["tileset"]
        self.assertIn(f'path="res://{sheet_rel}"', tres.read_text(encoding="utf-8"))

    def test_wang_sheet_layout_writes_no_tileset(self):
        api = make_api(self.game, False)
        api.b.comfy_client = FakeComfy()
        w = Walk(api, "real")
        self._coin_art_open(api, w)
        self._set_tiles_table(api, [{"piece": "floor", "name": "grass", "seamless": True},
                                    {"piece": "path", "name": "stone", "seamless": True}])
        self._approved_material(api, w, "floor")
        self._approved_material(api, w, "path")
        job = w.run("gold", "wang", "art", {"kind": "seamless", "from": "grass", "to": "stone",
                                            "size": "64", "layout": "sheet"})
        self.assertEqual(job["status"], "done", job)
        self.assertNotIn("tileset", job["result"], job)
        sheet = self.root / job["result"]["added"][0]["path"]
        self.assertEqual(list(sheet.parent.glob("*.tres")), [])

    def test_wang_refuses_until_both_materials_are_approved(self):
        api = make_api(self.game, False)
        api.b.comfy_client = FakeComfy()
        w = Walk(api, "real")
        self._coin_art_open(api, w)
        job = self._job_error(w, "wang", "gold", "art", {"kind": "wang-corner-16", "from": "grass",
                                                         "to": "stone", "size": "64", "layout": "sheet"})
        self.assertIn("No approved seamless tile", job["error"])

    def _job_error(self, w, cmd, sid, step, args):
        import time

        code, job = w.call("POST", "/jobs", {"cmd": cmd, "subject": sid, "step": step, "args": args})
        self.assertEqual(code, 200, job)
        end = time.time() + 30
        while time.time() < end:
            job = w.call("GET", f"/jobs/{job['id']}")[1]
            if job.get("status") not in ("queued", "running"):
                break
            time.sleep(0.02)
        self.assertEqual(job["status"], "error", job)
        return job

    def test_wang_seamless_kind_is_the_first_material_alone(self):
        api = make_api(self.game, False)
        fake = FakeComfy()
        api.b.comfy_client = fake
        w = Walk(api, "real")
        self._coin_art_open(api, w)
        self._set_tiles_table(api, [{"piece": "floor", "name": "grass", "seamless": True},
                                    {"piece": "path", "name": "stone", "seamless": True}])
        self._approved_material(api, w, "floor")
        self._approved_material(api, w, "path")
        runs_before = len(fake.queued)
        job = w.run("gold", "wang", "art", {"kind": "seamless", "from": "grass", "to": "stone",
                                            "size": "64", "layout": "sheet"})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(job["result"]["tiles"], 1, job)
        self.assertEqual(len(fake.queued), runs_before, "a seamless set paints no masked tiles")


class GuideRedraw(LoadedGameCase):
    """The guide loop in real mode: the action runs the guide-redraw workflow over the
    guide, checks the drawing with the real guide checker, and redraws on failure — a new
    seed each time, the better drawing kept, the worse one discarded, never warped.
    Driven through body_for with a real Job (the practice loop's pattern), because the
    fixture's steps do not list the action."""

    def _run(self, failures, job_prompt=None, override_prompt="a knight in crimson armor",
             facing="down", blanks=()):
        from depthdriver.core.jobs import Job

        api = make_api(self.game, False)
        backend = api.b
        fake = GuideComfy(failures=failures, blanks=blanks)
        backend.comfy_client = fake
        backend.create({"type": "hero", "name": "Hero"})
        if override_prompt is not None:
            doc = backend.store.load("hero")
            doc.setdefault("studio", {}).setdefault("overrides", {})["animation"] = \
                {"prompt": override_prompt}
            backend.store.save(doc, propagate=False)
        from tests.unit.test_guidecheck import _figure

        gen = backend.wip() / "gen"
        gen.mkdir(parents=True, exist_ok=True)
        guide_path = gen / "hero-guide.png"
        _figure(128).save(guide_path)
        args = {"image": backend.rel(guide_path), "facing": facing}
        if job_prompt is not None:
            args["prompt"] = job_prompt
        job = Job("guide-redraw", "hero", args, gpu=True, simulated=False)
        job.step = "animation"
        res = backend.body_for("guide-redraw", "hero", args)(job)
        return backend, fake, res

    @staticmethod
    def _graph_text(graph):
        """Every string the queued workflow graph carries — the prompt among them."""
        texts = []
        for node in graph.values():
            for value in (node.get("inputs") or {}).values():
                if isinstance(value, str):
                    texts.append(value)
        return "\n".join(texts)

    def test_redraw_keeps_the_drawing_that_keeps_its_guide(self):
        backend, fake, res = self._run(failures=1)
        self.assertTrue(res["ok"], res)
        # The first drawing moved its arm, so it was redrawn; the second kept the guide.
        self.assertEqual(res["attempts"], 2, res)
        self.assertTrue(res["verify"]["ok"], res)
        self.assertEqual(res["next"], "keep")
        self.assertEqual(len(fake.queued), 2)
        classes = {n.get("class_type") for n in fake.queued[0].values()}
        self.assertIn("ZImageFunControlnet", classes)
        self.assertIn("ModelPatchLoader", classes)
        seeds = [next(n["inputs"]["seed"] for n in g.values() if n.get("class_type") == "KSampler")
                 for g in fake.queued]
        self.assertNotEqual(seeds[0], seeds[1], "a redraw is a new seed on the same guide")
        # Only the kept drawing is registered; the refused one was discarded.
        doc = backend.store.load("hero")
        stills = [s for s in doc["pictures"].values() if s.get("cmd") == "guide-redraw"]
        self.assertEqual([s["file"] for s in stills], [res["added"][0]["path"]])
        self.assertEqual(len(res["added"]), 1)

    def test_a_drawing_that_keeps_its_guide_is_kept_at_once(self):
        _backend, fake, res = self._run(failures=0)
        self.assertEqual(res["attempts"], 1, res)
        self.assertTrue(res["verify"]["ok"], res)
        self.assertEqual(res["next"], "keep")
        self.assertEqual(len(fake.queued), 1)

    def test_when_no_drawing_keeps_the_guide_the_best_is_kept_and_marked_redraw(self):
        _backend, fake, res = self._run(failures=99)
        self.assertEqual(res["attempts"], 3, res)
        self.assertTrue(res["verify"]["fail"], res)
        self.assertEqual(res["next"], "redraw")
        self.assertEqual(len(res["added"]), 1, res)
        self.assertEqual(len(fake.queued), 3)

    def test_a_blank_first_try_counts_as_the_worse_drawing_and_is_redrawn(self):
        # Issue #1918: a try that comes back blank reads as empty to the
        # checker and carries no iou; the loop used to reach for that key on
        # the next try and crash, losing the run. The blank counts as the
        # worse drawing: it is discarded and the redrawn drawing is kept.
        backend, fake, res = self._run(failures=0, blanks={1})
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["attempts"], 2, res)
        self.assertTrue(res["verify"]["ok"], res)
        self.assertEqual(res["next"], "keep")
        self.assertEqual(len(fake.queued), 2)
        folder = backend.wip() / "gen" / "hero-animation"
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["fake-2.png"])
        doc = backend.store.load("hero")
        stills = [s for s in doc["pictures"].values() if s.get("cmd") == "guide-redraw"]
        self.assertEqual([s["file"] for s in stills], [res["added"][0]["path"]])

    def test_a_blank_try_after_a_drawing_is_discarded_and_the_loop_redraws(self):
        # The other arm of #1918: a scored first try, then a blank — the
        # crash reached for the blank's own missing key. The blank is
        # discarded, the loop redraws, and the drawing that keeps its
        # guide is the one kept.
        backend, fake, res = self._run(failures=1, blanks={2})
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["attempts"], 3, res)
        self.assertTrue(res["verify"]["ok"], res)
        self.assertEqual(res["next"], "keep")
        self.assertEqual(len(fake.queued), 3)
        folder = backend.wip() / "gen" / "hero-animation"
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["fake-3.png"])

    def test_when_every_try_comes_back_blank_the_best_is_kept_and_marked_redraw(self):
        # All tries missing the measure: no crash, and the outcome is the
        # loop's stated one — the first blank stands as the best of
        # what came back (later blanks tie it and are discarded), its
        # verify reads as the empty failure it is, and next says redraw.
        backend, fake, res = self._run(failures=0, blanks={1, 2, 3})
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["attempts"], 3, res)
        self.assertTrue(res["verify"]["fail"], res)
        self.assertNotIn("iou", res["verify"], res)
        self.assertEqual(res["next"], "redraw")
        self.assertEqual(len(res["added"]), 1, res)
        self.assertEqual(len(fake.queued), 3)
        folder = backend.wip() / "gen" / "hero-animation"
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["fake-1.png"])

    def test_the_facing_is_spoken_in_the_runs_words(self):
        # The stored panel words ride as before — and the facing the caller
        # picked ("down") is named in the prompt that reaches the workflow.
        # A prompt that never names the viewpoint lets the model draw its own
        # favourite angle inside the guide's massing (issue #289).
        _backend, fake, res = self._run(failures=0)
        self.assertTrue(res["verify"]["ok"], res)
        text = self._graph_text(fake.queued[0])
        self.assertIn("a knight in crimson armor", text)
        self.assertIn("seen from the front", text)

    def test_a_jobs_own_prompt_wins_over_the_panel_words(self):
        # One facing's words are per-run data: a driver redrawing four facings
        # sends four prompts, and the job's words are the ones that run.
        _backend, fake, res = self._run(failures=0, job_prompt="a brass golem, dented and old")
        self.assertTrue(res["verify"]["ok"], res)
        text = self._graph_text(fake.queued[0])
        self.assertIn("a brass golem, dented and old", text)
        self.assertNotIn("a knight in crimson armor", text)

    def test_a_job_prompt_runs_with_no_panel_words_at_all(self):
        _backend, fake, res = self._run(failures=0, job_prompt="a brass golem",
                                        override_prompt=None, facing="up")
        self.assertTrue(res["verify"]["ok"], res)
        text = self._graph_text(fake.queued[0])
        self.assertIn("a brass golem", text)
        self.assertIn("seen from behind", text)

    def test_no_words_of_anyones_runs_the_redraw_instruction(self):
        # Neither the job nor the panel carries a prompt: the run's body is the
        # redraw instruction naming the facing — not the step recipe's
        # still-words, which describe a fresh picture (the model step's say
        # "front view" for every facing) and fight the redraw (issue #289).
        _backend, fake, res = self._run(failures=0, override_prompt=None, facing="up")
        self.assertTrue(res["verify"]["ok"], res)
        text = self._graph_text(fake.queued[0])
        self.assertIn("behind", text)
        self.assertNotIn("front view", text)


class TurnaroundSheet(unittest.TestCase):
    """Issue #924: the turnaround action wires the sheet machinery
    (sheet_prompt + split_sheet) into a production caller — one still
    run asks for the 2x2 sheet, the sheet is split, and each cell is
    registered as the subject's picture for its view. Driven through
    body_for with a real Job, like the guide-redraw tests."""

    def setUp(self):
        self.root = fresh_game()
        self.game = load_game(self.root)

    def tearDown(self):
        cleanup(self.root)

    def _backend(self):
        # The hero body recipe the action runs on, written into the game
        # the way the smooth test writes its own: views plus the sheet
        # block the turnaround composes from.
        recipe = self.root / "depthdriver" / "recipes" / "hero"
        recipe.mkdir(parents=True, exist_ok=True)
        (recipe / "body.yaml").write_text(
            "schema: dd.recipe/1\nrole: isolated\nprompt: A hero in a plain stance.\nnegative: extra people\n"
            "views:\n"
            "  front: {prompt: 'Facing the camera.'}\n"
            "  left: {prompt: 'The left side.'}\n"
            "  right: {prompt: 'The right side.'}\n"
            "  back: {prompt: 'Back to the camera.'}\n"
            "sheet:\n"
            "  lead: One square image split into four equal cells. No border, no gutter, and no text.\n"
            "  cells: {front: 'Top-left cell, the front.', back: 'Top-right cell, the back.',"
            " left: 'Bottom-left cell, the left side.', right: 'Bottom-right cell, the right side.'}\n",
            encoding="utf-8")
        api = make_api(load_game(self.root), False)
        api.b.create({"type": "hero", "name": "Hero"})
        return api.b

    def _run(self, backend, step="body"):
        from depthdriver.core.jobs import Job

        job = Job("turnaround", "hero", {}, gpu=True, simulated=False)
        job.step = step
        return backend.body_for("turnaround", "hero", {})(job)

    def test_the_sheet_is_made_split_and_registered_by_view(self):
        from PIL import Image

        backend = self._backend()
        fake = SheetComfy()
        backend.comfy_client = fake
        res = self._run(backend)
        self.assertTrue(res["ok"], res)
        self.assertEqual(sorted(res["views"]), ["back", "front", "left", "right"])
        # Each registered still is its own cell of the sheet, recorded
        # under its view, in the grid's quadrants.
        doc = backend.store.load("hero")
        stills = [s for s in doc["pictures"].values() if s["cmd"] == "turnaround"]
        self.assertEqual(len(stills), 4, stills)
        want = {"front": (220, 40, 40), "back": (40, 200, 80),
                "left": (50, 80, 230), "right": (240, 200, 40)}
        for row in stills:
            path = Path(backend.root) / row["file"]
            with Image.open(path) as im:
                self.assertEqual(im.size, (32, 32), row)
                self.assertEqual(im.convert("RGB").getpixel((16, 16)), want[row["view"]], row)

    def test_a_step_whose_recipe_has_no_sheet_is_refused_in_plain_words(self):
        from depthdriver.studio.backend import ApiError

        backend = self._backend()
        backend.comfy_client = SheetComfy()
        with self.assertRaises(ApiError) as caught:
            self._run(backend, step="details")
        self.assertIn("no sheet", str(caught.exception))


class AnimationActions(LoadedGameCase):

    """M7 in real mode: animate renders through the animate driver (Blender faked the
    way test_animate fakes it), flatanim runs the frames-2d workflow and slices its
    strip, i2v writes a seed and a prompt and stops, and overlay places one picture
    by the offsets table or restacks captured piece sheets. Driven through body_for
    with real Jobs, like the guide-redraw tests."""

    def _backend(self):
        api = make_api(self.game, False)
        api.b.create({"type": "hero", "name": "Hero"})
        return api.b

    def _run(self, backend, cmd, args, step="animation"):
        from depthdriver.core.jobs import Job

        job = Job(cmd, "hero", args, gpu=True, simulated=False)
        job.step = step
        return backend.body_for(cmd, "hero", args)(job)

    def _approved_still(self, backend, name="hero-key.png", size=(128, 128), view="front"):
        from PIL import Image

        from depthdriver.core.jobs import Job

        path = backend.wip() / "gen" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        im = Image.new("RGBA", size, (0, 0, 0, 0))
        im.paste((220, 60, 60, 255), (size[0] // 4, size[1] // 4, size[0] * 3 // 4, size[1]))
        im.save(path)
        backend.register("hero", [path], Job("generate", "hero", {}, gpu=True, simulated=False))
        doc = backend.store.load("hero")
        doc.setdefault("studio", {}).setdefault("approvals", {})[backend.rel(path)] = \
            {"state": "approved", "view": view}
        backend.store.save(doc, propagate=False)
        return path

    def _fake_blender(self, _blender, script, spec, marker, blend=None):
        if script == "pose.py":
            Path(spec["dest"]).write_bytes(b"BLENDER")
            return marker
        for cam in spec["cameras"]:
            for row in spec["cycle"]:
                from PIL import Image

                n = int(row["frame"])
                im = Image.new("RGBA", (spec["size"], spec["size"]), (0, 0, 0, 0))
                im.paste((200, 50, 50, 255), (spec["size"] // 4 + n * 8, spec["size"] // 4,
                                              spec["size"] // 2 + n * 8, spec["size"] // 2))
                im.save(Path(spec["out"]) / f"{cam}-{n:02d}.png")
        return marker

    def _posed_blend(self, backend):
        blend = backend.wip() / "blend" / "hero.blend"
        blend.parent.mkdir(parents=True, exist_ok=True)
        blend.write_bytes(b"BLENDER")
        return blend

    def test_animate_renders_and_registers_the_sheets(self):
        from depthdriver.drivers import animate as A

        backend = self._backend()
        self._posed_blend(backend)
        with mock.patch.object(A, "_run_blender", self._fake_blender), \
                mock.patch.object(A, "blender_bin", lambda host=None: Path("blender")):
            res = self._run(backend, "animate", {"clip": "walk"})
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["clip"], "walk")
        self.assertEqual(res["model"], "subject")
        self.assertEqual(res["frames"], 8)
        self.assertEqual(len(res["facings"]), 8)
        folder = backend.wip() / "review" / "hero-walk"
        self.assertTrue((folder / "report.json").is_file())
        self.assertEqual(len(res["added"]), 8)
        for row in res["added"]:
            self.assertEqual(row["clip"], "walk")
            self.assertEqual(row["model"], "subject")
            self.assertTrue((self.root / row["path"]).is_file(), row)

    def test_animate_refuses_when_no_posed_blend_and_no_body(self):
        from depthdriver.studio.backend import ApiError

        backend = self._backend()
        with self.assertRaises(ApiError) as caught:
            self._run(backend, "animate", {"clip": "walk"})
        err = caught.exception
        self.assertEqual(err.status, 409)
        self.assertEqual(err.extra.get("gate"), "body")
        self.assertEqual(err.extra.get("needed"), ["posed blend"])
        self.assertIn("posed model of hero", err.message)
        self.assertIn("Make the 3D body first", err.message)
        # Nothing was written and nothing registered on the refused run.
        self.assertFalse((backend.wip() / "blend" / "hero.blend").is_file())
        doc = backend.store.load("hero")
        self.assertFalse((doc.get("sections") or {}).get("animation", {}).get("pictures"))

    def test_animate_refusal_names_the_rig_step_when_a_body_is_kept(self):
        from depthdriver.studio.backend import ApiError

        backend = self._backend()
        kept = backend.wip() / "gen" / "hero-body.glb"
        kept.parent.mkdir(parents=True, exist_ok=True)
        kept.write_bytes(b"glTF")
        with self.assertRaises(ApiError) as caught:
            self._run(backend, "animate", {"clip": "walk"})
        err = caught.exception
        self.assertEqual(err.status, 409)
        self.assertEqual(err.extra.get("gate"), "rig")
        self.assertIn("has not been rigged", err.message)
        self.assertIn("Rig the 3D body", err.message)
        self.assertFalse((backend.wip() / "blend" / "hero.blend").is_file())

    def _rig_verdict(self, method="proximity"):
        """The rig script's verdict as data, at fixture scale: the fused-mesh shape
        slice 3 measured (automatic weights cover nothing, proximity covers all)."""
        verdict = {
            "ok": True, "weights_method": method, "verts": 90,
            "fit": {"scale": 1.0, "mesh_height": 1.8, "figure_height": 1.8,
                    "bbox": [[-0.4, -0.2, 0.0], [0.4, 0.2, 1.8]]},
            "coverage": {"verts": 90, "unweighted": 0,
                         "per_bone": {"thigh.L": 40, "thigh.R": 50},
                         "bones_without_verts": [], "ok": True},
            "motion": {"max": 0.3, "mean": 0.1, "moved_fraction": 1.0},
        }
        if method == "proximity":
            verdict["auto_coverage"] = {"verts": 90, "unweighted": 90,
                                         "per_bone": {"thigh.L": 0, "thigh.R": 0},
                                         "bones_without_verts": ["thigh.L", "thigh.R"],
                                         "ok": False}
        return verdict

    def _fake_rig_run(self, verdict, calls):
        """Stand where rig_mesh.py stands (the test_rig_driver fake): write the blend
        to the spec's dest and return the verdict as data."""
        def fake(_blender, spec):
            calls.append(spec)
            dest = Path(spec["dest"])
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(b"BLENDER")
            return verdict
        return fake

    def _kept_body(self, backend, name="hero-body.glb"):
        kept = backend.wip() / "gen" / name
        kept.parent.mkdir(parents=True, exist_ok=True)
        kept.write_bytes(b"glTF")
        return kept

    def test_rig_builds_the_blend_and_surfaces_the_numbers(self):
        from depthdriver.drivers import animate as A
        from depthdriver.drivers import rig as RIG

        backend = self._backend()
        backend.host = {"rig": {"make_it_animatable": "", "skintokens": ""}}
        kept = self._kept_body(backend)
        calls = []
        with mock.patch.object(RIG, "_run_rig", self._fake_rig_run(self._rig_verdict(), calls)), \
                mock.patch.object(A, "blender_bin", lambda host=None: Path("blender")):
            res = self._run(backend, "rig", {})
        self.assertTrue(res["ok"], res)
        build = res["build"]
        self.assertEqual(build["status"], "pass")
        # The fallback is named on the surface, with the failed attempt's coverage
        # beside it — nobody opens a Blender log to learn which weights the rig used.
        self.assertEqual(build["weights"], "proximity")
        self.assertEqual(build["auto_coverage"]["unweighted"], 90)
        self.assertEqual(build["coverage"]["unweighted"], 0)
        self.assertEqual(build["coverage"]["per_bone"], {"thigh.L": 40, "thigh.R": 50})
        self.assertEqual(build["motion"], {"max": 0.3, "mean": 0.1, "moved_fraction": 1.0})
        self.assertEqual(build["fit"]["mesh_height"], 1.8)
        # The blend lands where animate looks, and the result and the registrations
        # name it and its rig report, labelled with the weights that made it.
        blend = backend.wip() / "blend" / "hero.blend"
        self.assertEqual(A.blend_for(backend.game, "hero"), blend)
        self.assertEqual(res["blend"], backend.rel(blend))
        self.assertEqual(build["blend"], backend.rel(blend))
        self.assertEqual(build["glb"], backend.rel(kept))
        self.assertEqual([row["path"] for row in res["added"]],
                         [backend.rel(blend),
                          backend.rel(blend.parent / "hero-rig-report.json")])
        for row in res["added"]:
            self.assertEqual(row["weights"], "proximity")
            self.assertTrue((self.root / row["path"]).is_file(), row)
        # The driver was invoked on the kept body, and the probe leg still reports.
        self.assertEqual(calls[0]["glb"], str(kept))
        self.assertEqual(res["status"], "blocked")

    def test_rig_reports_no_body_in_plain_words_and_runs_no_blender(self):
        from depthdriver.drivers import rig as RIG

        backend = self._backend()
        with mock.patch.object(RIG, "_run_rig",
                               side_effect=AssertionError("blender must not run")):
            res = self._run(backend, "rig", {})
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["build"]["status"], "no body")
        self.assertTrue(res["build"]["reason"])
        self.assertIsNone(res["blend"])
        self.assertEqual(res["added"], [])
        self.assertFalse((backend.wip() / "blend" / "hero.blend").is_file())

    def test_rig_builds_from_a_named_mesh(self):
        from depthdriver.drivers import animate as A
        from depthdriver.drivers import rig as RIG

        backend = self._backend()
        named = self._kept_body(backend, name="hero-alt.glb")
        calls = []
        verdict = self._rig_verdict(method="automatic")
        with mock.patch.object(RIG, "_run_rig", self._fake_rig_run(verdict, calls)), \
                mock.patch.object(A, "blender_bin", lambda host=None: Path("blender")):
            res = self._run(backend, "rig", {"glb": backend.rel(named)})
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["build"]["weights"], "automatic")
        self.assertNotIn("auto_coverage", res["build"])
        self.assertEqual(calls[0]["glb"], str(named))
        self.assertEqual(res["build"]["glb"], backend.rel(named))

    def test_rig_refuses_when_the_blend_already_exists(self):
        from depthdriver.studio.backend import ApiError

        backend = self._backend()
        self._kept_body(backend)
        self._posed_blend(backend)
        with self.assertRaises(ApiError) as caught:
            self._run(backend, "rig", {})
        self.assertEqual(caught.exception.status, 400)
        self.assertIn("already on disk", caught.exception.message)
        # Nothing new was registered on the refused run.
        doc = backend.store.load("hero")
        self.assertEqual((doc.get("studio") or {}).get("stills") or [], [])

    def test_rig_refusal_from_the_bridge_names_its_reason(self):
        from depthdriver.drivers import animate as A
        from depthdriver.drivers import rig as RIG
        from depthdriver.studio.backend import ApiError

        backend = self._backend()
        self._kept_body(backend)
        verdict = {"ok": False, "reason": "the rig's weights do not cover the mesh "
                                          "(12 of 90 vertices carry no weight)"}
        with mock.patch.object(RIG, "_run_rig", self._fake_rig_run(verdict, [])), \
                mock.patch.object(A, "blender_bin", lambda host=None: Path("blender")):
            with self.assertRaises(ApiError) as caught:
                self._run(backend, "rig", {})
        self.assertEqual(caught.exception.status, 400)
        self.assertIn("weights do not cover the mesh", caught.exception.message)
        self.assertFalse((backend.wip() / "blend" / "hero.blend").is_file())

    def test_animate_mannequin_only_when_named_and_labelled(self):
        from depthdriver.drivers import animate as A

        backend = self._backend()
        with mock.patch.object(A, "_run_blender", self._fake_blender), \
                mock.patch.object(A, "blender_bin", lambda host=None: Path("blender")):
            res = self._run(backend, "animate", {"clip": "walk", "mannequin": True})
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["model"], "mannequin")
        self.assertEqual(len(res["added"]), 8)
        for row in res["added"]:
            self.assertEqual(row["model"], "mannequin")
        # The mannequin pose was written on the way — because it was chosen, by name.
        self.assertTrue((backend.wip() / "blend" / "hero.blend").is_file())

    def test_animate_refuses_a_bad_clip_name(self):
        from depthdriver.studio.backend import ApiError

        backend = self._backend()
        with self.assertRaises(ApiError):
            self._run(backend, "animate", {"clip": "a walk"})

    def test_flatanim_slices_and_aligns_the_strip(self):
        from PIL import Image

        backend = self._backend()
        backend.comfy_client = StripComfy()
        self._approved_still(backend)
        res = self._run(backend, "flatanim", {"clip": "play", "frames": 6})
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["frames"], 6)
        # The result records the strip spec it packed by — the smoke
        # sheet judge checks the registered sheet against it.
        self.assertEqual(res["sheet_spec"]["count"], 6)
        folder = backend.wip() / "review" / "hero-play"
        with Image.open(folder / "down-00.png") as frame0:
            self.assertEqual(frame0.size,
                             (res["sheet_spec"]["w"], res["sheet_spec"]["h"]))
        bottoms = set()
        for i in range(6):
            frame_path = folder / f"down-{i:02d}.png"
            self.assertTrue(frame_path.is_file(), frame_path)
            with Image.open(frame_path) as im:
                bottoms.add(im.convert("RGBA").getbbox()[3])
        self.assertEqual(len(bottoms), 1, "the frames line up on one baseline")
        self.assertEqual(len(res["added"]), 1)
        self.assertEqual(res["added"][0]["clip"], "play")
        self.assertTrue((folder / "down-sheet.png").is_file())
        graph = backend.comfy_client.queued[-1]
        classes = {n.get("class_type") for n in graph.values()}
        self.assertIn("ZImageFunControlnet", classes)
        latent = next(n["inputs"] for n in graph.values() if n.get("class_type") == "EmptySD3LatentImage")
        self.assertEqual((latent["width"], latent["height"]), (768, 128))
        # The strip words lead the prompt: the step recipe's single-still words would
        # fight the strip (seen live), so they are not what the workflow is fed.
        texts = " ".join(str(n["inputs"].get("prompt") or "") for n in graph.values()
                         if n.get("class_type") == "TextEncodeZImageOmni")
        self.assertIn("one horizontal strip of 6 animation frames", texts)

    def test_flatanim_refuses_a_strip_off_the_grid(self):
        # Issue #1014: the strip is measured against the grid before it
        # is sliced. A strip whose figures do not sit on the grid is
        # refused in plain words and nothing is registered — where the
        # old handler sliced it anyway and reported success.
        from depthdriver.studio.backend import ApiError

        backend = self._backend()
        backend.comfy_client = OffGridStripComfy()
        self._approved_still(backend)
        with self.assertRaises(ApiError) as caught:
            self._run(backend, "flatanim", {"clip": "play", "frames": 6})
        self.assertIn("does not sit on the 6-frame grid", str(caught.exception))
        self.assertIn("5 figure group", str(caught.exception))
        folder = backend.wip() / "review" / "hero-play"
        self.assertFalse((folder / "down-sheet.png").exists())
        self.assertFalse((folder / "down-00.png").exists())
        doc = backend.store.load("hero")
        stills = backend.stills(doc)
        self.assertEqual([s["path"] for s in stills if "down-sheet" in s["path"]], [])
        self.assertEqual(len(stills), 1, "only the approved key picture is recorded")

    def _flatanim_prompt(self, data):
        """Run flatanim on a coin (its art step carries the `look` long field)
        whose art-step data is `data`, and return the prompt text the frames-2d
        workflow was actually fed."""
        from PIL import Image

        from depthdriver.core.jobs import Job

        backend = self._backend()
        # The run below asks for 4 frames, so the fake answers with a true
        # 4-figure strip — one figure per frame asked, on the 4-frame grid.
        backend.comfy_client = StripComfy(bands=4)
        backend.create({"type": "coin", "name": "Test Coin", "id": "test-coin"})
        doc = backend.store.load("test-coin")
        doc["sections"]["art"]["data"] = data
        backend.store.save(doc, propagate=False)
        path = backend.wip() / "gen" / "test-coin-key.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        im = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
        im.paste((220, 180, 60, 255), (32, 32, 96, 128))
        im.save(path)
        backend.register("test-coin", [path],
                         Job("generate", "test-coin", {}, gpu=True, simulated=False))
        doc = backend.store.load("test-coin")
        doc.setdefault("studio", {}).setdefault("approvals", {})[backend.rel(path)] = \
            {"state": "approved", "view": "front"}
        backend.store.save(doc, propagate=False)
        job = Job("flatanim", "test-coin", {"clip": "play", "frames": 4},
                  gpu=True, simulated=False)
        job.step = "art"
        res = backend.body_for("flatanim", "test-coin", {"clip": "play", "frames": 4})(job)
        self.assertTrue(res["ok"], res)
        graph = backend.comfy_client.queued[-1]
        texts = [str(n["inputs"].get("prompt") or "") for n in graph.values()
                 if n.get("class_type") == "TextEncodeZImageOmni"]
        return next(t for t in texts if "horizontal strip" in t)

    def test_flatanim_prompt_is_the_look_once_then_whole_sentences(self):
        """Issue #609: the assembled prompt is the style lock, then the look
        exactly once with its punctuation intact, then the strip/loop
        boilerplate as whole sentences. The old assembly spliced the look into
        the strip words with a ".," join and then appended the step's raw
        string fields (the look again, plus the blend choice dangling as
        "normal") behind it."""
        prompt = self._flatanim_prompt({"look": "A burst of glowing blue sparks.",
                                        "blend": "normal", "loop": True})
        self.assertTrue(prompt.startswith("One shiny coin."), prompt)
        self.assertEqual(prompt.count("A burst of glowing blue sparks."), 1, prompt)
        self.assertTrue(prompt.endswith(
            "A burst of glowing blue sparks. "
            "Drawn as one horizontal strip of 4 animation frames of the same subject, "
            "side by side in order, evenly spaced, the subject the same size and in the "
            "same position in every frame, plain background. "
            "The last frame is identical to the first frame, so the strip loops."), prompt)
        self.assertNotIn(".,", prompt)
        self.assertNotIn("normal", prompt)

    def test_flatanim_prompt_closes_a_look_without_terminal_punctuation(self):
        """The same shape when the look carries no full stop of its own: one is
        supplied, so the strip sentence still starts cleanly after it."""
        prompt = self._flatanim_prompt({"look": "A burst of glowing blue sparks"})
        self.assertEqual(prompt.count("A burst of glowing blue sparks."), 1, prompt)
        self.assertTrue(prompt.endswith(
            "A burst of glowing blue sparks. "
            "Drawn as one horizontal strip of 4 animation frames of the same subject, "
            "side by side in order, evenly spaced, the subject the same size and in the "
            "same position in every frame, plain background."), prompt)
        self.assertNotIn(".,", prompt)

    def test_flatanim_refuses_without_a_key_picture(self):
        from depthdriver.studio.backend import ApiError

        backend = self._backend()
        backend.comfy_client = StripComfy()
        with self.assertRaises(ApiError) as caught:
            self._run(backend, "flatanim", {"clip": "play", "frames": 6})
        self.assertEqual(caught.exception.status, 409)

    def test_i2v_writes_the_seed_and_prompt_and_stops(self):
        from PIL import Image

        backend = self._backend()
        self._approved_still(backend)
        res = self._run(backend, "i2v", {"facing": "down", "clip": "walk"})
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["clip"], "walk")
        seed = self.root / res["seed"]
        self.assertTrue(seed.is_file(), res)
        with Image.open(seed) as im:
            self.assertEqual(im.size, (128, 128))  # the fixture's source_px
        self.assertTrue(res["prompt"], res)
        self.assertTrue(seed.with_name(seed.stem + "-prompt.txt").is_file())
        self.assertEqual(len(res["added"]), 1)
        self.assertEqual(res["added"][0]["clip"], "walk")
        self.assertEqual(res["added"][0]["facing"], "down")

    def test_i2v_refuses_without_a_picture(self):
        from depthdriver.studio.backend import ApiError

        backend = self._backend()
        with self.assertRaises(ApiError) as caught:
            self._run(backend, "i2v", {"facing": "down", "clip": "walk"})
        self.assertEqual(caught.exception.status, 409)

    def test_overlay_places_one_picture_by_the_offsets_table(self):
        from PIL import Image

        backend = self._backend()
        self._approved_still(backend)
        doc = backend.store.load("hero")
        doc.setdefault("sections", {}).setdefault("animation", {}).setdefault("data", {})["offsets"] = [
            {"body": "default", "facing": "down", "x": 5, "y": 0, "scale": 1},
        ]
        backend.store.save(doc, propagate=False)
        res = self._run(backend, "overlay", {"body": "default"})
        self.assertTrue(res["ok"], res)
        self.assertEqual(len(res["added"]), 4)
        boxes = {}
        for row in res["added"]:
            facing = row["path"].rsplit("-", 1)[1].split(".")[0]
            with Image.open(self.root / row["path"]) as im:
                boxes[facing] = im.convert("RGBA").getbbox()
        self.assertEqual(boxes["down"][0], boxes["left"][0] + 5, boxes)
        self.assertEqual(boxes["down"][1], boxes["left"][1], boxes)

    def test_overlay_keys_a_plate_picture_and_seats_the_subject_low(self):
        """Issue #1694: the approved picture a generate leaves is opaque —
        the subject on a flat plate — so fitting it by its alpha box fitted
        the whole frame and the subject kept the generation's own size and
        seat (small and high, on the flagged runs). Overlay keys the plate
        first, so the fit seats the subject itself: whole, centred, on the
        canvas's bottom edge, the way a worn item sits."""
        from PIL import Image

        from depthdriver.core.jobs import Job

        backend = self._backend()
        path = backend.wip() / "gen" / "hero-plate.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        im = Image.new("RGB", (200, 200), (205, 0, 160))
        im.paste((150, 20, 20), (70, 15, 130, 105))   # the subject: small, high in its frame
        im.save(path)
        backend.register("hero", [path], Job("generate", "hero", {}, gpu=True, simulated=False))
        doc = backend.store.load("hero")
        doc.setdefault("studio", {}).setdefault("approvals", {})[backend.rel(path)] = \
            {"state": "approved", "view": "front"}
        backend.store.save(doc, propagate=False)
        res = self._run(backend, "overlay", {"body": "default"})
        self.assertTrue(res["ok"], res)
        self.assertEqual(len(res["added"]), 4)
        for row in res["added"]:
            with Image.open(self.root / row["path"]) as out:
                rgba = out.convert("RGBA")
            self.assertEqual(rgba.split()[3].getpixel((0, 0)), 0, row)   # the plate is gone
            import numpy as np

            arr = np.asarray(rgba).astype(int)
            subject = (arr[..., 3] > 200) & (arr[..., 0] > 110) & (arr[..., 0] < 190) \
                & (arr[..., 1] < 70) & (arr[..., 2] < 70)
            ys, xs = np.where(subject)
            self.assertTrue(len(xs), row)
            self.assertEqual(ys.max() + 1, rgba.height, row)   # seated on the bottom edge
            self.assertEqual(ys.min(), 0, row)                # whole: fills the canvas height
            self.assertAlmostEqual(xs.min(), rgba.width - 1 - xs.max(), delta=1, msg=str(row))  # centred

    def test_overlay_restacks_captured_piece_sheets(self):
        from PIL import Image

        backend = self._backend()
        review = backend.wip() / "review" / "hero-walk"
        for piece, colour, box in (("body", (200, 40, 40, 255), (8, 8, 40, 56)),
                                   ("coat", (40, 40, 220, 255), (16, 16, 32, 40))):
            folder = review / piece
            folder.mkdir(parents=True, exist_ok=True)
            for facing in ("down", "left", "up", "right"):
                im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
                im.paste(colour, box)
                im.save(folder / f"{facing}-sheet.png")
        res = self._run(backend, "overlay", {"body": "default"})
        self.assertTrue(res["ok"], res)
        self.assertEqual(len(res["added"]), 4)
        down = next(r for r in res["added"] if r["path"].endswith("-down.png"))
        with Image.open(self.root / down["path"]) as im:
            px = im.convert("RGBA")
        self.assertEqual(px.getpixel((10, 10)), (200, 40, 40, 255))   # body only
        self.assertEqual(px.getpixel((20, 20)), (40, 40, 220, 255))   # coat over body


class CutoutActions(LoadedGameCase):
    """The cutout action end to end on a fake ComfyUI (CutoutComfy answers the
    driver's segment and edit runs): approved picture in, part layers, rest
    layer, stack and parts data registered out."""

    def _backend(self):
        api = make_api(self.game, False)
        api.b.create({"type": "hero", "name": "Hero"})
        return api.b

    def _run(self, backend, cmd, args, step="animation"):
        from depthdriver.core.jobs import Job

        job = Job(cmd, "hero", args, gpu=True, simulated=False)
        job.step = step
        return backend.body_for(cmd, "hero", args)(job)

    def _still(self, backend):
        from PIL import Image, ImageDraw

        from depthdriver.core.jobs import Job

        path = backend.wip() / "gen" / "hero-key.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        im = Image.new("RGBA", (96, 96), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rectangle([32, 8, 63, 31], fill=(220, 60, 60, 255))    # head
        d.rectangle([24, 36, 71, 63], fill=(60, 200, 60, 255))   # torso
        d.rectangle([32, 68, 63, 87], fill=(60, 60, 220, 255))   # legs
        im.save(path)
        backend.register("hero", [path], Job("generate", "hero", {}, gpu=True, simulated=False))
        doc = backend.store.load("hero")
        doc.setdefault("studio", {}).setdefault("approvals", {})[backend.rel(path)] = \
            {"state": "approved", "view": "front"}
        backend.store.save(doc, propagate=False)
        return path

    def test_cutout_registers_layers_and_parts_data(self):
        from PIL import Image

        backend = self._backend()
        backend.comfy_client = CutoutComfy()
        self._still(backend)
        res = self._run(backend, "cutout", {"parts": "head, torso, legs"})
        self.assertTrue(res["ok"], res)
        self.assertEqual([p["name"] for p in res["parts"]], ["head", "torso", "legs"])
        self.assertTrue(all(p["completed"] for p in res["parts"]), res["parts"])
        self.assertEqual(len(res["added"]), 5)  # the stack, three part layers, the rest layer
        for row in res["added"]:
            self.assertTrue((self.root / row["path"]).is_file(), row)
        data = json.loads(Path(self.root / res["data"]).read_text())
        self.assertEqual(data["schema"], "dd.cutout/1")
        self.assertEqual([p["name"] for p in data["parts"]], ["head", "torso", "legs"])
        segs = [u for u in res["used"] if u["workflow"] == "sam3-segment"]
        from depthdriver.drivers import cutout as cutout_driver

        self.assertEqual([u["prompt"] for u in segs],
                         [cutout_driver.segment_prompt(p)
                          for p in ("head", "torso", "legs")])
        self.assertEqual(len(res["used"]), 6)  # three segment runs, three edit runs
        head = next(r for r in res["added"] if r["path"].endswith("head.png"))
        with Image.open(self.root / head["path"]) as im:
            px = im.convert("RGBA")
        self.assertEqual(px.getpixel((10, 20)), (220, 60, 60, 255))  # the completion filled its crop
        self.assertEqual(px.getpixel((2, 20)), (0, 0, 0, 0))  # and stayed inside it
        stack = next(r for r in res["added"] if r["path"].endswith("stack.png"))
        with Image.open(self.root / stack["path"]) as im:
            spx = im.convert("RGBA")
        self.assertEqual(spx.getpixel((48, 20)), (220, 60, 60, 255))
        self.assertEqual(spx.getpixel((48, 50)), (60, 200, 60, 255))
        self.assertEqual(spx.getpixel((48, 78)), (60, 60, 220, 255))

    def test_cutout_refuses_without_parts(self):
        from depthdriver.studio.backend import ApiError

        backend = self._backend()
        backend.comfy_client = CutoutComfy()
        self._still(backend)
        with self.assertRaises(ApiError):
            self._run(backend, "cutout", {"parts": "  "})

    def test_cutout_refuses_without_a_picture(self):
        from depthdriver.studio.backend import ApiError

        backend = self._backend()
        backend.comfy_client = CutoutComfy()
        with self.assertRaises(ApiError):
            self._run(backend, "cutout", {"parts": "head, torso"})


class CompileChain(GameCase):
    """S2: a subject's chain compiled into one ComfyUI workflow (practice mode: file work only)."""

    def setUp(self):
        super().setUp()
        self.api = make_api(load_game(self.root), True)
        self.api.handle("POST", "/api/studio/subjects", {"type": "hero", "name": "Hero"})

    def test_compile_splices_what_it_can_and_names_the_rest(self):
        code, out = self.api.handle("POST", "/api/studio/subjects/hero/compile", {})
        self.assertEqual(code, 200, out)
        self.assertEqual([s["step"] for s in out["steps"]], ["body"])
        self.assertEqual([o["step"] for o in out["ops"]], ["animation"])  # its work is done by tools, not a workflow
        self.assertEqual(out["missing"], [])
        path = self.root / out["file"]
        self.assertTrue(path.is_file())
        doc = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(doc["extra"]["dd_compiled"], ["body"])
        # The step's prompt stays fillable in the compiled workflow, under a
        # DD: title (Qwen) or a dd_inputs key (Klein) depending on the graph.
        names = {n.get("title") for n in doc["nodes"]} | {
            k for n in doc["nodes"] for k in (n.get("properties") or {}).get("dd_inputs") or {}}
        self.assertIn("DD:body.prompt", names)
        self.assertTrue(out["simulated"])

    def test_an_inserted_step_compiles_in_too(self):
        from depthdriver.data import set_field
        from depthdriver.studio.sim import SimBackend

        backend = SimBackend(load_game(self.root))
        set_field(backend.store, "hero", "hero", "chain.edits",
                  [{"op": "insert", "step": "polish", "kind": "edit", "to": "animation"}])
        code, out = self.api.handle("POST", "/api/studio/subjects/hero/compile", {})
        self.assertEqual(code, 200, out)
        self.assertEqual([s["step"] for s in out["steps"]], ["body", "polish"])
        doc = json.loads((self.root / out["file"]).read_text(encoding="utf-8"))
        self.assertEqual(doc["extra"]["dd_compiled"], ["body", "polish"])
        titles = [n.get("title") for n in doc["nodes"]]
        self.assertNotIn("DD:body.save", titles, "the first step's save is dropped; the combined workflow saves at the end")
        ids = [n["id"] for n in doc["nodes"]]
        self.assertEqual(len(ids), len(set(ids)))

    def test_a_step_whose_workflow_is_not_saved_is_named(self):
        import shutil
        import tempfile

        from depthdriver import shared
        from depthdriver.data import set_field
        from depthdriver.studio import backend as backend_mod
        from depthdriver.studio.sim import SimBackend

        backend = SimBackend(load_game(self.root))
        set_field(backend.store, "hero", "hero", "chain.edits",
                  [{"op": "insert", "step": "seams", "kind": "guide-redraw", "to": "animation"}])
        # Every shipped workflow is saved now, so the not-saved naming is exercised
        # with a copied workflows tree that lacks the frames setup's file (frames-2d,
        # the frames kind's first setup): the seams step is named as missing while
        # the chain's other steps still splice from the same tree.
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp) / "workflows"
            shutil.copytree(shared("workflows"), tree)
            (tree / "frames" / "frames-2d.json").unlink()
            real = backend_mod.shared
            with mock.patch.object(backend_mod, "shared",
                                   lambda name: tree if name == "workflows" else real(name)):
                code, out = self.api.handle("POST", "/api/studio/subjects/hero/compile", {})
        self.assertEqual(code, 200, out)
        self.assertEqual([m["step"] for m in out["missing"]], ["seams"])


class ChainEditor(GameCase):
    """The steps editor's endpoints: replace a subject's chain edits, previews on/off."""

    def setUp(self):
        super().setUp()
        self.api = make_api(load_game(self.root), True)
        self.api.handle("POST", "/api/studio/subjects", {"type": "hero", "name": "Hero"})

    def show(self):
        return self.api.handle("GET", "/api/studio/subjects/hero", {})[1]

    def test_show_carries_what_the_editor_needs(self):
        info = self.show()["chain_info"]
        self.assertEqual(info["edits"], [])
        self.assertEqual([b["id"] for b in info["base"]],
                         ["start", "details", "body", "animation", "export"])
        self.assertIn("generate", [k["id"] for k in info["kinds"]])
        self.assertEqual(info["marked"], [])
        self.assertFalse(info["preview"])

    def test_set_chain_applies_and_the_show_follows(self):
        edits = [{"op": "insert", "step": "polish", "kind": "edit", "to": "animation"},
                 {"op": "bypass", "step": "details"}]
        code, out = self.api.handle("POST", "/api/studio/subjects/hero/chain", {"edits": edits})
        self.assertEqual(code, 200, out)
        self.assertEqual(out["chain_info"]["edits"], edits)
        rows = {r["id"]: r for r in out["steps"]}
        self.assertIn("polish", rows)
        self.assertTrue(rows["details"]["bypassed"])
        code, out = self.api.handle("POST", "/api/studio/subjects/hero/chain", {"edits": []})
        self.assertEqual(code, 200, out)
        self.assertEqual(out["chain_info"]["edits"], [])
        self.assertNotIn("polish", {r["id"] for r in out["steps"]})

    def test_set_chain_refuses_edits_that_do_not_fit(self):
        code, out = self.api.handle("POST", "/api/studio/subjects/hero/chain",
                                    {"edits": [{"op": "bypass", "step": "nowhere"}]})
        self.assertEqual(code, 400, out)
        self.assertIn("there is no step 'nowhere'", out["error"])
        self.assertEqual(self.show()["chain_info"]["edits"], [])

    def test_a_marked_step_is_named_for_the_editor(self):
        self.api.b.set_mark({"scope": "instances", "key": "hero/body", "state": "working"})
        self.assertEqual(self.show()["chain_info"]["marked"], ["body"])

    def test_preview_toggle_and_the_carried_picture(self):
        w = Walk(self.api, "sim")
        w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
        w.finish("gold", "start")
        w.fill("gold", w.row("gold", "art"))
        job = w.run("gold", "generate", "art", {"count": 1})
        self.assertEqual(job["status"], "done", job)
        pic = job["result"]["added"][0]["path"]
        rows = {r["id"]: r for r in w.subject("gold")["steps"]}
        self.assertNotIn("preview", rows["art"], "previews are off until switched on")
        code, out = w.call("POST", "/subjects/gold/preview", {"on": True})
        self.assertEqual(code, 200, out)
        rows = {r["id"]: r for r in out["steps"]}
        self.assertIsNone(rows["start"]["preview"])
        self.assertEqual(rows["art"]["preview"], pic)
        self.assertEqual(rows["stats"]["preview"], pic, "the picture carries forward to later steps")
        code, out = w.call("POST", "/subjects/gold/preview", {"on": False})
        self.assertEqual(code, 200, out)
        self.assertNotIn("preview", {r["id"]: r for r in out["steps"]}["art"])

    def test_a_chain_with_no_saved_workflow_refuses_in_plain_words(self):
        self.api.handle("POST", "/api/studio/subjects", {"type": "lore", "name": "Tale"})
        code, out = self.api.handle("POST", "/api/studio/subjects/tale/compile", {})
        self.assertEqual(code, 400, out)
        self.assertIn("Nothing to put together yet", out["error"])


class OneWriterRuleSet(GameCase):
    """DD #2872: one writer, in the Studio. The section save carries the
    field law beside the step gates, the chain writers are one body, and
    the Studio's link operation is the typed writer — the store's
    untyped link writer is gone."""

    def setUp(self):
        super().setUp()
        self.b = Backend(load_game(self.root))
        self.b.create({"type": "hero", "name": "Hero", "id": "hero"})
        self.b.create({"type": "coin", "name": "Gold", "id": "gold"})

    def _open_fielded_step(self, sid="hero"):
        """The first step that declares fields, walked open: every earlier
        step filled with sample data and finished, in the Studio's order."""
        from tests.walk import sample
        doc = self.b.store.load(sid)
        for row in self.b.step_states(doc):
            if row["fields"]:
                return row
            if row["status"] == "done":
                continue
            self.b.set_step(sid, row["id"], {"action": "finish"})
        raise AssertionError("the template hero has no fielded step")

    def _fill(self, sid, row):
        from tests.walk import sample
        return {"data": {fd["key"]: sample(fd) for fd in row["fields"]}}

    def test_a_section_write_refuses_a_value_the_field_spec_refuses(self):
        from depthdriver.studio.backend import ApiError
        row = self._open_fielded_step()
        field = row["fields"][0]
        before = self.b.store.load("hero")["sections"][row["id"]]["data"]
        with self.assertRaises(ApiError) as caught:
            self.b.save_section("hero", row["id"], {"data": {field["key"]: [5]}})
        self.assertEqual(caught.exception.status, 400)
        self.assertEqual(self.b.store.load("hero")["sections"][row["id"]]["data"], before,
                         "a refused write lands nothing")

    def test_a_section_write_refuses_an_undeclared_field(self):
        from depthdriver.studio.backend import ApiError
        row = self._open_fielded_step()
        data = dict(self._fill("hero", row)["data"])
        data["no_such_field"] = "x"
        with self.assertRaises(ApiError) as caught:
            self.b.save_section("hero", row["id"], {"data": data})
        self.assertEqual(caught.exception.status, 400)
        self.assertIn("has no field 'no_such_field'", caught.exception.message)

    def test_a_locked_step_refuses_a_section_write(self):
        from depthdriver.studio.backend import ApiError
        row = self._open_fielded_step()
        self.b.save_section("hero", row["id"], self._fill("hero", row))
        self.b.set_step("hero", row["id"], {"action": "finish"})
        with self.assertRaises(ApiError) as caught:
            self.b.save_section("hero", row["id"], self._fill("hero", row))
        self.assertEqual(caught.exception.status, 409)

    def test_the_studio_link_route_applies_the_declared_props_law(self):
        from depthdriver.studio.backend import ApiError
        self.b.create({"type": "slime", "name": "Green Slime", "id": "green-slime"})
        with self.assertRaises(ApiError):
            self.b.link("green-slime", {"rel": "drops", "to": "gold",
                                        "props": {"chance": "often"}})
        self.assertEqual(self.b.store.load("green-slime")["links"], [],
                         "a refused link writes nothing")
        self.b.link("green-slime", {"rel": "drops", "to": "gold", "props": {"chance": 0.5}})
        link = next(l for l in self.b.store.load("green-slime")["links"] if l["rel"] == "drops")
        self.assertEqual(link["chance"], 0.5)
        self.assertEqual(link["id"], "gold")

    def test_the_studio_link_route_stores_an_undeclared_link_once(self):
        self.b.link("hero", {"rel": "carries", "to": "gold"})
        self.assertIn({"rel": "carries", "id": "gold"}, self.b.store.load("hero")["links"])
        self.assertEqual(self.b.store.load("gold")["links"], [])

    def test_the_chain_writers_are_one_body(self):
        from depthdriver.data import set_chain_edits
        self.b.create({"type": "hero", "name": "Twin", "id": "twin"})
        edits = [{"op": "bypass", "step": "details"}]
        self.b.set_chain("hero", {"edits": edits, "by": "one-writer-test"})
        set_chain_edits(self.b.store, "hero", "twin", edits, by="one-writer-test")
        a, twin = self.b.store.load("hero"), self.b.store.load("twin")
        self.assertEqual(a["chain"], twin["chain"])
        self.assertEqual(a.get("updated_by"), twin.get("updated_by"))

    def test_the_store_carries_no_untyped_link_writer(self):
        from depthdriver.core.store import Store
        self.assertFalse(hasattr(Store, "link"))


class AgentRouteRuleSet(GameCase):
    """DD #2873: the agent surface and the `dd data` CLI write through
    the Studio's operations. The operations carry the Studio's step
    gate, so an agent write is judged by the one rule set; and neither
    surface imports a data writer — the route is the only way in."""

    def setUp(self):
        super().setUp()
        self.b = Backend(load_game(self.root))
        self.b.create({"type": "hero", "name": "Hero", "id": "hero"})

    def _api(self):
        from depthdriver.core.jobs import Registry
        from depthdriver.studio.api import Api
        return Api(self.b, Registry(self.b.layout.wip / "_studio" / "jobs.json"))

    def _open_fielded_step(self, sid="hero"):
        """The first step that declares fields, walked open (the
        OneWriterRuleSet walk)."""
        doc = self.b.store.load(sid)
        for row in self.b.step_states(doc):
            if row["fields"]:
                return row
            if row["status"] == "done":
                continue
            self.b.set_step(sid, row["id"], {"action": "finish"})
        raise AssertionError("the template hero has no fielded step")

    def _fill(self, row):
        from tests.walk import sample
        return {"data": {fd["key"]: sample(fd) for fd in row["fields"]}}

    def test_an_agent_route_set_refuses_a_locked_steps_field(self):
        from depthdriver.studio.backend import ApiError
        api = self._api()
        row = self._open_fielded_step()
        field = row["fields"][0]
        self.b.save_section("hero", row["id"], self._fill(row))
        self.b.set_step("hero", row["id"], {"action": "finish"})
        before = self.b.store.load("hero")["sections"][row["id"]]["data"]
        with self.assertRaises(ApiError) as caught:
            api.data_set("hero", "hero", {"path": f"sections.{row['id']}.{field['key']}",
                                          "value": "changed", "by": "agent"})
        self.assertIn("is approved. Reopen it to change it.", caught.exception.message)
        self.assertEqual(self.b.store.load("hero")["sections"][row["id"]]["data"], before,
                         "a gate-refused agent write lands nothing")

    def test_an_agent_route_set_lands_ahead_of_the_walk(self):
        """The gate is the locked half only: a field of a step whose
        earlier steps are not done yet still sets — the availability
        order is the walk's law, not the writer's."""
        api = self._api()
        doc = self.b.store.load("hero")
        rows = self.b.step_states(doc)
        later = next(r for r in rows if r["fields"] and r["status"] != "done"
                     and any(e["status"] != "done" for e in rows[:rows.index(r)]))
        field = later["fields"][0]
        from tests.walk import sample
        out = api.data_set("hero", "hero",
                           {"path": f"sections.{later['id']}.{field['key']}",
                            "value": sample(field), "by": "agent"})
        self.assertEqual(out["subject"]["sections"][later["id"]]["data"][field["key"]],
                         sample(field))

    def test_a_batch_set_reports_the_gates_refusal_as_its_reason(self):
        api = self._api()
        row = self._open_fielded_step()
        field = row["fields"][0]
        self.b.save_section("hero", row["id"], self._fill(row))
        self.b.set_step("hero", row["id"], {"action": "finish"})
        before = self.b.store.load("hero")["sections"][row["id"]]["data"]
        report = api.data_set_fields("hero", "hero",
                                     [{"path": f"sections.{row['id']}.{field['key']}",
                                       "value": "changed"}], by="agent")
        self.assertEqual(report["applied"], [])
        self.assertIn("is approved. Reopen it to change it.", report["refused"]["reason"])
        self.assertEqual(self.b.store.load("hero")["sections"][row["id"]]["data"], before,
                         "a gate-refused batch lands nothing")

    def test_an_agent_route_set_refuses_a_value_the_field_spec_refuses(self):
        from depthdriver.studio.backend import ApiError
        api = self._api()
        row = self._open_fielded_step()
        field = row["fields"][0]
        before = self.b.store.load("hero")["sections"][row["id"]]["data"]
        with self.assertRaises(ApiError) as caught:
            api.data_set("hero", "hero", {"path": f"sections.{row['id']}.{field['key']}",
                                          "value": [5], "by": "agent"})
        self.assertEqual(caught.exception.status, 400)
        self.assertEqual(self.b.store.load("hero")["sections"][row["id"]]["data"], before)

    def test_no_data_writer_is_imported_by_the_agent_surface_or_the_cli(self):
        import ast
        from pathlib import Path
        writers = {
            "add_link", "add_pair_record", "add_ref", "add_ref_rule", "add_signature",
            "approve_fill", "create_subject", "ingest_cell_catalog", "lift_facet_refs",
            "place_ref", "reject_fill", "remove_family", "remove_link",
            "remove_pair_record", "remove_ref", "remove_ref_rule", "remove_signature",
            "remove_subject", "seed_ref", "set_family", "set_field", "set_fields",
            "set_many", "tag_ref", "update_link", "upload_lore", "write_data_export",
            "compose_sheet", "lock_sheet", "unlock_sheet",
            "build_sprite_read", "seat_voice_ref", "build_subject_profile",
            "confirm_subject_profile", "recast_subject_voice", "add_voice_ref_rule",
            "remove_voice_ref_rule", "write_dataset", "register_lora",
            "export_subject", "import_subject",
        }
        root = Path(__file__).resolve().parents[2]
        for rel in ("depthdriver/mcp/server.py", "depthdriver/data/cli.py"):
            tree = ast.parse((root / rel).read_text(encoding="utf-8"))
            imported = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("depthdriver.data"):
                    imported.update(alias.name for alias in node.names)
                elif isinstance(node, ast.Import):
                    imported.update(alias.name for alias in node.names
                                    if alias.name.startswith("depthdriver.data"))
            self.assertEqual(imported & writers, set(),
                             f"{rel} imports data writers directly: {sorted(imported & writers)}")


class Picker(GameCase):
    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.toml = self.root / "depthdriver.toml"

    def _pick(self, api, kind, workflow):
        return api.handle("POST", "/api/studio/models", {"kind": kind, "workflow": workflow})

    def test_model_picker_writes_the_game_pick(self):
        api = make_api(self.game, False)
        code, out = self._pick(api, "still", "zimage-turbo")
        self.assertEqual(code, 200, out)
        self.assertEqual(out["registry"]["picks"]["still"], {"id": "zimage-turbo", "by": "game"})
        self.assertEqual(api.b.setup_for("still"), "zimage-turbo")
        text = self.toml.read_text(encoding="utf-8")
        self.assertIn("# A tiny fake game", text, "the game's own file keeps its comments")
        self.assertIn('still = "zimage-turbo"', text)
        self.assertEqual(load_game(self.root).models, {"still": "zimage-turbo"})

    def test_model_picker_rejects_bad_picks(self):
        api = make_api(self.game, False)
        before = self.toml.read_text(encoding="utf-8")
        for kind, workflow, words in (
                ("still", "klein-base-4b-edit", "makes edit, not still"),
                ("still", "not-a-workflow", "no model setup"),
                ("nope", "zimage-turbo", "unknown model kind")):
            code, out = self._pick(api, kind, workflow)
            self.assertEqual(code, 400, out)
            self.assertIn(words, out["error"])
        self.assertEqual(self.toml.read_text(encoding="utf-8"), before, "a refused pick leaves the file alone")

    def test_model_picker_clears_a_pick(self):
        api = make_api(self.game, False)
        self.assertEqual(self._pick(api, "still", "zimage-turbo")[0], 200)
        code, out = self._pick(api, "still", "")
        self.assertEqual(code, 200, out)
        self.assertEqual(out["registry"]["picks"]["still"]["by"], "profile")
        self.assertEqual(load_game(self.root).models, {})
        self.assertNotIn('still = "zimage-turbo"', self.toml.read_text(encoding="utf-8"))

    def test_model_picker_allows_a_too_big_pick_but_says_so(self):
        import contextlib
        import io
        from unittest import mock

        from depthdriver.cli.main import main

        with mock.patch.dict(os.environ, {"DD_GPU_PROFILE": "8gb"}):
            api = make_api(self.game, False)
            code, out = self._pick(api, "review", "qwen3-vl-int8")
            self.assertEqual(code, 200, out)
            self.assertEqual(out["registry"]["picks"]["review"], {"id": "qwen3-vl-int8", "by": "game"})
            fit = out["registry"]["setups"]["qwen3-vl-int8"]["fit"]
            self.assertEqual(fit["state"], "too_big")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                main(["doctor", "--game", str(self.root)])
            self.assertIn("qwen3-vl-int8", buf.getvalue())

    def test_model_picker_in_practice_mode_stays_in_practice(self):
        api = make_api(self.game, True)
        code, out = self._pick(api, "still", "zimage-turbo")
        self.assertEqual(code, 200, out)
        self.assertEqual(out["registry"]["picks"]["still"], {"id": "zimage-turbo", "by": "game"})
        self.assertNotIn("[models]", self.toml.read_text(encoding="utf-8"))
        sim_models = self.root / "depthdriver" / "wip" / "_sim" / "models.json"
        self.assertTrue(sim_models.is_file())
        again = make_api(load_game(self.root), True)
        self.assertEqual(again.b.info()["registry"]["picks"]["still"], {"id": "zimage-turbo", "by": "game"})


class StyleLoras(GameCase):
    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.toml = self.root / "depthdriver.toml"

    def _set(self, api, loras):
        return api.handle("POST", "/api/studio/style/loras", {"loras": loras})

    def test_prompts_and_registry_name_the_lock(self):
        api = make_api(self.game, False)
        code, out = api.handle("GET", "/api/studio/prompts", {})
        self.assertEqual(code, 200, out)
        self.assertEqual(out["loras"]["hero"], [{"name": "tiny-test-style.safetensors", "strength": 0.7}])
        reg = api.b.registry()
        self.assertEqual(reg["loras"], [{"name": "tiny-test-style.safetensors", "strength": 0.7}])
        self.assertTrue(reg["setups"]["krea2-turbo-edit"]["lora"])
        self.assertFalse(reg["setups"]["qwen-int8"]["lora"])
        self.assertFalse(reg["setups"]["klein-base-4b-edit"]["lora"])

    def test_style_loras_writes_the_game_lock(self):
        api = make_api(self.game, False)
        code, out = self._set(api, [{"name": "new-style.safetensors", "strength": 0.5}])
        self.assertEqual(code, 200, out)
        self.assertEqual(out["registry"]["loras"], [{"name": "new-style.safetensors", "strength": 0.5}])
        text = self.toml.read_text(encoding="utf-8")
        self.assertIn("# A tiny fake game", text, "the game's own file keeps its comments")
        self.assertIn('loras = [{name = "new-style.safetensors", strength = 0.5}]', text)
        self.assertEqual(load_game(self.root).style_for("hero")["loras"],
                         [{"name": "new-style.safetensors", "strength": 0.5}])
        code, out = self._set(api, [])
        self.assertEqual(code, 200, out)
        self.assertEqual(out["registry"]["loras"], [])
        self.assertNotIn("loras", self.toml.read_text(encoding="utf-8"))

    def test_style_loras_refuses_bad_entries(self):
        api = make_api(self.game, False)
        before = self.toml.read_text(encoding="utf-8")
        for bad, words in (([{"name": "dir/a.safetensors"}], "not a path"),
                           ([{"name": "a.safetensors", "strength": 2}], "0 to 1"),
                           ([{"name": "a.safetensors"}, {"name": "a.safetensors"}], "listed twice")):
            code, out = self._set(api, bad)
            self.assertEqual(code, 400, out)
            self.assertIn(words, out["error"])
        self.assertEqual(self.toml.read_text(encoding="utf-8"), before, "a refused write leaves the file alone")

    def test_style_loras_in_practice_mode_stays_in_practice(self):
        api = make_api(self.game, True)
        code, out = self._set(api, [{"name": "practice-style.safetensors", "strength": 0.9}])
        self.assertEqual(code, 200, out)
        self.assertEqual(out["registry"]["loras"], [{"name": "practice-style.safetensors", "strength": 0.9}])
        self.assertNotIn("practice-style", self.toml.read_text(encoding="utf-8"))
        sim_loras = self.root / "depthdriver" / "wip" / "_sim" / "loras.json"
        self.assertTrue(sim_loras.is_file())
        again = make_api(load_game(self.root), True)
        self.assertEqual(again.b.lock_loras(), [{"name": "practice-style.safetensors", "strength": 0.9}])

    def test_verify_names_the_lora_check(self):
        api = make_api(self.game, False)
        pending = api.b.verify()["pending"]
        krea = next(p for p in pending if p["key"] == "krea2-turbo-edit")
        self.assertIn("LoRA", krea["how"])
        qwen = next(p for p in pending if p["key"] == "qwen-int8")
        self.assertNotIn("LoRA", qwen["how"])

    def test_practice_variant_records_the_lock_lora(self):
        w = Walk(make_api(self.game, True), "sim")
        w.call("POST", "/subjects", {"type": "slime", "name": "Blob"})
        w.finish("blob", "start")
        w.fill("blob", w.row("blob", "details"))
        w.finish("blob", "details")
        w.fill("blob", w.row("blob", "look"))
        job = w.run("blob", "generate", "look", {"count": 1})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(job["result"]["used"][0]["settings"],
                         {"lora": "tiny-test-style.safetensors", "lora_strength": 0.7},
                         "the still setup takes the lock's LoRA since issue #2745, "
                         "so the run records it")
        code, out = w.call("POST", "/models", {"kind": "edit", "workflow": "krea2-turbo-edit"})
        self.assertEqual(code, 200, out)
        pic = job["result"]["added"][0]["path"]
        job = w.run("blob", "variant", "look", {"image": pic, "text": "Greener."})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(job["result"]["used"][0]["settings"],
                         {"lora": "tiny-test-style.safetensors", "lora_strength": 0.7})
        added = job["result"]["added"][0]["path"]
        still = next(s for s in w.subject("blob")["stills"] if s["path"] == added)
        self.assertEqual(still["settings"], {"lora": "tiny-test-style.safetensors", "lora_strength": 0.7})


class CableRefusal(GameCase):
    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.b = make_api(self.game, False).b  # real mode: the refusal applies

    def _open_body(self, backend):
        """Finish Start and Details so Body is the open step."""
        backend.set_step("test-hero", "start", {"action": "finish"})
        doc = backend._load("test-hero")
        doc.setdefault("sections", {})["details"] = {"data": {"summary": "A test hero."}}
        backend.store.save(doc, propagate=False)
        backend.set_step("test-hero", "details", {"action": "finish"})

    def test_blocked_action_is_refused_in_plain_words(self):
        from depthdriver.core.store import Layout, Store
        from depthdriver.studio.backend import ApiError

        Store(self.game, Layout.real(self.game)).create("hero", "Test Hero")
        self._open_body(self.b)
        with self.assertRaises(ApiError) as ctx:
            self.b.check_step_job("mesh", "test-hero", "body", {})
        self.assertEqual(ctx.exception.status, 400)
        self.assertIn("3D model", ctx.exception.message)

    def test_practice_mode_never_blocks(self):
        from depthdriver.core.store import Layout, Store

        sim = make_api(self.game, True).b  # seeds the demo subjects, including sim-hero
        doc = Store(self.game, Layout.sim(self.game)).load("sim-hero")
        doc.setdefault("sections", {})["details"] = {"data": {"summary": "A demo hero."}}
        sim.store.save(doc, propagate=False)
        sim.set_step("sim-hero", "start", {"action": "finish"})
        sim.set_step("sim-hero", "details", {"action": "finish"})
        self.assertEqual(sim.check_step_job("mesh", "sim-hero", "body", {}), "body")

class ChainEdits(GameCase):
    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.b = make_api(self.game, True).b  # practice mode: gating does not depend on it

    def test_bypassed_step_does_not_gate_later_steps(self):
        from depthdriver.core.store import Layout, Store
        from depthdriver.studio.backend import ApiError

        doc = Store(self.game, Layout.sim(self.game)).create("hero", "Test Hero")
        doc["chain"] = {"edits": [{"op": "bypass", "step": "details"}]}
        self.b.store.save(doc, propagate=False)
        self.b.set_step(doc["id"], "start", {"action": "finish"})
        rows = {r["id"]: r for r in self.b.step_states(self.b._load(doc["id"]))}
        self.assertEqual(rows["details"]["status"], "bypassed")
        self.assertFalse(rows["details"]["available"])
        self.assertFalse(rows["details"]["can_finish"])
        self.assertTrue(rows["body"]["available"])
        self.assertIsNone(rows["body"]["blocked_by"])
        with self.assertRaises(ApiError) as ctx:
            self.b.check_step_job("mesh", doc["id"], "details", {})
        self.assertEqual(ctx.exception.status, 409)
        self.assertIn("Details is switched off on this subject.", ctx.exception.message)

    def test_bad_edits_cannot_be_saved(self):
        from depthdriver.core.store import Layout, Store

        doc = Store(self.game, Layout.sim(self.game)).create("hero", "Test Hero")
        doc["chain"] = {"edits": [{"op": "bypass", "step": "nope"}]}
        with self.assertRaises(ValueError) as ctx:
            self.b.store.save(doc, propagate=False)
        self.assertIn("there is no step 'nope' on a hero", str(ctx.exception))


class Verify(GameCase):
    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.w = Walk(make_api(self.game, True))

    def _verify(self):
        code, out = self.w.call("GET", "/verify")
        self.assertEqual(code, 200, out)
        return out

    def test_pending_lists_workflows_actions_and_kinds_in_plain_words(self):
        from depthdriver.core import catalog

        v = self._verify()
        self.assertEqual(v["checked"], 0)
        self.assertEqual(v["total"], len(v["pending"]) + len(v["missing"]))
        self.assertGreater(len(v["pending"]), 0)
        self.assertEqual({r["kind"] for r in v["pending"]}, {"workflow", "action", "kind"})
        self.assertEqual([p["key"] for p in v["plan"]], [],
                         "no repo plan item is waiting for confirmation (auto-tune's source match "
                         "left the list 2026-12-07 when its live tune run recorded its match "
                         "sentences and the PR #124 cancel spot-checks passed — before it, the MCP "
                         "job control item left when its real-run cancel check passed, and Stable "
                         "Diffusion left it 2026-12-07 when the SD 3 split-build run confirmed)")
        for p in v["plan"]:
            self.assertTrue(p["title"] and p["about"] and p["how"], p)
        missing = {w["id"] for w in catalog.workflows() if catalog.workflow_file_state(w) == "missing"}
        self.assertTrue(any(r["scope"] == "kinds" and r["key"] == "pixelate" for r in v["pending"]),
                        "the pixelate kind is a check to run")
        for r in v["pending"]:
            self.assertTrue(r["title"] and r["how"], r)
            # A workflow row's second line is its model spec, which rides under
            # Details as `specs`; every other row carries its words in `about`.
            self.assertTrue(r["about"] or r.get("specs"), r)
            self.assertIn(r["scope"], ("workflows", "actions", "kinds"))
            if r["scope"] == "workflows":
                self.assertNotIn(r["key"], missing, "a workflow with no saved file is Missing, not a check to run")
        # Missing is surfaced, not dropped: every unmarked workflow with no
        # saved file is named in `missing` (and counted in the total above),
        # so the screen never claims a group complete while a setup is absent.
        self.assertEqual({r["key"] for r in v["missing"]}, missing)
        for r in v["missing"]:
            self.assertTrue(r["title"] and r["how"], r)
            self.assertEqual(r["scope"], "workflows")

    def test_confirming_a_check_drops_it_and_moves_the_count_and_the_build_list(self):
        v = self._verify()
        row = v["pending"][0]
        code, out = self.w.call("POST", "/status", {"scope": row["scope"], "key": row["key"], "state": "working"})
        self.assertEqual(code, 200, out)
        again = self._verify()
        self.assertEqual(again["checked"], 1)
        self.assertEqual(again["total"], v["total"])
        self.assertEqual(len(again["pending"]), len(v["pending"]) - 1)
        self.assertNotIn(row["key"], [r["key"] for r in again["pending"]])
        code, build = self.w.call("GET", "/build")
        self.assertEqual(code, 200, build)
        self.assertEqual(build["counts"]["working"], 1)

    def test_payload_carries_group_progress_and_row_notes(self):
        # The Verify screen's summaries and row prose ride the payload (#509):
        # each group's marked/total, counted over the same sets the rows come
        # from, and each row's one special thing as its note.
        v = self._verify()
        groups = v["groups"]
        self.assertEqual(sum(g["marked"] for g in groups.values()), v["checked"])
        self.assertEqual(sum(g["total"] for g in groups.values()), v["total"])
        for r in v["pending"]:
            self.assertIn("note", r)
            g = groups[r["group"]]
            self.assertEqual(g["total"] - g["marked"],
                             sum(1 for x in v["pending"] if x["group"] == r["group"])
                             + sum(1 for x in v["missing"] if x["group"] == r["group"]), r)
            if r["scope"] == "workflows":
                self.assertEqual("LoRA" in r["note"], "LoRA" in r["how"], r)
            if r["scope"] == "actions":
                self.assertEqual(r["how"].startswith("Not set up yet"), bool(r["note"]), r)
        row = v["pending"][0]
        code, out = self.w.call("POST", "/status", {"scope": row["scope"], "key": row["key"], "state": "working"})
        self.assertEqual(code, 200, out)
        again = self._verify()
        self.assertEqual(again["groups"][row["group"]]["marked"], groups[row["group"]]["marked"] + 1)
        self.assertEqual(again["groups"][row["group"]]["total"], groups[row["group"]]["total"])

    def test_a_workflow_whose_file_goes_missing_is_counted_and_named_not_dropped(self):
        # The defect in #1331: verify() skipped a missing workflow before
        # both the row append and the counts, so the totals could read
        # fully marked while a setup was absent. Force one pending
        # workflow's file missing and hold the payload against the
        # unforced one: same total, same checked, the row moves from
        # pending to missing, and its group total does not move.
        from depthdriver.core import catalog

        v = self._verify()
        row = next(r for r in v["pending"] if r["scope"] == "workflows")
        real_state = catalog.workflow_file_state

        def forced(w):
            return "missing" if w["id"] == row["key"] else real_state(w)

        with mock.patch.object(catalog, "workflow_file_state", forced):
            gone = self._verify()
        self.assertEqual(gone["total"], v["total"])
        self.assertEqual(gone["checked"], v["checked"])
        self.assertEqual(len(gone["pending"]), len(v["pending"]) - 1)
        self.assertNotIn(row["key"], [r["key"] for r in gone["pending"]])
        self.assertEqual({r["key"] for r in gone["missing"]},
                         {r["key"] for r in v["missing"]} | {row["key"]})
        moved = next(r for r in gone["missing"] if r["key"] == row["key"])
        self.assertEqual(moved["title"], row["title"])
        self.assertEqual(moved["group"], row["group"])
        self.assertTrue(moved["how"])
        self.assertEqual(gone["groups"][row["group"]], v["groups"][row["group"]])

    def test_a_broken_mark_leaves_the_list_too(self):
        from depthdriver.core import catalog

        v = self._verify()
        row = next(r for r in v["pending"] if r["scope"] == "workflows")
        code, out = self.w.call("POST", "/status", {"scope": "workflows", "key": row["key"], "state": "broken",
                                                    "note": "it made nothing"})
        self.assertEqual(code, 200, out)
        again = self._verify()
        self.assertEqual(again["checked"], 1)
        self.assertNotIn(row["key"], [r["key"] for r in again["pending"]])
        code, build = self.w.call("GET", "/build")
        self.assertEqual(build["counts"]["broken"], 1)
        self.assertEqual(build["sections"][0]["rows"][0]["key"], row["key"])

    def test_pending_verification_plan_items_join_the_list(self):
        from unittest import mock

        from depthdriver.core import roadmap

        # The plan list reads design/roadmap.yaml through core.roadmap
        # since issue #588 (it read spec.yaml through buildlist before);
        # the fake source rides the reader's source() seam.
        fake = {"milestones": {"M3": "x"},
                "items": [{"id": "try-this", "title": "Try this", "needs": "gpu", "status": "pending-verification",
                           "want": "Run it on a real card and see.", "milestone": "M3"}]}
        with mock.patch.object(roadmap, "source", lambda: fake):
            v = self._verify()
        self.assertEqual(len(v["plan"]), 1)
        self.assertEqual(v["plan"][0]["title"], "Try this")
        self.assertIn("real hardware", v["plan"][0]["how"])


class Feedback(GameCase):
    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.w = Walk(make_api(self.game, True))

    def _file(self, api=None, **body):
        w = api or self.w
        code, out = w.call("POST", "/feedback", {"kind": "gap", "words": "the picker shows the wrong fit word",
                                                 "location": {"route": "/verify"}, **body})
        self.assertEqual(code, 200, out)
        return out["report"]

    def test_filing_a_gap_saves_a_file_and_lists_it_newest_first(self):
        first = self._file()
        self.assertEqual(first["schema"], "dd.feedback/1")
        self.assertEqual(first["kind"], "gap")
        self.assertEqual(first["state"], "new")
        self.assertEqual(first["where"], "Verify")
        self.assertTrue(first["simulated"])
        self.assertEqual(first["game"], "Minigame")
        self.assertNotEqual(first.get("by"), "None", "an unset name must stay unset, not the word None")
        path = self.root / "depthdriver/wip/_sim/feedback" / f"{first['at'][:10]}-{first['id']}.json"
        self.assertTrue(path.is_file(), "practice report was not saved under _sim/feedback")
        self.assertFalse((self.root / "depthdriver/feedback").exists(), "practice report leaked into the real folder")
        second = self._file(kind="bug", words="it crashed")
        self.assertGreater(second["filed_at"], first["filed_at"])
        code, out = self.w.call("GET", "/feedback")
        self.assertEqual(code, 200, out)
        self.assertEqual(out["new"], 2)
        self.assertEqual([r["id"] for r in out["reports"]], [second["id"], first["id"]])

    def test_two_reports_filed_on_one_clock_tick_list_newest_first(self):
        from datetime import datetime, timedelta, timezone

        from depthdriver.studio import feedback as fb

        frozen = datetime(2026, 6, 15, 12, 0, 0, tzinfo=timezone(timedelta(hours=-5)))
        minute = frozen.isoformat(timespec="minutes")
        saved = fb._last_filed_at
        fb._last_filed_at = ""
        try:
            with mock.patch.object(fb, "_now", return_value=frozen):
                first = self._file()
                second = self._file(kind="bug", words="it crashed")
        finally:
            fb._last_filed_at = saved
        self.assertEqual(first["at"], minute)
        self.assertEqual(second["at"], minute)
        self.assertNotEqual(first["at"], first["filed_at"])
        self.assertEqual(second["filed_at"],
                         (frozen + timedelta(microseconds=1)).isoformat(timespec="microseconds"))
        folder = self.w.api.b.feedback_dir()
        older = folder / f"{minute[:10]}-{first['id']}.json"
        newer = folder / f"{minute[:10]}-{second['id']}.json"
        # Identical write times, then the older file touched later: mtime must not win.
        os.utime(older, (1_700_000_100, 1_700_000_100))
        os.utime(newer, (1_700_000_100, 1_700_000_100))
        code, out = self.w.call("GET", "/feedback")
        self.assertEqual(code, 200, out)
        self.assertEqual([r["id"] for r in out["reports"]], [second["id"], first["id"]])
        os.utime(older, (1_700_000_500, 1_700_000_500))
        code, out = self.w.call("GET", "/feedback")
        self.assertEqual([r["id"] for r in out["reports"]], [second["id"], first["id"]])

    def test_same_minute_order_follows_the_stored_stamp_when_mtimes_tie(self):
        minute = "2026-06-15T12:00-05:00"
        later = "2026-06-15T12:01-05:00"
        # Ids and write times run opposite the filing order. Only the stored
        # stamp (or, with no stamp, the display minute) can produce this list.
        specs = [
            ("ffffffff", minute, "2026-06-15T12:00:01.000000-05:00", 400),
            ("00000000", minute, "2026-06-15T12:00:03.000000-05:00", 100),
            ("88888888", minute, "2026-06-15T12:00:02.000000-05:00", 200),
            ("bbbbbbbb", later, None, 50),
            ("aaaaaaaa", minute, None, 500),
        ]
        folder = self.w.api.b.feedback_dir()
        folder.mkdir(parents=True, exist_ok=True)
        for rid, at, filed_at, mtime in specs:
            record = {"schema": "dd.feedback/1", "id": rid, "kind": "gap", "words": "a report",
                      "at": at, "state": "new"}
            if filed_at is not None:
                record["filed_at"] = filed_at
            path = folder / f"{at[:10]}-{rid}.json"
            path.write_text(json.dumps(record) + "\n", encoding="utf-8")
            os.utime(path, (mtime, mtime))
        want = ["bbbbbbbb", "00000000", "88888888", "ffffffff", "aaaaaaaa"]
        code, out = self.w.call("GET", "/feedback")
        self.assertEqual(code, 200, out)
        self.assertEqual([r["id"] for r in out["reports"]], want)
        code, again = self.w.call("GET", "/feedback")
        self.assertEqual(code, 200, again)
        self.assertEqual([r["id"] for r in again["reports"]], want)

    def test_location_line_names_the_subject_step_and_action(self):
        code, out = self.w.call("POST", "/subjects", {"type": "hero", "name": "Hero", "id": "hero-1"})
        self.assertEqual(code, 200, out)
        report = self._file(location={"route": "/s/hero-1/step/body/do/generate", "subject_id": "hero-1",
                                     "step_id": "body", "action": "generate"})
        self.assertEqual(report["where"], "Hero › Body › Make pictures")

    def test_bad_reports_are_refused_in_plain_words(self):
        code, out = self.w.call("POST", "/subjects", {"type": "hero", "name": "Hero", "id": "hero-1"})
        self.assertEqual(code, 200, out)
        for body, why in (
                ({"kind": "rant", "words": "x"}, "unknown kind"),
                ({"kind": "gap", "words": "   "}, "empty words"),
                ({"kind": "gap", "words": "x" * 2001}, "words over the cap"),
                ({"kind": "gap", "words": "x", "location": {"subject_id": "nobody"}}, "unknown subject"),
                ({"kind": "gap", "words": "x", "location": {"subject_id": "hero-1", "step_id": "nope"}},
                 "unknown step")):
            code, out = self.w.call("POST", "/feedback", {"location": {"route": "/verify"}, **body})
            self.assertEqual(code, 400, (why, out))
            self.assertIn("error", out)

    def test_mark_seen_sticks_and_unknown_reports_404(self):
        report = self._file()
        code, out = self.w.call("POST", f"/feedback/{report['id']}/seen", {"by": "Vira"})
        self.assertEqual(code, 200, out)
        self.assertEqual(out["report"]["state"], "seen")
        self.assertEqual(out["report"]["seen_by"], "Vira")
        self.assertTrue(out["report"]["seen_at"])
        self.assertEqual(out["report"]["filed_at"], report["filed_at"])
        code, out = self.w.call("GET", "/feedback")
        self.assertEqual(out["new"], 0)
        self.assertEqual(out["reports"][0]["state"], "seen")
        code, out = self.w.call("POST", "/feedback/01234567/seen", {})
        self.assertEqual(code, 404, out)

    def test_practice_and_real_reports_never_mix(self):
        practice = self._file()
        real = Walk(make_api(self.game, False))
        code, out = real.call("POST", "/feedback", {"kind": "feedback", "words": "a real-mode idea",
                                                    "location": {"route": "/verify"}})
        self.assertEqual(code, 200, out)
        real_report = out["report"]
        self.assertFalse(real_report["simulated"])
        self.assertTrue((self.root / "depthdriver/feedback" / f"{real_report['at'][:10]}-{real_report['id']}.json").is_file())
        code, out = self.w.call("GET", "/feedback")
        self.assertEqual([r["id"] for r in out["reports"]], [practice["id"]])
        code, out = real.call("GET", "/feedback")
        self.assertEqual([r["id"] for r in out["reports"]], [real_report["id"]])

    def test_verify_screen_counts_new_reports(self):
        code, out = self.w.call("GET", "/verify")
        self.assertEqual(out["new_reports"], 0)
        self._file()
        code, out = self.w.call("GET", "/verify")
        self.assertEqual(out["new_reports"], 1)

    def _miss(self, trait="arms straight out", **body):
        code, out = self.w.call("POST", "/feedback", {"kind": "checker-miss", "trait": trait,
                                                      "words": "the arms are bent, not straight out",
                                                      "location": {"route": "/verify"}, **body})
        self.assertEqual(code, 200, out)
        return out["report"]

    def test_checker_miss_files_trait_and_what_the_checker_said(self):
        report = self._miss(checker_said="passed: arms look straight")
        self.assertEqual(report["kind"], "checker-miss")
        self.assertEqual(report["trait"], "arms straight out")
        self.assertEqual(report["checker_said"], "passed: arms look straight")
        self.assertEqual(report["state"], "new")

    def test_checker_miss_names_the_picture_in_the_location_line(self):
        from PIL import Image

        from depthdriver.core.jobs import Job

        code, out = self.w.call("POST", "/subjects", {"type": "hero", "name": "Hero", "id": "hero-1"})
        self.assertEqual(code, 200, out)
        pic = self.w.api.b.wip() / "gen" / "hero-1-body.png"
        pic.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGBA", (64, 64), (40, 160, 200, 255)).save(pic)
        self.w.api.b.register("hero-1", [pic], Job("generate", "hero-1", {}, gpu=False, simulated=True), {})
        report = self._miss(location={"route": "/s/hero-1/step/body", "subject_id": "hero-1",
                                      "step_id": "body", "image": self.w.api.b.rel(pic)})
        # The picture is recorded on the report (location.image); the where line stays
        # plain words, with no file name on screen.
        self.assertEqual(report["where"], "Hero › Body")
        self.assertEqual(report["location"]["image"], self.w.api.b.rel(pic))

    def test_checker_miss_without_a_trait_is_refused_in_plain_words(self):
        code, out = self.w.call("POST", "/subjects", {"type": "hero", "name": "Hero", "id": "hero-1"})
        self.assertEqual(code, 200, out)
        for body, why in (
                ({"kind": "checker-miss", "words": "x"}, "no trait"),
                ({"kind": "checker-miss", "trait": "   ", "words": "x"}, "blank trait"),
                ({"kind": "checker-miss", "trait": "x" * 201, "words": "x"}, "trait over the cap"),
                ({"kind": "checker-miss", "trait": "arms", "words": "x",
                  "location": {"subject_id": "hero-1", "image": "depthdriver/wip/gen/nope.png"}},
                 "unknown picture")):
            code, out = self.w.call("POST", "/feedback", {"location": {"route": "/verify"}, **body})
            self.assertEqual(code, 400, (why, out))
            self.assertIn("error", out)

    def test_checker_misses_are_counted_per_trait(self):
        self._miss(trait="arms straight out")
        self._miss(trait="arms straight out")
        self._miss(trait="feet apart")
        self._miss(trait="not listed")
        self._file(kind="gap")  # a plain gap is not a miss and must not count
        code, out = self.w.call("GET", "/feedback")
        self.assertEqual(code, 200, out)
        self.assertEqual(out["checker_misses"], [
            {"trait": "arms straight out", "count": 2},
            {"trait": "feet apart", "count": 1},
            {"trait": "not listed", "count": 1},
        ])

    def test_checker_miss_never_changes_a_mark(self):
        code, before = self.w.call("GET", "/status")
        self.assertEqual(code, 200, before)
        self._miss()
        code, after = self.w.call("GET", "/status")
        self.assertEqual(code, 200, after)
        self.assertEqual(after["marks"], before["marks"])


class RealPictureChecks(GameCase):
    """The M4 picture checks in real mode: review, correct, tune and reference run
    on the review/tune drivers over a fake ComfyUI that answers vision asks."""

    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.api = make_api(self.game, False)
        self.fake = ReviewComfy()
        self.api.b.comfy_client = self.fake
        self.w = Walk(self.api, "real")

    def _hero_on_body(self):
        self.w.call("POST", "/subjects", {"type": "hero", "name": "Hero"})
        for row in self.w.subject("hero")["steps"]:
            if row["id"] == "body":
                break
            if row["fields"]:
                self.w.fill("hero", row)
            self.w.finish("hero", row["id"])

    def _picture(self, name="hero-start.png", shift=0):
        path = figure(self.api.b.wip() / "gen" / name, shift=shift)
        return self.api.b.rel(path)

    def test_review_runs_and_writes_the_review_file(self):
        self._hero_on_body()
        pic = self._picture()
        job = self.w.run("hero", "review", "body", {"image": pic, "role": "isolated"})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(job["result"]["verdict"], "pass")
        self.assertEqual(job["result"]["failed"], [])
        review = self.root / job["result"]["review"]
        self.assertTrue(review.is_file(), job)
        doc = self.api.b.store.load("hero")
        rows = self.api.b.reviews(doc)
        self.assertEqual([r["verdict"] for r in rows], ["pass"])

    def _run_check(self, sid, cmd, step, args):
        """Run a picture-check job: a failing check ends the job as "failed" with the
        result attached (the job system's reading of ok=False), which is the outcome
        under test — not a job error."""
        code, job = self.w.call("POST", "/jobs", {"cmd": cmd, "subject": sid, "step": step,
                                                  "args": args, "ack_soft": True})
        self.assertEqual(code, 200, job)
        end = time.time() + 30
        while time.time() < end:
            job = self.w.call("GET", f"/jobs/{job['id']}")[1]
            if job.get("status") not in ("queued", "running"):
                break
            time.sleep(0.02)
        self.assertIn(job.get("status"), ("done", "failed"), job)
        return job

    def test_review_fail_is_a_result_not_a_job_error(self):
        self._hero_on_body()
        pic = self._picture()
        self.fake.fail = {"hero-start": {"magenta"}}
        job = self._run_check("hero", "review", "body", {"image": pic, "role": "isolated"})
        self.assertIsNone(job["error"], job)
        self.assertFalse(job["result"]["ok"])
        self.assertEqual(job["result"]["verdict"], "fail")
        self.assertEqual(job["result"]["failed"], ["magenta"])

    def test_correct_patches_the_workflow_prompt(self):
        self._hero_on_body()
        pic = self._picture()
        self.fake.fail = {"hero-start": {"magenta"}}
        job = self._run_check("hero", "review", "body", {"image": pic, "role": "isolated"})
        wf = self.api.b.wip() / "gen" / "still-wf.json"
        wf.write_text(json.dumps({"nodes": [
            {"id": 1, "type": "CLIPTextEncode", "title": "DD:prompt",
             "properties": {"dd_widgets": ["text"], "dd_inputs": {"DD:prompt": "text"}},
             "widgets_values": ["A hero."]},
            {"id": 2, "type": "CLIPTextEncode", "title": "DD:negative",
             "properties": {"dd_widgets": ["text"], "dd_inputs": {"DD:negative": "text"}},
             "widgets_values": ["blurry"]},
        ]}), encoding="utf-8")
        # Correct is offered on no fixture step, so it runs subject-less here —
        # its catalog entry makes the subject optional for exactly this use.
        code, job = self.w.call("POST", "/jobs", {"cmd": "correct",
                                                  "args": {"from": job["result"]["review"], "role": "isolated",
                                                           "workflow": self.api.b.rel(wf)}})
        self.assertEqual(code, 200, job)
        end = time.time() + 30
        while time.time() < end:
            job = self.w.call("GET", f"/jobs/{job['id']}")[1]
            if job.get("status") not in ("queued", "running"):
                break
            time.sleep(0.02)
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(job["result"]["action"], "prompt")
        out = json.loads((self.root / job["result"]["out"]).read_text(encoding="utf-8"))
        texts = {n["title"]: n["widgets_values"][0] for n in out["nodes"]}
        self.assertEqual(texts["DD:prompt"], "A hero. A flat magenta background.")
        self.assertIn("scenery", texts["DD:negative"])

    def test_tune_edits_until_it_passes_and_reports_source_drift(self):
        # Tune reads the step's recipe in real mode; the fixture hero has none,
        # so this game copy gets one before the backend is built over it.
        recipe = self.root / "depthdriver" / "recipes" / "hero" / "body.yaml"
        recipe.parent.mkdir(parents=True, exist_ok=True)
        recipe.write_text("schema: dd.recipe/1\nrole: isolated\nprompt: A hero, full body.\n"
                          "negative: extra people\nmodel: null\n", encoding="utf-8")
        self.api = make_api(load_game(self.root), False)
        self.api.b.comfy_client = self.fake
        self.w = Walk(self.api, "real")
        self._hero_on_body()
        pic = self._picture()
        self.fake.fail = {"turn-0": {"magenta"}}
        job = self.w.run("hero", "tune", "body", {"image": pic, "role": "isolated", "turns": 2})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(job["result"]["status"], "pass")
        self.assertEqual(job["result"]["turns"], 1)
        self.assertEqual(len(job["result"]["added"]), 1)
        self.assertTrue(any("further right" in line for line in job["result"]["match"]), job["result"])
        report = json.loads((self.root / job["result"]["review"]).read_text(encoding="utf-8"))
        self.assertEqual(report["schema"], "dd.tune/1")

    def test_reference_keeps_what_the_picture_shows(self):
        import base64

        self.w.call("POST", "/subjects", {"type": "hero", "name": "Hero"})
        raw = figure(self.root / "ref-src.png")
        code, out = self.w.call("POST", "/subjects/hero/reference",
                                {"kind": "upload", "filename": "ref.png",
                                 "data": base64.b64encode(raw.read_bytes()).decode()})
        self.assertEqual(code, 200, out)
        job = self.w.run("hero", "reference", "start", {})
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(job["result"]["description"], "One figure, full body, facing the camera.")
        self.assertEqual(job["result"]["traits"], ["dark hair"])
        doc = self.api.b.store.load("hero")
        self.assertEqual(doc["studio"]["reference"]["ingest"]["base"], ["upright, arms at its sides"])


class AskPictures(GameCase):
    """The single-job view carries the job's pictures and their check reviews,
    so the \"Did that work?\" sheet can show them (PR #38)."""

    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.w = Walk(make_api(self.game, True))

    def _walk_to(self, sid, step):
        for row in self.w.subject(sid)["steps"]:
            if row["id"] == step:
                break
            if row["fields"]:
                self.w.fill(sid, row)
            code, out = self.w.call("POST", f"/subjects/{sid}/steps/{row['id']}", {"action": "finish"})
            self.assertEqual(code, 200, (row["id"], out))

    def _run(self, sid, cmd, step, args):
        # Like Walk.run, but a review may end "failed" — the review file is still
        # written, and that is the interesting case for the sheet.
        code, job = self.w.call("POST", "/jobs", {"cmd": cmd, "subject": sid, "step": step,
                                                 "args": args, "ack_soft": True})
        self.assertEqual(code, 200, job)
        end = time.time() + 30
        while time.time() < end:
            job = self.w.call("GET", f"/jobs/{job['id']}")[1]
            if job.get("status") not in ("queued", "running"):
                break
            time.sleep(0.02)
        self.assertIn(job.get("status"), ("done", "failed"), job)
        return job

    def _picture(self, sid="ask-hero"):
        code, out = self.w.call("POST", "/subjects", {"type": "hero", "name": "Ask Hero", "id": sid})
        self.assertEqual(code, 200, out)
        self._walk_to(sid, "body")
        job = self._run(sid, "generate", "body", {"count": 1})
        self.assertEqual(job["status"], "done", job)
        code, view = self.w.call("GET", f"/jobs/{job['id']}")
        self.assertEqual(code, 200, view)
        return view["pictures"][0]["path"]

    def test_generate_job_view_names_its_pictures_with_no_review_yet(self):
        pic = self._picture()
        code, out = self.w.call("GET", "/jobs")
        self.assertEqual(code, 200, out)
        job = next(j for j in out["jobs"] if j["cmd"] == "generate")
        code, view = self.w.call("GET", f"/jobs/{job['id']}")
        self.assertEqual(code, 200, view)
        self.assertEqual(len(view["pictures"]), 1, view)
        self.assertEqual(view["pictures"][0]["path"], pic)
        self.assertEqual(view["pictures"][0]["checks"], [])
        self.assertEqual(view["pictures"][0]["clauses"], {})

    def test_job_view_pictures_carry_their_judgement_state(self):
        # §7.13: the job screen counts what is left to judge from the
        # payload — a picture starts pending, and judging it on the
        # picture screen moves the state the job view reports (#518).
        pic = self._picture()
        code, out = self.w.call("GET", "/jobs")
        job = next(j for j in out["jobs"] if j["cmd"] == "generate")
        code, view = self.w.call("GET", f"/jobs/{job['id']}")
        self.assertEqual(view["pictures"][0]["state"], "pending", view["pictures"])
        code, out = self.w.call("POST", "/subjects/ask-hero/stills", {"path": pic, "state": "approved"})
        self.assertEqual(code, 200, out)
        code, view = self.w.call("GET", f"/jobs/{job['id']}")
        self.assertEqual(view["pictures"][0]["state"], "approved", view["pictures"])

    def test_review_job_view_carries_the_picture_and_its_checklist(self):
        pic = self._picture()
        job = self._run("ask-hero", "review", "body", {"image": pic, "role": "isolated"})
        code, view = self.w.call("GET", f"/jobs/{job['id']}")
        self.assertEqual(code, 200, view)
        self.assertEqual(len(view["pictures"]), 1, view)
        self.assertEqual(view["pictures"][0]["path"], pic)
        self.assertEqual([c["id"] for c in view["pictures"][0]["checks"]],
                         ["one_thing", "magenta", "no_text", "no_border", "facing", "scale", "attachment"])
        self.assertTrue(view["pictures"][0]["notProven"])

    def test_jobs_list_stays_light(self):
        self._picture()
        code, out = self.w.call("GET", "/jobs")
        self.assertEqual(code, 200, out)
        self.assertTrue(out["jobs"])
        self.assertNotIn("pictures", out["jobs"][0], "the list must not carry every job's pictures")

    def test_a_miss_filed_from_the_job_view_traits_counts_and_changes_no_mark(self):
        pic = self._picture()
        job = self._run("ask-hero", "review", "body", {"image": pic, "role": "isolated"})
        code, view = self.w.call("GET", f"/jobs/{job['id']}")
        self.assertEqual(code, 200, view)
        trait = view["pictures"][0]["checks"][0]["id"]
        code, before = self.w.call("GET", "/status")
        self.assertEqual(code, 200, before)
        code, out = self.w.call("POST", "/feedback", {
            "kind": "checker-miss", "trait": trait, "checker_said": "passed",
            "words": "the arms are bent, not straight out",
            "location": {"route": "/s/ask-hero/step/body", "subject_id": "ask-hero",
                         "step_id": "body", "image": pic}})
        self.assertEqual(code, 200, out)
        code, after = self.w.call("GET", "/status")
        self.assertEqual(code, 200, after)
        self.assertEqual(after["marks"], before["marks"], "filing a miss changed a mark")
        code, out = self.w.call("GET", "/feedback")
        # The count keeps the filed trait and adds the checklist's plain words for it.
        self.assertEqual(out["checker_misses"], [{"trait": trait, "label": "Exactly one subject", "count": 1}])


class JobRegistry(unittest.TestCase):
    def test_concurrent_saves_leave_one_good_file(self):
        """Two jobs finishing at once used to race in Registry.save: both wrote
        the same jobs.tmp, and the second replace found the file already moved.
        Saves now run one at a time."""
        import shutil
        import tempfile
        import threading
        import time

        from depthdriver.core.jobs import Job, Registry

        tmp = tempfile.mkdtemp()
        try:
            reg = Registry(Path(tmp) / "jobs.json")

            def run_one():
                job = Job("generate", "hero-1", {}, gpu=False, simulated=True)
                reg.start(job, lambda j: {"ok": True})

            threads = [threading.Thread(target=run_one) for _ in range(8)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            end = time.time() + 10
            while time.time() < end:
                rows = reg.rows()
                if len(rows) == 8 and all(r["status"] == "done" for r in rows):
                    break
                time.sleep(0.02)
            rows = reg.rows()
            self.assertEqual(len(rows), 8, rows)
            self.assertTrue(all(r["status"] == "done" for r in rows), rows)
            # One more save from this thread, so any job thread still finishing
            # its own save has finished before the file is read.
            reg.save()
            saved = json.loads((Path(tmp) / "jobs.json").read_text(encoding="utf-8"))
            self.assertEqual(len(saved["jobs"]), 8)
        finally:
            # A job thread may still be writing as the test ends; ignore a
            # straggler so cleanup never fails the test for it.
            shutil.rmtree(tmp, ignore_errors=True)

    def _finished_job(self, reg, result):
        import time

        from depthdriver.core.jobs import Job

        job = Job("body", "hero-1", {}, gpu=False, simulated=True)
        reg.start(job, lambda j: result)
        end = time.time() + 10
        while time.time() < end and job.finished is None:
            time.sleep(0.02)
        self.assertIsNotNone(job.finished)
        return job

    def test_a_failed_jobs_reason_is_recorded_on_the_job(self):
        """Issue #462: the build/check jobs carry their failure reason as
        the result's `reason` (a body build's last try says why nothing
        was kept) — the registry lifts it onto job.error, the field a
        job's readers (the studio page, the smoke sweep) actually read,
        and the jobs file keeps it after the run is gone."""
        import shutil
        import tempfile

        from depthdriver.core.jobs import Registry

        tmp = tempfile.mkdtemp()
        try:
            reg = Registry(Path(tmp) / "jobs.json")
            job = self._finished_job(reg, {"ok": False,
                                           "reason": "planted: the mesh came back in two pieces"})
            self.assertEqual(job.status, "failed")
            self.assertEqual(job.error, "planted: the mesh came back in two pieces")
            reg.save()
            saved = json.loads((Path(tmp) / "jobs.json").read_text(encoding="utf-8"))
            row = next(r for r in saved["jobs"] if r["id"] == job.id)
            self.assertEqual(row["error"], "planted: the mesh came back in two pieces")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_a_failed_job_with_an_empty_reason_still_explains_itself(self):
        """A result that carries the reason field but leaves it empty
        must not leave the job blank: the job says in words that no
        reason was given, so a failed case never reads as a bare
        status with nothing behind it."""
        import shutil
        import tempfile

        from depthdriver.core.jobs import Registry

        tmp = tempfile.mkdtemp()
        try:
            reg = Registry(Path(tmp) / "jobs.json")
            job = self._finished_job(reg, {"ok": False, "reason": ""})
            self.assertEqual(job.status, "failed")
            self.assertEqual(job.error, "the job reported a failure without giving a reason")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_a_verdict_result_stays_error_free(self):
        """A review's fail is a verdict, not a job error (the design the
        API-level test of the same name states): a result carrying no
        reason field — it speaks through its verdict — keeps job.error
        None even though the job's status is failed."""
        import shutil
        import tempfile

        from depthdriver.core.jobs import Registry

        tmp = tempfile.mkdtemp()
        try:
            reg = Registry(Path(tmp) / "jobs.json")
            job = self._finished_job(reg, {"ok": False, "verdict": "fail", "failed": ["magenta"]})
            self.assertEqual(job.status, "failed")
            self.assertIsNone(job.error)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class Pin(unittest.TestCase):
    """The PIN gate (#713): part of the serving contract, pinned against
    the studio's one shell — the FastAPI shell. (Through the migration
    this suite ran against both shells, stdlib here and FastAPI in a
    PinFastAPI twin; the #756 cutover retired the stdlib shell and the
    twin with it.)"""

    def setUp(self):
        self.root = fresh_game()
        self.server = make_fastapi_server(load_game(self.root), host="127.0.0.1", port=0, simulate=True, pin="2468")
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.port = self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        cleanup(self.root)

    def req(self, method, path, body=None, cookie=None):
        c = HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Content-Type": "application/json"}
        if cookie:
            headers["Cookie"] = cookie
        c.request(method, path, json.dumps(body) if body is not None else None, headers)
        r = c.getresponse()
        data = r.read()
        return r.status, r.getheader("Set-Cookie"), data

    def test_pin_flow(self):
        status, _, data = self.req("GET", "/api/studio/info")
        self.assertEqual(status, 401)
        self.assertTrue(json.loads(data)["pin_required"])
        # the page itself stays open: the root redirects into the
        # app, and the app's entry page answers without the PIN
        self.assertEqual(self.req("GET", "/")[0], 301)
        self.assertEqual(self.req("GET", "/app/")[0], 200)
        self.assertEqual(self.req("POST", "/api/studio/login", {"pin": "0000"})[0], 401)
        status, cookie, _ = self.req("POST", "/api/studio/login", {"pin": "2468"})
        self.assertEqual(status, 200)
        jar = cookie.split(";")[0]
        status, _, data = self.req("GET", "/api/studio/info", cookie=jar)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data)["game"], "Minigame")
        self.assertEqual(self.req("GET", "/api/studio/info", cookie="dd_pin=forged")[0], 401)
        self.assertEqual(self.req("GET", "/api/studio/file?path=x", cookie="dd_pin=forged")[0], 401)


class LoginThrottle(unittest.TestCase):
    """The PIN login attempt limit's shape (#1842), read off the
    throttle directly with a clock the test moves by hand: when the
    pause engages, how it grows, that it is per address, and that a
    success clears the count."""

    def setUp(self):
        self.clock = [1000.0]
        self.throttle = _LoginThrottle(
            free_failures=3, first_wait=30, max_wait=100,
            now=lambda: self.clock[0])

    def fail(self, source="10.0.0.1", times=1):
        imposed = 0
        for _ in range(times):
            imposed = self.throttle.record_failure(source)
        return imposed

    def test_the_free_count_imposes_no_pause(self):
        self.assertEqual(self.fail(times=3), 0)
        self.assertEqual(self.throttle.wait_for("10.0.0.1"), 0)

    def test_past_the_free_count_the_pause_engages_and_grows_to_its_cap(self):
        self.assertEqual(self.fail(times=4), 30)
        self.assertEqual(self.throttle.wait_for("10.0.0.1"), 30)
        self.clock[0] += 31
        self.assertEqual(self.throttle.wait_for("10.0.0.1"), 0)
        self.assertEqual(self.fail(), 60)
        self.clock[0] += 61
        self.assertEqual(self.fail(), 100)  # 120, capped
        self.clock[0] += 101
        self.assertEqual(self.fail(), 100)  # still the cap, never past it

    def test_the_pause_is_per_address(self):
        """One address's guessing never pauses another's login: the
        owner's own address keeps its full free count throughout."""
        self.fail(times=4)
        self.assertEqual(self.throttle.wait_for("10.0.0.1"), 30)
        self.assertEqual(self.throttle.wait_for("10.0.0.2"), 0)
        self.assertEqual(self.throttle.record_failure("10.0.0.2"), 0)

    def test_a_success_clears_the_count(self):
        self.fail(times=4)
        self.clock[0] += 31
        self.throttle.record_success("10.0.0.1")
        self.assertEqual(self.throttle.failures("10.0.0.1"), 0)
        self.assertEqual(self.fail(times=3), 0)  # the free count starts over

    def test_wait_words(self):
        self.assertEqual(_wait_words(1), "1 second")
        self.assertEqual(_wait_words(30), "30 seconds")
        self.assertEqual(_wait_words(60), "1 minute")
        self.assertEqual(_wait_words(900), "15 minutes")


class PinAttemptLimit(unittest.TestCase):
    """The attempt limit on the wire (#1842): past the free count the
    login refuses — the right PIN included, unchecked — and names the
    wait; a success inside the limit clears the count and leaves the
    standing flow exactly as it was."""

    PIN = "2468"

    def setUp(self):
        self.root = fresh_game()

    def tearDown(self):
        cleanup(self.root)

    def boot(self, **limits):
        patcher = mock.patch.multiple(fastapi_server, **limits)
        patcher.start()
        self.addCleanup(patcher.stop)
        server = make_fastapi_server(load_game(self.root), host="127.0.0.1", port=0,
                                     simulate=True, pin=self.PIN)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_address[1]

    def login(self, port, pin):
        c = HTTPConnection("127.0.0.1", port, timeout=10)
        c.request("POST", "/api/studio/login", json.dumps({"pin": pin}),
                  {"Content-Type": "application/json"})
        r = c.getresponse()
        data = r.read()
        return r.status, r.getheader("Set-Cookie"), r.getheader("Retry-After"), data

    def test_the_limit_engages_and_refuses_even_the_right_pin(self):
        port = self.boot(LOGIN_FREE_FAILURES=3, LOGIN_FIRST_WAIT=30, LOGIN_MAX_WAIT=900)
        for _ in range(4):
            status, _, _, data = self.login(port, "0000")
            self.assertEqual(status, 401)
            self.assertEqual(json.loads(data)["error"], "That PIN is not right.")
        # The fourth failure imposed the pause: now even the right PIN
        # is refused, unchecked — no cookie is issued — and the refusal
        # names the wait it imposes.
        status, cookie, retry_after, data = self.login(port, self.PIN)
        self.assertEqual(status, 429)
        self.assertIsNone(cookie)
        self.assertEqual(retry_after, "30")
        payload = json.loads(data)
        self.assertTrue(payload["pin_required"])
        self.assertEqual(payload["retry_after"], 30)
        self.assertIn("30 seconds", payload["error"])
        # A wrong PIN knocks on the same refusal, not a fresh 401.
        self.assertEqual(self.login(port, "0000")[0], 429)

    def test_a_success_inside_the_limit_resets_the_count(self):
        port = self.boot(LOGIN_FREE_FAILURES=3, LOGIN_FIRST_WAIT=30, LOGIN_MAX_WAIT=900)
        self.assertEqual(self.login(port, "0000")[0], 401)
        self.assertEqual(self.login(port, "0000")[0], 401)
        status, cookie, _, _ = self.login(port, self.PIN)
        self.assertEqual(status, 200)
        self.assertIsNotNone(cookie)
        # The count started over with the success: three more wrong
        # PINs are plain 401s, and only the fourth imposes the pause.
        for _ in range(4):
            self.assertEqual(self.login(port, "0000")[0], 401)
        self.assertEqual(self.login(port, self.PIN)[0], 429)

    def test_the_pause_passing_lets_the_right_pin_in_again(self):
        port = self.boot(LOGIN_FREE_FAILURES=2, LOGIN_FIRST_WAIT=1, LOGIN_MAX_WAIT=60)
        for _ in range(3):
            self.assertEqual(self.login(port, "0000")[0], 401)
        self.assertEqual(self.login(port, self.PIN)[0], 429)
        time.sleep(1.2)
        status, cookie, _, _ = self.login(port, self.PIN)
        self.assertEqual(status, 200)
        self.assertIsNotNone(cookie)


class ChunkedBody(unittest.TestCase):
    """Request bodies sent chunked (#1844): a body with no
    Content-Length is read and handled like any other — never dropped
    for lacking the header (the old read answered as if every field
    were missing) — and the size cap is enforced on the bytes actually
    read, so a streamed body cannot slip past it either."""

    PIN = "2468"

    def setUp(self):
        self.root = fresh_game()
        self.server = make_fastapi_server(load_game(self.root), host="127.0.0.1", port=0,
                                          simulate=True, pin=self.PIN)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.port = self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        cleanup(self.root)

    def post(self, port, path, raw, chunked=False, cookie=None):
        c = HTTPConnection("127.0.0.1", port, timeout=10)
        headers = {"Content-Type": "application/json"}
        if cookie:
            headers["Cookie"] = cookie
        if chunked:
            # Several chunks and no Content-Length, the way a streaming
            # client (or a proxy that re-chunks) sends a body.
            pieces = [raw[i:i + 7] for i in range(0, len(raw), 7)] or [b""]
            c.request("POST", path, pieces, headers, encode_chunked=True)
        else:
            c.request("POST", path, raw, headers)
        r = c.getresponse()
        data = r.read()
        return r.status, r.getheader("Set-Cookie"), data

    def login_cookie(self, port):
        status, cookie, _ = self.post(port, "/api/studio/login",
                                      json.dumps({"pin": self.PIN}).encode())
        self.assertEqual(status, 200)
        return cookie.split(";")[0]

    def test_a_chunked_write_takes_effect_like_its_content_length_twin(self):
        cookie = self.login_cookie(self.port)
        body = json.dumps({"type": "coin", "name": "twinned"}).encode()
        status, _, data = self.post(self.port, "/api/studio/subjects", body, cookie=cookie)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data)["subject"]["id"], "twinned")
        body = json.dumps({"type": "coin", "name": "chunky"}).encode()
        status, _, data = self.post(self.port, "/api/studio/subjects", body,
                                    chunked=True, cookie=cookie)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data)["subject"]["id"], "chunky")

    def test_a_chunked_login_reads_the_pin(self):
        status, _, data = self.post(self.port, "/api/studio/login",
                                    json.dumps({"pin": "0000"}).encode(), chunked=True)
        self.assertEqual(status, 401)
        self.assertEqual(json.loads(data)["error"], "That PIN is not right.")
        status, cookie, _ = self.post(self.port, "/api/studio/login",
                                      json.dumps({"pin": self.PIN}).encode(), chunked=True)
        self.assertEqual(status, 200)
        self.assertIsNotNone(cookie)

    def test_a_chunked_body_that_is_not_json_gets_the_standing_400(self):
        status, _, data = self.post(self.port, "/api/studio/login", b"not json",
                                    chunked=True)
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(data)["error"], "body is not JSON")

    def test_a_streamed_body_over_the_cap_is_refused_like_a_declared_one(self):
        patcher = mock.patch.multiple(fastapi_server, MAX_BODY=64)
        patcher.start()
        self.addCleanup(patcher.stop)
        server = make_fastapi_server(load_game(self.root), host="127.0.0.1", port=0,
                                     simulate=True, pin=self.PIN)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        port = server.server_address[1]
        cookie = self.login_cookie(port)
        body = json.dumps({"type": "coin", "name": "x" * 200}).encode()
        status, _, data = self.post(port, "/api/studio/subjects", body, cookie=cookie)
        self.assertEqual(status, 413)
        self.assertEqual(json.loads(data)["error"], "request too large")
        status, _, data = self.post(port, "/api/studio/subjects", body,
                                    chunked=True, cookie=cookie)
        self.assertEqual(status, 413)
        self.assertEqual(json.loads(data)["error"], "request too large")

    def test_a_body_that_cannot_be_read_is_refused_in_plain_words(self):
        import asyncio

        app = fastapi_server.make_fastapi_app(load_game(self.root), simulate=True,
                                              pin=self.PIN)
        scope = {
            "type": "http", "http_version": "1.1", "method": "POST",
            "scheme": "http", "path": "/api/studio/login",
            "raw_path": b"/api/studio/login", "query_string": b"",
            "root_path": "", "client": ("127.0.0.1", 50000),
            "server": ("127.0.0.1", 80),
            "headers": [(b"host", b"127.0.0.1"),
                        (b"content-type", b"application/json")],
        }
        calls = []

        async def receive():
            if not calls:
                calls.append(1)
                return {"type": "http.request", "body": b'{"pin":', "more_body": True}
            raise RuntimeError("the connection broke mid-body")

        sent = []

        async def send(message):
            sent.append(message)

        asyncio.run(app(scope, receive, send))
        start = next(m for m in sent if m["type"] == "http.response.start")
        self.assertEqual(start["status"], 400)
        body = b"".join(m.get("body", b"") for m in sent
                        if m["type"] == "http.response.body")
        self.assertEqual(json.loads(body)["error"],
                         "the request body could not be read")


class OwnOrigin(unittest.TestCase):
    """The transport's boundary (#1841): the studio refuses requests that
    do not come from itself — a cross-site POST, an API post not sent as
    application/json, a Host header outside the served names — whether
    or not a PIN is set, while its own flows (the page, the SPA's calls,
    header-less tooling) answer exactly as before."""

    def setUp(self):
        self.root = fresh_game()
        self.server = make_fastapi_server(load_game(self.root), host="127.0.0.1", port=0, simulate=True)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.port = self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        cleanup(self.root)

    def req(self, method, path, body=None, headers=None):
        c = HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request(method, path, body, headers or {})
        r = c.getresponse()
        data = r.read()
        return r.status, data

    def req_headers(self, method, path, headers):
        c = HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request(method, path, None, headers)
        r = c.getresponse()
        r.read()
        return r.status, {k.lower(): v for k, v in r.getheaders()}

    def create(self, headers):
        return self.req("POST", "/api/studio/subjects",
                        json.dumps({"type": "hero", "name": "csrf probe"}), headers)

    def subject_names(self):
        status, data = self.req("GET", "/api/studio/subjects")
        self.assertEqual(status, 200)
        return [s["name"] for s in json.loads(data)["subjects"]]

    def test_cross_site_post_is_refused_and_writes_nothing(self):
        # The issue's repro shape: a no-cors fetch from any page — an
        # Origin that is not the studio's and a simple-request type.
        status, data = self.create({"Origin": "http://evil.example",
                                    "Content-Type": "text/plain"})
        self.assertEqual(status, 403)
        self.assertIn("did not come from this studio", json.loads(data)["error"])
        self.assertNotIn("csrf probe", self.subject_names())

    def test_cross_site_origin_is_refused_even_as_json(self):
        status, _ = self.create({"Origin": "http://evil.example",
                                 "Content-Type": "application/json"})
        self.assertEqual(status, 403)
        self.assertNotIn("csrf probe", self.subject_names())

    def test_cross_site_referer_is_refused_without_an_origin(self):
        status, _ = self.create({"Referer": "http://evil.example/page",
                                 "Content-Type": "application/json"})
        self.assertEqual(status, 403)
        self.assertNotIn("csrf probe", self.subject_names())

    def test_form_post_type_is_refused_and_writes_nothing(self):
        status, data = self.create({"Content-Type": "text/plain"})
        self.assertEqual(status, 415)
        self.assertIn("application/json", json.loads(data)["error"])
        self.assertNotIn("csrf probe", self.subject_names())

    def test_foreign_host_is_refused_on_reads_and_writes(self):
        status, data = self.req("GET", "/api/studio/subjects",
                                headers={"Host": "attacker.example:18877"})
        self.assertEqual(status, 403)
        self.assertIn("does not answer to", json.loads(data)["error"])
        # A refusal is still a studio answer: the contract's no-cache
        # stamp lands on it like on every other response.
        status, headers = self.req_headers("GET", "/api/studio/subjects",
                                           {"Host": "attacker.example"})
        self.assertEqual(status, 403)
        self.assertEqual(headers.get("cache-control"), "no-cache")
        status, _ = self.create({"Host": "attacker.example",
                                 "Content-Type": "application/json"})
        self.assertEqual(status, 403)
        self.assertNotIn("csrf probe", self.subject_names())

    def test_the_studios_own_flows_are_unchanged(self):
        self.assertEqual(self.req("GET", "/")[0], 301)  # the root redirects into the app
        self.assertEqual(self.req("GET", "/app/")[0], 200)  # the page itself
        own = f"http://127.0.0.1:{self.port}"
        status, _ = self.create({"Origin": own, "Content-Type": "application/json"})
        self.assertEqual(status, 200)  # the SPA's own call shape
        status, _ = self.req("POST", "/api/studio/subjects",
                             json.dumps({"type": "hero", "name": "tool made"}),
                             {"Content-Type": "application/json"})
        self.assertEqual(status, 200)  # no Origin at all: a tool, not a page
        self.assertEqual(self.subject_names().count("csrf probe"), 1)
        self.assertIn("tool made", self.subject_names())
        # Host named as the machine names itself, and as localhost, answer.
        import socket
        self.assertEqual(self.req("GET", "/api/studio/subjects",
                                  headers={"Host": f"{socket.gethostname()}:{self.port}"})[0], 200)
        self.assertEqual(self.req("GET", "/api/studio/subjects",
                                  headers={"Host": f"localhost:{self.port}"})[0], 200)

    def test_a_stalled_hostname_lookup_does_not_hold_startup(self):
        # #3011: known names answer while the lookup stalls, an unknown
        # name is refused once the grace runs out, and a name resolved
        # later is served from then on.
        import socket
        from unittest import mock
        from depthdriver.studio.fastapi_server import _ResolvedHosts
        release = threading.Event()
        timed_out = []
        real_addrinfo = socket.getaddrinfo

        def slow_fqdn():
            if not release.wait(8):
                timed_out.append(True)
            return "box.example"

        def addrinfo(host, *a, **k):
            return [] if host == socket.gethostname() else real_addrinfo(host, *a, **k)
        with mock.patch("socket.getfqdn", slow_fqdn), \
                mock.patch("socket.getaddrinfo", addrinfo), \
                mock.patch.object(_ResolvedHosts, "GRACE", 0.2):
            server = make_fastapi_server(load_game(self.root), host="127.0.0.1", port=0,
                                         simulate=True)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                port = server.server_address[1]

                def get(host):
                    c = HTTPConnection("127.0.0.1", port, timeout=10)
                    c.request("GET", "/api/studio/subjects", None, {"Host": host})
                    r = c.getresponse()
                    r.read()
                    return r.status
                self.assertEqual(get("127.0.0.1"), 200)
                self.assertEqual(get("attacker.example"), 403)
                self.assertEqual(timed_out, [])
                release.set()
                deadline = time.monotonic() + 5
                while get("box.example") != 200 and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertEqual(get("box.example"), 200)
                self.assertEqual(get("attacker.example"), 403)
            finally:
                release.set()
                server.shutdown()
                server.server_close()

    def test_the_boundary_holds_with_a_pin_set(self):
        server = make_fastapi_server(load_game(self.root), host="127.0.0.1", port=0,
                                     simulate=True, pin="2468")
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            port = server.server_address[1]
            c = HTTPConnection("127.0.0.1", port, timeout=10)
            c.request("GET", "/api/studio/subjects", None, {"Host": "attacker.example"})
            r = c.getresponse()
            r.read()
            self.assertEqual(r.status, 403)  # the boundary, before the PIN gate
        finally:
            server.shutdown()
            server.server_close()


class LivePush(unittest.TestCase):
    """Serving migration slice 3 (#755): the FastAPI shell's websocket at
    /api/studio/live pushes the live state — the jobs list, per-job views
    and the smoke watcher's state — as it changes. Parity is the point:
    every payload is Api's own read, so the state assembled from pushed
    messages must equal what polling the API returns. The PIN gate
    closes the channel without the cookie."""

    def setUp(self):
        self.root = fresh_game()
        self.server = make_fastapi_server(load_game(self.root), host="127.0.0.1", port=0,
                                          simulate=True, pin="")
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.port = self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        cleanup(self.root)

    def req(self, method, path, body=None, cookie=None):
        c = HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Content-Type": "application/json"}
        if cookie:
            headers["Cookie"] = cookie
        c.request(method, path, json.dumps(body) if body is not None else None, headers)
        r = c.getresponse()
        data = r.read()
        return r.status, json.loads(data) if data else {}

    def connect(self, cookie=None):
        from websockets.sync.client import connect as ws_connect
        headers = {"Cookie": cookie} if cookie else None
        return ws_connect(f"ws://127.0.0.1:{self.port}/api/studio/live",
                          additional_headers=headers, open_timeout=10)

    def test_snapshot_matches_the_polling_reads(self):
        with self.connect() as ws:
            snapshot = json.loads(ws.recv(timeout=10))
        self.assertEqual(snapshot["type"], "snapshot")
        _, jobs = self.req("GET", "/api/studio/jobs")
        self.assertEqual(snapshot["jobs"], jobs["jobs"])
        # Practice mode has no watcher; the pushed state is the API's read.
        self.assertIsNone(snapshot["watcher"])

    def test_pushed_job_views_reassemble_into_the_polling_view(self):
        # Walk the sim hero's chain to the Body step, as the page would:
        # finish Start, fill in Details, finish it — then a generate runs.
        self.assertEqual(self.req("POST", "/api/studio/subjects/sim-hero/steps/start",
                                  {"action": "finish"})[0], 200)
        self.assertEqual(self.req("POST", "/api/studio/subjects/sim-hero/sections/details",
                                  {"data": {"summary": "A hero for the live push test."}})[0], 200)
        self.assertEqual(self.req("POST", "/api/studio/subjects/sim-hero/steps/details",
                                  {"action": "finish"})[0], 200)
        with self.connect() as ws:
            self.assertEqual(json.loads(ws.recv(timeout=10))["type"], "snapshot")
            status, started = self.req("POST", "/api/studio/jobs",
                                       {"cmd": "generate", "subject": "sim-hero",
                                        "step": "body", "args": {}})
            self.assertEqual(status, 200)
            jid = started["id"]
            events, final, saw_list_change = [], None, False
            deadline = time.time() + 30
            while time.time() < deadline:
                msg = json.loads(ws.recv(timeout=10))
                if msg["type"] == "jobs" and any(r["id"] == jid for r in msg["jobs"]):
                    saw_list_change = True
                if msg["type"] == "job" and msg["job"]["id"] == jid:
                    events.extend(msg["job"]["events"])
                    if msg["job"]["status"] not in ("queued", "running"):
                        final = msg["job"]
                        break
            self.assertTrue(saw_list_change, "the jobs list change was never pushed")
            self.assertIsNotNone(final, "the job's finished view was never pushed")
            _, whole = self.req("GET", f"/api/studio/jobs/{jid}?since=0")
            self.assertEqual(events, whole["events"])
            for key in ("status", "result", "error", "stage", "pct", "last_seq"):
                self.assertEqual(final[key], whole[key], key)

    def test_the_pin_gate_closes_the_channel(self):
        self.server.shutdown()
        self.server.server_close()
        self.server = make_fastapi_server(load_game(self.root), host="127.0.0.1", port=0,
                                          simulate=True, pin="2468")
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.port = self.server.server_address[1]
        import websockets
        with self.assertRaises(Exception) as caught:
            with self.connect() as ws:
                ws.recv(timeout=10)
        closed = caught.exception
        code = getattr(closed, "code", None) or getattr(getattr(closed, "response", None), "status_code", None)
        self.assertEqual(code, 4401)
        # With the login cookie, the channel opens and snapshots.
        c = HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("POST", "/api/studio/login", json.dumps({"pin": "2468"}),
                  {"Content-Type": "application/json"})
        r = c.getresponse()
        r.read()
        jar = (r.getheader("Set-Cookie") or "").split(";")[0]
        with self.connect(cookie=jar) as ws:
            self.assertEqual(json.loads(ws.recv(timeout=10))["type"], "snapshot")

class ShellContract(unittest.TestCase):
    """The serving contract, pinned on the studio's one shell.

    Serving migration slices 1–3 (#713, #754, #755) proved the FastAPI
    shell a pure serving-layer substitution for the stdlib handler by
    running one matrix of requests against both shells and comparing
    the answers (status, content type, body). The #756 cutover retired
    the stdlib shell, and this suite — that matrix, converted — is the
    standing contract for the FastAPI shell alone. Where the comparison
    supplied the expected answer, the contract asserts it directly: the
    bytes on disk for the statics, Api.handle's own answers for the
    JSON surfaces (the shell is a pure serving layer over Api, so its
    HTTP answers must be Api's answers), and the recorded shapes for
    the PIN gate, the file routes' refusals and the error pages. The
    two divergences the parity suite named — the SPA fallback (#714)
    and info's live_push capability (#755) — are this shell's plain
    behaviour now, and are asserted as such."""

    def setUp(self):
        self.root = fresh_game()
        self.server = make_fastapi_server(load_game(self.root), host="127.0.0.1", port=0, simulate=True, pin="2468")
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.port = self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        cleanup(self.root)

    def req(self, method, path, body=None, cookie=None, headers=None, raw=None):
        c = HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Content-Type": "application/json"}
        if cookie:
            h["Cookie"] = cookie
        if headers:
            h.update(headers)
        payload = raw if raw is not None else (json.dumps(body) if body is not None else None)
        c.request(method, path, payload, h)
        r = c.getresponse()
        data = r.read()
        return r.status, {k.lower(): v for k, v in r.getheaders()}, data

    def one(self, method, path, **kw):
        """One request, with the contract's universal invariants asserted:
        every answer carries Cache-Control: no-cache, and its content
        type is the recorded one for its kind."""
        status, headers, data = self.req(method, path, **kw)
        self.assertEqual(headers.get("cache-control"), "no-cache", f"{method} {path}")
        return status, headers, data

    def api_answer(self, method, path, body=None):
        """What Api itself answers for the same ask, in-process: the
        shell's HTTP answer must be this answer, byte for byte."""
        status, payload = self.server.api.handle(method, path, body or {})
        return status, json.dumps(payload).encode("utf-8")

    def login_jar(self):
        status, headers, data = self.req("POST", "/api/studio/login", body={"pin": "2468"})
        self.assertEqual((status, data), (200, b'{"ok": true}'))
        jar = headers.get("set-cookie") or ""
        self.assertTrue(jar.startswith("dd_pin="), jar)
        for attr in ("Path=/", "HttpOnly", "SameSite=Strict", "Max-Age=2592000"):
            self.assertIn(attr, jar)
        return jar.split(";")[0]

    def test_static_files(self):
        """Since the cutover (#2477) the shell serves the SPA alone:
        the root redirects into the app, the app's own files serve
        under /app/, and every legacy address answers with the app's
        entry page — no legacy file exists to serve."""
        status, headers, _ = self.one("GET", "/")
        self.assertEqual((status, headers.get("location")), (301, "/app/"))
        for path, rel in (("/app/", "index.html"), ("/app/index.html", "index.html"),
                          ("/app/icon.svg", "icon.svg")):
            status, headers, data = self.one("GET", path)
            self.assertEqual((status, data), (200, (APP_DIST_DIR / rel).read_bytes()), path)
        index = (APP_DIST_DIR / "index.html").read_bytes()
        for path in ("/index.html", "/js/app.js", "/sw.js"):
            status, headers, data = self.one("GET", path)
            self.assertEqual((status, data), (200, index), path)
        # a directory address is never a listing of the bundle: an
        # address inside the bundle's own tree redirects to the app's
        # door, and a legacy directory answers with the entry page
        status, headers, _ = self.one("GET", "/assets/")
        self.assertEqual((status, headers.get("location")), (301, "/app/"))
        status, _, data = self.one("GET", "/js/")
        self.assertEqual((status, data), (200, index))
        # HEAD on an app file: the file's headers, no body
        status, headers, data = self.req("HEAD", "/app/icon.svg")
        self.assertEqual(status, 200)
        self.assertEqual(data, b"")
        self.assertEqual(int(headers["content-length"]),
                         len((APP_DIST_DIR / "icon.svg").read_bytes()))
        # an unmodified app file answers 304, no body
        status, _, data = self.req("GET", "/app/icon.svg",
                                   headers={"If-Modified-Since": "Wed, 01 Jan 2042 00:00:00 GMT"})
        self.assertEqual((status, data), (304, b""))

    def test_pin_gate_and_login(self):
        status, _, data = self.one("GET", "/api/studio/pin")
        self.assertEqual((status, json.loads(data)), (200, {"pin_required": True, "ok": False}))
        status, _, data = self.one("GET", "/api/studio/info")  # 401 before the gate
        self.assertEqual(status, 401)
        self.assertTrue(json.loads(data)["pin_required"])
        self.assertEqual(self.one("POST", "/api/studio/login", body={"pin": "0000"})[0], 401)
        jar = self.login_jar()
        status, _, data = self.req("GET", "/api/studio/info", cookie=jar)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data)["game"], "Minigame")

    def test_api_and_file_routes(self):
        jar = self.login_jar()
        # Unauthed: 401 precedes routing.
        self.assertEqual(self.one("GET", "/api/studio/nope")[0], 401)
        for path in ("/api/studio/nope",
                     "/api/studio/smoke-file?case=..--..&slot=latest&name=x.png"):
            status, _, _ = self.req("GET", path, cookie=jar)
            self.assertEqual(status, 404, path)
        # The file route carries the backend's own refusal.
        from depthdriver.studio.backend import ApiError
        with self.assertRaises(ApiError) as caught:
            self.server.api.b.resolve_file("x")
        status, headers, data = self.req("GET", "/api/studio/file?path=x", cookie=jar)
        self.assertEqual(status, caught.exception.status)
        self.assertEqual(headers.get("content-type"), "application/json")
        self.assertEqual(json.loads(data), {"error": caught.exception.message})
        # A malformed body is answered before the PIN is checked.
        status, _, data = self.one("POST", "/api/studio/info", raw=b"not json")
        self.assertEqual((status, json.loads(data)), (400, {"error": "body is not JSON"}))
        self.assertEqual(self.one("POST", "/api/studio/info", body={})[0], 401)  # well-formed, unauthed
        # A POST to a GET-only route: Api's own 404.
        status, _, data = self.req("POST", "/api/studio/info", body={}, cookie=jar)
        self.assertEqual((status, json.loads(data)["error"]),
                         (404, "no route POST /api/studio/info"))
        # Outside the API: the 404 page, and the 501 page for a bad method.
        status, headers, data = self.one("POST", "/")
        self.assertEqual(status, 404)
        self.assertTrue(headers.get("content-type", "").startswith("text/html"))
        self.assertIn(b"404", data)
        status, _, data = self.one("PUT", "/index.html")
        self.assertEqual(status, 501)
        self.assertIn(b"Unsupported method", data)

    def test_json_api_reads(self):
        """Slice 2 (#754): every JSON API surface is a FastAPI route of
        its own — one sweep of reads over the shared practice game. The
        shell is a pure serving layer over Api, so each answer must be
        Api.handle's own answer for the same ask, byte for byte —
        including the shapes the route table has no entry for (an extra
        segment, an out-of-alphabet id, a trailing slash), which keep
        Api's own 404."""
        jar = self.login_jar()
        _, _, data = self.req("GET", "/api/studio/subjects", cookie=jar)
        first = json.loads(data)["subjects"][0]
        sid, stype = first["id"], first["type"]
        reads = [
            "/api/studio/comfy", "/api/studio/prompts",
            "/api/studio/coverage", "/api/studio/subjects", "/api/studio/status",
            "/api/studio/scenarios", "/api/studio/scenarios/find?q=hero",
            "/api/studio/scenarios/nope", "/api/studio/build", "/api/studio/verify",
            "/api/studio/smoke", "/api/studio/bench", "/api/studio/hardware",
            "/api/studio/feedback", "/api/studio/jobs", "/api/studio/jobs/abcdef",
            "/api/studio/data", "/api/studio/data?type=hero", "/api/studio/data?name=zzz",
            f"/api/studio/data/{stype}/{sid}", f"/api/studio/data/{stype}/{sid}/graph",
            f"/api/studio/data/{stype}/{sid}/tags",
            f"/api/studio/data/{stype}/{sid}/tag-suggestions",
            "/api/studio/data/nope/nope", "/api/studio/data/nope/nope/graph",
            f"/api/studio/subjects/{sid}", f"/api/studio/subjects/{sid}/run-plan",
            f"/api/studio/subjects/{sid}/run-plan?step=body&cmd=generate",
            "/api/studio/subjects/nope", f"/api/studio/recipes/{stype}/body",
            "/api/studio/recipes/nope/nope",
            "/api/studio/data/hero/hero/extra", "/api/studio/data/HERO/hero",
            "/api/studio/info/", "/api/studio/subjects/",
        ]
        for path in reads:
            status, headers, data = self.one("GET", path, cookie=jar)
            self.assertEqual(headers.get("content-type"), "application/json", path)
            self.assertEqual((status, data), self.api_answer("GET", path), path)

    def test_json_api_refusals(self):
        """The write surfaces' refusal shapes, on the shared game: unknown
        commands, missing jobs and subjects, malformed asks — each
        answered before anything is written, and each the same answer
        Api itself gives for the ask. (The writes themselves are swept
        in ShellContractWrites.)"""
        jar = self.login_jar()
        posts = [
            ("/api/studio/jobs", {"cmd": "nope"}),
            ("/api/studio/jobs", {"cmd": "generate", "args": []}),
            ("/api/studio/jobs/abcdef/cancel", {}),
            ("/api/studio/jobs/abcdef/worked", {"state": "working"}),
            ("/api/studio/subjects/nope/compile", {}),
            ("/api/studio/data/nope/nope", {"path": "x", "value": 1}),
            ("/api/studio/smoke/notes", {}),
            ("/api/studio/bench/cancel", {}),
            ("/api/studio/feedback/abcdef12/seen", {}),
            ("/api/studio/scenarios/nope/apply", {}),
            ("/api/studio/status/notes/delete", {}),
        ]
        for path, body in posts:
            status, _, data = self.one("POST", path, body=body, cookie=jar)
            self.assertEqual((status, data), self.api_answer("POST", path, body),
                             f"POST {path}")
            if path == "/api/studio/bench/cancel":
                # The one non-refusal in the sweep: cancelling a bench
                # that is not running is a no-op answer, not an error.
                self.assertEqual((status, json.loads(data)), (200, {"cancelling": False}))
            else:
                self.assertGreaterEqual(status, 400, f"POST {path}")
                self.assertIn("error", json.loads(data), f"POST {path}")

    def test_bench_file_refusals(self):
        """bench-file (a slice-1 miss, carried natively in slice 2): in
        practice mode the backend itself refuses (it keeps no benchmark
        pictures), and the shell carries that refusal exactly — the
        backend's status and message, bad parts and all."""
        from depthdriver.studio.backend import ApiError
        jar = self.login_jar()
        asks = [
            ("/api/studio/bench-file?batch=x&setup=y&task=z&name=n.png", ("x", "y", "z", "n.png")),
            ("/api/studio/bench-file?batch=..&setup=y&task=z&name=n.png", ("..", "y", "z", "n.png")),
            ("/api/studio/bench-file", ("", "", "", "")),
        ]
        for path, parts in asks:
            with self.assertRaises(ApiError) as caught:
                self.server.api.b.resolve_bench_file(*parts)
            status, _, data = self.req("GET", path, cookie=jar)
            self.assertEqual(status, caught.exception.status, path)
            self.assertEqual(json.loads(data), {"error": caught.exception.message}, path)

    def test_bench_file_serves_a_kept_picture(self):
        """The bench-file success case, on a real-mode shell (practice
        mode keeps no pictures): a kept file beside a throwaway bench
        store is served whole, its bytes and content type."""
        tmp = tempfile.mkdtemp()
        root = fresh_game()
        server = None
        try:
            kept = Path(tmp) / "benchmark-artifacts" / "bench-x" / "klein-base-4b" / "make"
            kept.mkdir(parents=True)
            (kept / "seed-101.png").write_bytes(b"\x89PNG swept")
            with mock.patch.dict(os.environ,
                                 {"DD_BENCH_FILE": str(Path(tmp) / "benchmarks.json")}):
                server = make_fastapi_server(load_game(root), host="127.0.0.1", port=0,
                                             simulate=False)
                threading.Thread(target=server.serve_forever, daemon=True).start()
                c = HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
                c.request("GET", "/api/studio/bench-file?batch=bench-x"
                                 "&setup=klein-base-4b&task=make&name=seed-101.png")
                r = c.getresponse()
                answer = (r.status, r.getheader("Content-Type"), r.read())
            self.assertEqual(answer, (200, "image/png", b"\x89PNG swept"))
        finally:
            if server is not None:
                server.shutdown()
                server.server_close()
            shutil.rmtree(tmp, ignore_errors=True)
            cleanup(root)

    def test_spa_fallback(self):
        """The SPA fallback (#714), since the cutover (#2477) the
        shell's only fallback: a path that is nothing on disk answers
        with the app's entry page."""
        index = (APP_DIST_DIR / "index.html").read_bytes()
        for path in ("/some/future/page", "/js/nope.js"):
            status, headers, data = self.one("GET", path)
            self.assertEqual((status, data), (200, index), path)
            self.assertEqual(headers.get("content-type"), "text/html")

    def test_legacy_smoke_route_redirects_to_the_app(self):
        """The retired legacy Smoke address (#911): Smoke landed in
        the SPA (#905), so the old server path redirects to /app/smoke
        instead of falling through to the static catch-all. The root
        itself redirects into the app since the cutover (#2477), and
        /app/smoke serves the app's entry page."""
        for path in ("/smoke", "/smoke/"):
            status, headers, _ = self.one("GET", path)
            self.assertEqual((status, headers.get("location")),
                             (301, "/app/smoke"), path)
        status, headers, _ = self.one("GET", "/")
        self.assertEqual((status, headers.get("location")), (301, "/app/"))
        status, _, data = self.one("GET", "/app/smoke")
        self.assertEqual((status, data),
                         (200, (APP_DIST_DIR / "index.html").read_bytes()))

    def test_live_push_capability(self):
        """Slice 3 (#755): info's live_push is the shell's word that it
        serves the websocket — True from this shell, and the rest of the
        info answer is Api's own."""
        jar = self.login_jar()
        status, _, data = self.req("GET", "/api/studio/info", cookie=jar)
        self.assertEqual(status, 200)
        payload = json.loads(data)
        self.assertTrue(payload["live_push"])
        self.assertEqual((status, data), self.api_answer("GET", "/api/studio/info"))

    def test_no_pin_info(self):
        root = fresh_game()
        server = make_fastapi_server(load_game(root), host="127.0.0.1", port=0, simulate=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            c = HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
            c.request("GET", "/api/studio/info")
            r = c.getresponse()
            payload = json.loads(r.read())
            self.assertEqual(r.status, 200)
            self.assertEqual(r.getheader("Content-Type"), "application/json")
            self.assertEqual(payload["game"], "Minigame")
            self.assertTrue(payload["live_push"])
        finally:
            server.shutdown()
            server.server_close()
            cleanup(root)


class _MovingStamp:
    """The substrate probe's test double: a checkout sha that the test
    can move under the studio, the way a deploy fast-forward does."""

    def __init__(self, sha):
        self.sha = sha

    def __call__(self):
        return self.sha


class StudioSubstrate(unittest.TestCase):
    """The studio's substrate stamp (issue #843, R4): the process
    names the code it serves — at startup, and on /info beside the
    checkout as it stands now, with the divergence named when the
    checkout moves under it. The stamp mechanism is the smoke watch's
    (#833): its probe, and its rule that an unreadable checkout is
    honest ignorance, never a match."""

    A = "a" * 40
    B = "b" * 40

    def stamp(self, sha=A):
        from depthdriver.studio.substrate import Substrate

        return Substrate(stamp=_MovingStamp(sha), interpreter="/venv/python")

    def test_startup_line_names_the_substrate(self):
        line = self.stamp().startup_line()
        self.assertIn("studio substrate:", line)
        self.assertIn(self.A[:12], line)
        self.assertIn("/venv/python", line)
        self.assertIn(self.stamp().version, line)

    def test_startup_line_unreadable_checkout(self):
        from depthdriver.studio.substrate import Substrate

        line = Substrate(stamp=lambda: None, interpreter="/venv/python").startup_line()
        self.assertIn("checkout unreadable", line)

    def test_pinned_version_rides_the_view(self):
        # The demo build's pin: the version is a seam like the
        # interpreter, because __version__ reads the installed
        # package's metadata — a build machine's install state, which
        # a committed snapshot must not carry.
        from depthdriver.studio.substrate import Substrate

        sub = Substrate(stamp=_MovingStamp(self.A), interpreter=None,
                        version=None)
        view = sub.view()
        self.assertIsNone(view["version"])
        self.assertIsNone(view["interpreter"])
        sub = Substrate(stamp=_MovingStamp(self.A), version="9.9.9")
        self.assertEqual(sub.view()["version"], "9.9.9")

    def test_view_on_the_starting_checkout(self):
        view = self.stamp().view()
        self.assertEqual(view["checkout"], self.A)
        self.assertEqual(view["checkout_now"], self.A)
        self.assertEqual(view["interpreter"], "/venv/python")
        self.assertFalse(view["diverged"])
        self.assertIn("serving the checkout it started on", view["words"])

    def test_view_names_the_divergence(self):
        sub = self.stamp()
        sub._stamp.sha = self.B  # the deploy fast-forwards the checkout
        view = sub.view()
        self.assertTrue(view["diverged"])
        self.assertEqual(view["checkout"], self.A)
        self.assertEqual(view["checkout_now"], self.B)
        self.assertIn(self.A[:12], view["words"])
        self.assertIn(self.B[:12], view["words"])

    def test_view_unreadable_checkout(self):
        from depthdriver.studio.substrate import Substrate

        view = Substrate(stamp=lambda: None, interpreter="/venv/python").view()
        self.assertIsNone(view["checkout"])
        self.assertIsNone(view["diverged"])
        self.assertIn("cannot tell", view["words"])

    def test_info_carries_the_substrate(self):
        root = fresh_game()
        try:
            api = make_api(load_game(root), True)
            api.substrate = self.stamp()
            status, payload = api.handle("GET", "/api/studio/info", {})
            self.assertEqual(status, 200)
            sub = payload["substrate"]
            self.assertEqual(sub["checkout"], self.A)
            self.assertFalse(sub["diverged"])
        finally:
            cleanup(root)

    def test_info_over_http_names_a_move(self):
        root = fresh_game()
        server = make_fastapi_server(load_game(root), host="127.0.0.1", port=0, simulate=True)
        stamp = _MovingStamp(self.A)
        from depthdriver.studio.substrate import Substrate

        server.api.substrate = Substrate(stamp=stamp, interpreter="/venv/python")
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            port = server.server_address[1]

            def info():
                c = HTTPConnection("127.0.0.1", port, timeout=10)
                c.request("GET", "/api/studio/info")
                r = c.getresponse()
                self.assertEqual(r.status, 200)
                data = r.read()
                c.close()
                return json.loads(data)["substrate"]

            self.assertFalse(info()["diverged"])
            stamp.sha = self.B
            moved = info()
            self.assertTrue(moved["diverged"])
            self.assertIn("restart the studio", moved["words"])
        finally:
            server.shutdown()
            server.server_close()
            cleanup(root)


class SpaShell(unittest.TestCase):
    """SPA step 0 (#757): the shell serves the new app's committed
    bundle under /app/ — the entry page, its hashed assets, and the
    fallback inside the app for addresses the client router owns.
    (Under the twin shells the /app/ tree was a named divergence — the
    stdlib shell 404'd it; the #756 cutover retired that shell, and
    the tree is simply this shell's contract.) The bundle's freshness
    against its source is guarded separately, by
    tools/build_app.py --check in the PR path; here it is enough that
    the committed dist/ exists and the entry page names assets on disk."""

    def setUp(self):
        self.root = fresh_game()
        self.server = make_fastapi_server(load_game(self.root), host="127.0.0.1", port=0, simulate=True, pin="2468")
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.port = self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        cleanup(self.root)

    def req(self, method, path):
        c = HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request(method, path)
        r = c.getresponse()
        data = r.read()
        return r.status, {k.lower(): v for k, v in r.getheaders()}, data

    def asset_paths(self):
        index = (APP_DIST_DIR / "index.html").read_text(encoding="utf-8")
        return [p for p in (part.split('"')[0] for part in index.split("/app/")[1:])
                if p.startswith("assets/")]

    def test_app_tree_served_by_fastapi(self):
        index = (APP_DIST_DIR / "index.html").read_bytes()
        status, headers, _ = self.req("GET", "/app")
        self.assertEqual((status, headers.get("location")), (301, "/app/"))
        status, headers, data = self.req("GET", "/app/")
        self.assertEqual((status, data), (200, index))
        self.assertEqual(headers.get("cache-control"), "no-cache")  # the entry page is never immutable
        for rel in self.asset_paths():
            status, headers, data = self.req("GET", f"/app/{rel}")
            self.assertEqual((status, data), (200, (APP_DIST_DIR / rel).read_bytes()), rel)
            self.assertEqual(headers.get("cache-control"),
                             "public, max-age=31536000, immutable", rel)
        status, _, data = self.req("GET", "/app/icon.svg")
        self.assertEqual((status, data), (200, (APP_DIST_DIR / "icon.svg").read_bytes()))
        # An address the client router owns: the app's entry page answers.
        status, _, data = self.req("GET", "/app/some/future/route")
        self.assertEqual((status, data), (200, index))
        # The app tree cannot be climbed out of: .. is normalised away and
        # the old tree's files are not reachable through it.
        status, _, data = self.req("GET", "/app/../studio.css")
        self.assertEqual((status, data), (200, index))

    def test_app_statics_stay_open_behind_the_pin(self):
        # Like every static file: the page itself is open, and the gate is
        # the app's own boot behaviour against the (gated) API.
        status, _, _ = self.req("GET", "/app/")
        self.assertEqual(status, 200)
        status, _, _ = self.req("GET", "/api/studio/info")
        self.assertEqual(status, 401)


class ShellContractWrites(unittest.TestCase):
    """The write surfaces, run as one sequence against one practice
    game on the one shell. Slice 2 (#754) ran this sequence against two
    identical games, a shell apiece, and compared the answers; since
    the #756 cutover the contract is the sequence's own shape: every
    step answers 200, and the reads inside the sequence return what
    the writes wrote. Job starts are left out on purpose: a job's id
    is a fresh uuid and the server keeps its own registry, so that
    answer is unique by construction; the surface is proven by the
    rest of the suite and its refusals ride in ShellContract's sweep."""

    def setUp(self):
        self.root = fresh_game()
        self.server = make_fastapi_server(load_game(self.root), host="127.0.0.1", port=0, simulate=True)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.port = self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        cleanup(self.root)

    def req(self, method, path, body=None):
        c = HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request(method, path, json.dumps(body) if body is not None else None,
                  {"Content-Type": "application/json"})
        r = c.getresponse()
        return r.status, json.loads(r.read())

    def test_write_sequence(self):
        ops = [
            ("POST", "/api/studio/subjects", {"type": "hero", "name": "Contract Pal"}),
            ("GET", "/api/studio/subjects/contract-pal", None),
            ("POST", "/api/studio/data/hero/contract-pal",
             {"path": "lore.description", "value": "A test knight."}),
            ("GET", "/api/studio/data/hero/contract-pal", None),
            ("POST", "/api/studio/subjects", {"type": "slime", "name": "Green Slime"}),
            ("POST", "/api/studio/subjects", {"type": "coin", "name": "Gold"}),
            ("POST", "/api/studio/data/slime/green-slime/links",
             {"rel": "drops", "target": "coin/gold", "props": {"chance": 0.25}}),
            ("GET", "/api/studio/subjects/gold", None),
            ("POST", "/api/studio/subjects/green-slime/mark", {"reason": "swept"}),
            ("POST", "/api/studio/subjects/green-slime/clear",
             {"kind": "hard", "reason": "swept"}),
            ("POST", "/api/studio/data/lore/upload",
             {"filename": "fall.md", "data": "IyBUaGUgRmFsbA=="}),
            ("GET", "/api/studio/subjects/the-fall", None),
        ]
        answers = {}
        for method, path, body in ops:
            status, payload = self.req(method, path, body)
            self.assertEqual(status, 200, f"{method} {path}: {payload}")
            answers[(method, path)] = payload
        # The reads inside the sequence return what the writes wrote.
        hero = answers[("GET", "/api/studio/data/hero/contract-pal")]
        self.assertIn("A test knight.", json.dumps(hero))
        slime = self.req("GET", "/api/studio/data/slime/green-slime")[1]
        links = slime["subject"]["links"]
        self.assertIn({"rel": "drops", "id": "gold", "chance": 0.25}, links)
        fall = answers[("GET", "/api/studio/subjects/the-fall")]
        self.assertIn("the-fall", json.dumps(fall))


class PlainWordsAndGroups(GameCase):
    """The UX pass: check results speak the checklist's own plain words (never a raw id),
    and the Verify queue arrives grouped so the screen can fold it into sections."""

    def setUp(self):
        super().setUp()
        self.backend = Backend(load_game(self.root))

    def test_check_labels_come_from_the_checklist(self):
        labels = self.backend.check_labels()
        self.assertEqual(labels["no_text"], "No letters, numbers, or watermark")
        self.assertEqual(labels["magenta"], "A flat magenta background")
        self.assertEqual(labels["one_thing"], "Exactly one subject")

    def test_reviews_carry_plain_labels(self):
        folder = self.backend.wip() / "review"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "hero-isolated.json").write_text(json.dumps({
            "verdict": "fail", "role": "isolated", "image": "hero.png", "clauses": {},
            "checks": [{"id": "no_text", "pass": False, "reason": "There is a caption."},
                       {"id": "not_a_real_check", "pass": True, "reason": ""}]}), encoding="utf-8")
        (review,) = self.backend.reviews({"id": "hero"})
        by_id = {c["id"]: c for c in review["checks"]}
        self.assertEqual(by_id["no_text"]["label"], "No letters, numbers, or watermark")
        self.assertNotIn("label", by_id["not_a_real_check"])

    def test_verify_step_kind_rows_speak_plainly(self):
        # Audit #3: a step-kind row read "Turn into pixel art (kind)" over
        # "A step kind, used by: animate, flatanim, i2v, keyframes" — the raw
        # action ids on a plain-words screen. The row is the kind's label, and
        # what it is used on is named by type and step, in words.
        data = self.backend.verify()
        kinds = [r for r in data["pending"] if r["kind"] == "kind"]
        self.assertTrue(kinds)
        for row in kinds:
            self.assertNotIn("(kind)", row["title"], row)
            self.assertTrue(row["about"].startswith("Used on "), row)
            self.assertIn(" > ", row["about"], row)

    def test_verify_workflow_rows_keep_the_spec_line_under_details(self):
        # The model line ("still · …") is a spec line, not a sentence: it rides
        # on the row as `specs` for the Details fold, not as the row's words.
        data = self.backend.verify()
        rows = [r for r in data["pending"] if r["kind"] == "workflow"]
        self.assertTrue(rows)
        for row in rows:
            self.assertEqual(row["about"], "", row)
            self.assertIn("specs", row, row)

    def test_show_names_the_scenario_in_words(self):
        # The subject's Details showed only the raw provenance stamp
        # (hero-and-coin@1.0.0); the page payload also carries the route's own
        # label, so the row can lead with words a person recognizes.
        doc = self.backend.store.create("hero", "Routed hero")
        doc["scenario"] = "hero-and-coin@1.0.0"
        self.backend.store.save(doc, propagate=False)
        self.assertEqual(self.backend.show(doc["id"])["scenario_label"], "A hero who carries a coin")

    def test_verify_rows_carry_groups(self):
        data = self.backend.verify()
        self.assertTrue(data["pending"])
        for row in data["pending"]:
            self.assertTrue(row["group"], row)
        wf_groups = {r["group"] for r in data["pending"] if r["kind"] == "workflow"}
        self.assertIn("Pictures", wf_groups)
        kinds = {}
        for r in data["pending"]:
            kinds.setdefault(r["kind"], r)
        self.assertIn(">", kinds["action"]["group"])
        self.assertEqual(kinds["kind"]["group"], "Step kinds")

    def test_checker_miss_surfaces_use_plain_labels(self):
        self.backend.file_feedback({"kind": "checker-miss", "words": "There is a caption.",
                                    "trait": "no_text", "location": {}})
        (count,) = self.backend.checker_miss_counts()
        self.assertEqual(count["trait"], "no_text")
        self.assertEqual(count["label"], "No letters, numbers, or watermark")
        (report,) = self.backend.feedback_list()
        self.assertEqual(report["trait_label"], "No letters, numbers, or watermark")

    def test_info_carries_role_abouts(self):
        info = self.backend.info()
        self.assertEqual(info["role_about"]["isolated"], "One subject on a flat magenta field.")


class SmokePage(unittest.TestCase):
    """The Smoke page: the machine's smoke ledger served as coverage, with
    each entry's kept outputs attached and servable — and practice mode
    showing none of the machine's real results."""

    CASE = "workflow:klein-base-4b"

    def setUp(self):
        self.root = fresh_game()
        self.td = tempfile.mkdtemp(prefix="dd-smoke-page-")
        self.ledger_file = Path(self.td) / "smoke.json"
        self.env = mock.patch.dict(os.environ, {"DD_SMOKE_FILE": str(self.ledger_file)})
        self.env.start()
        self.api = make_api(load_game(self.root), False)
        from depthdriver.smoke import artifacts as artifacts_mod
        from depthdriver.smoke import cases as cases_mod

        self.case = next(c for c in derived_cases() if c.id == self.CASE)
        src = Path(self.td) / "made.png"
        from PIL import Image

        Image.new("RGB", (32, 32), (200, 40, 40)).save(src)
        self.fields = artifacts_mod.keep(self.CASE, [src], "pass", None,
                                         at="2026-12-07T05:00:00-06:00", ledger_file=self.ledger_file)
        self.fields["request"] = {"prompt": "a brass compass", "negative": None, "seed": 4242,
                                  "size": [512, 512], "workflow": "klein-base-4b",
                                  "models": [], "settings": {}}
        self._record("pass", self.case.fingerprint)

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.td, ignore_errors=True)
        cleanup(self.root)

    def _record(self, verdict, fingerprint):
        from depthdriver.smoke import ledger as ledger_mod

        entry = {"at": "2026-12-07T05:00:00-06:00", "by": None, "machine": "testbox",
                 "profile": "rtx3080-16gb", "verdict": verdict, "seconds": 33.9,
                 "vram_mib": 9059, "fingerprint": fingerprint,
                 "measurements": {"saturation": 0.882}, "problems": [], "notProven": [],
                 **self.fields}
        ledger_mod.record(self.CASE, entry, self.ledger_file)

    def _row(self, data):
        return next(r for r in data["workflows"] if r["id"] == "klein-base-4b")

    def test_payload_carries_the_op_cases(self):
        # Op cases are cases (#490): coverage computes their rows, and
        # the payload must carry them or the page's one population
        # silently excludes a whole kind of proof.
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        self.assertTrue(data["ops"], "the payload carries no op rows")
        for row in data["ops"]:
            self.assertTrue(row["id"].startswith("op:"), row)
            self.assertIn("state", row)
            self.assertFalse(row["expects_inputs"])

    def test_owed_next_is_the_watchers_run_order(self):
        """Issue #861: the page cannot sort owed cases the way the
        watcher runs them — a row does not carry the case's model
        footprint — so the payload carries that order, from the same
        selection and schedule the watch uses. A case with a current
        pass is not in it."""
        from depthdriver.smoke import cli as smoke_cli
        from depthdriver.smoke import coverage as coverage_mod
        from depthdriver.smoke import ledger as ledger_mod
        from depthdriver.smoke import schedule as schedule_mod

        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        cases = self.api.b._smoke_cases()
        doc = ledger_mod.load(self.ledger_file)
        picked = [c for c in (smoke_cli.select(cases, doc) or []) if not c.skip]
        states = {c.id: coverage_mod.case_state(c, doc) for c in picked}
        ordered = schedule_mod.schedule(picked, states=states)
        self.assertEqual([(item["case"], item["label"]) for item in data["owed_next"]],
                         [(c.id, c.label) for c in ordered])
        self.assertNotIn(self.CASE, [item["case"] for item in data["owed_next"]])
        self.assertTrue(data["owed_next"])

    def _write_live_lock(self, doc):
        import json as json_mod

        (Path(self.td) / "smoke-watch.lock").write_text(
            json_mod.dumps({"pid": os.getpid(),
                            "started": "2026-12-13T04:00:00-06:00", **doc}),
            encoding="utf-8")

    def test_owed_next_excludes_a_live_watchs_set_aside_failures(self):
        """Issue #1727: PR #1204's claim — owed_next computed with the
        same selection the watch uses — was false for one class of
        case: a case that failed during the live watch's session is
        set aside in the watch's memory alone, so the page listed it
        as next while the watch would not run it. The watch now
        records its set-asides in its lock, and the page applies the
        watch's own exclusion: the set-aside failure leaves the list,
        while without the lock's record the same case is listed."""
        self._record("fail", self.case.fingerprint)
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        self.assertIn(self.CASE, [item["case"] for item in data["owed_next"]])
        self._write_live_lock({"set_asides": [self.CASE]})
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        self.assertNotIn(self.CASE, [item["case"] for item in data["owed_next"]])
        self.assertTrue(data["owed_next"])

    def test_counts_carry_the_documented_class_and_owed_next_excludes_it(self):
        """Issue #2043: the documented-issue skip on this surface. A
        case whose standing verdict is FAIL and whose failure
        signature is linked in the map beside the ledger to an issue
        that reads open is counted in the payload's counts under its
        own class — `documented`, beside the ledger's states, never
        counted as earned — and leaves owed_next, the list the watch
        will actually run. When the issue reads closed the hold
        lifts on both: the count drops and the case is owed again."""
        from depthdriver.smoke import docissues as docissues_mod

        self._record("fail", "0" * 64)  # a FAIL standing, its fingerprint moved
        doc = docissues_mod.load()
        docissues_mod.record_link(doc, self.CASE, [], 4242, by="test")
        docissues_mod.save(doc)
        self.api.b._issue_lookup = lambda number: {"state": "open", "title": None}
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        self.assertEqual(data["counts"]["documented"], 1)
        self.assertNotIn(self.CASE, [item["case"] for item in data["owed_next"]])
        self.api.b._issue_lookup = lambda number: {"state": "closed", "title": None}
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        self.assertEqual(data["counts"]["documented"], 0)
        self.assertIn(self.CASE, [item["case"] for item in data["owed_next"]])

    def test_owed_next_keeps_a_set_aside_whose_state_is_not_fail(self):
        """The watch's exclusion is narrower than the set-aside list:
        it lifts the moment the case's state stops being "fail" (the
        fingerprint moved), so a set-aside naming a case whose state
        is anything else — here a case never run — leaves it owed,
        exactly as the watch's owed_cases leaves it."""
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        owed = [item["case"] for item in data["owed_next"]]
        self.assertTrue(owed)
        self._write_live_lock({"set_asides": [owed[0]]})
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        self.assertIn(owed[0], [item["case"] for item in data["owed_next"]])

    def test_owed_next_excludes_a_live_watchs_unrunnable_and_timeout_set_asides(self):
        """Issues #1981 and #1982: the watch's unrunnable set-asides
        (the runner itself raised; the lock records the error) and
        its timeout set-asides ride the same lock record as the fail
        and blocked set-asides, and the page applies the watch's own
        exclusion to both — a case the watch has set aside for the
        session is not listed as next, while without the lock's
        record the same case is listed."""
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        owed = [item["case"] for item in data["owed_next"]]
        self.assertTrue(owed)
        self._write_live_lock({"unrunnable_set_asides":
                               [{"case": owed[0],
                                 "error": "RuntimeError: the store would "
                                          "not open"}]})
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        self.assertNotIn(owed[0],
                         [item["case"] for item in data["owed_next"]])
        self.assertTrue(data["owed_next"])
        self._write_live_lock({"timeout_set_asides": [owed[0]]})
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        self.assertNotIn(owed[0],
                         [item["case"] for item in data["owed_next"]])
        self.assertTrue(data["owed_next"])

    def test_payload_carries_picture_brightness(self):
        """Issue #1055: every kept picture the payload serves carries its
        measured mean brightness (picture_stats' brightness_mean) — the
        judged outputs, whose number also rides the entry's measurements,
        and the given pictures alike, which nobody judges: the payload
        builder holds their files, so it takes the same measurement
        there, and the page's near-black label reads one field on any
        picture block, given or made."""
        from PIL import Image

        from depthdriver.smoke import artifacts as artifacts_mod
        from depthdriver.smoke import verdicts

        # The setUp's kept output is a bright red: its number stands
        # above the near-black line.
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        ref = self._row(data)["entry"]["artifacts"][0]
        self.assertAlmostEqual(ref["brightness_mean"], 87.8, delta=1.0, msg=str(ref))
        self.assertGreater(ref["brightness_mean"], verdicts.NEAR_BLACK_BRIGHTNESS_MEAN)

        # A near-black run: a dark made picture and a darker guide it
        # was given — both references carry the number, under the line.
        dark_made = Path(self.td) / "dark-made.png"
        Image.new("RGB", (32, 32), (10, 10, 12)).save(dark_made)
        dark_guide = Path(self.td) / "dark-guide.png"
        Image.new("RGB", (32, 32), (6, 6, 6)).save(dark_guide)
        fields = artifacts_mod.keep(self.CASE, [dark_made], "pass", None,
                                    at="2026-12-07T06:00:00-06:00",
                                    ledger_file=self.ledger_file)
        fields.update(artifacts_mod.keep_inputs(
            self.CASE, [("The guide it followed", dark_guide)], "pass", None,
            ledger_file=self.ledger_file))
        fields["request"] = self.fields["request"]
        self.fields = fields
        self._record("pass", self.case.fingerprint)

        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        entry = self._row(data)["entry"]
        made = entry["artifacts"][0]
        self.assertAlmostEqual(made["brightness_mean"], 10.2, delta=1.0, msg=str(made))
        self.assertLess(made["brightness_mean"], verdicts.NEAR_BLACK_BRIGHTNESS_MEAN)
        given = entry["inputs"][0]
        self.assertAlmostEqual(given["brightness_mean"], 6.0, delta=1.0, msg=str(given))
        self.assertLess(given["brightness_mean"], verdicts.NEAR_BLACK_BRIGHTNESS_MEAN)

    def test_payload_carries_the_cases_purpose(self):
        """Issue #869: the case's purpose — what it proves, in plain
        words — rides the payload on its row, so the Smoke page can
        state the intent the result is judged against on the case's
        face. The payload carries the coverage row's own field; the
        page invents nothing."""
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        self.assertEqual(self._row(data)["purpose"], self.case.purpose)
        self.assertTrue(self.case.purpose)

    def test_review_standings_ride_the_payload(self):
        """Issue #811: the payload carries each row's review standing in
        the accounting vocabulary, plus the report-level review counts —
        the page's figures and the coverage read's are the same numbers
        from the same definitions. A review that could not run rides as
        its error trace on the entry and is named could-not-run, never
        folded into the run's unjudged state."""
        from depthdriver.smoke import ledger as ledger_mod
        from depthdriver.smoke import review as review_mod

        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        self.assertEqual(self._row(data)["review_state"], "awaiting")
        self.assertEqual(data["reviews"], {"total": 1, "judged": 0, "awaiting": 1,
                                           "failed-to-judge": 0, "could-not-run": 0})

        entry = dict(ledger_mod.load(self.ledger_file)["cases"][self.CASE])
        entry["review_error"] = {"at": "2026-12-07T06:00:00-06:00",
                                 "fingerprint": entry["fingerprint"],
                                 "contract": review_mod.CONTRACT_VERSION,
                                 "problems": ["RuntimeError: no review workflow"]}
        ledger_mod.record(self.CASE, entry, self.ledger_file)
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        row = self._row(data)
        self.assertEqual(row["review_state"], "could-not-run")
        self.assertEqual(row["entry"]["review_error"]["problems"],
                         ["RuntimeError: no review workflow"])
        self.assertEqual(data["reviews"]["could-not-run"], 1)
        self.assertEqual(data["reviews"]["total"], 1)

    def test_page_shows_the_run_and_its_kept_output(self):
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        row = self._row(data)
        self.assertEqual(row["state"], "pass")
        self.assertGreaterEqual(data["covered"], 1)
        ref = row["entry"]["artifacts"][0]
        self.assertTrue(ref["exists"], ref)
        self.assertIn("smoke-file", ref["url"])
        self.assertEqual(row["entry"]["machine"], "testbox")
        self.assertEqual(row["entry"]["measurements"]["saturation"], 0.882)

    def test_review_packet_rides_the_payload_enriched(self):
        """Issue #1693: the packet a review judged rides the payload on
        the entry's review — the exact prompt verbatim, and the kept
        packet picture enriched with its serving URL and on-disk
        state, like any other kept file — so the page can show the
        packet in the shape the model received it."""
        from depthdriver.smoke import artifacts as artifacts_mod
        from depthdriver.smoke import ledger as ledger_mod
        from PIL import Image

        sheet = Path(self.td) / "packet-sheet.png"
        Image.new("RGB", (32, 32), (40, 40, 200)).save(sheet)
        ref = artifacts_mod.keep_review_sheet(self.CASE, sheet, ledger_file=self.ledger_file)
        entry = dict(ledger_mod.load(self.ledger_file)["cases"][self.CASE])
        entry["review"] = {"at": "2026-12-07T05:30:00-06:00",
                           "fingerprint": entry["fingerprint"],
                           "workflow": "qwen3-vl-int8", "model": "qwen3vl-int8.gguf",
                           "outcome": "fail",
                           "answers": {"performed": True, "looks_correct": False, "clear": True},
                           "explanation": "The bottle is black, not red glass.",
                           "packet_prompt": "the exact words the reviewer was sent",
                           "packet_sheet": ref}
        ledger_mod.record(self.CASE, entry, self.ledger_file)
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        review = self._row(data)["entry"]["review"]
        self.assertEqual(review["packet_prompt"], "the exact words the reviewer was sent")
        sheet_ref = review["packet_sheet"]
        self.assertTrue(sheet_ref["exists"], sheet_ref)
        self.assertIn("smoke-file", sheet_ref["url"])
        self.assertIn("slot=review", sheet_ref["url"])

    def test_changed_case_reads_stale(self):
        self._record("pass", "some older fingerprint")
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        self.assertEqual(self._row(data)["state"], "stale")

    def test_missing_kept_file_degrades_to_a_note(self):
        (Path(self.td) / self.fields["artifacts"][0]["path"]).unlink()
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        self.assertFalse(self._row(data)["entry"]["artifacts"][0]["exists"])

    def test_review_rides_the_payload_and_vl_flags_count_apart(self):
        """A run's VL review reaches the page on the entry — the answers
        and the explanation readable beside the run — and a flag the
        review step raised counts as a VL flag, apart from a person's."""
        from depthdriver.smoke import ledger as ledger_mod
        from depthdriver.smoke import notes as notes_mod

        entry = dict(ledger_mod.load(self.ledger_file)["cases"][self.CASE])
        entry["review"] = {"at": "2026-12-07T05:30:00-06:00", "fingerprint": entry["fingerprint"],
                           "workflow": "qwen3-vl-int8", "model": "qwen3vl-int8.gguf",
                           "outcome": "fail",
                           "answers": {"performed": True, "looks_correct": False, "clear": True},
                           "explanation": "The bottle is black, not red glass."}
        ledger_mod.record(self.CASE, entry, self.ledger_file)
        notes_file = Path(self.td) / "smoke-notes.json"
        notes_doc = notes_mod.load(notes_file)
        notes_mod.add(notes_doc, self.CASE, "VL review flagged this result.",
                      flagged=True, by="VL review", entry=entry)
        notes_mod.add(notes_doc, self.CASE, "And an objection of my own.",
                      flagged=True, by="Vira", entry=entry)
        notes_mod.save(notes_doc, notes_file)
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        review = self._row(data)["entry"]["review"]
        self.assertEqual(review["outcome"], "fail")
        self.assertEqual(review["answers"]["looks_correct"], False)
        self.assertEqual(review["explanation"], "The bottle is black, not red glass.")
        self.assertEqual(data["vl_flagged"], 1)
        self.assertEqual(data["flagged"], 2)

    def test_mesh_corroboration_readout_counts_the_suspicion_record(self):
        """Issue #800: the payload's reviewer reliability readout is
        built from the corroboration blocks the mesh reviews leave on
        the entries — per reviewer model, the suspicions it raised
        and how they settled — with the structural source on its own
        row, never padding the model's. A corroborated flag's note
        counts with the VL review's flags, and the block itself rides
        the entry to the page."""
        from depthdriver.smoke import cases as cases_mod
        from depthdriver.smoke import ledger as ledger_mod
        from depthdriver.smoke import notes as notes_mod

        def review(model, outcome, block, fingerprint):
            return {"at": "2026-12-09T05:30:00-06:00", "fingerprint": fingerprint,
                    "workflow": "qwen3-vl-int8",
                    "model": model, "outcome": outcome,
                    "answers": {"performed": True, "looks_correct": outcome == "pass",
                                "clear": True},
                    "explanation": "words", "corroboration": block}

        def suspicion(source, outcome, cls="detachment"):
            return {"source": source, "class": cls, "part": None, "text": "a claim",
                    "outcome": outcome, "reason": "measured",
                    "measurements": {"pieces": 1}}

        # This case's reviewer manufactured charges: three suspicions,
        # none backed — the readout's refuted/indeterminate shape.
        entry = dict(ledger_mod.load(self.ledger_file)["cases"][self.CASE])
        entry["review"] = review("qwen3vl_8b.safetensors", "fail", {
            "state": "unverified", "flag_written": False,
            "suspicions": [suspicion("vl", "refuted"),
                           suspicion("vl", "refuted", "missing_part"),
                           suspicion("vl", "indeterminate", None)]}, entry["fingerprint"])
        ledger_mod.record(self.CASE, entry, self.ledger_file)

        # A second case: the same model raised one claim the checks
        # backed, and the structural source caught a missing head the
        # reviewer never mentioned — its flag stands as a note.
        case2 = next(c for c in derived_cases()
                     if c.kind == "workflow" and c.id != self.CASE)
        entry2 = {"at": "2026-12-09T05:00:00-06:00", "by": None, "machine": "testbox",
                  "profile": "rtx3080-16gb", "verdict": "pass", "seconds": 12.0,
                  "vram_mib": None, "fingerprint": case2.fingerprint,
                  "measurements": {}, "problems": [], "notProven": [],
                  "artifacts": [], "fail_artifacts": [],
                  "review": review("qwen3vl_8b.safetensors", "pass", {
                      "state": "flagged", "flag_written": True,
                      "suspicions": [suspicion("vl", "corroborated"),
                                     suspicion("structural", "corroborated", "missing_part")]},
                      case2.fingerprint)}
        ledger_mod.record(case2.id, entry2, self.ledger_file)
        notes_file = Path(self.td) / "smoke-notes.json"
        notes_doc = notes_mod.load(notes_file)
        notes_mod.add(notes_doc, case2.id,
                      "Structural check — missing_part (head) — measured [mesh_head_step 1.0]",
                      flagged=True, by="Mesh corroboration", entry=entry2)
        notes_mod.save(notes_doc, notes_file)

        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        rows = {r["model"]: r for r in data["reviewers"] if not r["structural"]}
        self.assertEqual(rows["qwen3vl_8b.safetensors"],
                         {"model": "qwen3vl_8b.safetensors", "structural": False,
                          "reviews": 2, "raised": 4, "corroborated": 1,
                          "refuted": 2, "indeterminate": 1,
                          "direction_contradiction": 0})
        structural = next(r for r in data["reviewers"] if r["structural"])
        self.assertEqual(structural,
                         {"model": None, "structural": True, "reviews": 1,
                          "raised": 1, "corroborated": 1, "refuted": 0,
                          "indeterminate": 0, "direction_contradiction": 0})
        # The corroborated flag counts with the VL review's flags.
        self.assertEqual(data["vl_flagged"], 1)
        self.assertEqual(data["flagged"], 1)
        # The block rides the entry, so the record can present it.
        row2 = next(r for r in data["workflows"] if r["case"] == case2.id)
        self.assertEqual(row2["entry"]["review"]["corroboration"]["state"], "flagged")
        self.assertEqual(row2["flagged"], 1)
        row1 = self._row(data)
        self.assertEqual(row1["entry"]["review"]["corroboration"]["state"], "unverified")

    def test_reliability_readout_is_empty_without_mesh_reviews(self):
        # Stills reviews carry no corroboration block; the readout
        # stays empty rather than inventing a row for them.
        from depthdriver.smoke import ledger as ledger_mod

        entry = dict(ledger_mod.load(self.ledger_file)["cases"][self.CASE])
        entry["review"] = {"at": "2026-12-07T05:30:00-06:00",
                           "fingerprint": entry["fingerprint"],
                           "workflow": "qwen3-vl-int8", "model": "qwen3vl.gguf",
                           "outcome": "pass",
                           "answers": {"performed": True, "looks_correct": True,
                                       "clear": True},
                           "explanation": "fine"}
        ledger_mod.record(self.CASE, entry, self.ledger_file)
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        self.assertEqual(data["reviewers"], [])

    def test_kept_file_is_served_and_paths_are_guarded(self):
        _, data = self.api.handle("GET", "/api/studio/smoke", {})
        url = self._row(data)["entry"]["artifacts"][0]["url"]
        # The serving shell (#713): the file route is part of the serving
        # contract, so the kept file is served and the guards hold.
        server = make_fastapi_server(load_game(self.root), host="127.0.0.1", port=0, simulate=False)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            port = server.server_address[1]

            def get(path):
                c = HTTPConnection("127.0.0.1", port, timeout=10)
                c.request("GET", path)
                r = c.getresponse()
                return r.status, r.read()

            status, body = get(url)
            self.assertEqual(status, 200)
            self.assertEqual(body, (Path(self.td) / self.fields["artifacts"][0]["path"]).read_bytes())
            self.assertEqual(get("/api/studio/smoke-file?case=workflow--klein-base-4b&slot=latest&name=missing.png")[0], 404)
            self.assertEqual(get("/api/studio/smoke-file?case=workflow--klein-base-4b&slot=latest&name=..%2F..%2Fsmoke.json")[0], 404)
            self.assertEqual(get("/api/studio/smoke-file?case=..--..&slot=latest&name=x.png")[0], 404)
        finally:
            server.shutdown()
            server.server_close()

    def test_practice_mode_shows_no_machine_results(self):
        sim = make_api(load_game(self.root), True)
        status, data = sim.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        self.assertEqual(self._row(data)["state"], "never")
        self.assertEqual(data["covered"], 0)
        from depthdriver.studio.backend import ApiError

        with self.assertRaises(ApiError):
            sim.b.resolve_smoke_file("workflow--klein-base-4b", "latest", "made.png")

    def test_a_mesh_output_carries_a_preview_that_serves_lighter(self):
        """Issue #708: a kept mesh's payload names a preview-grade copy,
        the preview route serves a valid GLB under the triangle budget
        (cached — the second ask does not rebuild it), the raw route
        still serves the true file, and the preview route guards its
        paths exactly like the file route."""
        import numpy as np

        from depthdriver.mesh import glb as glb_mod
        from depthdriver.mesh import preview as preview_mod
        from depthdriver.smoke import artifacts as artifacts_mod

        # A picture ref carries no preview; only meshes do.
        _, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertNotIn("preview_url", self._row(data)["entry"]["artifacts"][0])

        nu, nv = 160, 110  # a 35,200-triangle sphere grid: over budget
        pts, faces = [], []
        for j in range(nv + 1):
            theta = (j / nv) * np.pi
            for i in range(nu + 1):
                phi = (i / nu) * 2 * np.pi
                pts.append((np.sin(theta) * np.cos(phi), np.cos(theta), np.sin(theta) * np.sin(phi)))
        for j in range(nv):
            for i in range(nu):
                a = j * (nu + 1) + i
                faces += [(a, a + nu + 1, a + 1), (a + 1, a + nu + 1, a + nu + 2)]
        src = Path(self.td) / "body.glb"
        glb_mod.write_glb(src, np.array(pts, float), np.array(faces))
        kept = artifacts_mod.keep(self.CASE, [src], "pass", None,
                                  at="2026-12-07T06:00:00-06:00", ledger_file=self.ledger_file)
        self.fields = {**self.fields, **kept}
        self._record("pass", self.case.fingerprint)

        _, data = self.api.handle("GET", "/api/studio/smoke", {})
        ref = self._row(data)["entry"]["artifacts"][0]
        self.assertEqual(ref["kind"], "mesh")
        self.assertIn("smoke-preview", ref["preview_url"])
        self.assertIn("smoke-file", ref["url"])

        server = make_fastapi_server(load_game(self.root), host="127.0.0.1", port=0, simulate=False)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            port = server.server_address[1]

            def get(path):
                c = HTTPConnection("127.0.0.1", port, timeout=30)
                c.request("GET", path)
                r = c.getresponse()
                return r.status, r.read()

            status, body = get(ref["preview_url"])
            self.assertEqual(status, 200)
            with tempfile.TemporaryDirectory() as d:
                p = Path(d, "served.glb")
                p.write_bytes(body)
                _, tris = glb_mod.load(p)
            self.assertLessEqual(len(tris), preview_mod.MAX_TRIS)
            self.assertLess(len(body), src.stat().st_size)
            # Cached: the second ask serves the same bytes, and the
            # cache file on disk was not rebuilt between the asks.
            cache = list((Path(self.td) / "smoke-artifacts" / "preview-cache").rglob("*.glb"))
            self.assertEqual(len(cache), 1)
            mtime = cache[0].stat().st_mtime_ns
            self.assertEqual(get(ref["preview_url"]), (200, body))
            self.assertEqual(cache[0].stat().st_mtime_ns, mtime)
            # The true file is still served whole at the raw URL.
            self.assertEqual(get(ref["url"]), (200, src.read_bytes()))
            self.assertEqual(get("/api/studio/smoke-preview?case=workflow--klein-base-4b&slot=latest&name=missing.glb")[0], 404)
            self.assertEqual(get("/api/studio/smoke-preview?case=..--..&slot=latest&name=body.glb")[0], 404)
        finally:
            server.shutdown()
            server.server_close()

    def test_a_flagged_note_can_be_resolved_from_the_page(self):
        """The page's close-out for a flag: resolving needs an account of
        what was done, and afterwards the note stays on the row as history
        while the page's flagged count no longer includes it."""
        status, out = self.api.handle("POST", "/api/studio/smoke/notes",
                                      {"case": self.CASE, "text": "Passed, but the pose is wrong.",
                                       "flagged": True})
        self.assertEqual(status, 200, out)
        note = out["note"]
        _, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(data["flagged"], 1)
        # No account of what was done: refused, in plain words.
        status, out = self.api.handle("POST", f"/api/studio/smoke/notes/{note['id']}/resolve",
                                      {"case": self.CASE, "resolution": "  "})
        self.assertEqual(status, 400)
        self.assertIn("say what was done", out["error"])
        status, out = self.api.handle("POST", f"/api/studio/smoke/notes/{note['id']}/resolve",
                                      {"case": self.CASE,
                                       "resolution": "Re-posed the guide; the re-run matches it."})
        self.assertEqual(status, 200, out)
        self.assertEqual(out["note"]["resolution"]["text"],
                         "Re-posed the guide; the re-run matches it.")
        _, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(data["flagged"], 0)
        row = self._row(data)
        self.assertEqual(row["flagged"], 0)
        self.assertEqual(row["notes"][0]["resolution"]["text"],
                         "Re-posed the guide; the re-run matches it.")
        # Resolving a note that is not there is a plain 404.
        status, _ = self.api.handle("POST", "/api/studio/smoke/notes/deadbeef/resolve",
                                    {"case": self.CASE, "resolution": "done"})
        self.assertEqual(status, 404)

    def test_skip_and_review_records_ride_the_payload(self):
        """The review queue's two acts (issue #561): Skip records the
        case as sent to the back of the queue — still unreviewed — and
        Mark reviewed records the person's eyes on the current run and
        clears the skip. Both facts ride on the row the page reads."""
        status, out = self.api.handle("POST", "/api/studio/smoke/skip", {"case": self.CASE})
        self.assertEqual(status, 200, out)
        self.assertEqual(out["skip"]["run"]["verdict"], "pass")
        _, data = self.api.handle("GET", "/api/studio/smoke", {})
        row = self._row(data)
        self.assertIsNotNone(row["skip"])
        self.assertIsNone(row["review"])
        status, out = self.api.handle("POST", "/api/studio/smoke/review", {"case": self.CASE})
        self.assertEqual(status, 200, out)
        _, data = self.api.handle("GET", "/api/studio/smoke", {})
        row = self._row(data)
        self.assertIsNotNone(row["review"])
        self.assertIsNone(row["skip"])  # the review cleared it
        # A reviewed case has left the queue: skipping it is refused.
        status, out = self.api.handle("POST", "/api/studio/smoke/skip", {"case": self.CASE})
        self.assertEqual(status, 400)
        self.assertIn("has been reviewed", out["error"])
        # A case that is not there is a plain 404, on either act.
        for path in ("/api/studio/smoke/skip", "/api/studio/smoke/review"):
            status, _ = self.api.handle("POST", path, {"case": "workflow:no-such"})
            self.assertEqual(status, 404, path)
        # A freshly failed run is proven on its face in the payload.
        self._record("fail", self.case.fingerprint)
        _, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertTrue(self._row(data)["proof_failed"])

    def test_known_issue_attach_park_unpark_detach_ride_the_payload(self):
        """The known-issue acts (issue #622): attach by number, park,
        un-park, detach — each landing as the case's record in the
        notes store and riding on the row the page reads. With no
        [github] repo configured, an attached issue's state reads
        unknown (None) and nothing claims otherwise."""
        self.api.b.host = {**self.api.b.host, "github": {"repo": ""}}
        # Parking takes an attached issue first.
        status, out = self.api.handle("POST", "/api/studio/smoke/known/park",
                                      {"case": self.CASE})
        self.assertEqual(status, 400)
        self.assertIn("attach an issue first", out["error"])
        # A bad number is refused in plain words.
        status, out = self.api.handle("POST", "/api/studio/smoke/known/attach",
                                      {"case": self.CASE, "number": "abc"})
        self.assertEqual(status, 400)
        self.assertIn("give the issue's number", out["error"])
        status, out = self.api.handle("POST", "/api/studio/smoke/known/attach",
                                      {"case": self.CASE, "number": 607,
                                       "title": "Proportion measurer degenerates"})
        self.assertEqual(status, 200, out)
        _, data = self.api.handle("GET", "/api/studio/smoke", {})
        known = self._row(data)["known"]
        self.assertEqual([i["number"] for i in known["issues"]], [607])
        self.assertIsNone(known["issues"][0]["state"])  # no repo configured: unknown
        self.assertIsNone(known["parked"])
        self.assertFalse(known["resurfaced"])
        status, out = self.api.handle("POST", "/api/studio/smoke/known/park",
                                      {"case": self.CASE})
        self.assertEqual(status, 200, out)
        _, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertIsNotNone(self._row(data)["known"]["parked"])
        # Un-park returns it; detaching the last issue removes the record.
        status, _ = self.api.handle("POST", "/api/studio/smoke/known/unpark",
                                    {"case": self.CASE})
        self.assertEqual(status, 200)
        status, out = self.api.handle("POST", "/api/studio/smoke/known/detach",
                                      {"case": self.CASE, "number": 607})
        self.assertEqual(status, 200, out)
        self.assertIsNone(out["known"])
        _, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertIsNone(self._row(data)["known"])
        # A case that is not there is a plain 404.
        status, _ = self.api.handle("POST", "/api/studio/smoke/known/attach",
                                    {"case": "workflow:no-such", "number": 607})
        self.assertEqual(status, 404)

    def test_a_parked_case_resurfaces_when_its_issue_reads_closed(self):
        """The payload reads each attached issue's state where the page
        data is built: open keeps the park; closed resurfaces the case.
        The stored record itself is untouched by the read — the park
        lifts only when a person un-parks or detaches."""
        self.api.b.host = {**self.api.b.host, "github": {"repo": "some-owner/some-repo"}}
        states = {607: {"state": "open", "title": "The issue's own title"}}
        self.api.b._fetch_issue = lambda repo, number: states.get(number)
        status, out = self.api.handle("POST", "/api/studio/smoke/known/attach",
                                      {"case": self.CASE, "number": 607})
        self.assertEqual(status, 200, out)
        # No title was given: the read supplied the issue's own title.
        self.assertEqual(out["known"]["issues"][0]["title"], "The issue's own title")
        self.api.handle("POST", "/api/studio/smoke/known/park", {"case": self.CASE})
        _, data = self.api.handle("GET", "/api/studio/smoke", {})
        known = self._row(data)["known"]
        self.assertEqual(known["issues"][0]["state"], "open")
        self.assertFalse(known["resurfaced"])
        # The issue closes: the next payload build resurfaces the case.
        states[607] = {"state": "closed", "title": "The issue's own title"}
        self.api.b._issue_cache.clear()
        _, data = self.api.handle("GET", "/api/studio/smoke", {})
        known = self._row(data)["known"]
        self.assertEqual(known["issues"][0]["state"], "closed")
        self.assertTrue(known["resurfaced"])
        from depthdriver.smoke import notes as notes_mod

        doc = notes_mod.load()
        self.assertIsNotNone(doc["known"][self.CASE]["parked"])

    def test_github_lookup_fails_soft_and_caches(self):
        """The Smoke payload reads GitHub while it is built (issue #967).
        Practice mode never calls the network. An outage is an unknown
        state, never a failed page, and is remembered for the short miss
        window. A read that lands is remembered for the long hit window.
        A body that is not an open or closed issue is unknown too."""
        from urllib.error import URLError

        calls = []

        def down(req, timeout=0):
            calls.append(getattr(req, "full_url", str(req)))
            raise URLError("down")

        self.api.b.simulated = True
        self.api.b.host = {**self.api.b.host, "github": {"repo": "some-owner/some-repo"}}
        with mock.patch("urllib.request.urlopen", down):
            self.assertIsNone(self.api.b._issue_lookup(607))
        self.assertEqual(calls, [])

        self.api.b.simulated = False
        with mock.patch("urllib.request.urlopen", down):
            status, out = self.api.handle(
                "POST", "/api/studio/smoke/known/attach",
                {"case": self.CASE, "number": 607})
            self.assertEqual(status, 200, out)
            self.assertEqual(len(calls), 1)
            read_at, ttl, found = self.api.b._issue_cache[607]
            self.assertIsNone(found)
            self.assertEqual(ttl, 60.0)
            self.assertIsInstance(read_at, float)
            status, data = self.api.handle("GET", "/api/studio/smoke", {})
            self.assertEqual(status, 200)
            known = self._row(data)["known"]
            self.assertIsNone(known["issues"][0]["state"])
            self.assertFalse(known["resurfaced"])
            self.assertEqual(len(calls), 1)

        class Body:
            def __init__(self, raw):
                self.raw = raw

            def read(self):
                return self.raw

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def ok(req, timeout=0):
            calls.append("ok")
            return Body(b'{"state":"closed","title":"From GitHub"}')

        self.api.handle("POST", "/api/studio/smoke/known/park", {"case": self.CASE})
        self.api.b._issue_cache.clear()
        with mock.patch("urllib.request.urlopen", ok):
            status, data = self.api.handle("GET", "/api/studio/smoke", {})
            self.assertEqual(status, 200)
            known = self._row(data)["known"]
            self.assertEqual(known["issues"][0]["state"], "closed")
            self.assertTrue(known["resurfaced"])
            _read_at, ttl, found = self.api.b._issue_cache[607]
            self.assertEqual(ttl, 600.0)
            self.assertEqual(found["state"], "closed")
            before = len(calls)
            self.api.handle("GET", "/api/studio/smoke", {})
            self.assertEqual(len(calls), before)

        def weird(req, timeout=0):
            return Body(b'{"state":"weird"}')

        self.api.b._issue_cache.clear()
        with mock.patch("urllib.request.urlopen", weird):
            self.assertIsNone(self.api.b._fetch_issue("some-owner/some-repo", 607))

    def _setup_smoke(self, api):
        _, info = api.handle("GET", "/api/studio/info", {})
        return info["registry"]["setups"]

    def _no_case_for(self, workflow_id):
        """Withhold one workflow's smoke case, as if its file were not saved.

        Case derivation skips a workflow with no saved file, so dropping its
        case here produces exactly the state an unsaved workflow is in:
        coverage reads the setup as "missing" (no case exists). The picker
        tests create the state this way instead of relying on a real
        workflow staying unsaved — frames-2d was the unsaved example until
        the animation batch saved its file, which is what broke them."""
        from depthdriver.smoke import cases as cases_mod

        real = cases_mod.derive_cases
        return mock.patch.object(
            cases_mod, "derive_cases",
            lambda: [c for c in real()
                     if not (c.kind == "workflow" and c.workflows == (workflow_id,))])

    def test_build_picker_reads_smoke_state_from_the_ledger(self):
        """The model picker's setups annotate themselves from the ledger:
        the seeded pass shows as passed with its time, an unrun setup as
        never run, and a setup with no smoke case as missing.
        Nothing is stored on the setup itself — the ledger is the record."""
        with self._no_case_for("frames-2d"):
            setups = self._setup_smoke(self.api)
        self.assertEqual(setups["klein-base-4b"]["smoke"],
                         {"state": "pass", "at": "2026-12-07T05:00:00-06:00", "verdict": "pass"})
        self.assertEqual(setups["sdxl"]["smoke"]["state"], "never")
        self.assertIsNone(setups["sdxl"]["smoke"]["at"])
        self.assertEqual(setups["frames-2d"]["smoke"]["state"], "missing")

    def test_build_picker_shows_stale_when_the_case_changed(self):
        self._record("pass", "some older fingerprint")
        setups = self._setup_smoke(self.api)
        self.assertEqual(setups["klein-base-4b"]["smoke"]["state"], "stale")
        self.assertEqual(setups["klein-base-4b"]["smoke"]["verdict"], "pass")

    def test_practice_picker_shows_nothing_run(self):
        sim = make_api(load_game(self.root), True)
        with self._no_case_for("frames-2d"):
            setups = self._setup_smoke(sim)
        self.assertEqual(setups["klein-base-4b"]["smoke"]["state"], "never")
        self.assertEqual(setups["frames-2d"]["smoke"]["state"], "missing")


class SmokeDerivationCache(unittest.TestCase):
    """The Smoke payload's case definitions are derived once per backend
    and re-derived only when the files that define them change (issue
    #647: derivation re-read the declarations, re-rendered the fixtures
    and re-hashed every workflow file on every read — three times per
    payload — which made the payload seconds-slow and every tap on the
    page pay for it). The ledger is never part of the cache: a run
    recorded between two reads shows on the second."""

    def setUp(self):
        self.root = fresh_game()
        self.td = tempfile.mkdtemp(prefix="dd-smoke-cache-")
        self.ledger_file = Path(self.td) / "smoke.json"
        self.env = mock.patch.dict(os.environ, {"DD_SMOKE_FILE": str(self.ledger_file)})
        self.env.start()
        self.api = make_api(load_game(self.root), False)

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.td, ignore_errors=True)
        cleanup(self.root)

    def _counting_derive(self):
        from depthdriver.smoke import cases as cases_mod

        real = cases_mod.derive_cases
        calls = []

        def counting():
            calls.append(1)
            return real()

        return mock.patch.object(cases_mod, "derive_cases", counting), calls

    def test_payloads_derive_once_until_a_defining_file_changes(self):
        from depthdriver.smoke import cases as cases_mod

        patcher, calls = self._counting_derive()
        with patcher:
            self.assertEqual(self.api.handle("GET", "/api/studio/smoke", {})[0], 200)
            self.assertEqual(len(calls), 1)
            self.assertEqual(self.api.handle("GET", "/api/studio/smoke", {})[0], 200)
            self.assertEqual(len(calls), 1, "the second payload re-derived unchanged cases")
            # A defining file changes — here the declarations file moves
            # and then appears — and the next read derives again.
            decl = Path(self.td) / "smoke.yaml"
            with mock.patch.object(cases_mod, "DECL_FILE", decl):
                self.assertEqual(self.api.handle("GET", "/api/studio/smoke", {})[0], 200)
                self.assertEqual(len(calls), 2)
                decl.write_text("workflows: {}\n", encoding="utf-8")
                self.assertEqual(self.api.handle("GET", "/api/studio/smoke", {})[0], 200)
                self.assertEqual(len(calls), 3)
                self.assertEqual(self.api.handle("GET", "/api/studio/smoke", {})[0], 200)
                self.assertEqual(len(calls), 3)

    def test_the_ledger_is_reread_while_the_derivation_is_cached(self):
        from depthdriver.smoke import ledger as ledger_mod

        case = next(c for c in self.api.b._smoke_cases()
                    if c.id == "workflow:klein-base-4b")
        self.assertEqual(self.api.handle("GET", "/api/studio/smoke", {})[0], 200)
        entry = {"at": "2026-12-09T03:00:00-06:00", "by": None, "machine": "testbox",
                 "profile": "16gb", "verdict": "pass", "seconds": 12.0,
                 "vram_mib": 8000, "fingerprint": case.fingerprint,
                 "measurements": {}, "problems": [], "notProven": [],
                 "request": {"prompt": "a brass compass", "negative": None,
                             "seed": 4242, "size": [512, 512],
                             "workflow": "klein-base-4b", "models": [], "settings": {}}}
        ledger_mod.record(case.id, entry, self.ledger_file)
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        row = next(r for r in data["workflows"] if r["id"] == "klein-base-4b")
        self.assertEqual(row["state"], "pass",
                         "a run recorded between reads did not show — the ledger was cached")


class SmokeFreshnessClock(unittest.TestCase):
    """The Smoke payload's freshness clock (issue #1978): the figures
    are computed from a derivation, and a derivation is a fact about
    the code that ran it. A studio whose checkout has moved past the
    code it loaded re-derives fresh from the checkout as it stands —
    a verdict the superseded judge gave then reads stale and owed,
    with no restart — and the payload names the code its figures
    were computed with. A fresh read that fails leaves the loaded
    code's figures standing, with the lag named on the payload
    beside both checkouts, and earns a retry once its window passes.

    The clock's hands are the backend's seams: the loaded stamp is
    set on the instance, the checkout's head is the mixin's probe,
    and the fresh derivation is the freshderive module's route —
    each test moves exactly the hand it is about."""

    CASE = "workflow:klein-base-4b"
    LOADED = "a" * 40
    MOVED = "b" * 40

    def setUp(self):
        self.root = fresh_game()
        self.td = tempfile.mkdtemp(prefix="dd-smoke-fresh-")
        self.ledger_file = Path(self.td) / "smoke.json"
        self.env = mock.patch.dict(os.environ, {"DD_SMOKE_FILE": str(self.ledger_file)})
        self.env.start()
        self.api = make_api(load_game(self.root), False)
        self.backend = self.api.b
        from depthdriver.smoke import cases as cases_mod
        from depthdriver.smoke import ledger as ledger_mod

        self.cases = derived_cases()
        self.case = next(c for c in self.cases if c.id == self.CASE)
        entry = {"at": "2026-12-12T05:00:00-06:00", "by": None, "machine": "testbox",
                 "profile": "rtx3080-16gb", "verdict": "pass", "seconds": 33.9,
                 "vram_mib": 9059, "fingerprint": self.case.fingerprint,
                 "measurements": {}, "problems": [], "notProven": [],
                 "request": {"prompt": "a brass compass", "negative": None,
                             "seed": 4242, "size": [512, 512],
                             "workflow": "klein-base-4b", "models": [], "settings": {}}}
        ledger_mod.record(self.CASE, entry, self.ledger_file)
        # The standing studio: built on LOADED, its checkout unmoved.
        self.backend._smoke_loaded_stamp = self.LOADED
        self.backend._smoke_checkout_head = lambda: self.LOADED

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.td, ignore_errors=True)
        cleanup(self.root)

    def _payload(self):
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        return data

    def _row(self, data):
        return next(r for r in data["workflows"] if r["id"] == "klein-base-4b")

    def _moved_cases(self):
        """The case list a moved checkout derives: the same cases,
        but klein's judge moved under it — its fingerprint is a
        different string, so the standing pass is a superseded
        judge's verdict."""
        import dataclasses

        return [dataclasses.replace(c, fingerprint="f" * 16)
                if c.id == self.CASE else c for c in self.cases]

    def test_unmoved_checkout_derives_in_process_and_names_its_code(self):
        from depthdriver.smoke import freshderive

        with mock.patch.object(freshderive, "derive_fresh",
                               side_effect=AssertionError("derived fresh")) as fresh:
            data = self._payload()
        self.assertEqual(fresh.call_count, 0)
        self.assertEqual(self._row(data)["state"], "pass")
        self.assertEqual(data["code"]["checkout"], self.LOADED)
        self.assertIsNone(data["code_lag"])

    def test_moved_checkout_rederives_fresh_and_stales_the_verdict(self):
        from depthdriver.smoke import freshderive

        self.backend._smoke_checkout_head = lambda: self.MOVED
        with mock.patch.object(freshderive, "derive_fresh",
                               return_value=self._moved_cases()) as fresh:
            data = self._payload()
        self.assertEqual(fresh.call_count, 1)
        self.assertEqual(self._row(data)["state"], "stale",
                         "the superseded judge's pass still reads current")
        self.assertIn(self.CASE, [item["case"] for item in data["owed_next"]],
                      "the staled case never entered the page's owed list")
        self.assertEqual(data["code"]["checkout"], self.MOVED,
                         "the payload does not name the code that computed it")
        self.assertIsNone(data["code_lag"])
        # The fresh derivation is cached under the moved head: the
        # next payload does not pay for it again.
        with mock.patch.object(freshderive, "derive_fresh",
                               side_effect=AssertionError("derived fresh")):
            self.assertEqual(self._payload()["code"]["checkout"], self.MOVED)

    def test_a_failed_fresh_read_stands_the_loaded_code_and_names_the_lag(self):
        from depthdriver.smoke import freshderive

        self.backend._smoke_checkout_head = lambda: self.MOVED
        with mock.patch.object(
                freshderive, "derive_fresh",
                side_effect=freshderive.FreshDerivationError("no read")):
            data = self._payload()
        self.assertEqual(self._row(data)["state"], "pass",
                         "the fallback is the loaded code's own read")
        self.assertEqual(data["code"]["checkout"], self.LOADED,
                         "the payload names a code its figures were not computed with")
        self.assertEqual(data["code_lag"],
                         {"computed_with": self.LOADED, "checkout": self.MOVED})

    def test_the_lag_retries_once_its_window_passes(self):
        from depthdriver.smoke import freshderive

        self.backend._smoke_checkout_head = lambda: self.MOVED
        with mock.patch.object(
                freshderive, "derive_fresh",
                side_effect=freshderive.FreshDerivationError("no read")):
            self.assertIsNotNone(self._payload()["code_lag"])
        # Inside the window the failure stands — no retry per beat.
        with mock.patch.object(freshderive, "derive_fresh",
                               side_effect=AssertionError("retried early")):
            self.assertIsNotNone(self._payload()["code_lag"])
        # Past it, the next read retries, and a read that lands
        # clears the lag and stales the verdict.
        self.backend._smoke_fresh_failed_at = 0.0
        with mock.patch.object(freshderive, "derive_fresh",
                               return_value=self._moved_cases()):
            data = self._payload()
        self.assertIsNone(data["code_lag"])
        self.assertEqual(data["code"]["checkout"], self.MOVED)
        self.assertEqual(self._row(data)["state"], "stale")


class SmokeWatcherCodeClock(unittest.TestCase):
    """The freshness clock's second hand (issue #2322): the ledger is
    the watch's record, made under the watch's code, and the watch
    and the studio keep separate checkouts — the watch advances its
    own, the studio's moves only when a hand deploys it. A payload
    derived with the serving code alone therefore judges the watch's
    entries against fingerprints the watch never recorded under, and
    a case the watch completes under current code reads stale
    forever. While a live watch stands, the derivation is the
    watch's code's — read fresh from the checkout its lock records
    beside its stamp — and the payload names the serving process's
    own code standing behind the watch's. A fresh read of the
    watch's code that cannot be made stands the serving code's
    figures, with the lag named against the watch's code.

    The hands are the standing seams plus the lock file: the loaded
    stamp is set on the instance, the checkout's head is the mixin's
    probe, the fresh derivation is the freshderive module's route,
    and the watch's record is a lock written beside the ledger."""

    CASE = "workflow:klein-base-4b"
    LOADED = "a" * 40
    WATCH = "c" * 40

    def setUp(self):
        self.root = fresh_game()
        self.td = tempfile.mkdtemp(prefix="dd-smoke-watchcode-")
        self.ledger_file = Path(self.td) / "smoke.json"
        self.env = mock.patch.dict(os.environ, {"DD_SMOKE_FILE": str(self.ledger_file)})
        self.env.start()
        self.api = make_api(load_game(self.root), False)
        self.backend = self.api.b
        from depthdriver.smoke import cases as cases_mod
        from depthdriver.smoke import ledger as ledger_mod

        self.cases = derived_cases()
        self.case = next(c for c in self.cases if c.id == self.CASE)
        self.watch_root = Path(self.td) / "watchtree"
        entry = {"at": "2026-12-16T05:00:00-06:00", "by": None, "machine": "testbox",
                 "profile": "rtx3080-16gb", "verdict": "pass", "seconds": 33.9,
                 "vram_mib": 9059, "fingerprint": self.case.fingerprint,
                 "measurements": {}, "problems": [], "notProven": [],
                 "request": {"prompt": "a brass compass", "negative": None,
                             "seed": 4242, "size": [512, 512],
                             "workflow": "klein-base-4b", "models": [], "settings": {}}}
        ledger_mod.record(self.CASE, entry, self.ledger_file)
        # The standing studio: built on LOADED, its checkout unmoved.
        self.backend._smoke_loaded_stamp = self.LOADED
        self.backend._smoke_checkout_head = lambda: self.LOADED

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.td, ignore_errors=True)
        cleanup(self.root)

    def _payload(self):
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        return data

    def _row(self, data):
        return next(r for r in data["workflows"] if r["id"] == "klein-base-4b")

    def _lock(self, doc):
        (Path(self.td) / "smoke-watch.lock").write_text(json.dumps(doc), encoding="utf-8")

    def _watch_lock(self, **fields):
        doc = {"pid": os.getpid(), "started": "2026-12-16T09:00:00-06:00",
               "code": self.WATCH}
        doc.update(fields)
        self._lock(doc)

    def _moved_cases(self):
        """The case list the serving code derives: the same cases,
        but klein's fingerprint is a different string — the serving
        checkout's judges moved since the entry was recorded, so
        under the serving derivation the standing pass reads stale.
        The watch's code derives the recorded fingerprint (the real
        list above); that difference is the whole incident."""
        import dataclasses

        return [dataclasses.replace(c, fingerprint="f" * 16)
                if c.id == self.CASE else c for c in self.cases]

    def test_the_watchers_code_derives_and_the_recorded_pass_reads_pass(self):
        from depthdriver.smoke import cases as cases_mod
        from depthdriver.smoke import freshderive

        self._watch_lock(checkout=str(self.watch_root))
        with mock.patch.object(cases_mod, "derive_cases",
                               return_value=self._moved_cases()), \
                mock.patch.object(freshderive, "derive_fresh",
                                  return_value=self.cases) as fresh:
            data = self._payload()
        fresh.assert_called_once_with(self.watch_root)
        self.assertEqual(self._row(data)["state"], "pass",
                         "a case the watch completed under its code reads "
                         "stale in the payload — judged by the serving code")
        self.assertEqual(data["code"]["checkout"], self.WATCH,
                         "the payload does not name the watch's code as "
                         "the code that computed the figures")
        self.assertIsNone(data["code_lag"])
        # The serving process's own code standing behind the watch's
        # is named on the payload, beside the watch's own line.
        self.assertEqual(data["code_behind_watcher"],
                         {"serving": self.LOADED, "watcher_code": self.WATCH})
        self.assertEqual(data["watcher"]["code"], self.WATCH)
        # The watch's derivation is cached under its code: the next
        # payload does not pay for the fresh read again.
        with mock.patch.object(freshderive, "derive_fresh",
                               side_effect=AssertionError("derived fresh again")):
            self.assertEqual(self._payload()["code"]["checkout"], self.WATCH)

    def test_a_failed_watch_read_stands_the_serving_code_and_names_the_lag(self):
        from depthdriver.smoke import cases as cases_mod
        from depthdriver.smoke import freshderive

        self._watch_lock(checkout=str(self.watch_root))
        with mock.patch.object(cases_mod, "derive_cases",
                               return_value=self._moved_cases()), \
                mock.patch.object(
                    freshderive, "derive_fresh",
                    side_effect=freshderive.FreshDerivationError("no read")):
            data = self._payload()
        self.assertEqual(data["code"]["checkout"], self.LOADED,
                         "the payload names a code its figures were not "
                         "computed with")
        self.assertEqual(data["code_lag"],
                         {"computed_with": self.LOADED, "watcher_code": self.WATCH})
        self.assertEqual(data["code_behind_watcher"],
                         {"serving": self.LOADED, "watcher_code": self.WATCH})

    def test_a_watch_on_the_serving_code_needs_no_fresh_read(self):
        from depthdriver.smoke import freshderive

        self._lock({"pid": os.getpid(), "started": "2026-12-16T09:00:00-06:00",
                    "code": self.LOADED, "checkout": str(self.watch_root)})
        with mock.patch.object(freshderive, "derive_fresh",
                               side_effect=AssertionError("derived fresh")):
            data = self._payload()
        self.assertEqual(self._row(data)["state"], "pass")
        self.assertEqual(data["code"]["checkout"], self.LOADED)
        self.assertIsNone(data["code_lag"])
        self.assertIsNone(data["code_behind_watcher"],
                          "the two codes agree — nothing stands behind")

    def test_a_watch_code_the_serving_checkout_stands_at_derives_from_this_tree(self):
        from depthdriver import REPO_DIR
        from depthdriver.smoke import freshderive

        # A watch from before checkout recording: its lock names the
        # code but no tree. The serving checkout stands at that very
        # code, so this tree IS the watch's code and the fresh read
        # is made from it, as the standing clock reads a moved
        # checkout.
        self._watch_lock()
        self.backend._smoke_checkout_head = lambda: self.WATCH
        with mock.patch.object(freshderive, "derive_fresh",
                               return_value=self.cases) as fresh:
            data = self._payload()
        fresh.assert_called_once_with(REPO_DIR)
        self.assertEqual(self._row(data)["state"], "pass")
        self.assertEqual(data["code"]["checkout"], self.WATCH)
        self.assertIsNone(data["code_lag"])
        self.assertEqual(data["code_behind_watcher"],
                         {"serving": self.LOADED, "watcher_code": self.WATCH})

    def test_a_watch_that_recorded_no_code_leaves_the_standing_clock(self):
        from depthdriver.smoke import freshderive

        self._lock({"pid": os.getpid(), "started": "2026-12-16T09:00:00-06:00",
                    "activity": {"kind": "waiting",
                                 "since": "2026-12-16T10:00:00-06:00"}})
        with mock.patch.object(freshderive, "derive_fresh",
                               side_effect=AssertionError("derived fresh")):
            data = self._payload()
        self.assertEqual(self._row(data)["state"], "pass")
        self.assertEqual(data["code"]["checkout"], self.LOADED)
        self.assertIsNone(data["code_lag"])
        self.assertIsNone(data["code_behind_watcher"])
        self.assertEqual(data["watcher"]["code"], "code unrecorded")


class SmokeWatcherState(unittest.TestCase):
    """The Smoke page's watcher line reads the watch's own record, served
    on the payload as `watcher`: a live watch's activity (the case it is
    running right now) is carried through; a dead holder's lock reads as
    no watch at all, however current its record claims to be; and
    practice mode reports no watcher — the machine's real work is not
    practice content."""

    def setUp(self):
        self.root = fresh_game()
        self.td = tempfile.mkdtemp(prefix="dd-smoke-watcher-")
        self.ledger_file = Path(self.td) / "smoke.json"
        self.env = mock.patch.dict(os.environ, {"DD_SMOKE_FILE": str(self.ledger_file)})
        self.env.start()
        self.api = make_api(load_game(self.root), False)

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.td, ignore_errors=True)
        cleanup(self.root)

    def _lock(self, doc):
        (Path(self.td) / "smoke-watch.lock").write_text(json.dumps(doc), encoding="utf-8")

    def test_payload_names_the_case_the_watch_is_running(self):
        self._lock({"pid": os.getpid(), "started": "2026-12-08T09:00:00-06:00",
                    "activity": {"kind": "running", "case": "workflow:klein-base-4b",
                                 "label": "Flux Klein 4B, base",
                                 "since": "2026-12-08T10:00:00-06:00"}})
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        self.assertEqual(data["watcher"]["started"], "2026-12-08T09:00:00-06:00")
        self.assertEqual(data["watcher"]["activity"]["kind"], "running")
        self.assertEqual(data["watcher"]["activity"]["case"], "workflow:klein-base-4b")
        self.assertEqual(data["watcher"]["activity"]["since"], "2026-12-08T10:00:00-06:00")

    def test_payload_counts_the_watchs_setup_blocked_set_asides(self):
        """Issue #1979: a blocked verdict records nothing in the
        ledger, so a watch stalled behind a setup-blocked case used
        to present as frozen counts. The headline counts now carry
        the live watch's setup-blocked set-asides — read from its
        lock, setup records only — and the blocked cases leave
        owed_next, the list the watch itself would run."""
        case = "workflow:klein-base-4b"
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        self.assertEqual(data["counts"]["setup_blocked"], 0)
        self.assertIn(case, [item["case"] for item in data["owed_next"]])
        self._lock({"pid": os.getpid(), "started": "2026-12-13T09:00:00-06:00",
                    "blocked_set_asides": [{"case": case, "setup": True},
                                           {"case": "op:ocr", "setup": True},
                                           {"case": "action:tile", "setup": False}]})
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        self.assertEqual(data["counts"]["setup_blocked"], 2)
        owed = [item["case"] for item in data["owed_next"]]
        self.assertNotIn(case, owed)
        self.assertNotIn("action:tile", owed)
        self.assertTrue(owed)

    def test_payload_counts_no_setup_blocked_without_a_watch(self):
        """The field stands in the counts either way — with no live
        watch there is no session and no set-asides in force, and
        the count says so."""
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        self.assertIn("setup_blocked", data["counts"])
        self.assertEqual(data["counts"]["setup_blocked"], 0)

    def test_payload_counts_the_watchs_metered_reviews(self):
        """Issue #2348: a held review records nothing in the ledger,
        so the headline counts carry the live watch's VL-meter set —
        read from its lock — as their own class beside the reviews
        counts; with no live watch there is no meter in force and
        the count says so."""
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        self.assertIn("metered", data["counts"])
        self.assertEqual(data["counts"]["metered"], 0)
        self._lock({"pid": os.getpid(), "started": "2026-12-17T09:00:00-06:00",
                    "metered": [{"case": "workflow:qwen-int8", "fingerprint": "a" * 64},
                                {"case": "action:wang", "fingerprint": "b" * 64}]})
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        self.assertEqual(data["counts"]["metered"], 2)

    def test_payload_carries_the_waiting_reason(self):
        """Issue #1039: a waiting record's blocker — the watch's own
        plain words for why no quiet moment has come — rides from
        the lock onto the payload untouched, so the Smoke page's
        watcher line can say it."""
        self._lock({"pid": os.getpid(), "started": "2026-12-08T09:00:00-06:00",
                    "activity": {"kind": "waiting",
                                 "since": "2026-12-08T10:00:00-06:00",
                                 "reason": "ComfyUI is busy (2 in the queue)"}})
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        self.assertEqual(data["watcher"]["activity"]["reason"],
                         "ComfyUI is busy (2 in the queue)")

    def test_payload_names_the_watchers_code(self):
        """Issue #833: the watch's code stamp rides from its lock onto
        the payload, so the page can name the watch's code beside the
        code its own figures were computed with — a watch on different
        code from the page is visible as exactly that."""
        self._lock({"pid": os.getpid(), "started": "2026-12-08T09:00:00-06:00",
                    "code": "e" * 40,
                    "activity": {"kind": "waiting",
                                 "since": "2026-12-08T10:00:00-06:00"}})
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        self.assertEqual(data["watcher"]["code"], "e" * 40)

    def test_a_watch_from_before_code_recording_names_the_absence(self):
        """Issue #2218: a lock that carries no code stamp — a watch
        from before code recording, or one whose code record was
        denied at its startup — reads on the payload as the named
        absence, "code unrecorded". The surface never serves a
        fallback or last-known stamp as the watch's code: one
        missing field once met two invented answers (a stale scrub
        tip served for a live watch on current code, and a null
        that read as a malformed payload), and the invention was
        escalated as the watch judging under old rules."""
        self._lock({"pid": os.getpid(), "started": "2026-12-08T09:00:00-06:00",
                    "activity": {"kind": "waiting",
                                 "since": "2026-12-08T10:00:00-06:00"}})
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        self.assertEqual(data["watcher"]["code"], "code unrecorded")

    def test_payload_names_the_pages_own_code(self):
        """The payload carries the checkout stamp of the code that
        computed the figures (issue #833) — in this test environment
        that is the repo checkout the suite runs from, so a stamp
        stands."""
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        self.assertIn("checkout", data["code"])
        self.assertTrue(data["code"]["checkout"])

    def test_no_watch_and_a_dead_watch_both_read_as_none(self):
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        self.assertIsNone(data["watcher"])
        import subprocess
        import sys

        proc = subprocess.Popen([sys.executable, "-c", "pass"])
        proc.wait()
        self._lock({"pid": proc.pid, "started": "earlier",
                    "activity": {"kind": "running", "case": "workflow:klein-base-4b",
                                 "label": "Flux Klein 4B, base", "since": "earlier"}})
        _, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertIsNone(data["watcher"])

    def test_practice_reports_no_watcher(self):
        self._lock({"pid": os.getpid(), "started": "2026-12-08T09:00:00-06:00",
                    "activity": {"kind": "waiting", "since": "2026-12-08T10:00:00-06:00"}})
        sim = make_api(load_game(self.root), True)
        status, data = sim.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        self.assertIsNone(data["watcher"])


class SmokeInputsPage(unittest.TestCase):
    """What a run was given, on the Smoke page: a run's recorded inputs are
    served beside its outputs with their roles, the kept input files
    resolve through the same guarded route, and an entry from before
    input recording landed carries no inputs key — while its row still
    says the case is one that gets fed, so the page can word the absence
    instead of guessing."""

    CASE = "workflow:klein-base-4b-edit"

    def setUp(self):
        self.root = fresh_game()
        self.td = tempfile.mkdtemp(prefix="dd-smoke-inputs-")
        self.ledger_file = Path(self.td) / "smoke.json"
        self.env = mock.patch.dict(os.environ, {"DD_SMOKE_FILE": str(self.ledger_file)})
        self.env.start()
        self.api = make_api(load_game(self.root), False)
        from depthdriver.smoke import cases as cases_mod

        self.case = next(c for c in derived_cases() if c.id == self.CASE)

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.td, ignore_errors=True)
        cleanup(self.root)

    def _record(self, with_inputs: bool, fingerprint: str | None = None):
        from PIL import Image

        from depthdriver.smoke import artifacts as artifacts_mod
        from depthdriver.smoke import ledger as ledger_mod

        made = Path(self.td) / "made.png"
        Image.new("RGB", (32, 32), (200, 40, 40)).save(made)
        card = Path(self.td) / "card.png"
        Image.new("RGB", (32, 32), (24, 120, 60)).save(card)
        fields = artifacts_mod.keep(self.CASE, [made], "pass", None,
                                    at="2026-12-07T05:00:00-06:00",
                                    ledger_file=self.ledger_file)
        if with_inputs:
            fields.update(artifacts_mod.keep_inputs(
                self.CASE, [("The test card", card)], "pass", None,
                ledger_file=self.ledger_file))
        entry = {"at": "2026-12-07T05:00:00-06:00", "by": None, "machine": "testbox",
                 "profile": "rtx3080-16gb", "verdict": "pass", "seconds": 12.5,
                 "vram_mib": 9059, "fingerprint": fingerprint or self.case.fingerprint,
                 "measurements": {}, "problems": [], "notProven": [], **fields}
        ledger_mod.record(self.CASE, entry, self.ledger_file)

    def _row(self, data):
        return next(r for r in data["workflows"] if r["id"] == "klein-base-4b-edit")

    def test_recorded_inputs_are_served_with_their_role(self):
        self._record(with_inputs=True)
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        row = self._row(data)
        self.assertTrue(row["expects_inputs"])
        self.assertTrue(row["entry_current"])
        (ref,) = row["entry"]["inputs"]
        self.assertEqual(ref["role"], "The test card")
        self.assertTrue(ref["exists"], ref)
        self.assertIn("slot=inputs", ref["url"])
        path = self.api.b.resolve_smoke_file("workflow--klein-base-4b-edit", "inputs", "card.png")
        self.assertEqual(path.read_bytes(),
                         (Path(self.td) / "smoke-artifacts" / "workflow--klein-base-4b-edit"
                          / "inputs" / "card.png").read_bytes())

    def test_an_entry_from_a_different_shape_is_marked_not_current(self):
        """A run recorded under a different shape of the case — the
        definition changed after the run, wherever the run was made —
        still reaches the page as a record, inputs and all, but the row
        marks it not current, so the page never presents that shape's
        kept inputs as what this test, as it now stands, was fed."""
        self._record(with_inputs=True, fingerprint="recorded-under-a-different-shape")
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        row = self._row(data)
        self.assertEqual(row["state"], "stale")
        self.assertFalse(row["entry_current"])
        self.assertEqual(row["entry"]["inputs"][0]["role"], "The test card")

    def test_an_entry_from_before_recording_carries_no_inputs(self):
        self._record(with_inputs=False)
        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        row = self._row(data)
        # The case is fed media, and the entry says nothing about inputs:
        # the absence itself is the record the page words.
        self.assertTrue(row["expects_inputs"])
        self.assertNotIn("inputs", row["entry"])
        # The contrast row is a plain still, fed nothing. (klein-base-4b
        # itself no longer serves: its case became multi-reference in the
        # smoke multi-ref work, so it IS fed pictures now.)
        still = next(r for r in data["workflows"] if r["id"] == "qwen-int8")
        self.assertFalse(still["expects_inputs"])


class SmokeNotes(unittest.TestCase):
    """Comments and flags on smoke results, through the studio API: they
    live in the notes file beside the ledger (never in the ledger itself),
    snapshot the run they were made on, and practice mode's notes never
    reach the real file."""

    CASE = "workflow:klein-base-4b"

    def setUp(self):
        self.root = fresh_game()
        self.td = tempfile.mkdtemp(prefix="dd-smoke-notes-")
        self.ledger_file = Path(self.td) / "smoke.json"
        self.notes_file = Path(self.td) / "smoke-notes.json"
        self.env = mock.patch.dict(os.environ, {"DD_SMOKE_FILE": str(self.ledger_file)})
        self.env.start()
        self.api = make_api(load_game(self.root), False)
        from depthdriver.smoke import cases as cases_mod
        from depthdriver.smoke import ledger as ledger_mod

        self.case = next(c for c in derived_cases() if c.id == self.CASE)
        entry = {"at": "2026-12-07T05:00:00-06:00", "by": None, "machine": "testbox",
                 "profile": "rtx3080-16gb", "verdict": "pass", "seconds": 33.9,
                 "vram_mib": 9059, "fingerprint": self.case.fingerprint,
                 "measurements": {}, "problems": [], "notProven": []}
        ledger_mod.record(self.CASE, entry, self.ledger_file)

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.td, ignore_errors=True)
        cleanup(self.root)

    def _row(self, data):
        return next(r for r in data["workflows"] if r["id"] == "klein-base-4b")

    def _add(self, api=None, **body):
        return (api or self.api).handle("POST", "/api/studio/smoke/notes",
                                        {"case": self.CASE, **body})

    def test_add_flag_edit_delete_through_the_api(self):
        status, data = self._add(text="The checks passed it, but the sword is bent.",
                                 flagged=True, by="Vira")
        self.assertEqual(status, 200, data)
        note = data["note"]
        self.assertTrue(note["flagged"])
        self.assertEqual(note["by"], "Vira")
        # The note is about the run that was showing: the seeded pass.
        self.assertEqual(note["run"], {"at": "2026-12-07T05:00:00-06:00",
                                       "fingerprint": self.case.fingerprint, "verdict": "pass"})
        # It lives beside the ledger, and the ledger itself holds no notes.
        from depthdriver.smoke import ledger as ledger_mod
        from depthdriver.smoke import notes as notes_mod

        self.assertEqual(notes_mod.for_case(notes_mod.load(self.notes_file), self.CASE)[0]["id"],
                         note["id"])
        self.assertNotIn("notes", ledger_mod.load(self.ledger_file)["cases"][self.CASE])

        status, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(status, 200)
        row = self._row(data)
        self.assertEqual(row["flagged"], 1)
        self.assertEqual(row["notes"][0]["text"], "The checks passed it, but the sword is bent.")
        self.assertEqual(data["flagged"], 1)

        status, data = self.api.handle("POST", f"/api/studio/smoke/notes/{note['id']}/edit",
                                       {"case": self.CASE, "text": "Bent and doubled.", "flagged": False})
        self.assertEqual(status, 200, data)
        self.assertEqual(data["note"]["text"], "Bent and doubled.")
        self.assertFalse(data["note"]["flagged"])
        self.assertIn("edited_at", data["note"])
        self.assertEqual(data["note"]["run"]["fingerprint"], self.case.fingerprint)

        status, data = self.api.handle("POST", f"/api/studio/smoke/notes/{note['id']}/delete",
                                       {"case": self.CASE})
        self.assertEqual(status, 200, data)
        self.assertEqual(data["notes"], [])
        _, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(data["flagged"], 0)

    def test_add_without_by_signs_from_a_bom_host_file(self):
        # #579, the live failure: the laptop's host file carried a UTF-8
        # byte-order mark (an outside editor wrote it), and a flagged note
        # saved without an explicit `by` reads the name from that file.
        # Before the fix the save raised "Invalid statement (at line 1,
        # column 1)" — tomllib rejecting the mark — and the note was lost.
        host_file = Path(self.td) / "host.toml"
        host_file.write_bytes(b'\xef\xbb\xbf[me]\nname = "Vira"\n')
        with mock.patch.dict(os.environ, {"DD_HOST_FILE": str(host_file)}):
            api = make_api(load_game(self.root), False)
            status, data = self._add(api=api, text="The shapes moved.",
                                     flagged=True)
        self.assertEqual(status, 200, data)
        self.assertTrue(data["note"]["flagged"])
        self.assertEqual(data["note"]["by"], "Vira")
        from depthdriver.smoke import notes as notes_mod

        saved = notes_mod.for_case(notes_mod.load(self.notes_file), self.CASE)
        self.assertEqual([n["id"] for n in saved], [data["note"]["id"]])

    def test_one_tap_flag_through_the_api_needs_no_words(self):
        # The row's Flag button posts exactly this (#491): no text, the
        # flag set. The store must accept it — a flag is an act, not a
        # form — while a wordless comment is still refused.
        status, data = self._add(text="", flagged=True)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["note"]["text"], "")
        self.assertTrue(data["note"]["flagged"])
        _, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(self._row(data)["flagged"], 1)
        self.assertEqual(data["flagged"], 1)
        status, data = self._add(text="", flagged=False)
        self.assertEqual(status, 400, data)

    def test_a_flag_stays_on_its_run_when_the_case_runs_again(self):
        _, data = self._add(text="Wrong pose.", flagged=True)
        note = data["note"]
        from depthdriver.smoke import ledger as ledger_mod

        entry = {"at": "2026-12-07T09:30:00-06:00", "by": None, "machine": "testbox",
                 "profile": "rtx3080-16gb", "verdict": "pass", "seconds": 31.0,
                 "vram_mib": 9000, "fingerprint": self.case.fingerprint,
                 "measurements": {}, "problems": [], "notProven": []}
        ledger_mod.record(self.CASE, entry, self.ledger_file)  # a newer run replaces the entry
        _, data = self.api.handle("GET", "/api/studio/smoke", {})
        row = self._row(data)
        self.assertEqual(row["flagged"], 1)  # the new pass does not clear the flag
        self.assertEqual(row["notes"][0]["run"]["at"], "2026-12-07T05:00:00-06:00")
        self.assertNotEqual(row["notes"][0]["run"]["at"], row["entry"]["at"])

    def test_the_page_payload_carries_the_recorded_request(self):
        """The seeded entry predates prompt recording: the page data says so
        through its state. Once an entry carries a request (and a kept
        failing run's), the payload passes both through untouched, and the
        state is a plain pass again."""
        _, data = self.api.handle("GET", "/api/studio/smoke", {})
        row = self._row(data)
        self.assertEqual(row["state"], "no-prompt")
        self.assertNotIn("request", row["entry"])
        from depthdriver.smoke import ledger as ledger_mod

        entry = {"at": "2026-12-07T09:30:00-06:00", "by": None, "machine": "testbox",
                 "profile": "rtx3080-16gb", "verdict": "pass", "seconds": 31.0,
                 "vram_mib": 9000, "fingerprint": self.case.fingerprint,
                 "measurements": {}, "problems": [], "notProven": [],
                 "request": {"prompt": "a brass compass, top-down game icon",
                             "negative": "blurry", "seed": 4242, "size": [512, 512],
                             "workflow": "klein-base-4b", "models": [], "settings": {}},
                 "fail_request": {"prompt": "the earlier ask", "negative": None,
                                  "seed": 7, "size": [512, 512],
                                  "workflow": "klein-base-4b", "models": [], "settings": {}}}
        ledger_mod.record(self.CASE, entry, self.ledger_file)
        _, data = self.api.handle("GET", "/api/studio/smoke", {})
        row = self._row(data)
        self.assertEqual(row["state"], "pass")
        self.assertEqual(row["entry"]["request"]["prompt"], "a brass compass, top-down game icon")
        self.assertEqual(row["entry"]["fail_request"]["prompt"], "the earlier ask")

    def test_mistakes_are_plain_errors(self):
        status, data = self._add(text="   ")
        self.assertEqual(status, 400)
        self.assertIn("write the comment first", data["error"])
        status, data = self.api.handle("POST", "/api/studio/smoke/notes",
                                       {"case": "workflow:no-such", "text": "hello"})
        self.assertEqual(status, 404)
        _, data = self._add(text="a real note")
        nid = data["note"]["id"]
        status, _ = self.api.handle("POST", "/api/studio/smoke/notes/deadbeef/delete",
                                    {"case": self.CASE})
        self.assertEqual(status, 404)
        status, _ = self.api.handle("POST", f"/api/studio/smoke/notes/{nid}/edit",
                                    {"case": self.CASE, "text": "  "})
        self.assertEqual(status, 400)

    def test_attribution_uses_the_host_name_only_when_set(self):
        with mock.patch("depthdriver.studio.backend.who", lambda: None):
            _, data = self._add(text="no name on this machine")
            self.assertIsNone(data["note"]["by"])
        with mock.patch("depthdriver.studio.backend.who", lambda: "Vira"):
            _, data = self._add(text="a named note")
            self.assertEqual(data["note"]["by"], "Vira")

    def test_practice_notes_never_reach_the_real_file(self):
        sim = make_api(load_game(self.root), True)
        status, data = self._add(api=sim, text="a practice note", flagged=True)
        self.assertEqual(status, 200, data)
        self.assertFalse(self.notes_file.exists())
        _, data = sim.handle("GET", "/api/studio/smoke", {})
        row = self._row(data)
        self.assertEqual(row["notes"][0]["text"], "a practice note")
        self.assertIsNone(row["notes"][0]["run"])  # practice has no runs to be about
        _, data = self.api.handle("GET", "/api/studio/smoke", {})
        self.assertEqual(self._row(data)["notes"], [])


class QueueFakeComfy:
    """Just the queue read the header ticker uses: canned prompt ids, or
    None for a server that does not answer."""

    def __init__(self, ids):
        self.ids = ids
        self.calls = 0

    def queue_ids(self):
        self.calls += 1
        return self.ids


class ComfyTicker(GameCase):
    """The header ticker's read: GET /comfy says what the generation server
    is up to, in the states the header can show."""

    def read(self, api):
        code, out = api.handle("GET", "/api/studio/comfy", {})
        self.assertEqual(code, 200, out)
        return out["comfy"]

    def test_practice_mode_says_so(self):
        api = make_api(load_game(self.root), True)
        self.assertEqual(self.read(api), {"state": "practice"})

    def test_a_silent_server_reads_as_not_connected(self):
        api = make_api(load_game(self.root), False)
        api.b.comfy_client = QueueFakeComfy(None)
        self.assertEqual(self.read(api), {"state": "down"})

    def test_an_empty_queue_reads_as_idle(self):
        api = make_api(load_game(self.root), False)
        api.b.comfy_client = QueueFakeComfy(([], []))
        self.assertEqual(self.read(api), {"state": "idle", "waiting": 0})

    def test_a_busy_queue_names_the_waiting_count(self):
        api = make_api(load_game(self.root), False)
        api.b.comfy_client = QueueFakeComfy((["p1"], ["p2", "p3"]))
        self.assertEqual(self.read(api), {"state": "working", "waiting": 2})

    def test_the_read_is_cached_for_a_few_seconds(self):
        api = make_api(load_game(self.root), False)
        fake = QueueFakeComfy(([], []))
        api.b.comfy_client = fake
        self.read(api)
        self.read(api)
        self.assertEqual(fake.calls, 1)

    def test_the_studios_own_job_names_what_it_is_doing(self):
        from depthdriver.core import flow
        from depthdriver.core.jobs import Job

        api = make_api(load_game(self.root), False)
        api.b.comfy_client = QueueFakeComfy((["p1"], []))
        job = Job("generate", None, {}, gpu=True, simulated=False)
        api.jobs.jobs[job.id] = job
        status = self.read(api)
        self.assertEqual(status["state"], "working")
        self.assertEqual(status["doing"], flow.action_labels()["generate"])
        # The start time rides along, so the ticker's popout can say
        # how long the named work has been running (issue #654).
        self.assertEqual(status["doing_since"], job.created)

    def read_with_watch(self, activity):
        """The ticker's read with a live smoke watch whose lock carries
        the given activity record (or none, for a watch from before
        activity recording)."""
        from depthdriver.smoke import watch as smoke_watch

        api = make_api(load_game(self.root), False)
        api.b.comfy_client = QueueFakeComfy(([], []))
        doc = {"pid": 4242, "started": "2026-12-09T19:26:31", "activity": activity}
        with mock.patch.object(smoke_watch, "status", return_value=doc):
            return self.read(api)

    def test_a_reviewing_watcher_is_in_the_tickers_read(self):
        # Issue #888: the watcher reviews off-server, so an empty server
        # queue must not leave the ticker nothing to say but "idle" —
        # the watch's present work rides in the same read.
        status = self.read_with_watch(
            {"kind": "reviewing", "case": "workflow:pixal3d-mv",
             "label": "3D model from four pictures (Pixal3D)",
             "since": "2026-12-09T23:16:38"})
        self.assertEqual(status["state"], "idle")  # the server's own word stands
        self.assertEqual(status["watcher"],
                         {"kind": "reviewing",
                          "label": "3D model from four pictures (Pixal3D)",
                          "short_label": "3D model from four pictures (Pixal3D)",
                          "since": "2026-12-09T23:16:38"})

    def test_a_running_watcher_is_in_the_tickers_read(self):
        status = self.read_with_watch(
            {"kind": "running", "case": "workflow:krea2-turbo",
             "label": "Picture from a description (Krea 2 Turbo)",
             "since": "2026-12-09T23:10:00"})
        self.assertEqual(status["watcher"]["kind"], "running")
        self.assertEqual(status["watcher"]["label"],
                         "Picture from a description (Krea 2 Turbo)")

    def test_the_tickers_short_label_drops_the_action_suffix(self):
        # Issue #1042: the ticker words carry the short label — the
        # case name without its "(studio action…)" suffix, which at
        # ticker width cost the name itself. The full label stands
        # beside it for the popover.
        status = self.read_with_watch(
            {"kind": "running", "case": "action:smooth@boss/model",
             "label": "Make the four body pictures (studio action, boss / model)",
             "since": "2026-12-09T23:10:00"})
        self.assertEqual(status["watcher"]["label"],
                         "Make the four body pictures (studio action, boss / model)")
        self.assertEqual(status["watcher"]["short_label"],
                         "Make the four body pictures")

    def test_a_waiting_watcher_reads_as_waiting(self):
        # The waiting carries its start (issue #1036): the ticker
        # ages it against the Smoke page's warning threshold, which
        # the old projection made impossible by dropping `since`.
        # It carries its reason too (issue #1066) — the watch's own
        # words for its blocker (issue #1039), None when the record
        # names none — so the header indicator relaying the
        # watcher's line can say what the wait is for.
        status = self.read_with_watch({"kind": "waiting",
                                       "since": "2026-12-09T23:20:00"})
        self.assertEqual(status["watcher"],
                         {"kind": "waiting", "since": "2026-12-09T23:20:00",
                          "reason": None})
        status = self.read_with_watch(
            {"kind": "waiting", "since": "2026-12-09T23:20:00",
             "reason": "ComfyUI is busy (2 in the queue)"})
        self.assertEqual(status["watcher"]["reason"],
                         "ComfyUI is busy (2 in the queue)")

    def test_a_watch_with_no_recorded_activity_reads_as_live(self):
        status = self.read_with_watch(None)
        self.assertEqual(status["watcher"], {"kind": "live"})

    def test_no_watch_no_watcher_in_the_read(self):
        api = make_api(load_game(self.root), False)
        api.b.comfy_client = QueueFakeComfy(([], []))
        from depthdriver.smoke import watch as smoke_watch

        with mock.patch.object(smoke_watch, "status", return_value=None):
            status = self.read(api)
        self.assertNotIn("watcher", status)


class RecipeDoor(GameCase):
    """The Build page's "open the recipe" door (issue #497, design §7.7.4):
    a recipe reads in plain words and edits through the generation backend's
    recipe loading — a save that would not load is refused, in words, with
    the file left exactly as it was."""

    NEW = ("schema: dd.recipe/1\nrole: isolated\n"
           "prompt: One hero body, front view, full body.\n"
           "negative: extra subject, text\nmodel: null\n")

    def test_read_existing_recipe_in_words(self):
        w = Walk(make_api(load_game(self.root), True), "recipe")
        code, out = w.call("GET", "/recipes/coin/art")
        self.assertEqual(code, 200, out)
        r = out["recipe"]
        self.assertTrue(r["exists"])
        self.assertEqual(r["prompt"], "One coin, centered.")
        self.assertEqual(r["negative"], "extra coins")
        self.assertEqual(r["path"], "depthdriver/recipes/coin/art.yaml")
        self.assertIn("schema: dd.recipe/1", r["text"])
        self.assertIn("generate", [a["id"] for a in r["actions"]])

    def test_read_missing_recipe_names_what_would_fill_it(self):
        w = Walk(make_api(load_game(self.root), True), "recipe")
        code, out = w.call("GET", "/recipes/hero/body")
        self.assertEqual(code, 200, out)
        r = out["recipe"]
        self.assertFalse(r["exists"])
        self.assertNotIn("text", r)
        labels = {a["id"]: a["label"] for a in r["actions"]}
        self.assertEqual(labels.get("generate"), "Make pictures")

    def test_read_unknown_type_or_step_is_404_in_words(self):
        w = Walk(make_api(load_game(self.root), True), "recipe")
        for path in ("/recipes/coin/nope", "/recipes/nope/art"):
            code, out = w.call("GET", path)
            self.assertEqual(code, 404, (path, out))
            self.assertIn("no", out["error"])

    def test_save_creates_a_recipe_the_loader_accepts(self):
        backend = Backend(load_game(self.root))
        target = self.root / "depthdriver/recipes/hero/body.yaml"
        self.assertFalse(target.exists())
        out = backend.save_recipe("hero", "body", {"text": self.NEW})
        self.assertTrue(target.is_file())
        self.assertTrue(out["recipe"]["exists"])
        self.assertEqual(out["recipe"]["prompt"], "One hero body, front view, full body.")
        # The round trip through the loader: a fresh load finds no problem
        # with the new recipe and serves it as the step's recipe.
        game = load_game(self.root)
        self.assertFalse([p for p in game.problems if "recipes/hero/body" in p], game.problems)
        self.assertEqual((game.recipe("hero", "body") or {})["prompt"],
                         "One hero body, front view, full body.")
        # And the Build page's missing-recipe row for it is gone.
        rows = [r for s in out["build"]["sections"] for r in s["rows"] if r.get("kind") == "recipe"]
        self.assertFalse([r for r in rows if r.get("type") == "hero" and r.get("step") == "body"], rows)

    def test_save_edits_an_existing_recipe(self):
        backend = Backend(load_game(self.root))
        edited = self.NEW.replace("One hero body, front view, full body.", "One coin, centered, on a plain field.")
        out = backend.save_recipe("coin", "art", {"text": edited})
        self.assertEqual(out["recipe"]["prompt"], "One coin, centered, on a plain field.")
        game = load_game(self.root)
        self.assertEqual((game.recipe("coin", "art") or {})["prompt"], "One coin, centered, on a plain field.")

    def test_invalid_saves_are_refused_and_the_file_is_untouched(self):
        backend = Backend(load_game(self.root))
        target = self.root / "depthdriver/recipes/coin/art.yaml"
        before = target.read_bytes()
        bad = {
            "no prompt": "schema: dd.recipe/1\nrole: isolated\n",
            "wrong schema": "schema: dd.recipe/9\nprompt: One coin.\n",
            "unknown op": self.NEW.replace("model: null", "ops: [{op: no-such-op}]"),
            "not yaml": "prompt: [unclosed\n",
            "not a map": "- just\n- a\n- list\n",
            "empty": "  \n",
        }
        for name, text in bad.items():
            with self.assertRaises(Exception, msg=name) as ctx:
                backend.save_recipe("coin", "art", {"text": text})
            self.assertTrue(str(ctx.exception), name)
            self.assertEqual(target.read_bytes(), before, name)
        # The unknown-op refusal names the op problem, in the loader's words.
        with self.assertRaises(Exception) as ctx:
            backend.save_recipe("coin", "art", {"text": bad["unknown op"]})
        self.assertIn("no-such-op", str(ctx.exception))

    def test_practice_save_writes_a_practice_copy_only(self):
        w = Walk(make_api(load_game(self.root), True), "recipe")
        real = self.root / "depthdriver/recipes/coin/art.yaml"
        before = real.read_bytes()
        edited = self.NEW.replace("One hero body, front view, full body.", "One practice coin.")
        code, out = w.call("POST", "/recipes/coin/art", {"text": edited})
        self.assertEqual(code, 200, out)
        self.assertEqual(real.read_bytes(), before)
        code, out = w.call("GET", "/recipes/coin/art")
        self.assertEqual(out["recipe"]["prompt"], "One practice coin.")
        practice = [p for p in self.root.rglob("recipes/coin/art.yaml") if "_sim" in p.as_posix()]
        self.assertEqual(len(practice), 1)


class SectionSaveFlagAnswers(GameCase):
    """Issue #1919: a Studio section save answered with the flagged list
    but no `mine` marks — it called linked_flags without the signer. A
    store save raises its flags under the record's standing signature
    (the `_flag_linked` rule), so the answer now marks with that name:
    the flags the save raised read as the editor's own, and an unsigned
    record's flags stand unmarked rather than invented."""

    def setUp(self):
        super().setUp()
        from depthdriver.data import add_link
        self.b = Backend(load_game(self.root))
        self.b.create({"type": "hero", "name": "Hero", "id": "hero"})
        self.b.create({"type": "coin", "name": "Gold", "id": "gold"})
        add_link(self.b.store, "hero", "hero", "carries", "coin/gold")
        self.b.set_step("hero", "start", {"action": "finish"})
        self.clear_gold()

    def clear_gold(self):
        self.b.store.clear_flag("gold", kind="soft", all_soft=True)

    def test_a_section_save_marks_the_flags_it_raised(self):
        from depthdriver.data import set_field
        set_field(self.b.store, "hero", "hero", "lore.description",
                  "A brave keeper.", by="Alice")
        self.clear_gold()
        out = self.b.save_section("hero", "details", {"data": {}})
        (row,) = out["flagged"]
        self.assertEqual(row["id"], "gold")
        self.assertEqual(row["soft"][0]["by"], "Alice",
                         "the save raised its flag under the record's signature")
        self.assertTrue(row["soft"][0]["mine"],
                        "the answer marks that flag as the editor's own")

    def test_an_unsigned_records_flags_stand_unmarked(self):
        out = self.b.save_section("hero", "details", {"data": {}})
        (row,) = out["flagged"]
        self.assertEqual(row["id"], "gold")
        self.assertNotIn("by", row["soft"][0], "no name known, none invented")
        self.assertNotIn("mine", row["soft"][0],
                         "an unmarked answer, not a guessed one")


if __name__ == "__main__":
    unittest.main()
