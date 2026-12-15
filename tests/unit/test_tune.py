"""Auto-tune loop (drivers/tune.py) with a fake review and a fake edit."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from tests.helpers import TempDirCase

from PIL import Image

from depthdriver.drivers import tune as T

DOC = {"schema": "dd.checks/1",
       "fix_library": {"no_nose": {"add": "No nose.", "negative": "nose"}},
       "roles": {"side": {"flow": "prompt", "checks": [{"id": "no_nose", "fail_if": "A nose."}]},
                 "mesh": {"flow": "rebuild", "checks": [{"id": "no_nose", "fail_if": "A nose."}]}}}


def fake(failed):
    return {"verdict": "fail" if failed else "pass", "failed": list(failed),
            "checks": [{"id": "no_nose", "pass": not failed, "reason": "nose" if failed else ""}]}


class Tune(TempDirCase):
    def setUp(self):
        super().setUp()
        self.root = Path(self.td.name)
        self.pic = self.root / "still.png"
        Image.new("RGB", (8, 8), (255, 0, 255)).save(self.pic)
        self.edits = []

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

    def test_tune_records_the_seed_each_turn_used(self):
        rep = T.run_tune(DOC, self.pic, "side", self.root / "t", lambda _p: fake(["no_nose"]), self.edit,
                         turns=2, seed=100)
        self.assertEqual(rep["status"], "limit")
        self.assertEqual(rep["seed"], 100)
        self.assertEqual([s["seed"] for s in rep["steps"]], [100, 101, 102])
        self.assertIn("Seed 101.", (self.root / "t" / "report.md").read_text(encoding="utf-8"))

    def test_tune_without_a_seed_records_none(self):
        rep = T.run_tune(DOC, self.pic, "side", self.root / "t", lambda _p: fake(["no_nose"]), self.edit, turns=1)
        self.assertNotIn("seed", rep)
        self.assertTrue(all("seed" not in s for s in rep["steps"]))

    def test_editor_re_runs_with_the_recorded_seed(self):
        from types import SimpleNamespace
        from unittest import mock

        from tests.helpers import cleanup, fresh_game

        from depthdriver.config.load import load_game

        root = fresh_game()
        try:
            game = load_game(root)
            seen = []

            def fake_run(_game, _kind, **kw):
                seen.append(kw["seed"])
                dest = Path(kw["dest"])
                dest.mkdir(parents=True, exist_ok=True)
                out = dest / "edit-out.png"
                Image.new("RGB", (8, 8), (1, 0, 0)).save(out)
                return SimpleNamespace(dest=out)

            edit = T.comfy_editor(game, type_id="coin", step="art", seed=100)
            with mock.patch("depthdriver.drivers.run.run", side_effect=fake_run):
                rep = T.run_tune(DOC, self.pic, "side", self.root / "t", lambda _p: fake(["no_nose"]), edit,
                                 turns=2, seed=100)
            self.assertEqual(seen, [101, 102])
            self.assertEqual([s["seed"] for s in rep["steps"]], [100, 101, 102])
        finally:
            cleanup(root)

    def test_rebuild_and_hold_stop(self):
        rep = T.run_tune(DOC, self.pic, "mesh", self.root / "a", lambda _p: fake(["no_nose"]), self.edit)
        self.assertEqual(rep["status"], "rebuild")
        rep = T.run_tune(DOC, self.pic, "side", self.root / "b", lambda _p: {"failed": ["mystery"], "checks": []}, self.edit)
        self.assertEqual(rep["status"], "hold")
        self.assertEqual(self.edits, [])

    def test_unjudged_review_holds_without_editing(self):
        # Issue #279: the reviewer never answered the check. No edit is
        # computed from a verdict nobody gave; the tune holds, the starting
        # picture is the result, and the gap is on the record.
        rep = T.run_tune(DOC, self.pic, "side", self.root / "t",
                         lambda _p: {"verdict": "fail", "failed": [], "unjudged": ["no_nose"], "checks": []},
                         self.edit)
        self.assertEqual(rep["status"], "hold")
        self.assertEqual(self.edits, [])
        self.assertEqual(rep["image"], "turn-0.png")
        step = rep["steps"][0]
        self.assertEqual(step["unjudged"], ["no_nose"])
        self.assertIn("no_nose", step["note"])
        self.assertIn("Not judged: no_nose", (self.root / "t" / "report.md").read_text(encoding="utf-8"))

    def test_a_judged_failure_still_acts_beside_an_unjudged_check(self):
        answers = iter([{"verdict": "fail", "failed": ["no_nose"], "unjudged": ["other"],
                         "checks": [{"id": "no_nose", "pass": False, "reason": "nose"}]},
                        fake([])])
        rep = T.run_tune(DOC, self.pic, "side", self.root / "t", lambda _p: next(answers), self.edit)
        self.assertEqual(rep["status"], "pass")
        self.assertEqual(len(self.edits), 1)
        self.assertEqual(rep["steps"][0]["unjudged"], ["other"])

    def test_proportion_sentence_replaces_the_fix(self):
        gates = {"measures": [{"id": "thigh", "view": "front", "kind": "ratio", "max": 0.5, "field": "thigh_ratio",
                               "high": "thigh_thick", "low": "thigh_thin"}], "deltas": {}}
        answers = iter([{"failed": ["thigh_thick"], "checks": [],
                         "proportion": {"view": "front", "failed": ["thigh_thick"], "thigh_ratio": 0.6}}, fake([])])
        rep = T.run_tune(DOC, self.pic, "side", self.root / "t", lambda _p: next(answers), self.edit, gates=gates)
        self.assertEqual(rep["status"], "pass")
        self.assertIn("0.60", self.edits[0][0])


class SourceMatch(TempDirCase):
    """The tune-source-match addition: a turn that drifted from the starting
    picture's silhouette earns one match sentence, said once per run."""

    def setUp(self):
        super().setUp()
        self.root = Path(self.td.name)
        from tests.unit.test_studio import figure

        self.pic = figure(self.root / "source.png")
        self.edits = []

    def edit(self, prompt, negatives, turn, current, target):
        from tests.unit.test_studio import figure

        self.edits.append(turn)
        return figure(target, shift=30)  # every edit drifts the same way

    def test_a_drifted_turn_earns_one_sentence_said_once(self):
        answers = iter([fake(["no_nose"]), fake(["no_nose"]), fake([])])
        rep = T.run_tune(DOC, self.pic, "side", self.root / "t", lambda _p: next(answers), self.edit,
                         turns=3, source=self.pic)
        self.assertEqual(rep["status"], "pass")
        matched = [(s["turn"], s["match"]) for s in rep["steps"] if s.get("match")]
        self.assertEqual(len(matched), 1, rep["steps"])
        self.assertEqual(matched[0][0], 1, "the drift is named on the first edited turn, not repeated")
        self.assertTrue(any("further right" in line for line in matched[0][1]))
        report = (self.root / "t" / "report.md").read_text(encoding="utf-8")
        self.assertEqual(report.count("Source match:"), 1)

    def test_no_source_no_sentences(self):
        answers = iter([fake(["no_nose"]), fake([])])
        rep = T.run_tune(DOC, self.pic, "side", self.root / "t", lambda _p: next(answers), self.edit)
        self.assertFalse(any(s.get("match") for s in rep["steps"]))


