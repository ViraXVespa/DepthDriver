"""Issue #1802: project-aware agent skills, generated from setup.

The generated SKILLS.md is a pure function of the game's files:
the resolved [uses] lines, the capability declaration that
stands, the steps and actions that stand open under the [uses]
verdicts, the media routing per kind, and pointers at the prompt
files the Studio shows and edits — never copies of them. The
`dd skills` verb writes it, and `--check` fails while it is
stale, so a setup change that nobody regenerated is caught.
Scenario 2 — one agent, its own media tools, no local models —
is the agent-routed game below: generation reads config only,
so it works with no local model stack anywhere in sight.
"""
import unittest

from depthdriver.config.load import load_game
from depthdriver.core import skills as skills_mod
from tests.helpers import GameCase
from tests.unit.test_cli import run


class SkillsRender(GameCase):
    def _render(self, toml: str = "") -> str:
        if toml:
            with open(self.root / "depthdriver.toml", "a", encoding="utf-8") as fh:
                fh.write(toml)
        return skills_mod.skills_markdown(load_game(self.root))

    def test_the_render_is_deterministic(self):
        self.assertEqual(self._render(), self._render())

    def test_the_default_game_reads_its_whole_setup(self):
        text = self._render()
        self.assertIn("- media: local", text)
        self.assertIn("- video: on", text)
        self.assertIn("generate, tune, review", text)  # the hero's body step
        self.assertIn("depthdriver/types/hero.yaml", text)
        self.assertIn("depthdriver/recipes/hero/", text)
        self.assertIn("Generation runs on this machine", text)

    def test_a_switched_off_use_removes_its_work(self):
        text = self._render('\n[uses]\nworld = false\nvideo = false\n')
        self.assertIn("- world: off", text)
        self.assertNotIn("tile", text)
        self.assertNotIn("wang", text)
        self.assertIn("generate", text)

    def test_the_prompts_are_pointed_at_never_copied(self):
        text = self._render()
        game = load_game(self.root)
        style_prompt = (game.config.get("style") or {}).get("prompt") or ""
        self.assertTrue(style_prompt)
        self.assertNotIn(style_prompt, text)

    def test_scenario_two_the_agent_routed_game(self):
        """One agent, its own media tools, no local models: the
        skills name the agent route and its declared capabilities,
        and no kind is spoken of as this machine's work."""
        text = self._render('\n[uses]\nmedia = "agent"\n\n[uses.agent]\n'
                            'can = ["text-to-image", "image-to-video"]\n')
        self.assertIn("- media: agent", text)
        self.assertIn("- text-to-image", text)
        self.assertIn("- image-to-video", text)
        self.assertIn("the agent makes it with its own tools", text)
        self.assertNotIn("Generation runs on this machine", text)
        # The declaration clamps what it does not cover: review
        # needs a "review" capability the agent did not declare.
        self.assertIn("- review: off", text)


class SkillsVerb(GameCase):
    def test_write_then_check_then_stale(self):
        code, _ = run("skills", "--game", str(self.root))
        self.assertEqual(code, 0)
        written = self.root / "depthdriver" / "SKILLS.md"
        self.assertTrue(written.is_file())
        code, out = run("skills", "--game", str(self.root), "--check")
        self.assertEqual((code, "current" in out), (0, True), out)
        with open(self.root / "depthdriver.toml", "a", encoding="utf-8") as fh:
            fh.write('\n[uses]\nvideo = false\n')
        code, out = run("skills", "--game", str(self.root), "--check")
        self.assertEqual(code, 1)
        self.assertIn("stale", out)
        self.assertEqual(run("skills", "--game", str(self.root))[0], 0)
        self.assertEqual(run("skills", "--game", str(self.root), "--check")[0], 0)


if __name__ == "__main__":
    unittest.main()
