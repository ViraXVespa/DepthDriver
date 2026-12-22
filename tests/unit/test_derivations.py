"""Per-model derivations of the direction vocabulary (issue #2546):
the data form and its registry, the seams' overrides, the notation's
derivation rendering, the film compile's application and record, and
tuning findings landing as derivations.

No real model runs: the compile is exercised against a template
game, and every derivation is a fixture file written by the test.
"""
from __future__ import annotations

import os
import unittest
from pathlib import Path

from PIL import Image

from depthdriver.config.load import load_game
from depthdriver.core import pictures as picreg
from depthdriver.core.store import Layout, Store
from depthdriver.style import derivations as deriv
from depthdriver.style import film as film_comp
from depthdriver.style import notation as notation_mod
from depthdriver.style import panels as panel_comp
from depthdriver.style import treatments as treat_mod
from tests.helpers import RootCase, template_game

WAN = """schema: dd.derivation/1
model: wan-test
version: 1.2.0
label: Wan, as tuned
phrasings:
  camera:
    push-in: a slow push toward the subject
  speeds:
    slow: at a walking pace
  motion:
    push-in: the camera glides forward
  motion_speeds:
    slow: gently
  lip_sync: Mouths move exactly with the spoken words, and close between lines.
negative:
  - morphing faces
strengths:
  motion: 0.8
time_scale: 0.5
failure_modes:
  - name: morph-on-turn
    problem: a turn melts the face
    avoid: state the end pose in the action words
"""


def _write(root: Path, model: str, text: str) -> Path:
    folder = root / "depthdriver" / "derivations"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{model}.yaml"
    path.write_text(text, encoding="utf-8")
    return path


class RegistryCase(RootCase):
    """A bare game root with derivation files written per test."""

    def setUp(self):
        self.root = template_game("Derivations")

    def test_loads_with_defaults_and_summary(self):
        _write(self.root, "wan-test", WAN)
        found = deriv.list_derivations(self.root)
        self.assertEqual(found["broken"], [])
        self.assertEqual(len(found["derivations"]), 1)
        row = found["derivations"][0]
        self.assertEqual(row["model"], "wan-test")
        self.assertEqual(row["version"], "1.2.0")
        self.assertEqual(row["source"], "game")
        self.assertEqual(row["phrasings"]["motion"], ["push-in"])
        self.assertEqual(row["failure_modes"], ["morph-on-turn"])
        self.assertTrue(row["lip_sync"])
        resolved = deriv.resolve_derivation(self.root, "wan-test")
        self.assertEqual(deriv.record_name(resolved), "wan-test@1.2.0")

    def test_no_derivation_is_the_neutral_condition(self):
        self.assertIsNone(deriv.resolve_derivation(self.root, "wan-test"))
        self.assertEqual(deriv.list_derivations(self.root)["derivations"], [])

    def test_broken_files_are_listed_and_never_answer(self):
        _write(self.root, "bad-schema",
               "schema: dd.derivation/9\nmodel: bad-schema\n")
        _write(self.root, "mismatch",
               "schema: dd.derivation/1\nmodel: other-model\n")
        _write(self.root, "bad-term",
               "schema: dd.derivation/1\nmodel: bad-term\n"
               "phrasings:\n  camera:\n    swoop: the camera swoops\n")
        found = deriv.list_derivations(self.root)
        self.assertEqual(found["derivations"], [])
        problems = {b["path"]: b["problem"] for b in found["broken"]}
        self.assertEqual(len(problems), 3)
        self.assertIn("depthdriver/derivations/mismatch.yaml",
                      problems)
        self.assertIn("must agree", problems["depthdriver/derivations/mismatch.yaml"])
        self.assertIn("swoop", problems["depthdriver/derivations/bad-term.yaml"])
        for model in ("bad-schema", "mismatch", "bad-term"):
            self.assertIsNone(deriv.resolve_derivation(self.root, model))

    def test_semantic_problems_in_plain_words(self):
        base = deriv.normalize_derivation(
            {"schema": "dd.derivation/1", "model": "m"})
        base["phrasings"]["treatments"] = {"grain": "the look {look}"}
        problems = deriv.validate_derivation(base)
        self.assertTrue(any("post kind" in p for p in problems), problems)
        base["phrasings"]["treatments"] = {"style-shift": "no slot here"}
        problems = deriv.validate_derivation(base)
        self.assertTrue(any("{look}" in p for p in problems), problems)
        base["phrasings"]["treatments"] = {}
        base["failure_modes"] = [{"name": "x", "problem": "p", "avoid": ""}]
        problems = deriv.validate_derivation(base)
        self.assertTrue(any("no wording that avoids it" in p for p in problems),
                        problems)


