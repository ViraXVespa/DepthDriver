"""The assembly painter (issue #864, Gap 4): layered frame-sequence
assembly, generalised from the Video B production's hand-rolled layer
builder — an ordered stack of layers composited frame by frame, each
layer placed once or by a table keyed by frame, and attachment points
as layer data: a piece attached to another layer's anchor is placed
by the attachment, or measured against it when it states its own
place. The synthetic stack is a dark plate, a gold haft with a tip
anchor, and a pale chain with a start anchor — the flail's own shape.
"""
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from depthdriver import clip
from depthdriver.clip import edit as clip_edit
from depthdriver.imaging import assemble

PLATE = (16, 16, 20, 255)
GOLD = (255, 186, 54, 255)
PALE = (240, 230, 180, 255)
SIZE = (80, 40)

needs_ffmpeg = unittest.skipUnless(clip.have_ffmpeg(), "ffmpeg not installed")


def plate():
    return Image.new("RGBA", SIZE, PLATE)


def haft():
    return Image.new("RGBA", (20, 6), GOLD)


def chain():
    return Image.new("RGBA", (16, 6), PALE)


def rig(chain_layer):
    """The plate, the haft (tip anchor at its right end, placed by a
    table: (10, 20) at frame 0, (40, 20) at frame 2), and the chain."""
    return [{"name": "plate", "image": plate()},
            {"name": "haft", "image": haft(), "anchors": {"tip": (19, 3)},
             "at": {0: (10, 20), 2: (40, 20)}},
            chain_layer]


def attached_chain(**kw):
    layer = {"name": "chain", "image": chain(), "anchors": {"start": (0, 3)},
             "attach": {"to": "haft", "mine": "start", "theirs": "tip"}}
    layer.update(kw)
    return layer


def px(frame, x, y):
    return frame.getpixel((x, y))


class Stacking(unittest.TestCase):
    def test_the_upper_layer_wins_the_overlap(self):
        frames, report = assemble.assemble_frames(
            [{"name": "plate", "image": plate()},
             {"name": "haft", "image": haft(), "at": (10, 20)}], 2)
        self.assertEqual(px(frames[0], 15, 22), GOLD)
        self.assertEqual(px(frames[0], 5, 5), PLATE)
        self.assertEqual(report["layers"], ["plate", "haft"])
        self.assertTrue(report["ok"])

    def test_a_static_layer_is_pixel_stable_across_frames(self):
        frames, _ = assemble.assemble_frames(
            [{"name": "plate", "image": plate()},
             {"name": "haft", "image": haft(), "at": (10, 20)}], 4)
        for f in frames[1:]:
            self.assertTrue(np.array_equal(np.array(f), np.array(frames[0])))

    def test_a_placement_table_moves_only_its_own_layer(self):
        frames, _ = assemble.assemble_frames(rig(attached_chain()), 3)
        self.assertEqual(px(frames[0], 15, 22), GOLD)   # the haft at frame 0
        self.assertEqual(px(frames[2], 15, 22), PLATE)  # gone from there by frame 2
        self.assertEqual(px(frames[2], 45, 22), GOLD)   # and standing at its new place
        self.assertEqual(px(frames[1], 15, 22), GOLD)   # frame 1 holds the latest key

    def test_a_layer_may_carry_a_picture_per_frame(self):
        poses = [Image.new("RGBA", (10, 10), c) for c in (GOLD, PALE, GOLD)]
        frames, _ = assemble.assemble_frames(
            [{"name": "plate", "image": plate()},
             {"name": "pose", "image": poses, "at": (30, 10)}], 3)
        self.assertEqual(px(frames[1], 32, 12), PALE)
        self.assertEqual(px(frames[0], 32, 12), GOLD)


