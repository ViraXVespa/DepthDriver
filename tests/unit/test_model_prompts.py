"""Starter prompts fitted to SSD-1B (issue #3050)."""
import shutil
from pathlib import Path

from depthdriver import PKG_DIR
from depthdriver.config.load import load_game
from depthdriver.drivers import run as runner
from depthdriver.style import model_prompts
from depthdriver.style.compose import compose
from tests.helpers import TempDirCase

MAC = {"gpu": {"profile": "macos-6gb"}}
SCOUT = {"shape": "young scout, red hair, green tunic"}


class ModelPrompts(TempDirCase):
    def setUp(self):
        super().setUp()
        root = Path(self.td.name) / "game"
        shutil.copytree(PKG_DIR / "templates" / "project", root)
        cfg = root / "depthdriver.toml"
        cfg.write_text(cfg.read_text(encoding="utf-8").replace("{name}", "Test"), encoding="utf-8")
        self.game = load_game(root)

    def plan(self, type_id="character", **kw):
        kw.setdefault("host", MAC)
        return runner.plan(self.game, "still", type_id=type_id, step="body", fields=SCOUT, **kw)

    def test_the_starter_body_steps_get_short_subject_first_prompts(self):
        for type_id in ("character", "npc"):
            plan = self.plan(type_id)
            self.assertEqual(plan.workflow["id"], "ssd-1b")
            self.assertEqual(plan.composed["prompt"],
                             "young scout, red hair, green tunic. 2D game sprite, cartoon art. "
                             "(solid magenta background), full body, front view.")
            self.assertEqual(plan.composed["fitted"]["swapped"], ["style lock", "type style", "recipe prompt"])

    def test_the_projects_own_words_stand(self):
        self.game.config["style"]["prompt"] = "Pixel art."
        self.game.recipes["character/body"]["prompt"] = "Side view on green."
        out = compose(self.game, "character", "body", fields=SCOUT, family="ssd-1b")
        self.assertEqual(out["prompt"], "young scout, red hair, green tunic. Pixel art. Side view on green.")
        self.assertEqual(out["fitted"]["swapped"], ["type style"])

    def test_other_isolated_starter_recipes_get_the_background(self):
        out = compose(self.game, "vfx", "art", family="ssd-1b")
        self.assertIn("(solid magenta background), This effect at its brightest frame.", out["prompt"])
        self.assertNotIn(model_prompts.CLOSING, out["prompt"])

    def test_every_named_recipe_is_a_starter_recipe(self):
        for entry in model_prompts._families().values():
            for key in entry["recipes"]:
                self.assertTrue(model_prompts._starter_recipe(*key.split("/")), key)

    def test_an_edit_run_gets_the_fitted_prompt(self):
        plan = runner.plan(self.game, "edit", type_id="enemy", step="versions", host=MAC,
                           fields={"look": "a green slime"}, adjust="a blue slime")
        self.assertEqual(plan.workflow["id"], "ssd-1b-edit")
        self.assertIn("fitted", plan.composed)
        self.assertIn("blue slime", plan.composed["prompt"])
        self.assertNotIn("One subject, flat magenta background", plan.composed["prompt"])

    def test_other_runs_compose_as_before(self):
        plain = compose(self.game, "character", "body", fields=SCOUT)
        self.assertNotIn("fitted", plain)
        self.assertEqual(self.plan(host={}).composed["prompt"], plain["prompt"])
        self.assertNotIn("fitted", self.plan(prompt="A knight.").composed)
        self.assertNotIn("fitted", self.plan(fit_prompts=False).composed)

    def test_a_vendor_profile_passes_over_a_step_model_it_lacks(self):
        plan = runner.plan(self.game, "still", type_id="building", step="views", host=MAC)
        self.assertEqual(plan.workflow["id"], "ssd-1b")
        self.game.recipes["building/views"]["model_override"] = True
        plan = runner.plan(self.game, "still", type_id="building", step="views", host=MAC)
        self.assertEqual(plan.workflow["id"], "klein-base-4b")

    def test_later_steps_carry_the_subjects_description(self):
        from depthdriver.core.store import Layout, Store
        from depthdriver.data import set_field

        store = Store(self.game, Layout.real(self.game))
        self.addCleanup(store.close)
        store.create("biome", "Vale", "vale")
        set_field(store, "biome", "vale", "sections.details.summary", "A grassy valley.")
        set_field(store, "biome", "vale", "sections.details.mood", "calm")
        out = runner.plan(self.game, "still", type_id="biome", step="overview", subject="vale", store=store,
                          fields={"light": "warm sun", "music": "flute"}, host=MAC).composed["prompt"]
        self.assertIn("A grassy valley. calm", out)
        self.assertIn("2D game background", out)
        self.assertNotIn("flute", out)
        store.create("npc", "Smith", "smith")
        set_field(store, "npc", "smith", "sections.body.shape", "old smith with a grey beard")
        out = runner.plan(self.game, "still", type_id="npc", step="portrait", subject="smith", store=store,
                          fields={"expressions": ["happy"]}, host=MAC).composed["prompt"]
        self.assertIn("old smith with a grey beard", out)
        self.assertIn("happy expression", out)
        out = compose(self.game, "customization", "piece", fields={"notes": "blue eyes"}, family="ssd-1b")
        self.assertIn("only this piece", out["prompt"])
