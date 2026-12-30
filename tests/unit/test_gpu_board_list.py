"""The GPU lane's standing ready list (tools/gpu_board_list.py,
issue #2864).

The derivation's whole discipline: state the board's own state,
never weigh it. These tests pin the standings and their grounds
— a card is ready only when a staged entry stands and no open
blocker does; blocked names its blockers; not-ready states
which mechanical ground holds it — and the empty state's text,
which is what DD #2758's face reads when nothing stands ready.
"""
import importlib.util
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from tests.helpers import REPO

spec = importlib.util.spec_from_file_location(
    "gpu_board_list", REPO / "tools" / "gpu_board_list.py")
bl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bl)

STAMP = "2026-12-26T05:00:00-06:00"


def card(number, labels=(), blockers=(), title="a card"):
    return {"number": number, "title": title, "labels": list(labels),
            "blockers": [{"number": n, "state": s}
                         for n, s in blockers]}


def staged(entry_id, issue, status="staged"):
    return {"id": entry_id, "issue": issue, "status": status}


def compose(cards, entries=()):
    record = bl.compose_board_list(cards, list(entries), STAMP)
    return {c["number"]: c for c in record["cards"]}, record


class ComposeTests(unittest.TestCase):
    def test_ready_when_an_entry_stands_and_no_blocker_does(self):
        cards, _ = compose(
            [card(797, labels=["needs:gpu", "priority:high"])],
            [staged("e1", "DepthDriver#797")])
        self.assertEqual(cards[797]["standing"], "ready")
        self.assertEqual(cards[797]["entry"], "e1")
        self.assertEqual(cards[797]["priority"], 3)

    def test_blocked_names_its_open_blockers(self):
        cards, _ = compose(
            [card(431, blockers=[(1008, "open"), (999, "closed")])],
            [staged("e1", "DepthDriver#431")])
        self.assertEqual(cards[431]["standing"], "blocked")
        self.assertEqual(cards[431]["blockers"], [1008])
        self.assertIn("DepthDriver#1008", cards[431]["ground"])
        self.assertNotIn("DepthDriver#999", cards[431]["ground"])

    def test_blocked_outranks_a_standing_entry(self):
        cards, _ = compose(
            [card(431, blockers=[(1008, "open")])],
            [staged("e1", "DepthDriver#431")])
        self.assertEqual(cards[431]["standing"], "blocked")
        self.assertIn("held against it", cards[431]["ground"])

    def test_waiting_external_is_not_ready(self):
        cards, _ = compose(
            [card(903, labels=["needs:gpu", "waiting-external"])],
            [staged("e1", "DepthDriver#903")])
        self.assertEqual(cards[903]["standing"], "not-ready")
        self.assertIn("waiting-external", cards[903]["ground"])

    def test_deferred_is_not_ready_with_its_own_ground(self):
        cards, _ = compose(
            [card(3, labels=["needs:gpu", "deferred"])],
            [staged("e1", "DepthDriver#3")])
        self.assertEqual(cards[3]["standing"], "not-ready")
        self.assertIn("deferred stands", cards[3]["ground"])
        self.assertIn("held against it", cards[3]["ground"])

    def test_deferred_outranks_waiting_external(self):
        cards, _ = compose(
            [card(4, labels=["needs:gpu", "deferred",
                             "waiting-external"])])
        self.assertEqual(cards[4]["standing"], "not-ready")
        self.assertIn("deferred stands", cards[4]["ground"])
        self.assertNotIn("waiting-external stands",
                         cards[4]["ground"])

    def test_deferred_outranks_blocked_and_names_the_blockers(self):
        cards, _ = compose(
            [card(951, labels=["needs:gpu", "deferred"],
                  blockers=[(3, "open"), (4, "open"),
                            (5, "open")])])
        self.assertEqual(cards[951]["standing"], "not-ready")
        self.assertEqual(cards[951]["blockers"], [3, 4, 5])
        self.assertIn("deferred stands", cards[951]["ground"])
        self.assertIn("DepthDriver#3", cards[951]["ground"])
        self.assertIn("DepthDriver#5", cards[951]["ground"])

    def test_claimed_card_is_not_ready_preparation_in_course(self):
        cards, _ = compose([card(2829, labels=["needs:gpu", "claimed"])])
        self.assertEqual(cards[2829]["standing"], "not-ready")
        self.assertIn("preparation in course", cards[2829]["ground"])

    def test_unclaimed_card_is_not_ready_no_preparation_seated(self):
        cards, _ = compose([card(2763, labels=["needs:gpu"])])
        self.assertEqual(cards[2763]["standing"], "not-ready")
        self.assertIn("no preparation seated", cards[2763]["ground"])

    def test_dispatched_entry_no_longer_stands(self):
        cards, _ = compose(
            [card(797, labels=["needs:gpu"])],
            [staged("e1", "DepthDriver#797", status="dispatched")])
        self.assertEqual(cards[797]["standing"], "not-ready")
        self.assertIsNone(cards[797]["entry"])

    def test_bare_issue_forms_join_their_card(self):
        cards, _ = compose(
            [card(2042, labels=["needs:gpu"])],
            [staged("e1", "2042")])
        self.assertEqual(cards[2042]["standing"], "ready")

    def test_list_order_is_the_protocols_band_mapping(self):
        cards_in = [
            card(30, labels=["needs:gpu", "priority:low"]),
            card(10, labels=["needs:gpu", "priority:critical"]),
            card(20, labels=["needs:gpu"]),
            card(5, labels=["needs:gpu", "priority:high"]),
        ]
        _, record = compose(cards_in)
        self.assertEqual([c["number"] for c in record["cards"]],
                         [10, 5, 20, 30])
        self.assertEqual(record["derived_at"], STAMP)


