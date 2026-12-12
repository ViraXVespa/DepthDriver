"""F-006 (issue #985): the repeated-work verdicts, pinned shut.

Each test guards one optimisation that removed repeated work without
changing any answer: the cached answers must stay the answers the slow
path gave. The per-function dispositions for the whole DD share of the
audit's 37 are recorded on issue #985.
"""
from __future__ import annotations

import datetime
import json
import tempfile
import unittest
from pathlib import Path

from depthdriver.config.load import load_game
from depthdriver.core import buildlist, chain, flow
from depthdriver.core.backends import SqliteBackend
from tests.helpers import MINIGAME


class ChainKinds(unittest.TestCase):
    def test_kinds_is_stable_across_calls(self):
        first = chain.kinds()
        self.assertIn("pixelate", first)
        self.assertEqual(first, chain.kinds())

    def test_base_instances_stages_match_stage_for(self):
        game = load_game(MINIGAME)
        for type_id in game.type_ids():
            instances = chain.base_instances(game, type_id)
            expected = [chain.stage_for(game, type_id, s)
                        for s in ["start", *game.steps(type_id), "export"]]
            self.assertEqual([i["stage"] for i in instances[:len(expected)]], expected)


class BuildListPlans(unittest.TestCase):
    def test_game_rows_plans_each_type_once(self):
        game = load_game(MINIGAME)
        calls: list[str] = []
        real_plan = flow.plan

        def counting(g, t, edits=None):
            calls.append(t)
            return real_plan(g, t, edits)

        status = {"workflows": {}, "steps": {}, "kinds": {}, "instances": {},
                  "actions": {f"{t}/{st['id']}/reference": {"state": "broken", "notes": [{"text": "x"}]}
                              for t in game.type_ids() for st in real_plan(game, t)}}
        try:
            flow.plan = counting
            buildlist.game_rows(game, status)
        finally:
            flow.plan = real_plan
        self.assertEqual(sorted(set(calls)), sorted(game.type_ids()))
        self.assertEqual(len(calls), len(set(calls)), "a type was planned more than once")


class SqliteBackendReads(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="f006-backend-"))
        self.db = self.tmp / "store.db"
        self.backend = SqliteBackend(self.db)
        con = self.backend._connect()
        con.execute("CREATE TABLE IF NOT EXISTS subjects "
                    "(id TEXT PRIMARY KEY, type TEXT, name TEXT, updated TEXT, doc TEXT)")
        con.execute("CREATE TABLE IF NOT EXISTS changes "
                    "(seq INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, "
                    "subject TEXT, type TEXT, name TEXT, by_name TEXT, lines TEXT)")
        con.commit()

    def _changes(self, stamps: list[str]) -> None:
        con = self.backend._connect()
        lines = json.dumps(["did a thing"])
        con.executemany(
            "INSERT INTO changes (at, subject, type, name, by_name, lines) VALUES (?, 's', 'npc', 'n', 'me', ?)",
            [(s, lines) for s in stamps])
        con.commit()

    def test_has_data_is_existence_only(self):
        self.assertFalse(SqliteBackend(self.tmp / "missing.db").has_data())
        self.assertFalse(self.backend.has_data())
        con = self.backend._connect()
        con.execute("INSERT INTO subjects VALUES ('a', 'npc', 'A', '2026-01-01', '{}')")
        con.commit()
        self.assertTrue(self.backend.has_data())

    def test_change_years_match_the_full_decode(self):
        stamps = ["2024-03-01T00:00:00", "2024-11-01T00:00:00", "2026-01-01T00:00:00",
                  "199X-01-01", "abcd-02-02", "99-03-03", "202-04-04"]
        self._changes(stamps)
        from_decode = {int(c["at"][:4]) for c in self.backend.changes() if c["at"][:4].isdigit()}
        self.assertEqual(self.backend._change_years(), from_decode)
        self.assertEqual(from_decode, {2024, 2026})

    def test_roll_up_uses_those_years_and_is_idempotent(self):
        self._changes(["2020-05-01T00:00:00", "2021-06-01T00:00:00", "2026-06-01T00:00:00"])
        today = datetime.date(2026, 12, 1)
        self.assertEqual(self.backend.roll_up(keep_months=3, today=today), [2020, 2021])
        self.assertEqual(self.backend.roll_up(keep_months=3, today=today), [])
        self.assertEqual(self.backend.rolled_years(), [2020, 2021])


class GlyphFonts(unittest.TestCase):
    def test_font_faces_are_shared_per_size(self):
        from depthdriver import glyphs
        self.assertIs(glyphs._font(15, True), glyphs._font(15, True))
        self.assertIsNot(glyphs._font(15, True), glyphs._font(16, True))


class ScenarioResolveSharing(unittest.TestCase):
    def test_plan_apply_with_a_shared_report_matches(self):
        from depthdriver.catalog import scenarios as sc
        from tests.helpers import cleanup, fresh_game
        root = fresh_game()
        try:
            game = load_game(root)
            scenario = sc.get_scenario(root, "hero-and-coin")
            shared = sc.plan_apply(game, scenario, "Wren", report=sc.resolve_scenario(game, scenario))
            own = sc.plan_apply(game, scenario, "Wren")
            self.assertEqual(shared, own)
        finally:
            cleanup(root)


if __name__ == "__main__":
    unittest.main()
