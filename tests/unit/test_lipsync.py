"""Lip sync (issue #2545): the viseme track derivation, its fit,
and the mouth direction words.

The derivation is pinned by the shapes it must never lose: a
bilabial closure stands as its own span (the kit's rule — closures
are judged against the phoneme), a hum line derives a closed
track, punctuation stands as rest, and a fit rescales the spans
without touching their shapes or order. The words are pinned by
their doctrine: the speaker named, ownership where other faces
stand, and the no-chatter close.
"""
from __future__ import annotations

import unittest

from depthdriver.style import lipsync as L


class Track(unittest.TestCase):
    def test_track_record_shape(self):
        t = L.track_for_line("Put that back.", key="warning", speaker="ikael", beat=2)
        self.assertEqual(t["schema"], "dd.lipsync/1")
        self.assertEqual(t["key"], "warning")
        self.assertEqual(t["speaker"], "ikael")
        self.assertEqual(t["beat"], 2)
        self.assertEqual(t["fit"], "estimate")
        self.assertEqual(t["seconds"], t["estimated_seconds"])
        self.assertGreater(t["seconds"], 0)

    def test_spans_are_contiguous_and_cover_the_line(self):
        t = L.track_for_line("The bins are mine, keeper, and the loaf besides.")
        spans = t["spans"]
        self.assertEqual(spans[0]["start"], 0.0)
        for prev, nxt in zip(spans, spans[1:]):
            self.assertAlmostEqual(prev["end"], nxt["start"], places=3)
        self.assertAlmostEqual(spans[-1]["end"], t["seconds"], places=3)
        for span in spans:
            self.assertIn(span["viseme"], L.VISEMES)

    def test_bilabial_closures_stand_as_shut_spans(self):
        # P, b, m: the closures are the line being said correctly,
        # never smoothed into their neighbours.
        t = L.track_for_line("Mum pops bubbles.")
        shuts = [s for s in t["spans"] if s["viseme"] == "shut"]
        self.assertGreaterEqual(len(shuts), 3)
        self.assertEqual(t["spans"][0]["viseme"], "shut")

    def test_punctuation_stands_as_rest(self):
        t = L.track_for_line("Stop, thief.")
        self.assertIn("rest", [s["viseme"] for s in t["spans"]])

    def test_hum_line_derives_a_closed_track(self):
        t = L.track_for_line("Mmm.")
        self.assertTrue(t["spans"])
        self.assertTrue(all(s["viseme"] in ("shut", "rest") for s in t["spans"]))
        self.assertEqual(L.openness_at(t, 0.05), 0.0)

    def test_empty_line_derives_an_empty_track(self):
        t = L.track_for_line("   ")
        self.assertEqual(t["spans"], [])
        self.assertEqual(t["seconds"], 0)

    def test_digits_are_read_as_words(self):
        t = L.track_for_line("Room 42.")
        self.assertTrue(t["spans"])

    def test_fit_rescales_spans_and_keeps_shapes(self):
        t = L.track_for_line("Put that back, right now.")
        shapes = [s["viseme"] for s in t["spans"]]
        f = L.fit_track(t, 3.0, fit="segment")
        self.assertEqual(f["seconds"], 3.0)
        self.assertEqual(f["fit"], "segment")
        self.assertEqual(f["spans"][-1]["end"], 3.0)
        self.assertEqual([s["viseme"] for s in f["spans"]], shapes)
        self.assertEqual(f["estimated_seconds"], t["estimated_seconds"])

    def test_fit_refuses_what_it_cannot_honour(self):
        with self.assertRaises(ValueError):
            L.fit_track(L.track_for_line(""), 2.0)
        with self.assertRaises(ValueError):
            L.fit_track(L.track_for_line("Hello."), 0)
        with self.assertRaises(ValueError):
            L.track_for_line("Hello.", seconds=-1)

    def test_track_for_line_with_seconds_fits(self):
        t = L.track_for_line("Hello there.", seconds=2.5)
        self.assertEqual(t["seconds"], 2.5)
        self.assertEqual(t["fit"], "given")

    def test_openness_reads_the_standing_span(self):
        t = L.track_for_line("Ah.")
        self.assertEqual(L.openness_at(t, 0.02), L.VISEMES["open"]["open"])
        self.assertEqual(L.openness_at(t, 99.0), 0.0)
        self.assertEqual(L.openness_at(t, -1.0), 0.0)


class Words(unittest.TestCase):
    def _line(self, name, speaker_id, text):
        return {"speaker": name, "speaker_id": speaker_id,
                "track": L.track_for_line(text)}

    def test_words_name_the_speaker_and_close_with_no_chatter(self):
        words = L.mouth_words([self._line("Ikael", "ikael", "Put that back.")])
        self.assertIn("Ikael speaks the line", words)
        self.assertIn("lips pressed shut", words)
        self.assertTrue(words.endswith("Before and after the lines, mouths stay closed."))

    def test_words_state_ownership_only_when_others_stand(self):
        line = self._line("Ikael", "ikael", "Put that back.")
        self.assertNotIn("every other mouth", L.mouth_words([line]))
        self.assertIn("Only the speakers' mouths move; every other mouth in "
                      "the panel stays closed.", L.mouth_words([line], others=True))

    def test_words_name_a_hum_line_as_one(self):
        words = L.mouth_words([self._line("Ikael", "ikael", "Mmm.")])
        self.assertIn("hums the line with lips closed throughout", words)

    def test_words_are_none_for_silence(self):
        self.assertIsNone(L.mouth_words([]))
        self.assertIsNone(L.mouth_words([self._line("Ikael", "ikael", "")]))


if __name__ == "__main__":
    unittest.main()
