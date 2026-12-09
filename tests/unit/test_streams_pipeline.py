"""Stream exclusion in generation (issue #744, the #738 design's pipeline
slice): the tag pool plan() pulls honours the exclusion in force, plan()
records `streams_excluded` beside the prompt and says so in plain words,
the studio's run loads project the record before fields are picked, and
the run records — the studio's used entries, `dd run`'s dry-run print,
the smoke ledger's request — carry the names.

The streams map is the one from test_streams (the Stankyverse shape):
`relations` is the links on every type, `words` lives in different homes
per type, `voice` is a stream coin does not have.
"""
import io
import json
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace

from depthdriver.cli.main import main
from depthdriver.config.load import load_game
from depthdriver.core.store import Layout, Store
from depthdriver.data import add_link, set_field, tag_pool
from depthdriver.drivers import run as R
from depthdriver.smoke.runner import _request_from_plan, _request_from_result
from depthdriver.studio.backend import ApiError, Backend
from tests.helpers import cleanup, fresh_game
from tests.unit.test_streams import STREAMS, write_streams

RECIPE = ("schema: dd.recipe/1\nrole: isolated\n"
          "prompt: \"One coin, centered. {tags} Worn by: {tags: carried_by}\"\n"
          "negative: extra coins\nmodel: null\n")


