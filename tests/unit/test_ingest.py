"""Ingesting outside art: the grid slicing and provenance in depthdriver/ingest.py,
and the studio path built on them (see TestIngestStudio below)."""
import base64
import io
import unittest

from PIL import Image

from depthdriver import ingest
from depthdriver.config.load import load_game
from depthdriver.studio.server import make_api
from tests.helpers import cleanup, fresh_game
from tests.walk import Walk


def _sheet(cols=4, rows=2, cell=16):
    """A drawn sheet whose every cell is a distinct flat colour, so a slice can
    be checked against the cell it must have come from."""
    im = Image.new("RGBA", (cols * cell, rows * cell), (0, 0, 0, 0))
    px = im.load()
    for i in range(cols * rows):
        colour = (10 + i * 20, 30 + i * 15, 200 - i * 10, 255)
        for x in range((i % cols) * cell, (i % cols + 1) * cell):
            for y in range((i // cols) * cell, (i // cols + 1) * cell):
                px[x, y] = colour
    return im


def _centre(frame):
    return frame.load()[frame.width // 2, frame.height // 2]


class TestSliceGrid(unittest.TestCase):
    def test_slices_in_row_major_order(self):
        out = ingest.slice_grid(_sheet(), 4, 2)
        self.assertEqual(len(out["frames"]), 8)
        self.assertEqual(out["cell"], (16, 16))
        self.assertEqual(out["skipped"], 0)
        for i, frame in enumerate(out["frames"]):
            self.assertEqual(_centre(frame), (10 + i * 20, 30 + i * 15, 200 - i * 10, 255),
                             f"frame {i} is not cell {i}")

    def test_a_single_cell_is_the_whole_picture(self):
        im = _sheet(1, 1, 32)
        out = ingest.slice_grid(im, 1, 1)
        self.assertEqual(len(out["frames"]), 1)
        self.assertEqual(out["frames"][0].size, (32, 32))

    def test_trailing_empty_cells_are_left_out_and_counted(self):
        im = _sheet()
        px = im.load()
        for i in (6, 7):  # clear the last two cells: a part-empty final row
            for x in range((i % 4) * 16, (i % 4 + 1) * 16):
                for y in range(16, 32):
                    px[x, y] = (0, 0, 0, 0)
        out = ingest.slice_grid(im, 4, 2)
        self.assertEqual(len(out["frames"]), 6)
        self.assertEqual(out["skipped"], 2)

    def test_an_empty_cell_in_the_middle_is_kept(self):
        im = _sheet()
        px = im.load()
        for x in range(16, 32):  # cell 1 only
            for y in range(0, 16):
                px[x, y] = (0, 0, 0, 0)
        out = ingest.slice_grid(im, 4, 2)
        self.assertEqual(len(out["frames"]), 8)
        self.assertEqual(out["skipped"], 0)

    def test_a_sheet_of_nothing_is_refused(self):
        with self.assertRaisesRegex(ValueError, "every cell"):
            ingest.slice_grid(Image.new("RGBA", (32, 32), (0, 0, 0, 0)), 2, 2)

    def test_a_sheet_that_does_not_divide_is_refused_in_plain_words(self):
        with self.assertRaisesRegex(ValueError, "does not divide"):
            ingest.slice_grid(Image.new("RGBA", (130, 32), (1, 2, 3, 255)), 4, 2)

    def test_bad_grids_are_refused(self):
        im = _sheet()
        for cols, rows in ((0, 2), (4, 0), (-1, 2), (65, 1), (2.5, 2), (True, 2)):
            with self.assertRaises(ValueError, msg=f"grid {cols}x{rows}"):
                ingest.slice_grid(im, cols, rows)


class TestProvenance(unittest.TestCase):
    def test_the_record_names_the_file_grid_and_frame(self):
        prov = ingest.provenance("walk-sheet.png", 4, 2, 3)
        self.assertEqual(prov, {"file": "walk-sheet.png", "grid": [4, 2], "frame": 3})
        self.assertIn("walk-sheet.png", ingest.provenance_words(prov))
        self.assertIn("frame 4", ingest.provenance_words(prov))

    def test_a_whole_picture_has_no_frame(self):
        prov = ingest.provenance("portrait.png", 1, 1, None)
        self.assertEqual(ingest.provenance_words(prov), "brought in from portrait.png")


def _upload(api, sid, name, image):
    buf = io.BytesIO()
    image.save(buf, "PNG")
    code, out = api.handle("POST", f"/api/studio/subjects/{sid}/ingest-source",
                           {"filename": name, "data": base64.b64encode(buf.getvalue()).decode()})
    assert code == 200, out
    return out


class TestIngestStudio(unittest.TestCase):
    """The fixture proof: a drawn sheet with known frames goes in through the
    studio's own doors, and the approval flow treats what lands exactly like
    made art."""

    def setUp(self):
        self.root = fresh_game()
        self.game = load_game(self.root)

    def tearDown(self):
        cleanup(self.root)

    def _coin_on_art(self, simulate):
        api = make_api(self.game, simulate)
        w = Walk(api, "sim" if simulate else "real")
        w.call("POST", "/subjects", {"type": "coin", "name": "Gold"})
        w.finish("gold", "start")
        w.fill("gold", w.row("gold", "art"))
        return api, w

    def _hero_on_animation(self):
        api = make_api(self.game, True)
        w = Walk(api, "sim")
        w.call("POST", "/subjects", {"type": "hero", "name": "Hero"})
        w.finish("hero", "start")
        w.fill("hero", w.row("hero", "details"))
        w.finish("hero", "details")
        w.make("hero", w.row("hero", "body"), w.fill("hero", w.row("hero", "body")))
        w.fill("hero", w.row("hero", "animation"))
        return api, w

    def test_preview_shows_the_slices_and_registers_nothing(self):
        api, w = self._coin_on_art(True)
        stored = _upload(api, "gold", "coins-sheet.png", _sheet(4, 2))
        self.assertEqual((stored["width"], stored["height"]), (64, 32))
        code, prev = api.handle("POST", "/api/studio/subjects/gold/ingest-preview",
                                {"source": stored["source"], "cols": 4, "rows": 2})
        self.assertEqual(code, 200, prev)
        self.assertEqual(prev["cell"], [16, 16])
        self.assertEqual(len(prev["frames"]), 8)
        for i, rel in enumerate(prev["frames"]):
            with Image.open(self.root / rel) as frame:
                self.assertEqual(_centre(frame.convert("RGBA")), (10 + i * 20, 30 + i * 15, 200 - i * 10, 255),
                                 f"preview frame {i} is not cell {i}")
        self.assertEqual(w.subject("gold")["stills"], [], "a preview must not register anything")

    def test_preview_refuses_a_grid_the_sheet_does_not_divide_by(self):
        api, w = self._coin_on_art(True)
        stored = _upload(api, "gold", "coins-sheet.png", _sheet(4, 2))
        code, out = api.handle("POST", "/api/studio/subjects/gold/ingest-preview",
                               {"source": stored["source"], "cols": 3, "rows": 2})
        self.assertEqual(code, 400)
        self.assertIn("does not divide", out["error"])

    def _frames_flow(self, simulate):
        api, w = self._coin_on_art(simulate)
        stored = _upload(api, "gold", "coins-sheet.png", _sheet(3, 1))
        job = w.run("gold", "ingest", "art", {"source": stored["source"], "cols": 3, "rows": 1})
        self.assertEqual(job["result"]["frames"], 3)
        stills = [s for s in w.subject("gold")["stills"] if s["step"] == "art"]
        self.assertEqual(len(stills), 3)
        for i, row in enumerate(sorted(stills, key=lambda s: s["ingested"]["frame"])):
            self.assertEqual(row["state"], "pending", "ingested art is never silently trusted")
            self.assertEqual(row["cmd"], "ingest")
            self.assertEqual(row["ingested"], {"file": "coins-sheet.png", "grid": [3, 1], "frame": i})
            with Image.open(self.root / row["path"]) as frame:
                self.assertEqual(_centre(frame.convert("RGBA")), (10 + i * 20, 30 + i * 15, 200 - i * 10, 255),
                                 f"registered frame {i} holds the wrong cell")
        # The approval flow treats them like made art: one OK and one
        # rejection, and the step finishes on the approved picture.
        by_frame = {s["ingested"]["frame"]: s for s in stills}
        self.assertEqual(w.judge("gold", by_frame[0]["path"], "approved"), 200)
        self.assertEqual(w.judge("gold", by_frame[1]["path"], "rejected"), 200)
        states = {s["ingested"]["frame"]: s["state"] for s in w.subject("gold")["stills"]}
        self.assertEqual(states, {0: "approved", 1: "rejected", 2: "pending"})
        kept = self.root / [s for s in w.subject("gold")["stills"]
                            if s["ingested"]["frame"] == 0][0]["kept"]
        self.assertTrue(kept.is_file(), "approving an ingested picture keeps it like a made one")
        w.finish("gold", "art")

    def test_frames_land_as_pictures_with_provenance_and_wait_for_an_ok(self):
        self._frames_flow(True)

    def test_frames_flow_in_real_mode_too(self):
        self._frames_flow(False)

    def test_a_sheet_ingests_as_a_clip_and_finishes_the_animation_step(self):
        api, w = self._hero_on_animation()
        walk = _upload(api, "hero", "walk-sheet.png", _sheet(4, 2))
        job = w.run("hero", "ingest", "animation", {"source": walk["source"], "cols": 4, "rows": 2, "clip": "walk"})
        self.assertEqual(job["result"]["frames"], 8)
        frames = sorted((api.b.wip() / "review" / "hero-walk").glob("down-*.png"))
        frames = [p for p in frames if p.name != "down-sheet.png"]
        self.assertEqual(len(frames), 8)
        for i, path in enumerate(frames):
            with Image.open(path) as frame:
                self.assertEqual(_centre(frame.convert("RGBA")), (10 + i * 20, 30 + i * 15, 200 - i * 10, 255),
                                 f"clip frame {i} holds the wrong cell")
        idle = _upload(api, "hero", "idle-sheet.png", _sheet(2, 1))
        w.run("hero", "ingest", "animation", {"source": idle["source"], "cols": 2, "rows": 1, "clip": "idle"})
        clips = {s["clip"]: s for s in w.subject("hero")["stills"] if s.get("clip")}
        self.assertEqual(set(clips), {"walk", "idle"})
        for clip, row in clips.items():
            self.assertEqual(row["state"], "pending")
            self.assertEqual(row["ingested"]["file"], f"{clip}-sheet.png")
            self.assertEqual(w.judge("hero", row["path"], "approved"), 200)
        # The packed sheet action reads the ingested frames back — the clip
        # layout is the pipeline's own, not a side door. (Practice mode's
        # sheet result reports the clips it found under "frames".)
        job = w.run("hero", "sheet", "animation", {})
        self.assertEqual(set(job["result"]["frames"]), {"walk", "idle"})
        w.finish("hero", "animation")

    def test_a_single_picture_ingests_whole(self):
        api, w = self._coin_on_art(False)
        stored = _upload(api, "gold", "one-coin.png", _sheet(1, 1, 32))
        job = w.run("gold", "ingest", "art", {"source": stored["source"], "cols": 1, "rows": 1})
        self.assertEqual(job["result"]["frames"], 1)
        stills = [s for s in w.subject("gold")["stills"] if s["step"] == "art"]
        self.assertEqual(len(stills), 1)
        self.assertEqual(stills[0]["ingested"], {"file": "one-coin.png", "grid": [1, 1], "frame": None})


class TestIngestCli(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        self.game = load_game(self.root)

    def tearDown(self):
        cleanup(self.root)

    def test_dd_ingest_registers_frames_waiting_for_an_ok(self):
        import argparse

        api = make_api(self.game, False)
        code, _out = api.handle("POST", "/api/studio/subjects", {"type": "coin", "name": "Gold"})
        self.assertEqual(code, 200)
        sheet = self.root / "loose-sheet.png"
        _sheet(2, 2).save(sheet)
        args = argparse.Namespace(game=str(self.root), subject="gold", file=str(sheet),
                                  cols=2, rows=2, clip=None, step="art")
        self.assertEqual(ingest._cmd_ingest(args), 0)
        backend = api.b
        stills = [s for s in backend.stills(backend._load("gold")) if s.get("cmd") == "ingest"]
        self.assertEqual(len(stills), 4)
        self.assertTrue(all(s["state"] == "pending" for s in stills))
        self.assertEqual({s["ingested"]["frame"] for s in stills}, {0, 1, 2, 3})
        self.assertTrue(all(s["ingested"]["file"] == "loose-sheet.png" for s in stills))


if __name__ == "__main__":
    unittest.main()
