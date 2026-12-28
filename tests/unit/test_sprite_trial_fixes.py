"""Fixes from the animated-sprite trial on macos-6gb: output names (#3041),
the active profile on every run path (#3042), export past a bypassed step (#3048)."""
import io
import os
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from PIL import Image

from depthdriver.cli.main import build_parser, cmd_keyset
from depthdriver.comfy.client import Client, _free_name
from depthdriver.core.jobs import Job
from depthdriver.drivers import cutout, run as runner
from depthdriver.imaging import posevar
from depthdriver.studio.backend import ApiError, Backend
from depthdriver.studio.server import make_api
from tests.helpers import LoadedGameCase
from tests.unit.test_cutout import PARTS, FakeRunner, character
from tests.walk import Walk


class ClearingComfy(Client):
    """A ComfyUI whose output folder is cleared after each run, so every run
    is handed the same file name again."""

    def __init__(self, output: Path):
        super().__init__(output_dir=output)
        output.mkdir(parents=True, exist_ok=True)
        self.runs = 0

    def upload(self, path):
        return Path(path).name

    def queue(self, graph):
        self.runs += 1
        return f"prompt-{self.runs}"

    def wait(self, prompt_id, timeout=1200, poll=5, cancelled=None):
        name = "gold-art_00001_.png"
        Image.new("RGB", (16, 16), (self.runs * 40 % 256, 90, 160)).save(self.output_dir / name)
        return {"outputs": {"9": {"images": [{"filename": name, "subfolder": "", "type": "output"}]}}}

    def _fetch(self, info, timeout=180):
        return (self.output_dir / info["filename"]).read_bytes()


def _job(backend, cmd, subject, step, args):
    job = Job(cmd, subject, args, gpu=True, simulated=False)
    job.step = step
    return backend.body_for(cmd, subject, args)(job)


class OutputNames(LoadedGameCase):
    def test_runs_that_reuse_a_comfyui_name_keep_both_pictures(self):
        backend = Backend(self.game)
        backend.create({"type": "coin", "name": "Gold"})
        backend.comfy_client = ClearingComfy(self.root / "comfy-out")
        first = _job(backend, "generate", "gold", "art", {"count": 2})
        second = _job(backend, "generate", "gold", "art", {"count": 1})
        paths = first["outs"] + second["outs"]
        self.assertEqual([Path(p).name for p in paths],
                         ["gold-art_00001_.png", "gold-art_00002_.png", "gold-art_00003_.png"])
        self.assertEqual(list((self.root / "comfy-out").iterdir()), [])
        rows = {s["path"]: s for s in backend.stills(backend.store.load("gold"))}
        for used in first["used"] + second["used"]:
            self.assertEqual(rows[used["path"]]["seed"], used["seed"])
        self.assertEqual(len({(self.root / p).read_bytes() for p in paths}), 3)

    def test_a_name_without_a_counter_gets_one(self):
        taken = self.root / "shot.png"
        self.assertEqual(_free_name(taken), taken)
        taken.write_bytes(b"x")
        self.assertEqual(_free_name(taken).name, "shot-2.png")


class ActiveProfile(LoadedGameCase):
    def setUp(self):
        super().setUp()
        host = self.root / "host.toml"
        host.write_text('[gpu]\nprofile = "macos-6gb"\n', encoding="utf-8")
        patcher = mock.patch.dict(os.environ, {"DD_HOST_FILE": str(host)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.backend = Backend(self.game)
        self.backend.create({"type": "coin", "name": "Gold"})

    def test_a_studio_generate_job_runs_the_profiles_workflow(self):
        self.backend.comfy_client = ClearingComfy(self.root / "comfy-out")
        planned = self.backend.run_plan("gold", "art", "generate")["plan"]["workflow"]
        res = _job(self.backend, "generate", "gold", "art", {"count": 1})
        self.assertEqual(planned, "ssd-1b")
        self.assertEqual(res["used"][0]["workflow"], "ssd-1b")

    def test_the_cutout_driver_picks_the_profiles_edit_workflow(self):
        src = self.root / "knight.png"
        character().save(src)
        with mock.patch.object(cutout.runner, "run", FakeRunner().run):
            report = cutout.build_rig(self.game, src, PARTS, dest=self.root / "rig", type_id="hero")
        self.assertIn("ssd-1b-edit", report["problems"][0])

    def test_the_pose_variant_generator_picks_the_profiles_edit_workflow(self):
        src = self.root / "master.png"
        character().save(src)
        seen = []
        real = runner.run

        def dry(game, kind, **kw):
            kw.pop("client"), kw.pop("dest")
            plan = real(game, kind, dry=True, **kw)
            seen.append(plan.workflow["id"])
            plan.dest = src
            return plan

        with mock.patch.object(runner, "run", dry):
            posevar.edit_generator(self.game, src)("Turn the head.", 0)
        self.assertEqual(seen, ["ssd-1b-edit"])

    def test_keyset_is_not_refused_for_a_missing_frames_workflow(self):
        args = build_parser().parse_args(["keyset", "--game", str(self.root), "--subject", "gold",
                                          "--step", "art", "--master", "m.png", "--guide", "a=g.png"])
        out = io.StringIO()
        with redirect_stdout(out):
            code = cmd_keyset(args)
        self.assertEqual(code, 1)
        self.assertIn("m.png", out.getvalue())
        self.assertNotIn("Z-Image", out.getvalue())
        self.assertNotIn("leaves", out.getvalue())

    def test_a_hidden_action_says_why_it_is_hidden(self):
        self.backend.set_step("gold", "start", {"action": "finish"})
        with self.assertRaises(ApiError) as caught:
            self.backend.check_step_job("tile", "gold", "art", {})
        self.assertIn("tile is hidden on Art", caught.exception.message)
        self.assertIn("Qwen", caught.exception.message)
        with self.assertRaises(ApiError) as caught:
            self.backend.check_step_job("film", "gold", "art", {})
        self.assertIn("film is not an action on Art", caught.exception.message)


class BypassExport(LoadedGameCase):
    def test_a_bypassed_step_does_not_block_the_export(self):
        api = make_api(self.game, True)
        w = Walk(api, "bypass")
        w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
        code, out = w.call("POST", "/subjects/gold/chain", {"edits": [{"op": "bypass", "step": "stats"}]})
        self.assertEqual(code, 200, out)
        w.finish("gold", "start")
        data = w.fill("gold", w.row("gold", "art"))
        w.make("gold", w.row("gold", "art"), data)
        doc = api.b.store.load("gold")
        self.assertTrue(api.b.gates(doc)["export"]["ok"])
        w.run("gold", "export", "export", {})
        self.assertEqual(w.bad, [])
        self.assertEqual(w.row("gold", "export")["status"], "done")