class Attachments(unittest.TestCase):
    def test_an_attachment_places_the_piece_on_the_anchor_every_frame(self):
        frames, report = assemble.assemble_frames(rig(attached_chain()), 3)
        (row,) = report["attachments"]
        self.assertEqual((row["resolved"], row["checked"]), (3, 0))
        self.assertEqual(row["worst_gap"], 0.0)
        self.assertTrue(report["ok"])
        # the chain's start stands on the haft's tip: frame 0 the tip is
        # at (29, 23), frame 2 at (59, 23); the chain paints from there
        self.assertEqual(px(frames[0], 30, 22), PALE)
        self.assertEqual(px(frames[2], 60, 22), PALE)
        self.assertEqual(px(frames[0], 60, 22), PLATE)

    def test_a_centre_gripped_chain_is_named_with_its_gap(self):
        # the flail defect itself: the chain placed by hand at (21, 23)
        # on its centre anchor (8, 3), so its start sits 16 px short of
        # the haft's tip at (29, 23)
        layer = attached_chain(at=(21, 23), anchor=(8, 3))
        _frames, report = assemble.assemble_frames(rig(layer), 2)
        self.assertFalse(report["ok"])
        (row,) = report["attachments"]
        self.assertEqual((row["resolved"], row["checked"]), (0, 2))
        self.assertEqual(row["worst_gap"], 16.0)
        self.assertEqual(row["worst_frame"], 0)
        self.assertIn("a mid-part attachment", report["problems"][0])
        self.assertIn("16.0 px", report["problems"][0])

    def test_a_gap_inside_the_tolerance_holds(self):
        layer = attached_chain(at=(28, 23), anchor=(0, 3))
        _frames, report = assemble.assemble_frames(rig(layer), 1, tolerance=1.0)
        self.assertTrue(report["ok"])
        self.assertEqual(report["attachments"][0]["worst_gap"], 1.0)


class Refusals(unittest.TestCase):
    def test_an_empty_stack_refuses(self):
        with self.assertRaisesRegex(ValueError, "layer stack is empty"):
            assemble.assemble_frames([], 3)

    def test_a_layer_with_no_picture_refuses(self):
        with self.assertRaisesRegex(ValueError, "has no picture"):
            assemble.assemble_frames([{"name": "ghost"}], 3)

    def test_a_picture_count_that_is_neither_one_nor_the_run_refuses(self):
        with self.assertRaisesRegex(ValueError, "one picture, or one per frame"):
            assemble.assemble_frames(
                [{"name": "pose", "image": [plate(), plate()]}], 3)

    def test_a_layer_changing_size_between_frames_refuses(self):
        pics = [Image.new("RGBA", (10, 10), GOLD), Image.new("RGBA", (12, 10), GOLD),
                Image.new("RGBA", (10, 10), GOLD)]
        with self.assertRaisesRegex(ValueError, "changes size at frame 1"):
            assemble.assemble_frames([{"name": "pose", "image": pics}], 3)

    def test_a_placement_outside_the_run_is_data_the_table_never_reads(self):
        # a key past the last frame simply never takes effect; a key
        # before frame 0 is refused as not a frame
        with self.assertRaisesRegex(ValueError, "whole numbers from 0"):
            assemble.assemble_frames(
                [{"name": "haft", "image": haft(), "at": {-1: (0, 0)}}], 2)

    def test_an_attachment_to_a_layer_above_refuses(self):
        layers = [attached_chain(),
                  {"name": "haft", "image": haft(), "anchors": {"tip": (19, 3)}}]
        with self.assertRaisesRegex(ValueError, "lower in the stack"):
            assemble.assemble_frames(layers, 2)

    def test_an_undeclared_anchor_refuses(self):
        layer = attached_chain()
        layer["attach"] = {"to": "haft", "mine": "start", "theirs": "end"}
        with self.assertRaisesRegex(ValueError, "does not declare the anchor"):
            assemble.assemble_frames(rig(layer), 2)

    def test_strict_fit_refuses_a_layer_past_the_canvas(self):
        with self.assertRaisesRegex(ValueError, "fit strict refuses"):
            assemble.assemble_frames(
                [{"name": "plate", "image": plate()},
                 {"name": "haft", "image": haft(), "at": (70, 20)}], 1, fit="strict")
        frames, _ = assemble.assemble_frames(
            [{"name": "plate", "image": plate()},
             {"name": "haft", "image": haft(), "at": (70, 20)}], 1, fit="clip")
        self.assertEqual(px(frames[0], 79, 22), GOLD)  # clipped at the edge, not refused