class SeamCase(unittest.TestCase):
    """The override points at their own seams: a named term speaks
    the derivation's way, an unnamed term speaks neutrally."""

    def test_camera_words_override(self):
        row = {"camera_move": "push-in", "camera_speed": "slow",
               "shot_size": "wide"}
        neutral = panel_comp.camera_words(row)
        spoken = panel_comp.camera_words(
            row, moves={"push-in": "a slow push toward the subject"},
            speeds={"slow": "at a walking pace"})
        self.assertNotEqual(neutral, spoken)
        self.assertIn("a slow push toward the subject at a walking pace", spoken)
        self.assertIn("a wide shot", spoken)
        partial = panel_comp.camera_words(row, moves={"pan": "the camera pans"})
        self.assertEqual(partial, neutral)

    def test_treatment_words_frame(self):
        treatment = {"nature": "generative", "kind": "style-shift",
                     "look": "a watercolour wash", "strength": 0.8}
        neutral = treat_mod.treatment_words(treatment)
        framed = treat_mod.treatment_words(
            treatment, frames={"style-shift": "drawn throughout as {look}, {strength}"})
        self.assertEqual(framed, "drawn throughout as a watercolour wash, fully")
        self.assertNotEqual(framed, neutral)
        other = treat_mod.treatment_words(
            treatment, frames={"color-grade": "graded as {look}"})
        self.assertEqual(other, neutral)


class NotationCase(unittest.TestCase):
    TEXT = ("prop cup: a tin cup\n"
            "ikael: lifts the @cup to her lips [for: 12f]\n"
            "camera: push-in slow\n"
            "hold: 8f")

    def test_neutral_is_notation_words_itself(self):
        steps, problems = notation_mod.parse_notation(self.TEXT)
        self.assertEqual(problems, [])
        self.assertEqual(deriv.derive_notation_words(steps, None),
                         notation_mod.notation_words(steps))

    def test_time_scale_first_then_phrasings(self):
        steps, _ = notation_mod.parse_notation(self.TEXT)
        d = deriv.normalize_derivation({
            "schema": "dd.derivation/1", "model": "wan-test",
            "time_scale": 0.5,
            "phrasings": {"camera": {"push-in": "a slow push toward the subject"}}})
        words = deriv.derive_notation_words(steps, d)
        self.assertIn("over 6 frames", words)          # 12f scaled by 0.5
        self.assertIn("the picture holds for 4 frames", words)
        self.assertIn("a slow push toward the subject", words)
        # The author's own action words are never rewritten.
        self.assertIn("lifts the tin cup to her lips", words)


class FindingCase(RootCase):
    """Tuning findings land as derivations: created, merged,
    versioned, and refused when they would break the file."""

    def setUp(self):
        self.root = template_game("Findings")

    def test_created_at_1_0_0_and_resolves(self):
        out = deriv.record_finding(
            self.root, "wan-test",
            failure_mode={"name": "morph-on-turn", "problem": "a turn melts",
                          "avoid": "state the end pose"})
        self.assertEqual(out["version"], "1.0.0")
        resolved = deriv.resolve_derivation(self.root, "wan-test")
        self.assertEqual(deriv.record_name(resolved), "wan-test@1.0.0")
        self.assertEqual(deriv.failure_mode_names(resolved), ["morph-on-turn"])

    def test_writes_merge_and_the_version_rises(self):
        deriv.record_finding(self.root, "wan-test", negative=["morphing faces"])
        out = deriv.record_finding(
            self.root, "wan-test", negative=["morphing faces", "extra limbs"],
            phrasings_in={"motion": {"push-in": "the camera glides forward"}},
            strengths={"motion": 0.8})
        self.assertEqual(out["version"], "1.0.1")
        self.assertEqual(out["negative"], ["morphing faces", "extra limbs"])
        self.assertEqual(out["phrasings"]["motion"],
                         {"push-in": "the camera glides forward"})
        self.assertEqual(out["strengths"], {"motion": 0.8})
        again = deriv.record_finding(
            self.root, "wan-test",
            failure_mode={"name": "morph-on-turn", "problem": "p", "avoid": "a"})
        self.assertEqual(again["version"], "1.0.2")

    def test_a_finding_that_would_break_the_file_refuses(self):
        with self.assertRaises(deriv.DerivationError):
            deriv.record_finding(
                self.root, "wan-test",
                failure_mode={"name": "x", "problem": "p", "avoid": ""})
        self.assertIsNone(deriv.resolve_derivation(self.root, "wan-test"))
        with self.assertRaises(deriv.DerivationError):
            deriv.record_finding(self.root, "wan-test",
                                 phrasings_in={"camera": {"swoop": "it swoops"}})
        self.assertIsNone(deriv.resolve_derivation(self.root, "wan-test"))

    def test_a_bad_model_name_refuses(self):
        with self.assertRaises(deriv.DerivationError):
            deriv.record_finding(self.root, "../escape", negative=["x"])


