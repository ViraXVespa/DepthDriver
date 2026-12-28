"""The 2D path from a first picture to a Godot project: recipe ops (#3066),
sprite bodies and clips (#3044), sheets in the export (#3049), background
removal (#3067) and `dd godot import` (#3068)."""
import json
import shutil
from pathlib import Path

from PIL import Image, ImageDraw

from depthdriver import PKG_DIR
from depthdriver.config.load import load_game
from depthdriver.core import bodyroute
from depthdriver.core.jobs import Job
from depthdriver.data.bodyroute import build_sprite_read
from depthdriver.drivers import spriteanim
from depthdriver.godot.importer import import_content
from depthdriver.smoke import fixtures
from depthdriver.smoke.matte import judge_matte
from depthdriver.studio.backend import Backend
from depthdriver.studio.server import make_api
from tests.helpers import LoadedGameCase, TempDirCase
from tests.unit.test_studio import FakeComfy
from tests.walk import Walk, sample


def figure(path: Path) -> Path:
    im = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([48, 10, 80, 42], fill=(220, 180, 150, 255))
    d.rectangle([44, 42, 84, 118], fill=(40, 90, 200, 255))
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return path


class MaskComfy(FakeComfy):
    def save_all(self, item, folder, keys=("images",)):
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "mask.png"
        im = Image.new("L", (64, 64), 0)
        ImageDraw.Draw(im).rectangle([16, 16, 47, 47], fill=240)
        im.save(path)
        return [path]


class RecipeOps(LoadedGameCase):
    def test_a_generate_job_runs_the_recipe_ops(self):
        self.game.recipes["coin/art"]["ops"] = [{"op": "fit", "size": 32}]
        backend = Backend(self.game)
        backend.create({"type": "coin", "name": "Gold"})
        backend.comfy_client = FakeComfy()
        args = {"count": 1}
        job = Job("generate", "gold", args, gpu=True, simulated=False)
        job.step = "art"
        res = backend.body_for("generate", "gold", args)(job)
        with Image.open(self.root / res["added"][0]["path"]) as im:
            self.assertEqual(im.size, (32, 32))