class IdentityPlacement(unittest.TestCase):
    """Issue #2767: a picture covering the canvas at its corner is
    its own composite — the assembled frames are the pictures
    themselves, and a stack of them composites directly."""

    def test_a_single_full_frame_layer_is_the_picture_itself(self):
        arr = np.zeros((40, 80, 4), dtype=np.uint8)
        arr[:] = (200, 100, 50, 128)  # half-clear: the composite must not move it
        arr[5:15, 5:15] = GOLD
        pic = Image.fromarray(arr, "RGBA")
        frames, report = assemble.assemble_frames([{"name": "only", "image": pic}], 3)
        self.assertTrue(report["ok"])
        for got in frames:
            self.assertEqual(got.tobytes(), pic.tobytes())
        self.assertIsNot(frames[0], pic)  # the run never hands back the layer itself

    def test_stacked_full_frame_layers_composite_directly(self):
        bottom = Image.new("RGBA", SIZE, (10, 20, 30, 255))
        top = Image.new("RGBA", SIZE, (200, 100, 50, 128))
        want = Image.alpha_composite(bottom, top)
        frames, _ = assemble.assemble_frames(
            [{"name": "bottom", "image": bottom}, {"name": "top", "image": top}], 2)
        for got in frames:
            self.assertEqual(got.tobytes(), want.tobytes())


@needs_ffmpeg
class Encode(unittest.TestCase):
    def test_the_clip_holds_every_assembled_frame_at_the_canvas_size(self):
        frames, _ = assemble.assemble_frames(rig(attached_chain()), 3)
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "rig.mp4"
            read = assemble.encode_clip(frames, out, fps=6)
            self.assertTrue(out.is_file())
            self.assertEqual(read["frames"], 3)
            self.assertEqual(read["size"], [80, 40])
            self.assertEqual(clip_edit.frame_count(out), 3)
            self.assertAlmostEqual(read["seconds"], 0.5, delta=0.1)

    def test_frames_of_two_sizes_refuse(self):
        frames = [Image.new("RGBA", SIZE), Image.new("RGBA", (40, 40))]
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                assemble.encode_clip(frames, Path(td) / "x.mp4", fps=6)


class Spec(unittest.TestCase):
    def test_the_cli_reads_a_spec_and_writes_frames_and_a_clip(self):
        from depthdriver.cli.main import main
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            plate().save(d / "plate.png")
            haft().save(d / "haft.png")
            chain().save(d / "chain.png")
            spec = {"size": [80, 40], "frames": 3, "fps": 6, "layers": [
                {"name": "plate", "image": "plate.png"},
                {"name": "haft", "image": "haft.png", "anchors": {"tip": [19, 3]},
                 "at": {"0": [10, 20], "2": [40, 20]}},
                {"name": "chain", "image": "chain.png", "anchors": {"start": [0, 3]},
                 "attach": {"to": "haft", "mine": "start", "theirs": "tip"}}]}
            (d / "rig.json").write_text(json.dumps(spec), encoding="utf-8")
            out_dir, clip_out = d / "frames", d / "rig.mp4"
            import io
            from contextlib import redirect_stdout
            argv = ["img", "assemble", str(d / "rig.json"), "--json",
                    "--out-dir", str(out_dir), "--out", str(clip_out)]
            if not clip.have_ffmpeg():
                argv.append("--frames-only")
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = main(argv)
            self.assertEqual(code, 0, buf.getvalue())
            result = json.loads(buf.getvalue())
            self.assertTrue(result["ok"])
            self.assertEqual(len(list(out_dir.glob("*.png"))), 3)
            if clip.have_ffmpeg():
                self.assertTrue(clip_out.is_file())
                self.assertEqual(result["clip"]["frames"], 3)

    def _spec_dir(self, d):
        plate().save(d / "plate.png")
        spec = {"size": [80, 40], "frames": 3, "fps": 6,
                "layers": [{"name": "plate", "image": "plate.png"}]}
        (d / "one.json").write_text(json.dumps(spec), encoding="utf-8")
        return d / "one.json"

    @needs_ffmpeg
    def test_the_cli_clip_only_writes_no_frame_set(self):
        from depthdriver.cli.main import main
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            spec = self._spec_dir(d)
            out_dir, clip_out = d / "frames", d / "one.mp4"
            import io
            from contextlib import redirect_stdout
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = main(["img", "assemble", str(spec), "--json", "--clip-only",
                             "--out-dir", str(out_dir), "--out", str(clip_out)])
            self.assertEqual(code, 0, buf.getvalue())
            result = json.loads(buf.getvalue())
            self.assertTrue(result["ok"])
            self.assertFalse(out_dir.exists())
            self.assertTrue(clip_out.is_file())
            self.assertEqual(result["outputs"], [str(clip_out)])
            self.assertEqual(result["clip"]["frames"], 3)

    def test_the_cli_refuses_frames_only_and_clip_only_together(self):
        from depthdriver.cli.main import main
        with tempfile.TemporaryDirectory() as td:
            spec = self._spec_dir(Path(td))
            import io
            from contextlib import redirect_stdout
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = main(["img", "assemble", str(spec), "--json",
                             "--frames-only", "--clip-only"])
            self.assertNotEqual(code, 0)


