"""The clip post operators (issue #2585): freeze, shake and flash
as registered ops — named, composable in a chain over files, and
deterministic.

The stills side of the ops registry stood whole; a finished clip
had only one-off verbs. These ops are pinned here by their
measured facts (the output's duration and decoded frame count,
read back), by the chain surface over files (including its refusal
of a mixed picture/file chain), and by byte-stability: the same
clip through the same op twice is the same file.
"""
from __future__ import annotations

import hashlib
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from depthdriver import clip, ops
from depthdriver.clip import edit
from depthdriver.ops import cli as ops_cli
from depthdriver.ops.core import OpError

needs_ffmpeg = unittest.skipUnless(clip.have_ffmpeg(), "ffmpeg not installed")


def _make_clip(folder: Path) -> Path:
    src = folder / "clip.mp4"
    subprocess.run(
        [clip.ffmpeg_path(), "-y", "-f", "lavfi", "-i",
         "testsrc2=size=160x90:rate=24:duration=2",
         "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
         "-shortest", str(src)],
        check=True, capture_output=True)
    return src


@needs_ffmpeg
class PostOpsCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.src = _make_clip(self.tmp)
        self.ctx = ops.Context(root=self.tmp)
        self.all = ops.builtin_ops()

    def run_one(self, op_id, given, src=None):
        return ops.run_op(self.all[op_id], [src or self.src], self.ctx,
                          given)

    def test_registered_as_file_ops(self):
        for op_id in ("freeze", "shake", "flash"):
            op = self.all[op_id]
            self.assertEqual((op.takes, op.makes), ("file", "file"))
            self.assertEqual(op.group, "Post (clips)")

    def test_freeze_grows_the_clip_by_the_hold(self):
        r = self.run_one("freeze", {"at": 1.0, "dur": 0.5})
        self.assertTrue(r.ok)
        self.assertEqual(r.data["out_sec"], 2.5)
        self.assertEqual(r.data["out_frames"], 60)
        self.assertEqual(r.data["audio"], "carried")

    def test_shake_and_flash_hold_the_clips_shape(self):
        r = self.run_one("shake", {"at": 0.5, "dur": 0.5, "amp": 4})
        self.assertEqual(r.data["out_frames"], 48)
        r = self.run_one("flash", {"at": 1.0, "frames": 2})
        self.assertEqual(r.data["out_frames"], 48)
        self.assertEqual(r.data["color"], "0xfff3c4")

    def test_flash_refuses_a_train(self):
        with self.assertRaises(OpError):
            self.run_one("flash", {"at": 1.0, "frames": 12})

    def test_a_span_past_the_end_is_refused_in_plain_words(self):
        with self.assertRaises(OpError) as caught:
            self.run_one("freeze", {"at": 3.0, "dur": 0.5})
        self.assertIn("no frame there", str(caught.exception))

    def test_the_same_clip_through_the_same_op_twice_is_one_file(self):
        a = self.run_one("freeze", {"at": 1.0, "dur": 0.5}).items[0]
        first = hashlib.sha256(Path(a).read_bytes()).hexdigest()
        b = self.run_one("freeze", {"at": 1.0, "dur": 0.5}).items[0]
        self.assertEqual(first,
                         hashlib.sha256(Path(b).read_bytes()).hexdigest())

    def test_chain_over_files_and_the_mixed_refusal(self):
        args = SimpleNamespace(
            game=None, recipe=None, preset=None, set=None, file=None,
            ops="[{op: freeze, at: 1.0, dur: 0.5}, {op: flash, at: 0.5}]",
            inputs=[str(self.src)], out_dir=None)
        res = ops_cli.t_chain(args)
        self.assertEqual(res["files"], 1)
        out = Path(res["outputs"][0])
        self.assertEqual(edit.info(out)["sec"], 2.5)
        args.ops = "[{op: freeze, at: 1.0, dur: 0.5}, {op: trim}]"
        with self.assertRaises(ValueError) as caught:
            ops_cli.t_chain(args)
        self.assertIn("mixes file ops with picture ops",
                      str(caught.exception))


if __name__ == "__main__":
    unittest.main()