class Cancel(TempDirCase):
    """The cancel seam: run_tune checks the callback between turns, and a ComfyCancelled out of
    an edit propagates as a cancel — never as an 'error' report, and no report is written."""

    def setUp(self):
        super().setUp()
        self.root = Path(self.td.name)
        self.pic = self.root / "still.png"
        Image.new("RGB", (8, 8), (255, 0, 255)).save(self.pic)
        self.edits = []

    def edit(self, prompt, negatives, turn, current, target):
        self.edits.append(turn)
        Image.new("RGB", (8, 8), (turn, 0, 0)).save(target)
        return target

    def test_cancelled_before_the_first_turn(self):
        from depthdriver.comfy.client import ComfyCancelled

        reviews = []
        with self.assertRaises(ComfyCancelled):
            T.run_tune(DOC, self.pic, "side", self.root / "t",
                       lambda p: reviews.append(p) or fake(["no_nose"]), self.edit,
                       cancelled=lambda: True)
        self.assertEqual(reviews, [], "a cancelled tune still ran a review")
        self.assertEqual(self.edits, [])
        self.assertFalse((self.root / "t" / "report.json").exists(), "a cancelled tune wrote a report")

    def test_cancelled_between_turns(self):
        from depthdriver.comfy.client import ComfyCancelled

        checks = {"n": 0}

        def cancelled():
            checks["n"] += 1
            return checks["n"] > 1  # the first turn runs; the cancel lands before the second

        with self.assertRaises(ComfyCancelled):
            T.run_tune(DOC, self.pic, "side", self.root / "t", lambda _p: fake(["no_nose"]), self.edit,
                       turns=4, cancelled=cancelled)
        self.assertEqual(self.edits, [1], "the tune kept editing after the cancel")
        self.assertFalse((self.root / "t" / "report.json").exists(), "a cancelled tune wrote a report")

    def test_an_edits_cancel_is_not_an_error_report(self):
        from depthdriver.comfy.client import ComfyCancelled

        def edit(prompt, negatives, turn, current, target):
            raise ComfyCancelled("Cancelled")

        with self.assertRaises(ComfyCancelled):
            T.run_tune(DOC, self.pic, "side", self.root / "t", lambda _p: fake(["no_nose"]), edit)
        self.assertFalse((self.root / "t" / "report.json").exists(), "a cancelled tune wrote a report")

    def test_editor_forwards_the_callback_to_the_run(self):
        from types import SimpleNamespace
        from unittest import mock

        from tests.helpers import cleanup, fresh_game

        from depthdriver.comfy.client import ComfyCancelled
        from depthdriver.config.load import load_game

        root = fresh_game()
        try:
            game = load_game(root)
            seen = []

            def fake_run(_game, _kind, **kw):
                seen.append(kw.get("cancelled"))
                if kw.get("cancelled") and kw["cancelled"]():
                    raise ComfyCancelled("Cancelled")
                dest = Path(kw["dest"])
                dest.mkdir(parents=True, exist_ok=True)
                out = dest / "edit-out.png"
                Image.new("RGB", (8, 8), (1, 0, 0)).save(out)
                return SimpleNamespace(dest=out)

            with mock.patch("depthdriver.drivers.run.run", side_effect=fake_run):
                edit = T.comfy_editor(game, type_id="coin", step="art", seed=100, cancelled=lambda: True)
                with self.assertRaises(ComfyCancelled):
                    edit("fix it", [], 1, self.pic, self.root / "turn-1.png")
                edit = T.comfy_editor(game, type_id="coin", step="art", seed=100, cancelled=lambda: False)
                out = edit("fix it", [], 1, self.pic, self.root / "turn-1.png")
                self.assertTrue(Path(out).is_file())
            self.assertEqual(len(seen), 2)
            self.assertTrue(all(c is not None for c in seen), "the editor never passed its callback to the run")
        finally:
            cleanup(root)


