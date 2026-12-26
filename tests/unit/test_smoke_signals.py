"""tools/smoke_signals.py: the two scripted smoke watches
(issues #2397, #2399) — the samples judged from fixture reads,
the episode fold judged against its stated policy, and the
primitive judged unreachable-or-real, never stubbed."""
import importlib.util
import json
import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from tests.helpers import REPO

spec = importlib.util.spec_from_file_location(
    "smoke_signals", REPO / "tools" / "smoke_signals.py")
ss = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ss)

T0 = datetime(2026, 12, 26, 12, 0, 0,
              tzinfo=ZoneInfo("America/Chicago")).timestamp()

FLAG = {"id": "3117264b", "by": "Vira", "text": "needs a look",
        "flagged": True}
ENTRY = {"at": "2026-12-26T10:00:00", "fingerprint": "fp1",
         "verdict": "pass", "request": {}}


def payload(state="stale", flag=FLAG, entry=ENTRY, case="action:preview-run"):
    row = {"case": case, "state": state, "entry": entry,
           "person_flag": flag, "notes": [flag] if flag else []}
    return {"watcher": {"code": "abc1234"}, "actions": [row],
            "workflows": [], "territory": [], "ops": []}


class VerdictSampleTests(unittest.TestCase):
    def test_judged_states_stand(self):
        for state in ("pass", "fail", "unjudged"):
            sample = ss.verdict_sample(payload(state=state))
            self.assertTrue(sample["standing"], state)
            self.assertEqual(sample["episode"], "2026-12-26T10:00:00|fp1")
            self.assertEqual(sample["evidence"]["entry"], ENTRY)
            self.assertEqual(sample["evidence"]["flag"], FLAG)

    def test_unjudged_states_do_not_stand(self):
        for state in ("stale", "never", "no-prompt", "interrupted",
                      "timeout", "blocked", "skipped"):
            sample = ss.verdict_sample(payload(state=state))
            self.assertFalse(sample["standing"], state)

    def test_flag_dispositioned_is_silence(self):
        sample = ss.verdict_sample(payload(state="pass", flag=None))
        self.assertFalse(sample["standing"])
        self.assertEqual(sample["evidence"]["flag"], "not standing")

    def test_another_flag_is_not_the_watchs_subject(self):
        other = dict(FLAG, id="99999999")
        sample = ss.verdict_sample(payload(state="pass", flag=other))
        self.assertFalse(sample["standing"])

    def test_case_absent_is_inconclusive(self):
        with self.assertRaises(ss.Inconclusive):
            ss.verdict_sample({"watcher": {"code": "x"}, "actions": []})

    def test_judged_tuple_matches_the_module(self):
        from depthdriver.smoke.verdicts import JUDGED
        self.assertEqual(tuple(ss.JUDGED), tuple(JUDGED))


def substrate(verdict="stale, checkout dirty -- named, not re-seated",
              checked_at="2026-12-26 12:00:00", **watcher_over):
    watcher = {"alive": True, "announced_stamp": "abc1234",
               "checkout_head": "abc1234full",
               "origin_main": "def5678full", "verdict": verdict,
               "drift_commits": "12",
               "judge_relevant_files": ["depthdriver/smoke/watch.py"]}
    watcher.update(watcher_over)
    return {"checked_at": checked_at, "watcher": watcher,
            "scripts": {}, "reseat": {"at": None}}


class ReseatSampleTests(unittest.TestCase):
    def test_dirty_verdict_stands_with_the_cycles_time(self):
        sample = ss.reseat_sample(substrate(), 60.0, None, [2390, 2401])
        self.assertTrue(sample["standing"])
        self.assertEqual(sample["at"], T0)
        self.assertEqual(sample["evidence"]["ground"],
                         "named, not re-seated")
        self.assertEqual(sample["evidence"]["prs_between"], [2390, 2401])
        self.assertEqual(sample["episode"], "abc1234|def5678full")

    def test_designed_standings_never_stand(self):
        for verdict in ("current", "drift, not judge-relevant",
                        "stale, re-seat debounced",
                        "not running (the watchdog owns revival)",
                        "stale -- re-seated"):
            sample = ss.reseat_sample(substrate(verdict=verdict),
                                      60.0, None, [])
            self.assertFalse(sample["standing"], verdict)

    def test_unreadable_cycle_is_inconclusive(self):
        for verdict in ("unreadable", "announced stamp unreadable"):
            with self.assertRaises(ss.Inconclusive, msg=verdict):
                ss.reseat_sample(substrate(verdict=verdict), 60.0, None, [])

    def test_stale_file_falls_back_to_the_live_comparison(self):
        live = {"announced": "abc1234", "origin_main": "def5678full",
                "drift": 12, "relevant": True}
        sample = ss.reseat_sample(substrate(), 3600.0, live, [2390])
        self.assertTrue(sample["standing"])
        self.assertIn("cadence dead", sample["evidence"]["ground"])
        self.assertEqual(sample["evidence"]["prs_between"], [2390])

    def test_stale_file_live_current_is_silence(self):
        live = {"announced": "def5678", "origin_main": "def5678full",
                "drift": 0, "relevant": False}
        sample = ss.reseat_sample(substrate(), 3600.0, live, [])
        self.assertFalse(sample["standing"])

    def test_stale_file_live_drift_not_relevant_is_silence(self):
        live = {"announced": "abc1234", "origin_main": "def5678full",
                "drift": 40, "relevant": False}
        sample = ss.reseat_sample(substrate(), 3600.0, live, [])
        self.assertFalse(sample["standing"])

    def test_stale_file_live_drift_over_bound_stands(self):
        live = {"announced": "abc1234", "origin_main": "def5678full",
                "drift": 140, "relevant": False}
        sample = ss.reseat_sample(substrate(), 3600.0, live, [])
        self.assertTrue(sample["standing"])

    def test_dead_cadence_without_a_live_read_is_inconclusive(self):
        with self.assertRaises(ss.Inconclusive):
            ss.reseat_sample(None, None, None, [])

    def test_judge_relevance_prefixes(self):
        self.assertTrue(ss.judge_relevant(["depthdriver/x.py"]))
        self.assertTrue(ss.judge_relevant(["docs/a.md", "workflows/w.json"]))
        self.assertFalse(ss.judge_relevant(["docs/a.md", "tools/t.py"]))


