"""tools/smoke_signals.py: the primitive fold — the fold judged
against the real primitive where the interpreter carries it, and
refused where it does not, never stubbed (split out of
test_smoke_signals.py, DD #2023). The samples stay in
test_smoke_signals; these judge the fold itself."""
import unittest

from tests.unit.test_smoke_signals import T0, ss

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


if __name__ == "__main__":
    unittest.main()