class EmptyStateTests(unittest.TestCase):
    def test_no_text_when_a_card_stands_ready(self):
        _, record = compose(
            [card(797, labels=["needs:gpu"])],
            [staged("e1", "DepthDriver#797")])
        self.assertIsNone(bl.empty_state_text(record))

    def test_text_names_every_ground(self):
        _, record = compose([
            card(431, blockers=[(1008, "open")]),
            card(2763, labels=["needs:gpu"]),
            card(903, labels=["needs:gpu", "waiting-external"]),
        ])
        text = bl.empty_state_text(record)
        self.assertIn("DepthDriver#431", text)
        self.assertIn("DepthDriver#1008", text)
        self.assertIn("DepthDriver#2763", text)
        self.assertIn("no preparation seated", text)
        self.assertIn("waiting-external", text)
        self.assertIn("No run is manufactured", text)

    def test_empty_board_still_posts_an_honest_state(self):
        _, record = compose([])
        text = bl.empty_state_text(record)
        self.assertIn("No open card carries needs:gpu", text)


class PostEmptyStateTests(unittest.TestCase):
    """The change test compares the standing, not the rendering
    (issue #3188): the posted text carries the run's derived_at
    stamp, so a digest of the text changed every cycle and the
    unchanged branch never fired — the standing re-posted to
    DD #2758 every derivation cycle. These tests run the
    posting act against a recording stand-in for gh: no board
    is touched."""

    STAMP_LATER = "2026-12-26T05:05:00-06:00"

    def post(self, record, state_path, calls):
        class Proc:
            returncode = 0
            stderr = ""

        def fake_run(command, **kwargs):
            calls.append(command)
            return Proc()

        with unittest.mock.patch.object(bl.subprocess, "run",
                                        fake_run):
            return bl.post_empty_state("gh", bl.REPO, record,
                                       state_path)

    def empty_record(self, stamp, cards):
        return bl.compose_board_list(cards, [], stamp)

    def test_stamp_only_difference_posts_once(self):
        cards = [card(2763, labels=["needs:gpu"])]
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "empty-state.digest"
            calls = []
            first = self.post(self.empty_record(STAMP, cards),
                              state, calls)
            second = self.post(
                self.empty_record(self.STAMP_LATER, cards),
                state, calls)
        self.assertIn("posted", first)
        self.assertEqual(
            second, "the empty standing stands as posted; "
                    "unchanged")
        self.assertEqual(len(calls), 1)

    def test_a_changed_standing_posts_afresh(self):
        before = [card(2763, labels=["needs:gpu"])]
        after = [card(2763, labels=["needs:gpu", "claimed"])]
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "empty-state.digest"
            calls = []
            self.post(self.empty_record(STAMP, before), state,
                      calls)
            outcome = self.post(
                self.empty_record(self.STAMP_LATER, after),
                state, calls)
        self.assertIn("posted", outcome)
        self.assertEqual(len(calls), 2)

    def test_digest_compares_the_standing_not_the_stamp(self):
        cards = [card(2763, labels=["needs:gpu"])]
        one = self.empty_record(STAMP, cards)
        two = self.empty_record(self.STAMP_LATER, cards)
        changed = self.empty_record(
            self.STAMP_LATER,
            [card(2763, labels=["needs:gpu", "claimed"])])
        self.assertNotEqual(one["derived_at"], two["derived_at"])
        self.assertEqual(bl.standing_digest(one),
                         bl.standing_digest(two))
        self.assertNotEqual(bl.standing_digest(one),
                            bl.standing_digest(changed))

    def test_a_ready_lane_clears_the_mark(self):
        empty = [card(2763, labels=["needs:gpu"])]
        ready = [card(797, labels=["needs:gpu"])]
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "empty-state.digest"
            calls = []
            self.post(self.empty_record(STAMP, empty), state,
                      calls)
            self.assertTrue(state.exists())
            record = bl.compose_board_list(
                ready, [staged("e1", "DepthDriver#797")], STAMP)
            outcome = self.post(record, state, calls)
            self.assertEqual(outcome,
                             "a card stands ready; nothing posted")
            self.assertFalse(state.exists())
            self.post(self.empty_record(self.STAMP_LATER, empty),
                      state, calls)
        self.assertEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()
