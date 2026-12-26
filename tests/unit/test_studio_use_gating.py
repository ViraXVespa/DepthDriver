"""Issue #1780: the Studio hides the actions and features a project
does not use.

The served listings are the surface: the /info plan and command
catalog, a subject's step states, and the feature destinations the
shell reads on /info. A use switched off removes its actions from
every one of them; a kind the active profile leaves out removes its
actions the same way; switching the use back on (a game with no
[uses] table) brings everything back with no other change.
"""
import unittest

from depthdriver.config.load import load_game
from depthdriver.studio.backend import Backend
from tests.helpers import GameCase, cleanup, fresh_game


def _backend_at(root, toml: str = ""):
    if toml:
        with open(root / "depthdriver.toml", "a", encoding="utf-8") as fh:
            fh.write(toml)
    backend = Backend(load_game(root))
    # The machine's own host profile is not this test's subject:
    # the [uses] legs read with no profile standing.
    backend.profile = None
    return backend


class UseGating(GameCase):
    def _backend(self, toml: str = ""):
        return _backend_at(self.root, toml)

    def _plan_actions(self, info: dict) -> set:
        return {a for rows in info["steps"].values() for row in rows for a in row["actions"]}

    def test_no_uses_table_shows_everything(self):
        backend = self._backend()
        info = backend.info()
        self.assertEqual(backend.hidden_actions(), {})
        self.assertEqual(info["hidden_destinations"], [])
        self.assertIn("i2v", info["commands"])
        self.assertIn("tile", self._plan_actions(info))

    def test_a_switched_off_use_removes_its_actions_everywhere(self):
        backend = self._backend('\n[uses]\nworld = false\nsound = false\n')
        info = backend.info()
        for name in ("tile", "wang", "sound"):
            self.assertNotIn(name, info["commands"], name)
            self.assertNotIn(name, self._plan_actions(info), name)
        self.assertIn("generate", info["commands"])
        self.assertIn("the project uses no maps or tiles", backend.hidden_actions()["tile"])

    def test_step_states_carry_no_hidden_action(self):
        backend = self._backend('\n[uses]\nbodies = "2d"\n')
        backend.create({"type": "hero", "name": "Mara", "id": "mara"})
        shown = backend.show("mara")
        offered = {a for row in shown["steps"] for a in row["actions"]}
        for name in ("smooth", "body", "mesh", "edit"):
            self.assertNotIn(name, offered, name)
        for name in ("generate", "frame", "proportion"):
            self.assertIn(name, offered, name)

    def test_a_profile_left_out_kind_hides_its_actions(self):
        backend = self._backend()
        backend.profile = {"id": "small", "label": "Small", "status": "ok", "vram_gb": 8, "models": {},
                           "why": {"video": "this card leaves video out"}}
        hidden = backend.hidden_actions()
        self.assertEqual(hidden["i2v"], "this card leaves video out")
        self.assertEqual(hidden["film"], "this card leaves video out")
        info = backend.info()
        self.assertNotIn("i2v", info["commands"])
        # A kind the profile picks is not left out, whatever its why
        # line says (profiles.left_out's standing rule).
        backend.profile = {"id": "small", "label": "Small", "status": "ok", "vram_gb": 8, "models": {"video": "flux-i2v"},
                           "why": {"video": "this card leaves video out"}}
        self.assertNotIn("i2v", backend.hidden_actions())

    def test_the_destinations_a_use_owns_hide_with_it(self):
        backend = self._backend('\n[uses]\ntesting = false\nreview = false\n')
        self.assertEqual(backend.info()["hidden_destinations"],
                         ["smoke", "bench", "verify"])

    def test_switching_the_use_back_on_brings_the_actions_back(self):
        off_root, on_root = fresh_game(), fresh_game()
        try:
            off = _backend_at(off_root, '\n[uses]\nvideo = false\n')
            self.assertNotIn("i2v", off.info()["commands"])
            on = _backend_at(on_root)
            self.assertIn("i2v", on.info()["commands"])
            self.assertIn("film", on.info()["commands"])
        finally:
            cleanup(off_root)
            cleanup(on_root)


if __name__ == "__main__":
    unittest.main()