class OneShotLoad(unittest.TestCase):
    """Issue #2535: the one-shot form's load is estimated from the
    spec's own declarations before any picture is decoded, and a
    spec past the ceiling refuses in plain words — naming the
    smaller-units route — instead of killing its server silently."""

    def test_the_estimate_counts_each_distinct_picture_once_and_a_canvas_per_frame(self):
        self.assertEqual(assemble.spec_load([(100, 50)], 10, (200, 100)),
                         100 * 50 * 4 + 10 * 200 * 100 * 4)
        self.assertEqual(assemble.spec_load([(10, 10)] * 3, 2, (10, 10)),
                         3 * 400 + 2 * 400)

    def test_the_filed_specimen_estimates_past_the_ceiling(self):
        # 216 frames x 3 layers of 1280x720 pictures, each layer a
        # picture per frame: 648 distinct pictures plus 216 canvases.
        estimate = assemble.spec_load([(1280, 720)] * 648, 216, (1280, 720))
        self.assertGreater(estimate, assemble.MAX_ONE_SHOT_BYTES)

    def _spec(self, td, spec):
        src = Path(td) / "p.png"
        Image.new("RGBA", (10, 10), GOLD).save(src)
        path = Path(td) / "spec.json"
        path.write_text(json.dumps(spec), encoding="utf-8")
        return path

    def _args(self, spec_path, out_dir):
        from types import SimpleNamespace
        return SimpleNamespace(spec=str(spec_path), frames=None, size=None,
                               fps=None, fit="clip", tolerance=1.0,
                               frames_only=True, clip_only=False,
                               out=None, out_dir=str(out_dir))

    def test_an_oversize_spec_refuses_before_loading_and_names_the_route(self):
        from depthdriver.imaging import cli
        with tempfile.TemporaryDirectory() as td:
            spec = self._spec(td, {"size": [4000, 4000], "frames": 100,
                                   "layers": [{"name": "a", "image": "p.png"}]})
            out_dir = Path(td) / "out"
            with self.assertRaises(ValueError) as caught:
                cli.t_assemble(self._args(spec, out_dir))
            self.assertIn("refuses before loading", str(caught.exception))
            self.assertIn("dd clip join", str(caught.exception))
            self.assertFalse(out_dir.exists())

    def test_an_ordinary_spec_still_assembles_through_the_op(self):
        from depthdriver.imaging import cli
        with tempfile.TemporaryDirectory() as td:
            spec = self._spec(td, {"size": [20, 20], "frames": 2,
                                   "layers": [{"name": "a", "image": "p.png"}]})
            out_dir = Path(td) / "out"
            result = cli.t_assemble(self._args(spec, out_dir))
            self.assertEqual(result["frames"], 2)
            self.assertEqual(len(result["outputs"]), 2)
            for path in result["outputs"]:
                self.assertTrue(Path(path).exists())


if __name__ == "__main__":
    unittest.main()
