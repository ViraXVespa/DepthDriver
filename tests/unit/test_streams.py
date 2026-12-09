"""Streams (`dd.streams/1`): the declaration loader, the read-time projection
on the shared data read, the save hazard, and the MCP `exclude` argument.

The map below is shaped like the Stankyverse one the design was drawn from:
a stream with two homes on one type (hero `words`: the dialog facet and the
animation section), a single-field home on one type against a whole-facet
home on another (hero `identity` is `facets.lore.description` only, coin's is
the whole lore facet), an `all` home (relations is the links everywhere),
a type list replacing `all` (hero `kit` is its body section, not the
prompts), and a stream one type does not have at all (`voice` on slime).
"""
import io
import json
import unittest

from depthdriver.config.load import load_game
from depthdriver.core.check import run_check
from depthdriver.core.store import Layout, ProjectedRecord, Store
from depthdriver.data import add_link, get, load_streams, project_record, set_field
from depthdriver.mcp.server import serve
from depthdriver.studio.backend import Backend
from tests.helpers import REPO, cleanup, fresh_game

STREAMS = """schema: dd.streams/1
streams:
  - id: words
    homes:
      hero: [facets.dialog, sections.animation]
      slime: [facets.lore]
  - id: identity
    homes:
      hero: [facets.lore.description]
      coin: [facets.lore]
  - id: relations
    homes:
      all: [links]
  - id: kit
    homes:
      all: [prompts]
      hero: [sections.body]
  - id: voice
    homes:
      hero: [facets.dialog]
"""


def write_streams(root, text):
    (root / "depthdriver" / "streams.yaml").write_text(text, encoding="utf-8")