class PipelineCase(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        write_streams(self.root, STREAMS)
        (self.root / "depthdriver/recipes/coin/art.yaml").write_text(RECIPE, encoding="utf-8")
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")
        self.store.create("coin", "Gold", "gold")
        set_field(self.store, "coin", "gold", "tags", ["shiny"])
        set_field(self.store, "hero", "hero", "tags", ["brave"])
        add_link(self.store, "hero", "hero", "carries", "coin/gold")

    def tearDown(self):
        cleanup(self.root)

    def plan(self, **kw):
        return R.plan(self.game, "still", type_id="coin", step="art",
                      subject="gold", seed=7, store=self.store, **kw)


class TagPool(PipelineCase):
    def test_whole_pool_carries_neighbour_tags_through_links(self):
        pool = tag_pool(self.store, "coin", "gold")
        self.assertEqual([(t["tag"], t["rel"]) for t in pool["tags"]],
                         [("shiny", None), ("brave", "carried_by")])

    def test_relations_excluded_takes_the_neighbour_tags_with_it(self):
        pool = tag_pool(self.store, "coin", "gold", exclude=["relations"])
        self.assertEqual([(t["tag"], t["rel"]) for t in pool["tags"]],
                         [("shiny", None)])

    def test_a_stream_with_no_homes_on_the_type_leaves_the_pool_whole(self):
        # `words` has no coin homes in the map: absent, not an error,
        # and the pool is the whole one.
        pool = tag_pool(self.store, "coin", "gold", exclude=["words"])
        self.assertEqual([t["tag"] for t in pool["tags"]], ["shiny", "brave"])


class Plan(PipelineCase):
    def test_whole_run_reads_the_whole_pool_and_records_no_exclusion(self):
        p = self.plan()
        self.assertIn("shiny, brave", p.composed["prompt"])
        self.assertIn("Worn by: brave", p.composed["prompt"])
        self.assertEqual(p.streams_excluded, [])
        self.assertFalse(any("leaves out" in w for w in p.warnings))

    def test_excluded_run_drops_the_pool_and_records_the_exclusion(self):
        p = self.plan(exclude_streams=["relations"])
        self.assertNotIn("brave", p.composed["prompt"])
        self.assertIn("shiny", p.composed["prompt"])
        self.assertEqual(p.streams_excluded, ["relations"])
        self.assertTrue(any("leaves out the relations stream" in w for w in p.warnings),
                        p.warnings)

    def test_unknown_stream_refuses_the_run_in_plain_words(self):
        with self.assertRaisesRegex(R.RunError, "unknown stream 'dialouge'"):
            self.plan(exclude_streams=["dialouge"])

    def test_exclusion_without_a_subject_record_refuses(self):
        with self.assertRaisesRegex(R.RunError, "no subject record"):
            R.plan(self.game, "still", type_id="coin", step="art",
                   subject="gold", seed=7, exclude_streams=["relations"])

    def test_exclusion_in_a_game_with_no_streams_refuses(self):
        root = fresh_game()
        try:
            (root / "depthdriver/recipes/coin/art.yaml").write_text(RECIPE, encoding="utf-8")
            game = load_game(root)
            store = Store(game, Layout.real(game))
            store.create("coin", "Gold", "gold")
            with self.assertRaisesRegex(R.RunError, "declares no streams"):
                R.plan(game, "still", type_id="coin", step="art", subject="gold",
                       seed=7, store=store, exclude_streams=["relations"])
        finally:
            cleanup(root)


class StudioLoad(PipelineCase):
    def setUp(self):
        super().setUp()
        self.backend = Backend(self.game)
        set_field(self.store, "hero", "hero", "dialog.lines",
                  [{"key": "greet", "text": "Hello.", "once": True, "when": ""}])

    def test_args_parse_as_a_list_or_a_comma_string(self):
        self.assertEqual(self.backend._exclude_streams({}), [])
        self.assertEqual(self.backend._exclude_streams({"exclude_streams": ["words"]}), ["words"])
        self.assertEqual(self.backend._exclude_streams({"exclude_streams": "words, relations"}),
                         ["words", "relations"])

    def test_malformed_args_refuse_in_plain_words(self):
        with self.assertRaisesRegex(ApiError, "must be a list of stream names"):
            self.backend._exclude_streams({"exclude_streams": 42})
        with self.assertRaisesRegex(ApiError, "names no streams"):
            self.backend._exclude_streams({"exclude_streams": ["", " "]})

    def test_the_run_loads_the_projection_and_the_store_stays_whole(self):
        doc = self.backend._load_for_run("hero", ["words"])
        self.assertNotIn("dialog", doc["facets"])
        self.assertNotIn("animation", doc["sections"])
        whole = self.store.load("hero")
        self.assertEqual(whole["facets"]["dialog"]["lines"][0]["text"], "Hello.")
        self.assertIn("animation", whole["sections"])

    def test_no_exclusion_loads_the_whole_record(self):
        doc = self.backend._load_for_run("hero", [])
        self.assertIn("dialog", doc["facets"])

    def test_an_unknown_stream_refuses_as_a_bad_request(self):
        with self.assertRaisesRegex(ApiError, "unknown stream 'dialouge'"):
            self.backend._load_for_run("hero", ["dialouge"])

    def test_used_entry_carries_the_exclusion_beside_the_prompt(self):
        plan = SimpleNamespace(
            used={"seed": 3, "steps": 20},
            sent={"prompt": "the sent words", "negative": "the sent avoid-list"},
            composed={"prompt": "the sent words", "negative": "the sent avoid-list"},
            workflow={"id": "klein-base-4b"}, streams_excluded=["relations"])
        entry = self.backend._used_entry(plan, self.root / "made.png")
        self.assertEqual(entry["streams_excluded"], ["relations"])
        self.assertEqual(entry["prompt"], "the sent words")
        plan.streams_excluded = []
        entry = self.backend._used_entry(plan, self.root / "made.png")
        self.assertNotIn("streams_excluded", entry)


class CliRun(PipelineCase):
    def dry_run(self, *extra):
        out = io.StringIO()
        with redirect_stdout(out):
            main(["run", "still", "--game", str(self.root), "--type", "coin",
                  "--step", "art", "--subject", "gold", "--dry-run", *extra])
        return json.loads(out.getvalue())

    def test_dry_run_names_the_exclusion_and_drops_the_pool(self):
        out = self.dry_run("--exclude-streams", "relations")
        self.assertEqual(out["streams_excluded"], ["relations"])
        self.assertNotIn("brave", out["prompt"])
        self.assertIn("shiny", out["prompt"])

    def test_dry_run_whole_names_no_exclusion(self):
        out = self.dry_run()
        self.assertNotIn("streams_excluded", out)
        self.assertIn("brave", out["prompt"])

    def test_an_unknown_stream_fails_the_command_in_plain_words(self):
        with self.assertRaisesRegex(SystemExit, "unknown stream 'dialouge'"):
            self.dry_run("--exclude-streams", "dialouge")


class SmokeRecord(unittest.TestCase):
    def test_action_request_carries_the_used_entrys_exclusion(self):
        result = {"used": [{"prompt": "P", "negative": "N", "seed": 1, "settings": {},
                            "workflow": "klein-base-4b", "streams_excluded": ["words"]}]}
        req = _request_from_result({"action": "generate", "args": {}}, result)
        self.assertEqual(req["streams_excluded"], ["words"])

    def test_action_request_without_an_exclusion_stays_as_before(self):
        result = {"used": [{"prompt": "P", "negative": "N", "seed": 1, "settings": {},
                            "workflow": "klein-base-4b"}]}
        req = _request_from_result({"action": "generate", "args": {}}, result)
        self.assertNotIn("streams_excluded", req)

    def test_workflow_request_carries_the_plans_exclusion(self):
        plan = SimpleNamespace(used={"seed": 1}, sent={"prompt": "P", "negative": "N"},
                               workflow={"id": "klein-base-4b", "models": {"files": []}},
                               streams_excluded=["kit"])
        req = _request_from_plan(None, plan)
        self.assertEqual(req["streams_excluded"], ["kit"])


if __name__ == "__main__":
    unittest.main()