class RemoveBackground(LoadedGameCase):
    def test_frame_removes_the_background_when_asked(self):
        backend = Backend(self.game)
        backend.create({"type": "coin", "name": "Gold"})
        backend.comfy_client = MaskComfy()
        src = backend.wip() / "gen" / "gold-src.png"
        src.parent.mkdir(parents=True, exist_ok=True)
        plate = Image.new("RGB", (64, 64), (220, 30, 180))
        ImageDraw.Draw(plate).rectangle([16, 16, 47, 47], fill=(200, 40, 40))
        plate.save(src)
        args = {"image": backend.rel(src), "remove_background": True}
        backend.precheck("frame", "gold", args)
        job = Job("frame", "gold", args, gpu=False, simulated=False)
        job.step = "art"
        res = backend.body_for("frame", "gold", args)(job)
        self.assertEqual(res["used"][0]["workflow"], "birefnet-v2")
        with Image.open(self.root / res["out"]) as im:
            self.assertEqual(im.convert("RGBA").getpixel((im.width // 2, im.height // 2))[3], 255)

    def test_the_matte_judge_wants_the_whole_figure(self):
        good = Image.new("L", (fixtures.SIZE, fixtures.SIZE), 0)
        fixtures._figure(ImageDraw.Draw(good), 255)
        good.save(self.root / "good.png")
        Image.new("L", good.size, 255).save(self.root / "bad.png")
        self.assertEqual(judge_matte(self.root / "good.png")["verdict"], "pass")
        self.assertEqual(judge_matte(self.root / "bad.png")["verdict"], "fail")

    def test_background_removal_clears_fringe_and_keeps_an_enclosed_face(self):
        from depthdriver.studio.sprites import _clean_matte
        import numpy as np

        rgb = np.zeros((8, 8, 3), dtype=np.uint8)
        rgb[:] = (220, 30, 180)
        rgb[2:6, 2:6] = (220, 30, 180)
        rgb[2, 2:6] = rgb[5, 2:6] = rgb[2:6, 2] = rgb[2:6, 5] = (180, 140, 40)
        alpha = np.zeros((8, 8), dtype=np.float32)
        alpha[2:6, 2:6] = 255
        alpha[3:5, 3:5] = 0  # the mask dropped the enclosed face
        alpha[0, 3] = 200  # plate fringe on the border
        cleaned = _clean_matte(rgb, alpha)
        self.assertEqual(cleaned[0, 3], 0)
        self.assertEqual(cleaned[3, 3], 255)
        self.assertEqual(cleaned[2, 2], 255)


class SpriteRoute(TempDirCase):
    def setUp(self):
        super().setUp()
        self.root = Path(self.td.name) / "game"
        shutil.copytree(PKG_DIR / "templates" / "project", self.root)
        cfg = self.root / "depthdriver.toml"
        text = cfg.read_text(encoding="utf-8").replace("{name}", "Test")
        cfg.write_text(text + '\n[uses]\nbodies = "2d"\nanimation = ["cutout"]\n', encoding="utf-8")
        self.game = load_game(self.root)
        self.api = make_api(self.game, False)
        self.b = self.api.b
        self.w = Walk(self.api, "sprite")

    def _picture(self, sid, step):
        path = figure(self.b.wip() / "gen" / f"{sid}-{step}.png")
        job = Job("generate", sid, {}, gpu=True, simulated=False)
        job.step = step
        self.b.register(sid, [path], job)
        self.b.set_still_state(sid, {"path": self.b.rel(path), "state": "approved", "view": "front"})

    def test_character_and_npc_reach_an_approved_clip(self):
        self.assertTrue(bodyroute.sprite_only(self.game))
        for type_id in ("character", "npc"):
            sid = type_id
            self.b.create({"type": type_id, "name": sid, "id": sid})
            for row in self.w.subject(sid)["steps"]:
                row = self.w.row(sid, row["id"])
                data = {f["key"]: sample(f) for f in row["fields"] if f.get("required")}
                if not data and row["fields"]:
                    data = {row["fields"][0]["key"]: sample(row["fields"][0])}
                if row["id"] == "animation":
                    data = {"clips": ["walk"]}
                if data:
                    self.b.save_section(sid, row["id"], {"data": data})
                if "mesh" in row["needs"]:
                    self.assertEqual(row["route"], "sprite")
                    self._picture(sid, row["id"])
                    if data.get("measures"):
                        build_sprite_read(self.b.store, type_id, sid, row["id"])
                elif "pictures" in row["needs"]:
                    self._picture(sid, row["id"])
                if "clips" in row["needs"]:
                    self.assertIn("animate", row["actions"])
                    self.assertIn("cutout", row["actions"])
                    job = self.w.run(sid, "animate", row["id"], {"clip": "walk"})
                    self.assertEqual(job["result"]["model"], "sprite", job)
                    self.w.judge(sid, job["result"]["added"][0]["path"], "approved")
                    self.w.run(sid, "sheet", row["id"], {})
                    self.w.finish(sid, row["id"])
                    break
                self.w.finish(sid, row["id"])
            self.assertEqual(self.w.bad, [])
            out = self.b.store.export(sid)
            self.assertEqual(out["frames"]["walk"]["count"], spriteanim.FRAMES)
            self.assertEqual(out["sheets"], [{"clip": "walk", "picture": f"{sid}-sheet-walk.png"}])
            self.assertIn("sheet", {r["kind"] for r in out["art"]})

        godot = Path(self.td.name) / "godot"
        godot.mkdir()
        (godot / "project.godot").write_text("config_version=5\n", encoding="utf-8")
        from depthdriver.core.store import Layout, Store
        from depthdriver.data import write_data_export

        store = Store(self.game, Layout.real(self.game))
        self.addCleanup(store.close)
        write_data_export(store)
        report = import_content(store.lay.export, store.lay.subjects, godot)
        self.assertEqual(sorted(report["subjects"]), ["character", "npc"])
        art = godot / "dd_content" / "art" / "npc" / "npc"
        self.assertTrue((art / "front.png").is_file())
        self.assertTrue((art / "npc-sheet-walk.png").is_file())
        self.assertTrue((godot / "dd_content" / "export" / "data.json").is_file())
        self.assertEqual(import_content(store.lay.export, store.lay.subjects, godot)["files"], report["files"])

    def test_a_cutout_rig_moves_its_parts(self):
        folder = Path(self.td.name) / "rig"
        src = figure(folder / "body.png")
        with Image.open(src) as im:
            im = im.convert("RGBA")
        head = im.crop((0, 0, 128, 42))
        layer = Image.new("RGBA", im.size)
        layer.paste(head)
        layer.save(folder / "head.png")
        rest = im.copy()
        rest.paste((0, 0, 0, 0), (0, 0, 128, 42))
        rest.save(folder / "rest.png")
        (folder / "parts.json").write_text(json.dumps({"rest": {"file": "rest.png"}, "parts": [
            {"name": "head", "file": "head.png", "order": 0, "pivot": [64, 42]}]}), encoding="utf-8")
        rig = spriteanim.load_rig(folder)
        frames = spriteanim.render(im, "walk", size=64, rig=rig)
        self.assertEqual(len(frames), spriteanim.FRAMES)
        self.assertNotEqual(frames[0].tobytes(), frames[2].tobytes())
