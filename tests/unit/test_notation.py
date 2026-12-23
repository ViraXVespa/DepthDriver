"""The action notation (issue #2585): parse, canonical render,
check, words, and the time-scale transform.

The notation is the structured form a panel's action is written in
— what #2541's field holds and what #2546's derivations render
from. It is pinned here by its round-trip (parse of render of parse
is the parse), by its checker problems in plain words, and by its
neutral rendering over a real panel row's authored action: the
guild-receptionist scene the tree's own panel tests carry, whose
caught panel is a handoff — the kit's worked case for spelled-out
action (h3-harvest/dd-2541-action.md).
"""
from __future__ import annotations

import unittest

from depthdriver.data import _scene_panel_problems
from depthdriver.style import notation as n

# The "caught" panel of the receptionist scene from the film
# tests, its action written in the notation:
# the receptionist hands the newcomer a token and a loaf — a
# handoff, spelled out the kit's way: where the objects are, which
# hand takes them, where they end.
HANDOFF = """\
prop token: a small brass token stamped with a wheat sheaf
prop loaf: a round brown loaf, still warm
receptionist: holds out the @token and the @loaf [at: 0.5s]
newcomer: reaches up and takes the @token and the @loaf [with: both hands] [ends: the token and loaf held against his chest]
camera: push-in slow
hold: 6f"""


class ParseRenderCase(unittest.TestCase):
    def test_round_trip_is_the_identity(self):
        steps, problems = n.parse_notation(HANDOFF)
        self.assertEqual(problems, [])
        again, problems2 = n.parse_notation(n.render_notation(steps))
        self.assertEqual(problems2, [])
        self.assertEqual(again, steps)

    def test_canonical_render_orders_slots_and_times(self):
        steps, problems = n.parse_notation(
            "ikael: waves [ends: hand still raised] [for: 12f] "
            "[with: right hand] [at: 1.50s]")
        self.assertEqual(problems, [])
        self.assertEqual(
            n.render_notation(steps),
            "ikael: waves [at: 1.5s] [for: 12f] [with: right hand] "
            "[ends: hand still raised]")

    def test_comments_and_blank_lines_say_nothing(self):
        steps, problems = n.parse_notation("# a note\n\nikael: waves\n")
        self.assertEqual(problems, [])
        self.assertEqual(len(steps), 1)


class WordsCase(unittest.TestCase):
    def test_words_restate_prop_looks_and_speak_the_camera(self):
        steps, _ = n.parse_notation(HANDOFF)
        words = n.notation_words(steps)
        self.assertIn("the small brass token stamped with a wheat sheaf",
                      words)
        self.assertNotIn("the a small brass token", words)
        self.assertIn("the camera pushes in slowly", words)
        self.assertIn("the picture holds for 6 frames", words)
        self.assertIn("it ends with the token and loaf held against "
                      "his chest", words)
        self.assertIn("At 0.5 seconds:", words)
        self.assertNotIn("@", words)

    def test_words_of_nothing_is_none(self):
        self.assertIsNone(n.notation_words([]))
        steps, _ = n.parse_notation("prop cup: a tin cup")
        self.assertIsNone(n.notation_words(steps))


class ProblemsCase(unittest.TestCase):
    def test_undeclared_and_duplicate_props(self):
        problems = n.notation_problems(
            "prop cup: a tin cup\nprop cup: a second cup\n"
            "ikael: lifts the @plate")
        self.assertTrue(any("declared twice" in p for p in problems))
        self.assertTrue(any("@plate is named but no prop line declares it"
                            in p for p in problems))

    def test_camera_vocabulary_is_the_panels_vocabulary(self):
        problems = n.notation_problems("camera: zoom slowly")
        self.assertTrue(any("camera move 'zoom'" in p for p in problems))
        problems = n.notation_problems("camera: locked slow")
        self.assertTrue(any("a locked camera takes no speed" in p
                            for p in problems))
        problems = n.notation_problems("camera: pan slow extra")
        self.assertTrue(any("one move per shot" in p for p in problems))

    def test_bad_times_and_slots(self):
        problems = n.notation_problems("ikael: waves [at: soon]")
        self.assertTrue(any("is not a time" in p for p in problems))
        problems = n.notation_problems("ikael: waves [for: 2.5f]")
        self.assertTrue(any("frames are whole" in p for p in problems))
        problems = n.notation_problems("ikael: waves [mood: grim]")
        self.assertTrue(any("not a slot" in p or "is not a notation step"
                            in p or "bracket" in p for p in problems))
        problems = n.notation_problems("ikael: waves [with: ]")
        self.assertTrue(any("says nothing" in p for p in problems))
        problems = n.notation_problems("ikael:")
        self.assertTrue(any("given no action" in p for p in problems))
        problems = n.notation_problems("waves at the crowd")
        self.assertTrue(any("is not a notation step" in p
                            for p in problems))


class ScaleTimesCase(unittest.TestCase):
    def test_scaling_moves_every_mark_and_keeps_frames_whole(self):
        steps, _ = n.parse_notation(HANDOFF)
        scaled = n.scale_times(steps, 0.5)
        hold = next(s for s in scaled if s["kind"] == "hold")
        self.assertEqual(hold["time"], (3.0, "f"))
        action = next(s for s in scaled if s["kind"] == "action")
        self.assertEqual(action["at"], (0.25, "s"))
        # The input stands unchanged.
        hold0 = next(s for s in steps if s["kind"] == "hold")
        self.assertEqual(hold0["time"], (6.0, "f"))

    def test_a_bad_factor_is_refused(self):
        with self.assertRaises(n.NotationError):
            n.scale_times([], 0)


class SceneCheckCase(unittest.TestCase):
    def test_dd_check_judges_a_rows_action_notation(self):
        doc = {"sections": {"panels": {"data": {"panels": [
            {"id": "caught", "action": "ikael: lifts the @plate"},
            {"id": "fine", "action": HANDOFF},
            {"id": "silent"},
        ]}}}}
        problems = [msg for _sec, msg in _scene_panel_problems(doc)]
        self.assertTrue(any("action notation" in p and "@plate" in p
                            for p in problems))
        self.assertFalse(any("'fine'" in p for p in problems))

    def test_dd_check_judges_a_rows_authored_length(self):
        # Issue #2540: a panel's length stands as authored data in
        # seconds; a standing value that is no number, or no more
        # than none, is a problem — the film leg would read it as
        # nothing and the run's length would stand in its place,
        # silently. A blank length says nothing and is not judged.
        doc = {"sections": {"panels": {"data": {"panels": [
            {"id": "worded", "seconds": "a while"},
            {"id": "zero", "seconds": 0},
            {"id": "fine", "seconds": 6},
            {"id": "blank", "seconds": ""},
            {"id": "silent"},
        ]}}}}
        problems = [msg for _sec, msg in _scene_panel_problems(doc)]
        self.assertTrue(any("'worded'" in p and "seconds" in p
                            for p in problems))
        self.assertTrue(any("'zero'" in p and "seconds" in p
                            for p in problems))
        self.assertFalse(any("'fine'" in p for p in problems))
        self.assertFalse(any("'blank'" in p for p in problems))
        self.assertFalse(any("'silent'" in p for p in problems))


if __name__ == "__main__":
    unittest.main()
