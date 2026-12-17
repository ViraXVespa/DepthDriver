"""Export staleness (issue #1955): a sent subject edited since its send.

`Store.export` writes the per-subject document the game reads and a row
in the export index, and `Store.coverage` used to count a slot filled
on index presence alone — so a rename or an edit after the send left
both surfaces presenting a send the record no longer matches, and
`dd check` said nothing. These tests pin the evidence standard the
issue filed: after a sent subject is renamed or edited, `dd check`
reports its per-subject export (and the export index row) as out of
date; Coverage shows the slot as needing a resend rather than filled;
a resend clears both; existing exports that match their records raise
nothing.
"""
import unittest

from depthdriver.config.load import load_game
from depthdriver.core.check import run_check
from depthdriver.core.store import Layout, Store
from tests.helpers import GameCase


class ExportStaleness(GameCase):
    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        doc = self.store.create("coin", "Gold")
        doc["sections"]["stats"]["data"] = {"value": 5}
        self.store.save(doc)

    def rename_gold(self, name: str = "Gold Vell") -> None:
        # The Studio's rename path: the record's name changes, the id stays.
        doc = self.store.load("gold")
        doc["name"] = name
        self.store.save(doc)

    def slot(self, subject_id: str) -> dict:
        return {s["id"]: s for s in self.store.coverage()["all"]}[subject_id]

    def test_an_unedited_export_raises_nothing(self):
        self.store.export("gold")
        self.assertEqual(self.store.stale_exports(), [])
        self.assertEqual(self.store.stale_export_problems(), [])
        gold = self.slot("gold")
        self.assertTrue(gold["exported"])
        self.assertFalse(gold["stale"])
        self.assertEqual(self.store.coverage()["open"], 1)  # silver alone stands open

    def test_a_rename_stales_the_export_and_the_index_row(self):
        self.store.export("gold")
        self.rename_gold()
        stale = {s["id"]: s for s in self.store.stale_exports()}
        self.assertTrue(stale["gold"]["file"])
        self.assertTrue(stale["gold"]["row"])
        problems = self.store.stale_export_problems()
        self.assertTrue(any("the export of gold is out of date" in p for p in problems), problems)
        self.assertTrue(any("the export index row for gold is out of date" in p
                            and '"Gold"' in p and '"Gold Vell"' in p for p in problems), problems)

    def test_coverage_counts_a_stale_export_as_open(self):
        self.store.export("gold")
        self.rename_gold()
        gold = self.slot("gold")
        self.assertTrue(gold["stale"])
        self.assertFalse(gold["exported"])
        self.assertEqual(self.store.coverage()["open"], 2)  # gold needs a resend, silver never sent
        self.assertIn("gold", {s["id"] for s in self.store.coverage()["missing"]})

    def test_a_section_edit_stales_the_document_but_not_the_row(self):
        self.store.export("gold")
        doc = self.store.load("gold")
        doc["sections"]["stats"]["data"] = {"value": 6}
        self.store.save(doc)
        stale = {s["id"]: s for s in self.store.stale_exports()}
        self.assertTrue(stale["gold"]["file"])
        self.assertFalse(stale["gold"]["row"])
        problems = self.store.stale_export_problems()
        self.assertTrue(any("the export of gold is out of date" in p for p in problems), problems)
        self.assertFalse(any("index row" in p for p in problems), problems)

    def test_a_resend_clears_both(self):
        self.store.export("gold")
        self.rename_gold()
        self.assertNotEqual(self.store.stale_export_problems(), [])
        self.store.export("gold")
        self.assertEqual(self.store.stale_exports(), [])
        self.assertEqual(self.store.stale_export_problems(), [])
        gold = self.slot("gold")
        self.assertTrue(gold["exported"])
        self.assertFalse(gold["stale"])

    def test_an_unsent_area_edit_does_not_stale_a_partial_send(self):
        doc = self.store.load("gold")
        sections = sorted(doc["sections"])
        self.assertGreaterEqual(len(sections), 2)
        sent, unsent = sections[0], sections[-1]
        self.store.export("gold", areas=[sent])
        self.assertEqual(self.store.stale_exports(), [])
        doc = self.store.load("gold")
        section = doc["sections"][unsent]
        section["data"] = {**(section.get("data") or {}), "touched": True}
        self.store.save(doc)
        self.assertEqual(self.store.stale_exports(), [])
        self.assertEqual(self.store.stale_export_problems(), [])

    def test_a_redo_flag_raised_after_a_clean_send_stales_the_export(self):
        self.store.export("gold")
        self.assertEqual(self.store.stale_exports(), [])
        self.store.mark_hard("gold", "look")
        stale = {s["id"]: s for s in self.store.stale_exports()}
        self.assertTrue(stale["gold"]["file"])

    def test_a_missing_export_file_reads_out_of_date(self):
        self.store.export("gold")
        (self.root / "export" / "coin" / "gold.json").unlink()
        stale = {s["id"]: s for s in self.store.stale_exports()}
        self.assertTrue(stale["gold"]["file"])
        self.assertFalse(stale["gold"]["row"])

    def test_dd_check_reports_the_stale_export(self):
        self.store.export("gold")
        before = [p for p in run_check(self.game)["problems"] if "export of gold" in p]
        self.assertEqual(before, [])
        self.rename_gold()
        after = [p for p in run_check(self.game)["problems"] if "export of gold" in p]
        self.assertTrue(any("out of date" in p for p in after), after)
        self.assertTrue(any("index row for gold" in p for p in
                            run_check(self.game)["problems"]), run_check(self.game)["problems"])


if __name__ == "__main__":
    unittest.main()
