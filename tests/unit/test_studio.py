import json
import os
import shutil
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path

from depthdriver.config.load import load_game
from depthdriver.studio.server import make_api, make_server, simulate_on
from tests.helpers import REPO, cleanup, fresh_game
from tests.walk import Walk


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


def _queued_prompt(graph):
    return next(n["inputs"]["prompt"] for n in graph.values()
                if isinstance(n, dict) and "prompt" in (n.get("inputs") or {}))


class PracticeWalk(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()

    def tearDown(self):
        cleanup(self.root)

    def test_every_type_reaches_the_game(self):
        w = Walk(make_api(load_game(self.root), True), "minigame")
        made = w.every_type()
        self.assertEqual(w.bad, [])
        self.assertEqual(len(made), 3)
        sim_export = self.root / "depthdriver/wip/_sim/export"
        for sid, t in zip(made, ("hero", "slime", "coin")):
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

    def test_template_game_walks(self):
        tmpl = fresh_game(REPO / "depthdriver" / "templates" / "game")
        try:
            cfg = tmpl / "depthdriver.toml"
            cfg.write_text(cfg.read_text().replace("{name}", "T"))
            w = Walk(make_api(load_game(tmpl), True), "template")
            w.every_type()
            self.assertEqual(w.bad, [])
        finally:
            cleanup(tmpl)

    @unittest.skipUnless(os.environ.get("DD_EXTRA_GAME"), "set DD_EXTRA_GAME to also walk a real game's config")
    def test_extra_game_walks(self):
        src = Path(os.environ["DD_EXTRA_GAME"])
        game = fresh_game(src)
        try:
            w = Walk(make_api(load_game(game), True), src.name)
            w.every_type()
            self.assertEqual(w.bad, [])
        finally:
            cleanup(game)

    def test_info_reads_config(self):
        w = Walk(make_api(load_game(self.root), True))
        info = w.info
        self.assertEqual(info["game"], "Minigame")
        self.assertEqual(info["types"], ["hero", "slime", "coin"])
        self.assertEqual(info["type_meta"]["slime"]["note"], "Look, then versions in any order")
        self.assertEqual(info["protect"], {"keeper": ["edit", "body", "smooth"]})
        self.assertEqual(info["reserved"], ["keeper"])
        self.assertTrue(info["simulated"])
        prompts = w.call("GET", "/prompts")[1]
        self.assertEqual(prompts["types"]["coin"], "One shiny coin.")


class Guards(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        self.game = load_game(self.root)

    def tearDown(self):
        cleanup(self.root)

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

    def test_steps_gate(self):
        api = make_api(self.game, True)
        api.handle("POST", "/api/studio/subjects", {"type": "hero", "name": "Hero"})
        code, out = api.handle("POST", "/api/studio/jobs", {"cmd": "generate", "subject": "hero", "step": "body", "args": {}})
        self.assertEqual((code, out.get("gate"), out.get("blocked_by")), (409, "steps", "start"))

    def test_real_mode_not_set_up_but_export_works(self):
        api = make_api(self.game, False)
        w = Walk(api, "real")
        w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
        code, out = w.call("POST", "/jobs", {"cmd": "reference", "subject": "gold", "step": "start", "args": {}})
        self.assertEqual(code, 501)
        self.assertEqual(out["not_wired"], "action:reference")
        self.assertIn("Not set up yet", out["error"])
        unwired = [k for k, a in w.info["registry"]["actions"].items() if not a["wired"]]
        self.assertIn("reference", unwired)
        self.assertNotIn("export", unwired)
        # Export is real in M1: with every step approved it writes the game contract.
        w.finish("gold", "start")
        w.fill("gold", w.row("gold", "art"))
        doc = api.b.store.load("gold")
        doc["sections"]["stats"]["data"] = {"value": 3}
        doc.setdefault("studio", {}).setdefault("steps", {}).update({s: {"done_at": "2026-01-01T00:00:00"} for s in ("art", "stats")})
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

    def test_pixel_runs_in_real_mode(self):
        api = make_api(self.game, False)
        w = Walk(api, "real")
        w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
        w.finish("gold", "start")
        rel = self._pixel_picture(api, "gold-128.png", 128)
        self.assertNotIn("pixel", [k for k, a in w.info["registry"]["actions"].items() if not a["wired"]])
        self.assertNotIn("pixel", w.row("gold", "art")["not_ready"])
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
        self.assertNotIn("frame", [k for k, a in w.info["registry"]["actions"].items() if not a["wired"]])
        self.assertNotIn("frame", w.row("hero", "body")["not_ready"])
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
        self.assertNotIn("generate", [k for k, a in w.info["registry"]["actions"].items() if not a["wired"]])
        self.assertNotIn("generate", w.row("gold", "art")["not_ready"])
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
        sampler = [n for n in fake.queued[0].values() if n.get("class_type") == "KSampler"][0]
        self.assertEqual((sampler["inputs"]["seed"], sampler["inputs"]["steps"]), (42, 9))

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
        import time

        api, fake = self._fake_api()
        self.game.recipes["coin/art"]["model"] = "frames-2d"
        w = Walk(api, "real")
        w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
        w.finish("gold", "start")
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

    def test_simulate_env_alias(self):
        self.assertTrue(simulate_on({"DD_SIMULATE": "1"}))
        self.assertTrue(simulate_on({"WDB_PIPELINE_SIMULATE": "yes"}))  # release-check: allow
        self.assertFalse(simulate_on({}))


class Picker(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        self.game = load_game(self.root)
        self.toml = self.root / "depthdriver.toml"

    def tearDown(self):
        cleanup(self.root)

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
            self.assertEqual(fit["words"], "Too big for this PC")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                main(["doctor", "--game", str(self.root)])
            self.assertIn("review: qwen3-vl-int8 (game pick): Too big for this PC", buf.getvalue())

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


class Verify(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        self.game = load_game(self.root)
        self.w = Walk(make_api(self.game, True))

    def tearDown(self):
        cleanup(self.root)

    def _verify(self):
        code, out = self.w.call("GET", "/verify")
        self.assertEqual(code, 200, out)
        return out

    def test_pending_lists_workflows_and_actions_in_plain_words(self):
        from depthdriver.core import catalog

        v = self._verify()
        self.assertEqual(v["checked"], 0)
        self.assertEqual(v["total"], len(v["pending"]))
        self.assertGreater(len(v["pending"]), 0)
        self.assertEqual({r["kind"] for r in v["pending"]}, {"workflow", "action"})
        self.assertEqual(v["plan"], [], "no repo plan item waits for confirmation today")
        missing = {w["id"] for w in catalog.workflows() if catalog.workflow_state(w) == "missing"}
        for r in v["pending"]:
            self.assertTrue(r["title"] and r["about"] and r["how"], r)
            self.assertIn(r["scope"], ("workflows", "actions"))
            if r["scope"] == "workflows":
                self.assertNotIn(r["key"], missing, "a workflow with no saved file is Missing, not a check to run")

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

        from depthdriver.core import buildlist

        fake = {"milestones": {"M3": "x"}, "milestone_states": {},
                "items": [{"id": "try-this", "title": "Try this", "needs": "gpu", "status": "pending-verification",
                           "want": "Run it on a real card and see.", "milestone": "M3"}]}
        with mock.patch.object(buildlist, "spec", lambda: fake):
            v = self._verify()
        self.assertEqual(len(v["plan"]), 1)
        self.assertEqual(v["plan"][0]["title"], "Try this")
        self.assertIn("real hardware", v["plan"][0]["how"])


class Feedback(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        self.game = load_game(self.root)
        self.w = Walk(make_api(self.game, True))

    def tearDown(self):
        cleanup(self.root)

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
        code, out = self.w.call("GET", "/feedback")
        self.assertEqual(code, 200, out)
        self.assertEqual(out["new"], 2)
        self.assertEqual([r["id"] for r in out["reports"]], [second["id"], first["id"]])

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


class Pin(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        self.server = make_server(load_game(self.root), host="127.0.0.1", port=0, simulate=True, pin="2468")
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
        self.assertEqual(self.req("GET", "/")[0], 200)  # the page itself stays open
        self.assertEqual(self.req("POST", "/api/studio/login", {"pin": "0000"})[0], 401)
        status, cookie, _ = self.req("POST", "/api/studio/login", {"pin": "2468"})
        self.assertEqual(status, 200)
        jar = cookie.split(";")[0]
        status, _, data = self.req("GET", "/api/studio/info", cookie=jar)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data)["game"], "Minigame")
        self.assertEqual(self.req("GET", "/api/studio/info", cookie="dd_pin=forged")[0], 401)
        self.assertEqual(self.req("GET", "/api/studio/file?path=x", cookie="dd_pin=forged")[0], 401)


if __name__ == "__main__":
    unittest.main()