class StreamsCase(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        write_streams(self.root, STREAMS)
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")
        self.store.create("slime", "Green Slime", "green-slime")
        self.store.create("coin", "Gold", "gold")
        set_field(self.store, "hero", "hero", "lore.description", "A brave keeper.")
        set_field(self.store, "hero", "hero", "lore.lore", "Born under a red moon.")
        set_field(self.store, "hero", "hero", "dialog.lines",
                  [{"key": "greet", "text": "Hello.", "once": True, "when": ""}])
        set_field(self.store, "slime", "green-slime", "lore.description", "It oozes.")
        set_field(self.store, "coin", "gold", "lore.description", "It glitters.")
        add_link(self.store, "slime", "green-slime", "drops", "coin/gold", {"chance": 0.25})
        doc = self.store.load("hero")
        doc["sections"]["animation"]["data"] = {"clips": ["idle", "walk"]}
        doc["sections"]["body"]["data"] = {"shape": "tall"}
        doc["prompts"]["detail"] = "a tall keeper"
        self.store.save(doc, propagate=False)
        doc = self.store.load("green-slime")
        doc["prompts"]["detail"] = "a green blob"
        self.store.save(doc, propagate=False)

    def tearDown(self):
        cleanup(self.root)


class Loader(StreamsCase):
    def test_loads_the_declared_map(self):
        doc = load_streams(self.game)
        self.assertEqual([s["id"] for s in doc["streams"]],
                         ["words", "identity", "relations", "kit", "voice"])
        self.assertEqual(doc["streams"][0]["homes"]["hero"],
                         ["facets.dialog", "sections.animation"])

    def test_no_file_declares_no_streams(self):
        root = fresh_game()
        try:
            game = load_game(root)
            self.assertEqual(load_streams(game), {"schema": "dd.streams/1", "streams": []})
        finally:
            cleanup(root)


class LoaderRefusals(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        self.game = load_game(self.root)

    def tearDown(self):
        cleanup(self.root)

    def refuse(self, text, pattern):
        write_streams(self.root, text)
        with self.assertRaisesRegex(ValueError, pattern):
            load_streams(self.game)

    def test_stream_listed_twice(self):
        self.refuse("schema: dd.streams/1\nstreams:\n"
                    "  - {id: words, homes: {hero: [links]}}\n"
                    "  - {id: words, homes: {hero: [prompts]}}\n",
                    "stream 'words' is listed twice")

    def test_home_listed_twice(self):
        self.refuse("schema: dd.streams/1\nstreams:\n"
                    "  - {id: words, homes: {hero: [links, links]}}\n",
                    "lists a home twice")

    def test_unknown_type(self):
        self.refuse("schema: dd.streams/1\nstreams:\n"
                    "  - {id: words, homes: {boss: [links]}}\n",
                    "names unknown type 'boss'")

    def test_home_names_a_step_the_type_does_not_have(self):
        self.refuse("schema: dd.streams/1\nstreams:\n"
                    "  - {id: words, homes: {hero: [sections.nope]}}\n",
                    "hero has no step 'nope'")

    def test_home_names_a_facet_the_type_does_not_have(self):
        self.refuse("schema: dd.streams/1\nstreams:\n"
                    "  - {id: words, homes: {hero: [facets.nope]}}\n",
                    "hero has no facet 'nope'")

    def test_home_names_a_field_the_facet_does_not_have(self):
        self.refuse("schema: dd.streams/1\nstreams:\n"
                    "  - {id: words, homes: {hero: [facets.lore.nope]}}\n",
                    "facet 'lore' has no field 'nope'")

    def test_home_names_a_field_of_a_list_facet(self):
        self.refuse("schema: dd.streams/1\nstreams:\n"
                    "  - {id: words, homes: {hero: [facets.tags.size]}}\n",
                    "facet 'tags' has no field 'size'")

    def test_all_home_must_fit_every_type(self):
        # facets.dialog under `all` promises the facet on every type;
        # slime and coin have none, so the file refuses and names a type.
        self.refuse("schema: dd.streams/1\nstreams:\n"
                    "  - {id: words, homes: {all: [facets.dialog]}}\n",
                    "has no facet 'dialog'")

    def test_home_outside_the_grammar(self):
        write_streams(self.root, "schema: dd.streams/1\nstreams:\n"
                                 "  - {id: words, homes: {hero: [sections.body.data]}}\n")
        with self.assertRaises(ValueError):
            load_streams(self.game)

    def test_check_reports_a_bad_streams_file(self):
        write_streams(self.root, "schema: dd.streams/1\nstreams:\n"
                                 "  - {id: words, homes: {boss: [links]}}\n")
        result = run_check(self.game)
        self.assertTrue(any("streams.yaml" in p for p in result["problems"]),
                        result["problems"])


class Projection(StreamsCase):
    def test_two_homes_on_one_type(self):
        doc = get(self.store, "hero", "hero", exclude=["words"])
        self.assertNotIn("dialog", doc["facets"])
        self.assertNotIn("animation", doc["sections"])
        self.assertEqual(doc["facets"]["lore"]["description"], "A brave keeper.")
        self.assertEqual(doc.excluded, ["words"])
        self.assertEqual(doc.absent, [])

    def test_single_field_home(self):
        doc = get(self.store, "hero", "hero", exclude=["identity"])
        self.assertEqual(doc["facets"]["lore"], {"lore": "Born under a red moon."})
        self.assertIn("dialog", doc["facets"])
        self.assertEqual(doc.excluded, ["identity"])

    def test_whole_facet_home_on_another_type(self):
        doc = get(self.store, "coin", "gold", exclude=["identity"])
        self.assertNotIn("lore", doc["facets"])
        self.assertEqual(doc.excluded, ["identity"])

    def test_all_home_removes_the_links(self):
        doc = get(self.store, "slime", "green-slime", exclude=["relations"])
        self.assertNotIn("links", doc)
        self.assertEqual(doc.excluded, ["relations"])

    def test_a_types_own_list_replaces_all(self):
        doc = get(self.store, "hero", "hero", exclude=["kit"])
        self.assertNotIn("body", doc["sections"])
        self.assertEqual(doc["prompts"]["detail"], "a tall keeper")
        self.assertEqual(doc.excluded, ["kit"])
        doc = get(self.store, "slime", "green-slime", exclude=["kit"])
        self.assertNotIn("prompts", doc)
        self.assertEqual(doc.excluded, ["kit"])

    def test_stream_the_type_does_not_have_is_absent(self):
        doc = get(self.store, "slime", "green-slime", exclude=["voice"])
        self.assertEqual(doc.absent, ["voice"])
        self.assertEqual(doc.excluded, [])
        self.assertEqual(doc, get(self.store, "slime", "green-slime"))

    def test_stream_whose_homes_hold_nothing_is_absent(self):
        self.store.create("hero", "Squire", "squire")
        doc = get(self.store, "hero", "squire", exclude=["voice"])
        self.assertNotIn("dialog", doc["facets"])
        self.assertEqual(doc.absent, ["voice"])
        self.assertEqual(doc.excluded, [])

    def test_unknown_stream_refuses_and_names_the_declared_ones(self):
        with self.assertRaisesRegex(
                ValueError, "unknown stream 'dialouge' — this game declares: "
                            "words, identity, relations, kit, voice"):
            get(self.store, "hero", "hero", exclude=["dialouge"])

    def test_exclude_nothing_projects_a_whole_copy(self):
        doc = get(self.store, "hero", "hero", exclude=[])
        self.assertEqual(doc, get(self.store, "hero", "hero"))
        self.assertEqual(doc.excluded, [])
        self.assertEqual(doc.absent, [])

    def test_get_without_exclude_is_the_plain_record(self):
        doc = get(self.store, "hero", "hero")
        self.assertNotIsInstance(doc, ProjectedRecord)
        self.store.save(doc)  # a plain read stays saveable, as before

    def test_projection_never_touches_the_store(self):
        before = json.loads(json.dumps(self.store.load("hero")))
        doc = get(self.store, "hero", "hero",
                  exclude=["words", "identity", "relations", "kit"])
        doc["name"] = "Changed"
        doc["facets"]["lore"]["lore"] = "rewritten"
        self.assertEqual(self.store.load("hero"), before)


class NoStreamsGame(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")

    def tearDown(self):
        cleanup(self.root)

    def test_any_exclusion_refuses_in_plain_words(self):
        with self.assertRaisesRegex(ValueError, "declares no streams"):
            get(self.store, "hero", "hero", exclude=["words"])

    def test_plain_get_is_unaffected(self):
        self.assertEqual(get(self.store, "hero", "hero")["name"], "Hero")


class Hazard(StreamsCase):
    def test_a_projected_record_cannot_be_saved(self):
        doc = get(self.store, "hero", "hero", exclude=["words"])
        self.assertIsInstance(doc, ProjectedRecord)
        with self.assertRaisesRegex(ValueError, "projection"):
            self.store.save(doc)
        # and nothing was written: the stored record still holds its dialog
        kept = self.store.load("hero")
        self.assertEqual(kept["facets"]["dialog"]["lines"][0]["text"], "Hello.")
        self.assertIn("animation", kept["sections"])

    def test_project_record_directly(self):
        doc = project_record(self.game, self.store.load("hero"), ["words"])
        self.assertIsInstance(doc, ProjectedRecord)
        with self.assertRaisesRegex(ValueError, "projection"):
            self.store.save(doc)


class McpExclude(StreamsCase):
    def setUp(self):
        super().setUp()
        self.backend = Backend(self.game)

    def call(self, name, args=None):
        req = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
               "params": {"name": name, "arguments": args or {}}}
        out = io.StringIO()
        serve(self.backend, inp=io.StringIO(json.dumps(req) + "\n"), out=out)
        row = json.loads(out.getvalue().splitlines()[0])
        if "error" in row:
            return {"error": row["error"]}
        content = row["result"]["content"]
        if row["result"].get("isError"):
            return {"isError": True, "text": content[0]["text"]}
        return json.loads(content[0]["text"])

    def test_get_with_exclude_answers_subject_and_notes(self):
        out = self.call("get", {"type": "hero", "id": "hero", "exclude": ["words"]})
        self.assertNotIn("dialog", out["subject"]["facets"])
        self.assertNotIn("animation", out["subject"]["sections"])
        self.assertEqual(out["excluded"], ["words"])
        self.assertEqual(out["absent"], [])

    def test_get_without_exclude_is_the_bare_record(self):
        out = self.call("get", {"type": "hero", "id": "hero"})
        self.assertEqual(out["name"], "Hero")
        self.assertNotIn("subject", out)

    def test_get_with_an_unknown_stream_is_an_error(self):
        out = self.call("get", {"type": "hero", "id": "hero", "exclude": ["nope"]})
        self.assertTrue(out.get("isError"))
        self.assertIn("unknown stream 'nope'", out["text"])

    def test_get_many_applies_one_exclude_list_to_every_record(self):
        out = self.call("get_many", {"subjects": [{"type": "hero", "id": "hero"},
                                                  {"type": "slime", "id": "green-slime"}],
                                     "exclude": ["relations"]})
        hero, slime = out["subjects"]
        self.assertNotIn("links", slime["subject"])
        self.assertEqual(slime["excluded"], ["relations"])
        # the hero holds no links, so the same stream removed nothing there
        self.assertEqual(hero["absent"], ["relations"])
        self.assertEqual(hero["excluded"], [])


class StarterStreams(unittest.TestCase):
    """The starter ships an example streams.yaml (#745, ruled on #738):
    three streams declared against the starter types as they ship, so the
    mechanism is in front of a new game from its first `dd check`. The
    example's teaching cases are the starter's own: an NPC's dialogue has
    two homes (the dialog facet and the dialog step), a lore subject's
    lore lives in its text step beside its facet, and relations is the
    links under `all`."""

    TEMPLATE = REPO / "depthdriver" / "templates" / "game"

    def template_game(self):
        root = fresh_game(self.TEMPLATE)
        cfg = root / "depthdriver.toml"
        cfg.write_text(cfg.read_text(encoding="utf-8").replace("{name}", "T"),
                       encoding="utf-8")
        return root

    def test_the_starter_declares_the_example_streams(self):
        root = self.template_game()
        try:
            doc = load_streams(load_game(root))
            self.assertEqual([s["id"] for s in doc["streams"]],
                             ["lore", "dialogue", "relations"])
            by_id = {s["id"]: s["homes"] for s in doc["streams"]}
            cast = ["character", "npc", "boss", "enemy", "sub-boss"]
            for t in cast:
                self.assertEqual(by_id["lore"][t], ["facets.lore"], t)
                self.assertEqual(by_id["dialogue"][t][0], "facets.dialog", t)
            self.assertEqual(by_id["dialogue"]["npc"],
                             ["facets.dialog", "sections.dialog"])
            self.assertEqual(by_id["lore"]["lore"],
                             ["facets.lore", "sections.text"])
            self.assertEqual(by_id["relations"], {"all": ["links"]})
        finally:
            cleanup(root)

    def test_a_fresh_starter_checks_clean_with_the_example(self):
        root = self.template_game()
        try:
            result = run_check(load_game(root))
            self.assertTrue(result["ok"], result["problems"])
        finally:
            cleanup(root)

    def test_the_example_projects_on_the_shipped_types(self):
        root = self.template_game()
        try:
            game = load_game(root)
            store = Store(game, Layout.real(game))
            store.create("npc", "Mayor", "mayor")
            set_field(store, "npc", "mayor", "lore.description", "Runs the town.")
            set_field(store, "npc", "mayor", "dialog.lines",
                      [{"key": "greet", "text": "Welcome.", "once": True, "when": ""}])
            doc = store.load("mayor")
            doc["sections"]["dialog"]["data"] = {"lines": [{"key": "greet"}]}
            store.save(doc, propagate=False)
            out = get(store, "npc", "mayor", exclude=["dialogue"])
            self.assertNotIn("dialog", out["facets"])
            self.assertNotIn("dialog", out["sections"])
            self.assertEqual(out["facets"]["lore"]["description"], "Runs the town.")
            self.assertEqual(out.excluded, ["dialogue"])

            store.create("lore", "Old War", "old-war")
            set_field(store, "lore", "old-war", "lore.lore", "It began at dawn.")
            out = get(store, "lore", "old-war", exclude=["lore"])
            self.assertNotIn("lore", out["facets"])
            self.assertNotIn("text", out["sections"])
            self.assertEqual(out.excluded, ["lore"])
        finally:
            cleanup(root)


if __name__ == "__main__":
    unittest.main()