try:
    _HAVE_PRIMITIVE = (
        __import__("importlib").util.find_spec("gameright.signal") is not None)
except ModuleNotFoundError:  # the parent package itself absent — the
    _HAVE_PRIMITIVE = False   # board's bare interpreter carries no gameright


@unittest.skipUnless(
    _HAVE_PRIMITIVE,
    "the coupling venv carries gameright-signal; the repo venv does not")
class PrimitiveFoldTests(unittest.TestCase):
    """The fold against the real primitive, where the
    interpreter carries it. In the repo venv these skip and
    RefusalTests carry the standing form instead."""

    def test_verdict_fires_once_per_verdict(self):
        state, firing = ss.step(
            "flag-verdict", None, standing=True, at=100.0,
            evidence={"state": "pass"}, episode="t1|fp1",
            new_episode_resets=True)
        self.assertIsNotNone(firing)
        self.assertEqual(firing["kind"], "smoke.verdict")
        state, firing = ss.step(
            "flag-verdict", state, standing=True, at=400.0,
            evidence={"state": "pass"}, episode="t1|fp1",
            new_episode_resets=True)
        self.assertIsNone(firing)  # latched on the same verdict
        state, firing = ss.step(
            "flag-verdict", state, standing=True, at=700.0,
            evidence={"state": "fail"}, episode="t2|fp2",
            new_episode_resets=True)
        self.assertIsNotNone(firing)  # a new verdict is a new episode

    def test_reseat_holds_across_episode_keys_until_it_cures(self):
        state, firing = ss.step(
            "watcher-reseat", None, standing=True, at=T0,
            evidence={}, episode="a|m1", new_episode_resets=False)
        self.assertIsNone(firing)  # the hold (one cycle) is not met
        state, firing = ss.step(
            "watcher-reseat", state, standing=True, at=T0 + 900,
            evidence={}, episode="a|m2", new_episode_resets=False)
        self.assertIsNotNone(firing)  # main moved; the miss is one episode
        state, firing = ss.step(
            "watcher-reseat", state, standing=True, at=T0 + 1800,
            evidence={}, episode="a|m3", new_episode_resets=False)
        self.assertIsNone(firing)  # latched while it stands
        state, firing = ss.step(
            "watcher-reseat", state, standing=False, at=T0 + 2700,
            evidence={}, episode=None, new_episode_resets=False)
        self.assertIsNone(firing)  # cured: the episode closes
        state, firing = ss.step(
            "watcher-reseat", state, standing=True, at=T0 + 3600,
            evidence={}, episode="a|m3", new_episode_resets=False)
        self.assertIsNone(firing)  # a new miss opens a new episode
        state, firing = ss.step(
            "watcher-reseat", state, standing=True, at=T0 + 4500,
            evidence={}, episode="a|m3", new_episode_resets=False)
        self.assertIsNotNone(firing)


class RefusalTests(unittest.TestCase):
    def test_conditions_record_parses_in_the_family_form(self):
        # The declarations stand in the primitive's own record
        # form: name, dotted kind, hold. Judged here as data,
        # so the suite carries the form even where the
        # primitive itself is not importable.
        for entry in ss.CONDITIONS:
            self.assertTrue(entry["name"])
            self.assertIn(".", entry["kind"])
            self.assertGreaterEqual(entry["hold_seconds"], 0)
        names = [entry["name"] for entry in ss.CONDITIONS]
        self.assertEqual(len(names), len(set(names)))

    def test_refusal_names_the_coupling_venv(self):
        # Where gameright.signal does not stand (the repo venv),
        # the fold refuses and names the prescribed interpreter.
        # Where it stands, the fold is PrimitiveFoldTests' ground.
        try:
            import gameright.signal.sustained  # noqa: F401
        except ImportError:
            with self.assertRaises(ss.Refusal) as caught:
                ss.step("flag-verdict", None, standing=True, at=0.0,
                        evidence={}, episode=None,
                        new_episode_resets=True)
            self.assertIn("coupling", str(caught.exception))


class StateRoundTripTests(unittest.TestCase):
    def test_state_survives_as_json(self):
        state = {"latch": {"since": 100.0, "fired": True},
                 "episode": "t1|fp1"}
        self.assertEqual(json.loads(json.dumps(state)), state)


if __name__ == "__main__":
    unittest.main()
