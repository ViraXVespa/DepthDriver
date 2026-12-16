"""design/game-data.md §3.5's worked examples, run as written (issue #1913).

§3.5 is the agents' reference for the `dd data` CLI — the commands an
agent copies first. Two of its worked examples did not run: `link
--chance` (a flag the CLI never had; link props go through `--prop`)
and `set ... stats.hp` (in the starter types `stats` is a step, not a
facet, so the path is `sections.stats.hp`), and the tuning bullet's
bulk-form note still called the shape undesigned while the MCP
`set_many` tool shipped it. These tests run the section's worked
commands, in the form the doc now carries, against a seeded starter
game, and pin the refusal that meets the old `stats.hp` form: it
names the `sections.<step>.<field>` path, so the correction can be
copied instead of guessed.

`suggest-tags` is the one example not run through the CLI here: the
CLI form asks a live local model and refuses in plain words without
one, so the behaviour the doc promises (suggestions from the model,
nothing saved) is exercised through the data layer with the repo's
fake model — the shape tests/unit/test_suggest.py established.
"""
import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from depthdriver.cli.main import main
from depthdriver.config.load import load_game
from depthdriver.core.store import Layout, Store
from depthdriver.data import set_field, set_many
from depthdriver.data.suggest import fake_ask, suggest_tags
from tests.helpers import GameCase, REPO, RootCase, template_game


def run(*argv):
    out = io.StringIO()
    with redirect_stdout(out):
        code = main(list(argv))
    return code, out.getvalue()


class StepNameSuggestion(GameCase):
    """A set path whose first part names a step refuses with the
    `sections.<step>.<field>` path written out; a name that is neither
    facet nor step keeps the plain refusal."""

    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")
        self.store.create("coin", "Gold", "gold")

    def test_a_step_name_refuses_with_the_sections_path(self):
        # The minigame's coin type declares a `stats` step (field
        # `value`) and no `stats` facet.
        with self.assertRaises(ValueError) as caught:
            set_field(self.store, "coin", "gold", "stats.value", 5)
        message = str(caught.exception)
        self.assertIn("coin has no facet 'stats'", message)
        self.assertIn("sections.stats.value", message)
        doc = self.store.load("gold")
        self.assertNotIn("value", (doc["sections"].get("stats") or {}).get("data") or {},
                         "a refused set writes nothing")

    def test_the_suggested_path_sets(self):
        doc = set_field(self.store, "coin", "gold", "sections.stats.value", 5)
        self.assertEqual(doc["sections"]["stats"]["data"]["value"], 5)

    def test_a_name_that_is_no_step_keeps_the_plain_refusal(self):
        # Hero declares no `stats` facet and no `stats` step either:
        # the refusal is the standing one, with no path suggested.
        with self.assertRaises(ValueError) as caught:
            set_field(self.store, "hero", "hero", "stats.hp", 40)
        self.assertEqual(str(caught.exception), "hero has no facet 'stats'")

    def test_the_cli_refusal_carries_the_suggestion(self):
        code, out = run("data", "set", "--game", str(self.root), "coin/gold", "stats.value", "5")
        self.assertEqual(code, 1)
        self.assertIn("sections.stats.value", out)


