"""The agent-route tune loop (drivers/agent_tune.py, issue #2065).

A session the agent answers question by question, over the one run_tune:
the scripted agent below is the test double for the agent's own reviewer
and editor — verdict objects in, edited pictures in, no ComfyUI anywhere.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from PIL import Image

from tests.helpers import TempDirCase

from depthdriver.drivers import agent_tune as AT

DOC = {"schema": "dd.checks/1",
       "fix_library": {"no_nose": {"add": "No nose.", "negative": "nose"},
                       "extra_arm": {"add": "Exactly two arms.", "negative": "extra arm"}},
       "roles": {"side": {"flow": "prompt",
                          "checks": [{"id": "no_nose", "fail_if": "A nose."},
                                     {"id": "extra_arm", "fail_if": "More than two arms."}]}}}

LOCKED = "Flat magenta background, even light, no text."
RESTATE = "Hands and feet fully drawn; five fingers on each hand."


def verdict(failed, unjudged=None):
    out = {"verdict": "fail" if failed else "pass", "failed": list(failed),
           "checks": [{"id": cid, "pass": cid not in failed, "reason": ""}
                      for cid in ("no_nose", "extra_arm")]}
    if unjudged:
        out["unjudged"] = list(unjudged)
    return out


class AgentTune(TempDirCase):
    def setUp(self):
        super().setUp()
        self.root = Path(self.td.name)
        self.pic = self.root / "still.png"
        Image.new("RGB", (8, 8), (255, 0, 255)).save(self.pic)
        self.dest = self.root / "session"
        self.prompts = []
        self.made = 0

    def drive(self, view, verdicts):
        """Answer the session's questions until it finishes: scripted
        verdicts for review questions, a fresh PNG per edit question."""
        answers = iter(verdicts)
        while view["state"] == "awaiting":
            ask = view["ask"]
            if ask["kind"] == "review":
                view = AT.answer(self.dest, DOC, verdict=next(answers))
            else:
                self.prompts.append(ask["prompt"])
                self.made += 1
                made = self.root / f"agent-edit-{self.made}.png"
                Image.new("RGB", (8, 8), (self.made, 0, 0)).save(made)
                view = AT.answer(self.dest, DOC, image=str(made))
        return view

    def test_agent_run_completes_with_the_local_report_shape(self):
        view = AT.start(self.dest, DOC, self.pic, "side")
        self.assertEqual(view["state"], "awaiting")
        ask = view["ask"]
        self.assertEqual(ask["kind"], "review")
        self.assertEqual(ask["turn"], 0)
        self.assertEqual([c["id"] for c in ask["checks"]], ["no_nose", "extra_arm"])
        self.assertEqual(ask["checks"][0]["fail_if"], "A nose.")
        view = self.drive(view, [verdict(["no_nose"]), verdict([])])
        self.assertEqual(view["state"], "done")
        report = view["report"]
        self.assertEqual(report["schema"], "dd.tune/1")
        self.assertEqual(report["status"], "pass")
        self.assertEqual(report["turns"], 1)
        on_disk = json.loads((self.dest / "report.json").read_text())
        self.assertEqual(on_disk["schema"], "dd.tune/1")
        self.assertEqual(on_disk["status"], "pass")
        self.assertTrue((self.dest / "report.md").is_file())

    def test_unjudged_check_holds_the_loop_and_is_named(self):
        view = AT.start(self.dest, DOC, self.pic, "side")
        view = self.drive(view, [verdict([], unjudged=["extra_arm"])])
        report = view["report"]
        self.assertEqual(report["status"], "hold")
        self.assertNotEqual(report["status"], "pass")
        step = report["steps"][0]
        self.assertEqual(step["unjudged"], ["extra_arm"])
        self.assertEqual(step["action"], "hold")
        self.assertIn("extra_arm", step["note"])
        self.assertEqual(self.prompts, [])  # no edit was ever asked for

    def test_locked_and_restate_lines_survive_every_turn_byte_identical(self):
        view = AT.start(self.dest, DOC, self.pic, "side", locked=[LOCKED], restate=[RESTATE])
        view = self.drive(view, [verdict(["no_nose"]), verdict(["extra_arm"]), verdict([])])
        self.assertEqual(view["report"]["status"], "pass")
        self.assertEqual(len(self.prompts), 2)
        self.assertNotEqual(self.prompts[0], self.prompts[1])  # the corrections differ
        for prompt in self.prompts:
            self.assertEqual(prompt.count(LOCKED), 1)
            self.assertEqual(prompt.count(RESTATE), 1)
        self.assertEqual(view["report"]["locked"], [LOCKED])
        self.assertEqual(view["report"]["restate"], [RESTATE])

    def test_turn_limit_bounds_the_loop(self):
        view = AT.start(self.dest, DOC, self.pic, "side", turns=1)
        view = self.drive(view, [verdict(["no_nose"]), verdict(["no_nose"])])
        self.assertEqual(view["report"]["status"], "limit")
        self.assertEqual(view["report"]["turns"], 1)
        self.assertEqual(len(self.prompts), 1)

    def test_an_answer_that_does_not_fit_is_refused_and_the_question_stands(self):
        view = AT.start(self.dest, DOC, self.pic, "side")
        with self.assertRaises(ValueError):
            AT.answer(self.dest, DOC, verdict={"checks": []})  # no failed list
        with self.assertRaises(ValueError):
            AT.answer(self.dest, DOC, image=str(self.pic))  # a picture answers no review
        standing = AT.status(self.dest)
        self.assertEqual(standing["ask"], view["ask"])
        view = self.drive(view, [verdict([])])
        self.assertEqual(view["report"]["status"], "pass")
        with self.assertRaises(ValueError):
            AT.answer(self.dest, DOC, verdict=verdict([]))  # the session has finished

    def test_the_session_reads_back_from_disk(self):
        view = AT.start(self.dest, DOC, self.pic, "side")
        standing = AT.status(self.dest)
        self.assertEqual(standing["state"], "awaiting")
        self.assertEqual(standing["ask"], view["ask"])
        with self.assertRaises(ValueError):
            AT.start(self.dest, DOC, self.pic, "side")  # a session already stands there
        with self.assertRaises(ValueError):
            AT.status(self.root / "nowhere")
        with self.assertRaises(ValueError):
            AT.start(self.root / "other", DOC, self.root / "missing.png", "side")


if __name__ == "__main__":
    unittest.main()
