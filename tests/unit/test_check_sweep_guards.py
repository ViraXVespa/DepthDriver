"""`dd check`'s sweeps under their own guards (issue #1897).

The store sweeps in `run_check` shared one guard, so a sweep that raised
skipped every sweep after it — and where the refusal was a problem an
earlier pass had already named, it printed twice. The standing specimen:
a broken progression condition. `progression_problems` names it;
`export_problems` then called the export, whose progression half
validates conditions again and raises — so the condition printed twice,
the problem count was inflated, and the data-export staleness verdict
("has not been exported" / "is out of date") never ran while any
condition was broken. These tests pin the cured shape: each problem
once, the independent sweeps still running, the staleness verdict still
reached. The MCP `check` tool shares `run_check`, so it answers the
same way by construction.
"""
import unittest
from unittest import mock

from depthdriver.config.load import load_game
from depthdriver.core import check as check_mod
from depthdriver.core.check import run_check
from depthdriver.core.store import Layout, Store
from depthdriver.data import write_data_export
from tests.helpers import GameCase, cleanup

BROKEN = """schema: dd.progression/1
flags: []
conditions:
- {id: c1, key: some-game-key}
- {id: c6, key: c1}
"""

SOUND = """schema: dd.progression/1
flags: []
conditions:
- {id: c1, key: some-game-key}
"""

C6 = "condition 'c6': 'c1' is a condition defined in progression.yaml"


class BrokenCondition(GameCase):
    def setUp(self):
        super().setUp()
        (self.root / "depthdriver" / "progression.yaml").write_text(BROKEN, encoding="utf-8")
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("coin", "Gold")

    def tearDown(self):
        cleanup(self.root)

    def test_the_condition_is_reported_once(self):
        problems = run_check(self.game, "test")["problems"]
        self.assertEqual(len([p for p in problems if C6 in p]), 1, problems)

    def test_the_export_staleness_verdict_still_runs(self):
        problems = run_check(self.game, "test")["problems"]
        self.assertIn("the game data has not been exported: run dd data export", problems)

    def test_an_export_made_stale_by_the_break_reports_out_of_date(self):
        (self.root / "depthdriver" / "progression.yaml").write_text(SOUND, encoding="utf-8")
        write_data_export(self.store)
        (self.root / "depthdriver" / "progression.yaml").write_text(BROKEN, encoding="utf-8")
        problems = run_check(self.game, "test")["problems"]
        self.assertEqual(len([p for p in problems if C6 in p]), 1, problems)
        self.assertIn("the data export is out of date: run dd data export", problems)


class RaisingSweep(GameCase):
    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("coin", "Gold")

    def tearDown(self):
        cleanup(self.root)

    def test_a_raising_sweep_does_not_skip_the_sweeps_after_it(self):
        def boom(store):
            raise ValueError("dialog sweep refused")

        with mock.patch.object(check_mod, "dialog_problems", boom):
            problems = run_check(self.game, "test")["problems"]
        self.assertEqual(problems.count("dialog sweep refused"), 1, problems)
        # export_problems stands after dialog_problems in the sweep order.
        self.assertIn("the game data has not been exported: run dd data export", problems)

    def test_a_raising_sweep_does_not_duplicate_a_standing_problem(self):
        (self.root / "depthdriver" / "progression.yaml").write_text(BROKEN, encoding="utf-8")
        game = load_game(self.root)
        standing = [p for p in run_check(game, "test")["problems"] if C6 in p][0]

        def boom(store):
            raise ValueError(standing)

        with mock.patch.object(check_mod, "stored_link_fit", boom):
            problems = run_check(game, "test")["problems"]
        self.assertEqual(len([p for p in problems if C6 in p]), 1, problems)
        self.assertIn("the game data has not been exported: run dd data export", problems)


if __name__ == "__main__":
    unittest.main()
