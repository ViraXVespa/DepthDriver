"""The sound classes (issue #2702): classification as data on the cue form.

The table is the one source: the cue form's class column and the sound
action's class field both offer exactly the table's keys, a cue resolves
to a class by the stated order (its row's class, then the ask's, then
the stated default), and a class's fields are what the delivery lift
states. The door cue of issue #610 pins the mechanism class: its proved
ask (2 seconds) stands inside the range, and the ~8-second file that
failure shipped stands outside it — the failure shape is expressible in
the form.
"""
import unittest

from depthdriver import sound_classes
from depthdriver import shipcatalog as catalog


class Table(unittest.TestCase):
    def test_exactly_one_default_and_it_is_general(self):
        marked = [k for k, rec in sound_classes.table().items() if rec.get("default")]
        self.assertEqual(marked, ["general"])
        self.assertEqual(sound_classes.default_key(), "general")

    def test_every_class_states_its_fields(self):
        for key, rec in sound_classes.table().items():
            with self.subTest(class_=key):
                secs = rec["seconds"]
                self.assertLess(secs["min"], secs["max"])
                self.assertGreater(secs["min"], 0)
                self.assertIsInstance(rec["loudness_lufs"], (int, float))
                self.assertIsInstance(rec["varied"], bool)
                self.assertTrue(rec["label"])

    def test_the_mechanism_range_holds_the_door_ask_and_refuses_610s_file(self):
        """#610: the door cue's proved ask is 2 seconds; the file the
        failure shipped ran about 8. The mechanism class's range holds
        the one and excludes the other, so the failure shape is a
        statement the form can make."""
        secs = sound_classes.for_key("mechanism")["seconds"]
        self.assertLessEqual(secs["min"], 2.0)
        self.assertGreaterEqual(secs["max"], 2.0)
        self.assertLess(secs["max"], 8.0)


class TheFormsAgreeWithTheTable(unittest.TestCase):
    """The cue form's class column and the sound action's class field
    offer the table's keys — one table, read by every form."""

    def test_the_sounds_tables_class_column_offers_the_table(self):
        sounds = catalog.presets()["sounds"]
        column = next(c for c in sounds["columns"] if c["key"] == "class")
        self.assertEqual(column["kind"], "choice")
        self.assertEqual(set(column["options"]), set(sound_classes.keys()))
        self.assertEqual(column["default"], sound_classes.default_key())

    def test_the_sound_actions_class_field_offers_the_table(self):
        field = next(f for f in catalog.actions()["sound"]["fields"] if f["name"] == "class")
        self.assertEqual(field["kind"], "choice")
        self.assertEqual(set(field["options"]), set(sound_classes.keys()))


class TheBedClass(unittest.TestCase):
    """Issue #2841: a film-length bed's span and level are stated as
    data. Attempt 5's bed ran 75.3 s, mastered hot, and stood declared
    as `general` — whose range ends at 10.0 s — with its span and level
    carried in the description's prose, where no consumer could read
    them. The bed class holds that statement as fields."""

    def test_the_bed_class_holds_a_film_length_span(self):
        secs = sound_classes.for_key("bed")["seconds"]
        self.assertLessEqual(secs["min"], 75.3)
        self.assertGreaterEqual(secs["max"], 75.3)

    def test_the_bed_states_a_hot_level_and_no_variations(self):
        rec = sound_classes.for_key("bed")
        self.assertGreater(rec["loudness_lufs"], sound_classes.for_key("general")["loudness_lufs"])
        self.assertFalse(rec["varied"])

    def test_a_bed_cue_resolves_and_states_its_fields(self):
        key, _ = sound_classes.resolve({"cue": "bed", "class": "bed"})
        self.assertEqual(key, "bed")
        stated = sound_classes.stated_fields("bed")
        self.assertEqual(stated["seconds"], sound_classes.for_key("bed")["seconds"])
        self.assertEqual(stated["loudness_lufs"], sound_classes.for_key("bed")["loudness_lufs"])


class Resolve(unittest.TestCase):
    def test_the_rows_class_wins_over_the_asks(self):
        key, _ = sound_classes.resolve({"class": "step"}, "impact")
        self.assertEqual(key, "step")

    def test_the_asks_class_stands_when_the_row_names_none(self):
        key, _ = sound_classes.resolve({"cue": "pick"}, "pickup")
        self.assertEqual(key, "pickup")
        key, _ = sound_classes.resolve(None, "pickup")
        self.assertEqual(key, "pickup")

    def test_a_classless_cue_migrates_to_the_stated_default(self):
        key, rec = sound_classes.resolve({"cue": "pick"})
        self.assertEqual(key, "general")
        self.assertTrue(rec["default"])
        key, _ = sound_classes.resolve(None, None)
        self.assertEqual(key, "general")

    def test_an_unknown_class_is_refused_in_plain_words(self):
        with self.assertRaises(ValueError) as ctx:
            sound_classes.resolve({"class": "arcane"})
        self.assertIn("arcane", str(ctx.exception))
        self.assertIn("not a class DepthDriver ships", str(ctx.exception))
        with self.assertRaises(ValueError):
            sound_classes.resolve(None, "arcane")


class StatedFields(unittest.TestCase):
    def test_a_shipped_class_states_its_fields(self):
        self.assertEqual(sound_classes.stated_fields("pickup"),
                         {"seconds": {"min": 0.2, "max": 2.0},
                          "loudness_lufs": -16.0, "varied": True})

    def test_an_unshipped_class_states_no_fields(self):
        self.assertIsNone(sound_classes.stated_fields("arcane"))


if __name__ == "__main__":
    unittest.main()