PANELS = [
    {"id": "bins", "description": "A figure crouched by the refuse bins at dawn.",
     "cast": [], "player": "from-behind", "framing": "wide establishing shot",
     "clip": True, "camera_move": "push-in", "camera_speed": "slow",
     "action": "ikael: lifts the cup to her lips [for: 12f]\nhold: 8f"},
]


class CompileCase(RootCase):
    """The film compile under a derivation, and the neutral default:
    the same scene compiled both ways."""

    def setUp(self):
        self.root = template_game("Derivation compile")
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("story-scene", "Caught at the Bins", "caught-at-the-bins")
        doc = self.store.load("caught-at-the-bins")
        doc["sections"]["panels"]["data"] = {"panels": PANELS}
        self.store.save(doc)
        rel = "wip/panels/bins.png"
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (8, 8), (200, 40, 40)).save(path)
        os.utime(path, (1000.0, 1000.0))
        doc = self.store.load("caught-at-the-bins")
        picreg.add_picture(doc, {"file": rel, "state": "approved",
                                 "step": "panels", "panel": "bins"})
        self.store.save(doc)
        self.doc = self.store.load("caught-at-the-bins")
        _write(self.root, "wan-test", WAN)
        self.derivation = deriv.resolve_derivation(self.root, "wan-test")

    def compile(self, **kw):
        return film_comp.compile_panel(self.game, self.store, self.doc,
                                       "panels", "bins", **kw)

    def test_neutral_default_names_none(self):
        plan = self.compile()
        self.assertIsNone(plan["model"])
        self.assertIsNone(plan["derivation"])
        seg = plan["segments"][0]
        self.assertNotIn("derivation", seg)
        self.assertNotIn("negative_additions", seg)
        self.assertIn("the camera pushes in slowly", seg["prompt"])
        self.assertIn("over 12 frames", seg["prompt"])

    def test_derivation_renders_and_the_record_names_it(self):
        plan = self.compile(model="wan-test", derivation=self.derivation)
        self.assertEqual(plan["model"], "wan-test")
        self.assertEqual(plan["derivation"], "wan-test@1.2.0")
        seg = plan["segments"][0]
        self.assertEqual(seg["derivation"]["name"], "wan-test@1.2.0")
        self.assertEqual(seg["derivation"]["failure_modes"], ["morph-on-turn"])
        self.assertEqual(seg["negative_additions"], ["morphing faces"])
        self.assertEqual(seg["strengths"], {"motion": 0.8})
        # The panel composition's camera sentence is the derivation's.
        self.assertIn("a slow push toward the subject at a walking pace",
                      seg["prompt"])
        # The move-as-motion is the derivation's.
        self.assertIn("The camera glides forward gently.", seg["prompt"])
        # The notation is time-scaled (12f -> 6f, 8f -> 4f).
        self.assertIn("over 6 frames", seg["prompt"])
        self.assertIn("the picture holds for 4 frames", seg["prompt"])
        # The authored scene stands unchanged behind both renderings.
        self.assertEqual(self.doc["sections"]["panels"]["data"]["panels"], PANELS)

    def test_lip_sync_sentence_stands_in(self):
        row = dict(PANELS[0])
        neutral = film_comp.segment_prompt(self.game, self.store, "bins", row,
                                           mouth="The speaker speaks the line.")
        spoken = film_comp.segment_prompt(self.game, self.store, "bins", row,
                                          mouth="The speaker speaks the line.",
                                          derivation=self.derivation)
        self.assertIn("The speaker speaks the line.", neutral)
        self.assertNotIn("Mouths move exactly", neutral)
        self.assertIn("Mouths move exactly with the spoken words", spoken)


if __name__ == "__main__":
    unittest.main()
