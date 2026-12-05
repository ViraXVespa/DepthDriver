"""Auto-tune loop (drivers/tune.py) with a fake review and a fake edit."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from depthdriver.drivers import tune as T

DOC = {"schema": "dd.checks/1",
       "fix_library": {"no_nose": {"add": "No nose.", "negative": "nose"}},
       "roles": {"side": {"flow": "prompt", "checks": [{"id": "no_nose", "fail_if": "A nose."}]},
                 "mesh": {"flow": "rebuild", "checks": [{"id": "no_nose", "fail_if": "A nose."}]}}}


def fake(failed):
    return {"verdict": "fail" if failed else "pass", "failed": list(failed),
            "checks": [{"id": "no_nose", "pass": not failed, "reason": "nose" if failed else ""}]}


class Tune(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.pic = self.root / "still.png"
        Image.new("RGB", (8, 8), (255, 0, 255)).save(self.pic)
        self.edits = []

    def tearDown(self):
        self.tmp.cleanup()

    def edit(self, prompt, negatives, turn, current, target):
        self.edits.append((prompt, negatives, turn, current.name))
        Image.new("RGB", (8, 8), (turn, 0, 0)).save(target)
        return target

    def test_passes_after_one_edit(self):
        answers = iter([fake(["no_nose"]), fake([])])
        rep = T.run_tune(DOC, self.pic, "side", self.root / "t", lambda _p: next(answers), self.edit)
        self.assertEqual(rep["status"], "pass")
        self.assertEqual(rep["turns"], 1)
        self.assertIn("No nose.", self.edits[0][0])
        self.assertEqual(self.edits[0][1], ["nose"])
        self.assertEqual(self.edits[0][3], "turn-0.png")
        self.assertTrue((self.root / "t" / "report.md").is_file())
        self.assertEqual(json.loads((self.root / "t" / "report.json").read_text())["schema"], "dd.tune/1")

    def test_limit_keeps_every_turn(self):
        rep = T.run_tune(DOC, self.pic, "side", self.root / "t", lambda _p: fake(["no_nose"]), self.edit, turns=2)
        self.assertEqual(rep["status"], "limit")
        self.assertEqual([e[3] for e in self.edits], ["turn-0.png", "turn-1.png"])
        self.assertTrue((self.root / "t" / "turn-2.png").is_file())

    def test_rebuild_and_hold_stop(self):
        rep = T.run_tune(DOC, self.pic, "mesh", self.root / "a", lambda _p: fake(["no_nose"]), self.edit)
        self.assertEqual(rep["status"], "rebuild")
        rep = T.run_tune(DOC, self.pic, "side", self.root / "b", lambda _p: {"failed": ["mystery"], "checks": []}, self.edit)
        self.assertEqual(rep["status"], "hold")
        self.assertEqual(self.edits, [])

    def test_proportion_sentence_replaces_the_fix(self):
        gates = {"measures": [{"id": "thigh", "view": "front", "kind": "ratio", "max": 0.5, "field": "thigh_ratio",
                               "high": "thigh_thick", "low": "thigh_thin"}], "deltas": {}}
        answers = iter([{"failed": ["thigh_thick"], "checks": [],
                         "proportion": {"view": "front", "failed": ["thigh_thick"], "thigh_ratio": 0.6}}, fake([])])
        rep = T.run_tune(DOC, self.pic, "side", self.root / "t", lambda _p: next(answers), self.edit, gates=gates)
        self.assertEqual(rep["status"], "pass")
        self.assertIn("0.60", self.edits[0][0])


if __name__ == "__main__":
    unittest.main()
