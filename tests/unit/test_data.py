import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from depthdriver.cli.main import main
from depthdriver.config.load import load_game
from depthdriver.core.store import Layout, Store
from depthdriver.data import add_link, find, get, graph, load_relations, set_field, set_many, tag_pool, upload_lore
from depthdriver.studio.server import make_api
from tests.helpers import cleanup, fresh_game
from tests.walk import Walk


def run(*argv):
    out = io.StringIO()
    with redirect_stdout(out):
        code = main(list(argv))
    return code, out.getvalue()


class DataLayer(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")
        self.store.create("slime", "Green Slime", "green-slime")
        self.store.create("coin", "Gold", "gold")

    def tearDown(self):
        cleanup(self.root)

    def test_blank_records_start_with_empty_facets(self):
        doc = self.store.load("hero")
        self.assertEqual(doc["facets"]["lore"], {})
        self.assertEqual(doc["facets"]["tags"], [])
        self.assertEqual(doc["facets"]["dialog"], {})

    def test_get_and_wrong_type(self):
        self.assertEqual(get(self.store, "hero", "hero")["name"], "Hero")
        with self.assertRaisesRegex(ValueError, "is a hero, not a slime"):
            get(self.store, "slime", "hero")
        with self.assertRaisesRegex(ValueError, "no subject"):
            get(self.store, "hero", "nobody")

    def test_set_facet_field_and_tags(self):
        doc = set_field(self.store, "hero", "hero", "lore.description", "A brave keeper.")
        self.assertEqual(doc["facets"]["lore"]["description"], "A brave keeper.")
        doc = set_field(self.store, "hero", "hero", "tags", "brave, keeper")
        self.assertEqual(doc["facets"]["tags"], ["brave", "keeper"])
        doc = set_field(self.store, "hero", "hero", "tags", ["one"])
        self.assertEqual(doc["facets"]["tags"], ["one"])

    def test_set_dialog_table(self):
        lines = [{"key": "greet", "text": "Hello.", "once": True, "when": ""}]
        doc = set_field(self.store, "hero", "hero", "dialog.lines", lines)
        self.assertEqual(doc["facets"]["dialog"]["lines"], lines)

    def test_set_many_applies_to_matches(self):
        out = set_many(self.store, path="tags", value="brave")
        self.assertEqual([r["id"] for r in out["applied"]], ["gold", "green-slime", "hero"])
        self.assertIsNone(out["refused"])
        self.assertEqual(out["skipped"], [])
        self.assertEqual(len(find(self.store, tag="brave")), 3)

    def test_set_many_stops_at_first_refusal(self):
        out = set_many(self.store, path="stats.hp", value=40)
        self.assertEqual(out["applied"], [])
        self.assertEqual(out["refused"]["id"], "gold")
        self.assertIn("has no facet", out["refused"]["reason"])
        self.assertEqual([r["id"] for r in out["skipped"]], ["green-slime", "hero"])

    def test_set_many_no_matches_is_empty(self):
        out = set_many(self.store, type_id="hero", name="nobody", path="tags", value="x")
        self.assertEqual(out, {"applied": [], "refused": None, "skipped": []})

    def test_set_refusals(self):
        with self.assertRaisesRegex(ValueError, "has no facet 'stats'"):
            set_field(self.store, "hero", "hero", "stats.hp", 40)
        with self.assertRaisesRegex(ValueError, "has no field 'hp'"):
            set_field(self.store, "hero", "hero", "lore.hp", 40)
        with self.assertRaisesRegex(ValueError, "want words"):
            set_field(self.store, "hero", "hero", "lore.description", 40)
        with self.assertRaisesRegex(ValueError, "too deep"):
            set_field(self.store, "hero", "hero", "lore.description.x", "hi")
        with self.assertRaisesRegex(ValueError, "no column 'nope'"):
            set_field(self.store, "hero", "hero", "dialog.lines", [{"key": "g", "nope": 1}])
        with self.assertRaisesRegex(ValueError, "want words, got int"):
            set_field(self.store, "hero", "hero", "dialog.lines",
                      [{"key": "g", "text": 5, "once": True, "when": ""}])
        self.assertEqual(self.store.load("hero")["facets"]["lore"], {}, "a refused set writes nothing")

    def test_find(self):
        set_field(self.store, "hero", "hero", "tags", "brave, keeper")
        set_field(self.store, "slime", "green-slime", "tags", "brave")
        self.assertEqual([r["id"] for r in find(self.store, tag="keeper")], ["hero"])
        self.assertEqual([r["id"] for r in find(self.store, tag="brave")], ["green-slime", "hero"])
        self.assertEqual([r["id"] for r in find(self.store, type_id="coin")], ["gold"])
        self.assertEqual([r["id"] for r in find(self.store, name="slime")], ["green-slime"])
        self.assertEqual(find(self.store, tag="nobody"), [])
        with self.assertRaisesRegex(ValueError, "unknown type 'boss'"):
            find(self.store, type_id="boss")

    def test_link_typed_with_props(self):
        doc = add_link(self.store, "slime", "green-slime", "drops", "coin/gold", {"chance": 0.25})
        self.assertIn({"rel": "drops", "id": "gold", "chance": 0.25}, doc["links"])
        # the other side holds no mirror copy: the inverse is computed when reading
        self.assertEqual(self.store.load("gold")["links"], [])

    def test_link_refusals(self):
        with self.assertRaisesRegex(ValueError, "does not start from coin"):
            add_link(self.store, "coin", "gold", "drops", "slime/green-slime")
        with self.assertRaisesRegex(ValueError, "does not point at hero"):
            add_link(self.store, "slime", "green-slime", "drops", "hero/hero")
        with self.assertRaisesRegex(ValueError, "has no prop 'when'"):
            add_link(self.store, "slime", "green-slime", "drops", "coin/gold", {"when": "soon"})
        with self.assertRaisesRegex(ValueError, "wants a number"):
            add_link(self.store, "slime", "green-slime", "drops", "coin/gold", {"chance": "often"})
        with self.assertRaisesRegex(ValueError, "as type/id"):
            add_link(self.store, "slime", "green-slime", "drops", "gold")
        with self.assertRaisesRegex(ValueError, "no subject"):
            add_link(self.store, "slime", "green-slime", "drops", "coin/silver")
        self.assertEqual(self.store.load("green-slime")["links"], [], "a refused link writes nothing")

    def test_link_twice_is_a_noop(self):
        add_link(self.store, "slime", "green-slime", "drops", "coin/gold", {"chance": 0.25})
        doc = add_link(self.store, "slime", "green-slime", "drops", "coin/gold", {"chance": 0.25})
        self.assertEqual(len([l for l in doc["links"] if l["rel"] == "drops"]), 1)
        with self.assertRaisesRegex(ValueError, "already links"):
            add_link(self.store, "slime", "green-slime", "drops", "coin/gold", {"chance": 0.5})

    def test_link_max(self):
        path = Path(self.root) / "depthdriver" / "relations.yaml"
        path.write_text(path.read_text().replace("inverse: carried_by}",
                                                 "inverse: carried_by, max: 1}"))
        game = load_game(self.root)
        store = Store(game, Layout.real(game))
        add_link(store, "hero", "hero", "carries", "coin/gold")
        store.create("coin", "Silver", "silver")
        with self.assertRaisesRegex(ValueError, "already has 1 carries"):
            add_link(store, "hero", "hero", "carries", "coin/silver")

    def test_untyped_link_without_relations_file(self):
        (Path(self.root) / "depthdriver" / "relations.yaml").unlink()
        game = load_game(self.root)
        store = Store(game, Layout.real(game))
        doc = add_link(store, "hero", "hero", "anything", "coin/gold", {"note": "hi"})
        self.assertIn({"rel": "anything", "id": "gold", "note": "hi"}, doc["links"])

    def test_graph_reads_the_inverse(self):
        add_link(self.store, "slime", "green-slime", "drops", "coin/gold", {"chance": 0.25})
        add_link(self.store, "hero", "hero", "carries", "coin/gold")
        out = graph(self.store, "coin", "gold")
        self.assertEqual(out["subject"]["id"], "gold")
        self.assertEqual([(n["rel"], n["id"], n["direction"]) for n in out["neighbours"]],
                         [("carried_by", "hero", "in"), ("dropped_by", "green-slime", "in")])
        self.assertEqual(out["neighbours"][1]["props"], {"chance": 0.25})
        mine = graph(self.store, "slime", "green-slime")
        self.assertEqual([(n["rel"], n["id"], n["direction"]) for n in mine["neighbours"]],
                         [("drops", "gold", "out")])

    def test_relations_validation(self):
        path = Path(self.root) / "depthdriver" / "relations.yaml"
        path.write_text("schema: dd.relations/1\nrelations:\n- {id: drops, from: [boss], to: [coin], inverse: dropped_by}\n")
        with self.assertRaisesRegex(ValueError, "unknown type 'boss'"):
            load_relations(load_game(self.root))
        path.write_text("schema: dd.relations/1\nrelations:\n- {id: drops, from: [slime], to: [coin], inverse: dropped_by, props: {chance: weird}}\n")
        with self.assertRaisesRegex(ValueError, "not one of"):
            load_relations(load_game(self.root))

    def test_old_record_without_facets_loads(self):
        doc = self.store.load("hero")
        del doc["facets"]
        self.store.save(doc, propagate=False)
        loaded = self.store.load("hero")
        self.assertEqual(loaded["facets"]["tags"], [])

    def test_upload_lore_becomes_a_subject(self):
        text = "# The Fall\n\nAsh covered the city."
        doc = upload_lore(self.store, "fall.md", text)
        self.assertEqual((doc["type"], doc["id"], doc["name"]), ("lore", "the-fall", "The Fall"))
        self.assertEqual(doc["facets"]["lore"]["lore"], text)
        kept = self.root / "depthdriver/subjects/lore/the-fall.md"
        self.assertTrue(kept.is_file())
        self.assertEqual(kept.read_text(encoding="utf-8"), text)

    def test_upload_lore_name_from_filename(self):
        doc = upload_lore(self.store, "fall-of-ash.md", "Ash covered the city.")
        self.assertEqual((doc["id"], doc["name"]), ("fall-of-ash", "fall of ash"))

    def test_upload_lore_refusals(self):
        for filename, text, why in (("fall.txt", "x", "upload a markdown file"),
                                    ("fall.md", "   ", "the file is empty"),
                                    ("a/b.md", "x", "not a path")):
            with self.assertRaisesRegex(ValueError, why):
                upload_lore(self.store, filename, text)

    def test_tag_pool_own_and_linked(self):
        set_field(self.store, "hero", "hero", "tags", ["brave", "keeper"])
        lore = upload_lore(self.store, "fall.md", "# The Fall\n\nAsh.")
        set_field(self.store, "lore", lore["id"], "tags", ["ash", "brave"])
        add_link(self.store, "lore", lore["id"], "describes", "hero/hero")
        pool = tag_pool(self.store, "hero", "hero")
        self.assertEqual([t["tag"] for t in pool["tags"]], ["brave", "keeper", "ash"])
        self.assertEqual((pool["tags"][2]["from"], pool["tags"][2]["name"]),
                         ("lore/the-fall", "The Fall"))


class DataCli(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        game = load_game(self.root)
        store = Store(game, Layout.real(game))
        store.create("hero", "Hero", "hero")
        store.create("slime", "Green Slime", "green-slime")
        store.create("coin", "Gold", "gold")

    def tearDown(self):
        cleanup(self.root)

    def test_get_find_set_link_graph(self):
        code, out = run("data", "set", "--game", str(self.root), "hero/hero", "lore.description", "A brave keeper.")
        self.assertEqual(code, 0, out)
        code, out = run("data", "get", "--game", str(self.root), "hero/hero")
        self.assertEqual(code, 0, out)
        self.assertIn("A brave keeper.", out)
        code, out = run("data", "set", "--game", str(self.root), "hero/hero", "tags", "brave")
        self.assertEqual(code, 0, out)
        code, out = run("data", "find", "--game", str(self.root), "--tag", "brave")
        self.assertIn("hero/hero: Hero", out)
        code, out = run("data", "link", "--game", str(self.root), "slime/green-slime", "drops", "coin/gold", "--prop", "chance=0.25")
        self.assertEqual(code, 0, out)
        code, out = run("data", "graph", "--game", str(self.root), "coin/gold")
        self.assertIn("dropped_by <- slime/green-slime", out)
        code, out = run("data", "get", "--game", str(self.root), "hero/hero", "--json")
        self.assertEqual(json.loads(out)["facets"]["lore"]["description"], "A brave keeper.")

    def test_cli_refusals_are_plain_words(self):
        code, out = run("data", "set", "--game", str(self.root), "hero/hero", "lore.hp", "5")
        self.assertEqual(code, 1)
        self.assertIn("has no field 'hp'", out)
        code, out = run("data", "get", "--game", str(self.root), "hero/nobody")
        self.assertEqual(code, 1)
        self.assertIn("no subject nobody", out)
        code, out = run("data", "get", "--game", str(self.root), "hero")
        self.assertEqual(code, 1)
        self.assertIn("as type/id", out)

    def test_upload_lore_and_tags(self):
        md = self.root / "fall.md"
        md.write_text("# The Fall\n\nAsh covered the city.", encoding="utf-8")
        code, out = run("data", "upload-lore", "--game", str(self.root), str(md))
        self.assertEqual(code, 0, out)
        self.assertIn("uploaded lore/the-fall: The Fall", out)
        code, out = run("data", "tags", "--game", str(self.root), "lore/the-fall")
        self.assertEqual(code, 0, out)
        self.assertIn("(no tags)", out)
        code, out = run("data", "set", "--game", str(self.root), "lore/the-fall", "tags", "ash, grey city")
        self.assertEqual(code, 0, out)
        code, out = run("data", "tags", "--game", str(self.root), "lore/the-fall")
        self.assertIn("ash (from The Fall)", out)
        self.assertIn("grey city (from The Fall)", out)
        code, out = run("data", "upload-lore", "--game", str(self.root), str(self.root / "depthdriver.toml"))
        self.assertEqual(code, 1)
        self.assertIn("upload a markdown file", out)


class DataApi(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()

    def tearDown(self):
        cleanup(self.root)

    def test_routes_use_the_same_shapes(self):
        w = Walk(make_api(load_game(self.root), True), "data")
        code, found = w.call("GET", "/data")
        self.assertEqual(code, 200, found)
        self.assertEqual([r["id"] for r in found["subjects"]], ["sim-coin", "sim-hero", "sim-slime"])
        code, got = w.call("GET", "/data/hero/sim-hero")
        self.assertEqual(code, 200, got)
        self.assertEqual(got["subject"]["facets"]["tags"], [])
        code, saved = w.call("POST", "/data/hero/sim-hero", {"path": "lore.description", "value": "A brave keeper."})
        self.assertEqual(code, 200, saved)
        self.assertEqual(saved["subject"]["facets"]["lore"]["description"], "A brave keeper.")
        code, saved = w.call("POST", "/data/hero/sim-hero", {"path": "tags", "value": ["brave"]})
        self.assertEqual(code, 200, saved)
        code, found = w.call("GET", "/data?tag=brave")
        self.assertEqual([r["id"] for r in found["subjects"]], ["sim-hero"])
        code, saved = w.call("POST", "/data/slime/sim-slime/links",
                             {"rel": "drops", "target": "coin/sim-coin", "props": {"chance": 0.25}})
        self.assertEqual(code, 200, saved)
        code, g = w.call("GET", "/data/coin/sim-coin/graph")
        self.assertEqual(code, 200, g)
        self.assertIn(("dropped_by", "sim-slime", "in"),
                      [(n["rel"], n["id"], n["direction"]) for n in g["neighbours"]])

    def test_api_refusals_are_400s(self):
        w = Walk(make_api(load_game(self.root), True), "data")
        code, body = w.call("POST", "/data/hero/sim-hero", {"path": "lore.hp", "value": 5})
        self.assertEqual(code, 400)
        self.assertIn("has no field 'hp'", body["error"])
        code, body = w.call("GET", "/data/hero/nobody")
        self.assertEqual(code, 400)
        self.assertIn("no subject nobody", body["error"])
        code, body = w.call("POST", "/data/coin/sim-coin/links",
                            {"rel": "drops", "target": "slime/sim-slime"})
        self.assertEqual(code, 400)
        self.assertIn("does not start from coin", body["error"])

    def test_lore_upload_and_tags_routes(self):
        import base64
        w = Walk(make_api(load_game(self.root), True), "data")
        text = "# The Fall\n\nAsh covered the city."
        b64 = base64.b64encode(text.encode()).decode()
        code, out = w.call("POST", "/data/lore/upload", {"filename": "fall.md", "data": b64})
        self.assertEqual(code, 200, out)
        self.assertEqual(out["subject"]["id"], "the-fall")
        self.assertEqual(out["subject"]["facets"]["lore"]["lore"], text)
        code, pool = w.call("GET", "/data/lore/the-fall/tags")
        self.assertEqual(code, 200, pool)
        self.assertEqual(pool["tags"], [])
        code, saved = w.call("POST", "/data/lore/the-fall", {"path": "tags", "value": ["ash"]})
        self.assertEqual(code, 200, saved)
        code, pool = w.call("GET", "/data/lore/the-fall/tags")
        self.assertEqual([t["tag"] for t in pool["tags"]], ["ash"])
        code, body = w.call("POST", "/data/lore/upload", {"filename": "fall.txt", "data": b64})
        self.assertEqual(code, 400)
        self.assertIn("upload a markdown file", body["error"])
        code, body = w.call("POST", "/data/lore/upload", {"filename": "fall.md", "data": "not-base64!!"})
        self.assertEqual(code, 400)
        self.assertIn("not base64", body["error"])


if __name__ == "__main__":
    unittest.main()