class Section35WorkedExamples(RootCase):
    """Every worked `dd data` command in §3.5, run in the form the
    doc carries, against a starter game seeded for the doc's own cast
    (enemy/wolf, item/wolf-pelt)."""

    def setUp(self):
        self.root = template_game("Examples")
        self.game = load_game(self.root)

    def test_the_sections_worked_examples_run(self):
        g = str(self.root)

        def data(*argv):
            return run("data", argv[0], "--game", g, *argv[1:])

        # The doc's cast, created with the documented create forms.
        code, out = data("create", "enemy", "Wolf", "--id", "wolf")
        self.assertEqual((code, out.strip()), (0, "created enemy/wolf: Wolf"))
        code, out = data("create", "item", "Wolf Pelt", "--id", "wolf-pelt")
        self.assertEqual(code, 0, out)
        code, out = data("create", "enemy", "Bear", "--id", "bear")
        self.assertEqual(code, 0, out)
        code, out = data("create", "enemy", "Dire Wolf", "--id", "dire-wolf", "--template", "wolf")
        self.assertEqual(code, 0, out)
        (self.root / "fall.md").write_text("# The Fall\n\nAsh covered the city.", encoding="utf-8")
        code, out = data("upload-lore", str(self.root / "fall.md"))
        self.assertEqual(code, 0, out)
        self.assertIn("uploaded lore/the-fall: The Fall", out)

        # Reads and facet writes from the section's first bullet.
        code, out = data("get", "enemy/wolf")
        self.assertEqual(code, 0, out)
        self.assertIn("enemy/wolf: Wolf", out)
        code, out = data("set", "enemy/wolf", "tags", "undead, beast")
        self.assertEqual(code, 0, out)
        code, out = data("find", "--type", "enemy", "--tag", "undead")
        self.assertEqual(code, 0, out)
        self.assertIn("enemy/wolf: Wolf", out)
        code, out = data("set", "enemy/wolf", "lore.description", "It hunts by moonlight.")
        self.assertEqual(code, 0, out)
        code, out = data("get", "enemy/wolf", "--json")
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)["facets"]["lore"]["description"], "It hunts by moonlight.")
        code, out = data("tags", "enemy/wolf")
        self.assertEqual(code, 0, out)
        self.assertIn("undead (from Wolf)", out)

        # The link example, in the `--prop` form the doc now carries.
        code, out = data("link", "enemy/wolf", "drops", "item/wolf-pelt", "--prop", "chance=0.25")
        self.assertEqual(code, 0, out)
        self.assertIn("linked enemy/wolf drops -> item/wolf-pelt", out)
        code, out = data("graph", "enemy/wolf")
        self.assertEqual(code, 0, out)
        self.assertIn("drops -> item/wolf-pelt", out)

        # The whole-game link queries.
        code, out = data("links", "--rel", "drops")
        self.assertEqual(code, 0, out)
        self.assertIn("enemy/wolf drops -> item/wolf-pelt chance=0.25", out)
        code, out = data("links", "--prop", "chance=0.25")
        self.assertEqual(code, 0, out)
        self.assertIn("enemy/wolf drops -> item/wolf-pelt", out)
        code, out = data("links", "--from", "enemy/wolf", "--json")
        self.assertEqual(code, 0, out)
        rows = json.loads(out)["links"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["props"], {"chance": 0.25})

        # Mediated links: about a third subject, named on the update.
        code, out = data("link", "enemy/wolf", "drops", "item/wolf-pelt",
                         "--about", "lore/the-fall", "--prop", "chance=0.5")
        self.assertEqual(code, 0, out)
        code, out = data("links", "--about", "lore/the-fall")
        self.assertEqual(code, 0, out)
        self.assertIn("about lore/the-fall", out)
        code, out = data("link-update", "enemy/wolf", "drops", "item/wolf-pelt",
                         "--about", "lore/the-fall", "--prop", "chance=0.6")
        self.assertEqual(code, 0, out)
        self.assertIn("updated enemy/wolf drops -> item/wolf-pelt", out)

        # Phased links, then kind-level and partial ones.
        code, out = data("link", "enemy/bear", "drops", "item/wolf-pelt",
                         "--phase", "1", "--phase-scope", "the first hunt", "--prop", "chance=0.1")
        self.assertEqual(code, 0, out)
        code, out = data("links", "--phase", "current")
        self.assertEqual(code, 0, out)
        self.assertIn("(phase 1: the first hunt)", out)
        code, out = data("link", "enemy/bear", "drops", "item/wolf-pelt",
                         "--phase", "2", "--from-kind", "--participation", "partial",
                         "--prop", "chance=0.2")
        self.assertEqual(code, 0, out)
        code, out = data("links", "--endpoint-kind", "any")
        self.assertEqual(code, 0, out)
        self.assertIn("in part", out)
        code, out = data("links", "--participation", "partial")
        self.assertEqual(code, 0, out)
        self.assertIn("(phase 2)", out)

        # Pair records: written, read back, removed.
        code, out = data("pair", "enemy/bear", "lore/the-fall", "--claim", "co-present",
                         "--scope", "the first hunt", "--note", "Both appear in the hunt.",
                         "--source", "corpus audit")
        self.assertEqual(code, 0, out)
        code, out = data("pairs")
        self.assertEqual(code, 0, out)
        self.assertIn("co-present", out)
        code, out = data("pair-remove", "enemy/bear", "lore/the-fall", "--claim", "co-present")
        self.assertEqual(code, 0, out)
        code, out = data("pairs")
        self.assertEqual(code, 0, out)
        self.assertIn("No pair records match.", out)

        # The set paths the section names: chain edits, project, a
        # step's own field — and the old `stats.hp` form, refused with
        # the sections path written out.
        code, out = data("set", "enemy/wolf", "chain.edits", "[]")
        self.assertEqual(code, 0, out)
        code, out = data("set", "enemy/wolf", "project", "other-project")
        self.assertEqual(code, 0, out)
        code, out = data("set", "enemy/wolf", "sections.stats.hp", "40")
        self.assertEqual(code, 0, out)
        code, out = data("get", "enemy/wolf", "--json")
        doc = json.loads(out)
        self.assertEqual(doc["sections"]["stats"]["data"]["hp"], 40)
        self.assertEqual(doc["project"], "other-project")
        code, out = data("set", "enemy/wolf", "stats.hp", "40")
        self.assertEqual(code, 1)
        self.assertIn("enemy has no facet 'stats'", out)
        self.assertIn("sections.stats.hp", out)

        # Tag suggestions: the doc's promise is suggestions from the
        # model and nothing saved (see the module docstring for why
        # this runs through the data layer with the fake model).
        store = Store(self.game, Layout.real(self.game))
        before = store.load("wolf")["facets"]["tags"]
        result = suggest_tags(store, "enemy", "wolf", fake_ask)
        self.assertIsInstance(result["suggestions"], list)
        self.assertEqual(store.load("wolf")["facets"]["tags"], before)

        # The bulk form the tuning bullet points at: one change to
        # everything a find matches (the data layer's `set_many`,
        # the MCP `set_many` tool over it).
        out_many = set_many(store, type_id="enemy", path="lore.description",
                            value="It hunts by moonlight.")
        self.assertIsNone(out_many["refused"])
        self.assertEqual({r["id"] for r in out_many["applied"]}, {"wolf", "bear", "dire-wolf"})

        # The tuning bullet's last step: export regenerates the files.
        # (§3.7: data.json holds facets, links and pair records; the
        # tuned hp rides the record itself, read back above.)
        code, out = data("export")
        self.assertEqual(code, 0, out)
        exported = Path(self.root) / "depthdriver" / "export" / "data.json"
        self.assertTrue(exported.is_file())
        subjects = {s["id"]: s for s in json.loads(exported.read_text(encoding="utf-8"))["subjects"]}
        standing = [link for link in subjects["wolf"]["links"] if "about" not in link]
        self.assertEqual(standing, [{"rel": "drops", "id": "wolf-pelt", "chance": 0.25}])

    def test_the_section_carries_no_dead_examples(self):
        text = (REPO / "design" / "game-data.md").read_text(encoding="utf-8")
        section = text.split("## 3.5 ", 1)[1].split("## 3.6 ", 1)[0]
        self.assertNotIn("--chance", section)
        self.assertNotIn("enemy/wolf stats.hp", section)
        self.assertNotIn("not designed yet", section)
        self.assertIn("sections.stats.hp 40", section)
        self.assertIn("--prop chance=0.25", section)
        self.assertIn("set_many", section)


if __name__ == "__main__":
    unittest.main()
