"""Issue #1781: smoke runs only the cases that fit the active setup.

A case whose kind the hardware profile leaves out — or whose gate
the game's [uses] close — is listed "not for this setup" with the
reason: not run, not failed, and not recorded in the ledger (it did
not run, so there is no run to record). The cases that fit run as
before. The verdicts are read off the runner's own split
(runner._setup_fit) and off a whole run against the fake server.
"""
import unittest
from pathlib import Path
from unittest import mock

from depthdriver.config.load import load_game
from depthdriver.config.uses import effective_uses
from depthdriver.core import profiles as profiles_mod
from depthdriver.smoke import cases as cases_mod
from depthdriver.smoke import fixtures, ledger as ledger_mod
from depthdriver.smoke import runner as runner_mod
from tests.helpers import GameCase, TempDirCase
from tests.unit.test_smoke import SetupFakeComfy, _object_info_for

LEFT_OUT = {"id": "small", "label": "Small", "status": "ok", "vram_gb": 8,
            "models": {}, "why": {"video": "this card leaves video out"}}


def _case(case_id: str, kind: str, workflows=()):
    return cases_mod.Case(id=case_id, kind=kind, label=case_id,
                          workflows=tuple(workflows), models=(), judge="none")


class SetupFitReads(GameCase):
    """The split itself, against fabricated setups."""

    def _uses(self, toml: str = ""):
        if toml:
            with open(self.root / "depthdriver.toml", "a", encoding="utf-8") as fh:
                fh.write(toml)
        game = load_game(self.root)
        return effective_uses(game), game.models

    def test_a_profile_left_out_kind_does_not_fit(self):
        uses, models = self._uses()
        case = _case("workflow:wan2.2-ti2v-5b", "workflow", ("wan2.2-ti2v-5b",))
        self.assertEqual(runner_mod._setup_fit(case, uses, LEFT_OUT, models),
                         "this card leaves video out")
        still = _case("workflow:qwen-int8", "workflow", ("qwen-int8",))
        self.assertIsNone(runner_mod._setup_fit(still, uses, LEFT_OUT, models))

    def test_a_switched_off_use_does_not_fit(self):
        uses, models = self._uses('\n[uses]\nvideo = false\n')
        case = _case("workflow:wan2.2-ti2v-5b", "workflow", ("wan2.2-ti2v-5b",))
        why = runner_mod._setup_fit(case, uses, None, models)
        self.assertIn("video", why)
        action = _case("action:i2v", "action")
        self.assertIsNotNone(runner_mod._setup_fit(action, uses, None, models))

    def test_an_agent_routed_kind_does_not_fit(self):
        uses, models = self._uses('\n[uses]\nmedia = "agent"\n')
        case = _case("workflow:qwen-int8", "workflow", ("qwen-int8",))
        why = runner_mod._setup_fit(case, uses, None, models)
        self.assertIn("routes still generation to an agent", why)

    def test_op_and_command_cases_always_fit(self):
        uses, models = self._uses('\n[uses]\nvideo = false\n')
        for kind in ("op", "command"):
            case = _case(f"{kind}:x", kind)
            self.assertIsNone(runner_mod._setup_fit(case, uses, LEFT_OUT, models))


class SetupFitRun(TempDirCase):
    """A whole run: the unfit case is listed, the fit case runs, and
    the ledger records only the run that happened."""

    def setUp(self):
        super().setUp()
        self.base = Path(self.td.name)
        self.made = fixtures.build(self.base / "fx")
        self.ledger_file = self.base / "smoke.json"
        self.cases = {c.id: c for c in cases_mod.derive_cases()}

    def _no_video_profile(self):
        from depthdriver.config.host import load_host

        real = profiles_mod.active(load_host())
        profile = dict(real or LEFT_OUT)
        models = dict(profile.get("models") or {})
        models.pop("video", None)
        profile["models"] = models
        profile["why"] = {**(profile.get("why") or {}),
                          "video": "this card leaves video out"}
        return profile

    def test_the_run_lists_the_unfit_case_and_records_only_the_run(self):
        fake = SetupFakeComfy(self.made["mesh"],
                              info=_object_info_for("workflow:qwen-int8"))
        picked = [self.cases["workflow:wan2.2-ti2v-5b"], self.cases["workflow:qwen-int8"]]
        with mock.patch.object(profiles_mod, "active",
                               return_value=self._no_video_profile()):
            outcome = runner_mod.run_cases(picked, client=fake,
                                           ledger_file=self.ledger_file, wait_s=0,
                                           progress=lambda s: None,
                                           scratch_base=self.base / "run")
        rows = {r["case"]: r for r in outcome["results"]}
        unfit = rows["workflow:wan2.2-ti2v-5b"]
        self.assertEqual(unfit["verdict"], "not for this setup", unfit)
        self.assertEqual(unfit["problems"], ["this card leaves video out"])
        self.assertEqual(rows["workflow:qwen-int8"]["verdict"], "pass",
                         rows["workflow:qwen-int8"])
        recorded = (ledger_mod.load(self.ledger_file).get("cases") or {})
        self.assertNotIn("workflow:wan2.2-ti2v-5b", recorded)
        self.assertIn("workflow:qwen-int8", recorded)


if __name__ == "__main__":
    unittest.main()