class StandingLines(TempDirCase):
    """Issue #2065: the caller's standing lines — locked structural lines and
    re-statements — ride every turn's edit text exactly as written."""

    def setUp(self):
        super().setUp()
        self.root = Path(self.td.name)
        self.pic = self.root / "still.png"
        Image.new("RGB", (8, 8), (255, 0, 255)).save(self.pic)
        self.prompts = []

    def edit(self, prompt, negatives, turn, current, target):
        self.prompts.append(prompt)
        Image.new("RGB", (8, 8), (turn, 0, 0)).save(target)
        return target

    def test_lines_ride_every_turn_and_stand_on_the_report(self):
        locked = ["A flat magenta background."]
        restate = ["Five fingers on each hand."]
        answers = iter([fake(["no_nose"]), fake(["no_nose"]), fake([])])
        rep = T.run_tune(DOC, self.pic, "side", self.root / "t", lambda _p: next(answers),
                         self.edit, turns=3, locked=locked, restate=restate)
        self.assertEqual(rep["status"], "pass")
        self.assertEqual(len(self.prompts), 2)
        for prompt in self.prompts:
            self.assertEqual(prompt.count("A flat magenta background."), 1)
            self.assertEqual(prompt.count("Five fingers on each hand."), 1)
        self.assertEqual(rep["locked"], locked)
        self.assertEqual(rep["restate"], restate)

    def test_no_standing_lines_keeps_the_plain_edit_text(self):
        self.assertEqual(
            T.edit_prompt(["No nose."]),
            "Edit Picture 1. It is the still to change. Change only what this says. "
            "Keep the pose, the camera, the framing, and the background. No nose.")
        answers = iter([fake(["no_nose"]), fake([])])
        rep = T.run_tune(DOC, self.pic, "side", self.root / "t", lambda _p: next(answers), self.edit)
        self.assertNotIn("locked", rep)
        self.assertNotIn("restate", rep)


if __name__ == "__main__":
    unittest.main()
