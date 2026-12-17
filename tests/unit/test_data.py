import io
import json
import os
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from depthdriver.cli.main import main
from depthdriver.config.load import load_game
from depthdriver.core.backends import FilesBackend, SqliteBackend, db_path_for
from depthdriver.core.store import Layout, Store
from depthdriver.data import (add_link, add_pair_record, create_subject, data_export_path,
                              export_data, export_problems, find, find_links, find_mirrored_links,
                              find_pair_records, get, graph, linked_flags, load_relations,
                              migrate_mirrored_links,
                              remove_link, remove_pair_record, resolve_subject, row, set_field,
                              set_fields, set_many,
                              set_project, set_section_field,
                              stored_link_fit, stored_pair_fit, stored_qualifier_fit, tag_pool,
                              update_link, upload_lore, write_data_export)
from depthdriver.mcp.server import serve
from depthdriver.studio.backend import Backend
from depthdriver.studio.server import make_api
from tests.helpers import GameCase, RootCase, cleanup, fresh_game
from tests.walk import Walk


def run(*argv):
    out = io.StringIO()
    with redirect_stdout(out):
        code = main(list(argv))
    return code, out.getvalue()


class DataLayer(GameCase):
    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")
        self.store.create("slime", "Green Slime", "green-slime")
        self.store.create("coin", "Gold", "gold")

    def test_blank_records_start_with_empty_facets(self):
        doc = self.store.load("hero")
        self.assertEqual(doc["facets"]["lore"], {})
        self.assertEqual(doc["facets"]["tags"], [])
        self.assertEqual(doc["facets"]["dialog"], {})

    def test_a_blank_subject_inherits_a_type_scale_exemption(self):
        # #1247: a type declaring draw_scale "exempt" passes the
        # exemption to its blank subjects as data — the exemption is
        # a property of the record, not prose beside it.
        self.game.types["hero"]["draw_scale"] = "exempt"
        doc = self.store.blank("hero", "new-hero", "New Hero")
        self.assertEqual(doc["draw_scale"], "exempt")

    def test_an_exempt_subject_exports_with_the_exemption_named(self):
        # #1247: the export document carries the record's exemption
        # verbatim, so a read of the subject's scale names it.
        doc = self.store.load("hero")
        doc["draw_scale"] = "exempt"
        self.store.save(doc, propagate=False)
        out = self.store.export("hero")
        self.assertEqual(out["draw_scale"], "exempt")

    def test_blank_records_have_no_assets_key(self):
        # The orphaned assets dict is gone from the record shape (#771):
        # blank() wrote it, nothing ever read it, the schema never had it.
        self.assertNotIn("assets", self.store.load("hero"))
        self.assertNotIn("assets", self.store.blank("hero", "new-hero", "New Hero"))

    def test_a_stored_assets_key_still_loads_and_saves(self):
        # A record written before #771 carries the key: validate() never
        # required it and does not reject unknown keys, so the record keeps
        # loading and saving unchanged — the key is unread legacy data.
        doc = self.store.load("hero")
        doc["assets"] = {"portrait": {"kind": "picture", "path": "art/hero.png"}}
        self.store.save(doc, propagate=False)
        self.assertEqual(self.store.load("hero")["assets"],
                         {"portrait": {"kind": "picture", "path": "art/hero.png"}})

    def test_get_and_wrong_type(self):
        self.assertEqual(get(self.store, "hero", "hero")["name"], "Hero")
        with self.assertRaisesRegex(ValueError, "is a hero, not a slime"):
            get(self.store, "slime", "hero")
        with self.assertRaisesRegex(ValueError, "no subject"):
            get(self.store, "hero", "nobody")

    def test_create_subject_blank_with_derived_id(self):
        doc = create_subject(self.store, "hero", "Brave Knight")
        self.assertEqual((doc["type"], doc["id"], doc["name"]), ("hero", "brave-knight", "Brave Knight"))
        self.assertEqual(doc["facets"]["lore"], {})
        self.assertEqual(doc["facets"]["tags"], [])
        self.assertEqual(get(self.store, "hero", "brave-knight")["name"], "Brave Knight")

    def test_create_subject_explicit_id_and_template(self):
        set_field(self.store, "hero", "hero", "lore.description", "A brave keeper.")
        doc = create_subject(self.store, "hero", "Second Knight", subject_id="knight-2", template="hero")
        self.assertEqual(doc["id"], "knight-2")
        self.assertEqual(doc["template_of"], "hero")
        self.assertEqual(doc["facets"]["lore"]["description"], "A brave keeper.")

    def test_create_subject_refusals_write_nothing(self):
        before = len(find(self.store))
        for kwargs, why in (
                ({"type_id": "dragon", "name": "Puff"}, "unknown type 'dragon'"),
                ({"type_id": "hero", "name": "  "}, "name is required"),
                ({"type_id": "hero", "name": "!!!"}, "must contain a letter or number"),
                ({"type_id": "hero", "name": "Hero Again", "subject_id": "hero"}, "already exists"),
                ({"type_id": "hero", "name": "The Keeper", "subject_id": "keeper"}, "is reserved in this game"),
                ({"type_id": "hero", "name": "Bad Id", "subject_id": "Bad Id!"}, "id must match"),
                ({"type_id": "hero", "name": "Copy", "template": "green-slime"}, "is a slime, not a hero"),
                ({"type_id": "hero", "name": "Copy", "template": "nobody"}, "no subject nobody")):
            with self.assertRaisesRegex(ValueError, why, msg=kwargs):
                create_subject(self.store, **kwargs)
        self.assertEqual(len(find(self.store)), before)
        for gone in ("puff", "hero-again", "the-keeper", "bad-id", "copy"):
            self.assertFalse(self.store.exists(gone), gone)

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

    def test_set_section_field_lands_and_reads_back(self):
        doc = set_field(self.store, "hero", "hero", "sections.animation.clips", ["idle", "jump"])
        self.assertEqual(doc["sections"]["animation"]["data"]["clips"], ["idle", "jump"])
        doc = set_section_field(self.store, "hero", "hero", "details", "summary", "A keeper of the gate.")
        self.assertEqual(doc["sections"]["details"]["data"]["summary"], "A keeper of the gate.")
        back = get(self.store, "hero", "hero")
        self.assertEqual(back["sections"]["animation"]["data"]["clips"], ["idle", "jump"])
        self.assertEqual(back["sections"]["details"]["data"]["summary"], "A keeper of the gate.")
        self.assertEqual(back["sections"]["body"]["data"], {}, "another step's section is untouched")
        self.assertEqual(back["facets"]["lore"], {}, "the facets are untouched")

    def test_set_section_refusals_write_nothing(self):
        set_field(self.store, "hero", "hero", "sections.details.summary", "Kept.")
        before = self.store.load("hero")["sections"]
        with self.assertRaisesRegex(ValueError, "has no step 'nope'"):
            set_field(self.store, "hero", "hero", "sections.nope.summary", "x")
        with self.assertRaisesRegex(ValueError, "step animation has no field 'nope'"):
            set_field(self.store, "hero", "hero", "sections.animation.nope", "x")
        with self.assertRaisesRegex(ValueError, "want a list of words"):
            set_field(self.store, "hero", "hero", "sections.animation.clips", "idle")
        with self.assertRaisesRegex(ValueError, "is not in idle, walk, jump"):
            set_field(self.store, "hero", "hero", "sections.animation.clips", ["idle", "fly"])
        with self.assertRaisesRegex(ValueError, "want words, got int"):
            set_field(self.store, "hero", "hero", "sections.details.summary", 40)
        with self.assertRaisesRegex(ValueError, "does not name a section field"):
            set_field(self.store, "hero", "hero", "sections.animation", ["idle"])
        with self.assertRaisesRegex(ValueError, "does not name a section field"):
            set_field(self.store, "hero", "hero", "sections.animation.clips.extra", ["idle"])
        self.assertEqual(self.store.load("hero")["sections"], before, "a refused set writes nothing")

    def test_set_pictures_registry_lands_and_reads_back(self):
        entries = [{"file": "pictures/hero-idle.png", "state": "pending",
                    "provenance": {"source": "run 12", "note": "first pose"},
                    "pose": "idle"},
                   {"file": "pictures/hero-jump.png", "state": "approved"}]
        doc = set_field(self.store, "hero", "hero", "pictures", entries)
        landed = list(doc["pictures"].values())
        self.assertEqual([e["file"] for e in landed], [e["file"] for e in entries])
        self.assertEqual([e["state"] for e in landed], ["pending", "approved"])
        self.assertEqual(landed[0]["provenance"], entries[0]["provenance"])
        self.assertTrue(all(e["id"] and e["subject"] == "hero" for e in landed))
        back = get(self.store, "hero", "hero")
        self.assertEqual(back["pictures"], doc["pictures"])
        self.assertEqual(back["sections"]["animation"]["data"], {}, "the steps' sections are untouched")
        self.assertNotIn("pictures", back["sections"])
        # The registry is no type's step: a type that declares no pictures
        # step still carries it, and setting the list replaces it whole.
        doc = set_field(self.store, "slime", "green-slime", "pictures",
                        [{"file": "pictures/slime.png", "state": "pending"}])
        self.assertEqual([(e["file"], e["state"]) for e in doc["pictures"].values()],
                         [("pictures/slime.png", "pending")])

    def test_set_pictures_refusals_write_nothing(self):
        set_field(self.store, "hero", "hero", "pictures",
                  [{"file": "pictures/kept.png", "state": "approved"}])
        before = self.store.load("hero")
        with self.assertRaisesRegex(ValueError, "the pictures are the record's own registry now"):
            set_field(self.store, "hero", "hero", "sections.pictures.pictures", [])
        with self.assertRaisesRegex(ValueError, "want a list of rows"):
            set_field(self.store, "hero", "hero", "pictures", "pictures/kept.png")
        with self.assertRaisesRegex(ValueError, "want a list of rows"):
            set_field(self.store, "hero", "hero", "pictures", ["pictures/kept.png"])
        with self.assertRaisesRegex(ValueError, "each picture needs its file"):
            set_field(self.store, "hero", "hero", "pictures", [{"state": "pending"}])
        with self.assertRaisesRegex(ValueError, "each picture needs its file"):
            set_field(self.store, "hero", "hero", "pictures", [{"file": "  "}])
        with self.assertRaisesRegex(ValueError, "standing is its state now"):
            set_field(self.store, "hero", "hero", "pictures",
                      [{"file": "pictures/kept.png", "status": "approved"}])
        with self.assertRaisesRegex(ValueError, "state is pending, approved"):
            set_field(self.store, "hero", "hero", "pictures",
                      [{"file": "pictures/kept.png", "state": "fine"}])
        self.assertEqual(self.store.load("hero"), before, "a refused set writes nothing")

    def test_set_section_keeps_facet_and_chain_paths(self):
        doc = set_field(self.store, "hero", "hero", "lore.description", "A brave keeper.")
        self.assertEqual(doc["facets"]["lore"]["description"], "A brave keeper.")
        doc = set_field(self.store, "hero", "hero", "sections.body.shape", "Tall and lean.")
        self.assertEqual(doc["sections"]["body"]["data"]["shape"], "Tall and lean.")
        with self.assertRaisesRegex(ValueError, "chain edits must be a list"):
            set_field(self.store, "hero", "hero", "chain.edits", "not a list")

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
        with self.assertRaisesRegex(ValueError, "facets are addressed without the prefix: lore.description"):
            set_field(self.store, "hero", "hero", "facets.lore.description", "A brave keeper.")
        with self.assertRaisesRegex(ValueError, "facets are addressed without the prefix: tags"):
            set_field(self.store, "hero", "hero", "facets.tags", ["brave"])
        with self.assertRaisesRegex(ValueError, "no column 'nope'"):
            set_field(self.store, "hero", "hero", "dialog.lines", [{"key": "g", "nope": 1}])
        with self.assertRaisesRegex(ValueError, "want words, got int"):
            set_field(self.store, "hero", "hero", "dialog.lines",
                      [{"key": "g", "text": 5, "once": True, "when": ""}])
        self.assertEqual(self.store.load("hero")["facets"]["lore"], {}, "a refused set writes nothing")

    def test_set_refuses_the_prompts_block_and_writes_nothing(self):
        before = self.store.load("hero")
        for path in ("prompts", "prompts.detail", "prompts.steps", "prompts.steps.idle"):
            with self.assertRaises(ValueError) as caught:
                set_field(self.store, "hero", "hero", path, "a tall keeper")
            message = str(caught.exception)
            self.assertIn("prompts is not a facet", message, path)
            self.assertIn("a run does not read", message, path)
            self.assertIn("style lock", message, path)
            # Issue #2062: the refusal names the block legacy, so the
            # stored shape stops presenting as a prompt home.
            self.assertIn("legacy", message, path)
        self.assertEqual(self.store.load("hero"), before, "a refused set writes nothing")
        out = set_many(self.store, path="prompts.detail", value="a tall keeper")
        self.assertEqual(out["applied"], [])
        self.assertIn("prompts is not a facet", out["refused"]["reason"])
        self.assertEqual(self.store.load("hero"), before)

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
        with self.assertRaisesRegex(ValueError, "any allowed shape"):
            load_relations(load_game(self.root))

    def test_relations_inverse_colliding_with_another_id_is_refused(self):
        path = Path(self.root) / "depthdriver" / "relations.yaml"
        path.write_text("schema: dd.relations/1\nrelations:\n"
                        "- {id: drops, from: [slime], to: [coin], inverse: dropped_by}\n"
                        "- {id: wears, from: [hero], to: [coin], inverse: drops}\n")
        with self.assertRaisesRegex(ValueError, "relation 'wears' has inverse 'drops', which is relation 'drops' itself"):
            load_relations(load_game(self.root))

    def test_relations_inverse_shared_by_two_relations_is_refused(self):
        path = Path(self.root) / "depthdriver" / "relations.yaml"
        path.write_text("schema: dd.relations/1\nrelations:\n"
                        "- {id: wears, from: [hero], to: [coin], inverse: worn_by}\n"
                        "- {id: bears, from: [hero], to: [coin], inverse: worn_by}\n")
        with self.assertRaisesRegex(ValueError, "relations 'wears' and 'bears' share the inverse 'worn_by'"):
            load_relations(load_game(self.root))

    def test_relations_symmetric_inverse_stays_allowed(self):
        path = Path(self.root) / "depthdriver" / "relations.yaml"
        path.write_text("schema: dd.relations/1\nrelations:\n"
                        "- {id: drops, from: [slime], to: [coin], inverse: dropped_by}\n"
                        "- {id: related, from: [lore], to: [lore], inverse: related}\n")
        doc = load_relations(load_game(self.root))
        self.assertEqual([r["id"] for r in doc["relations"]], ["drops", "related"])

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
        # Each entry names the relation it came through, as graph names the link from
        # this subject (a link in reads under its inverse); own tags name none.
        self.assertEqual([t["rel"] for t in pool["tags"]], [None, None, "described_by"])

    def test_known_relations_declared_and_undeclared(self):
        from depthdriver.data import known_relations
        self.assertEqual(known_relations(self.game),
                         {"drops", "dropped_by", "carries", "carried_by", "uses", "used_by",
                          "describes", "described_by", "related"})

    def test_check_names_a_recipe_tag_relation_the_game_does_not_declare(self):
        from depthdriver.core.check import recipe_tag_problems, run_check

        recipe = self.root / "depthdriver/recipes/coin/art.yaml"
        recipe.write_text("schema: dd.recipe/1\nrole: isolated\n"
                          "prompt: \"One coin. {tags} {tags: carried_by} {tags: worn_by}\"\n"
                          "negative: extra coins\nmodel: null\n", encoding="utf-8")
        game = load_game(self.root)
        problems = recipe_tag_problems(game)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("worn_by", problems[0])
        self.assertIn("no relation with that name", problems[0])
        self.assertTrue(any("worn_by" in p for p in run_check(game, "test")["problems"]))


class SetFieldsSingleSave(RootCase):
    """Issue #1964: a `set_fields` batch applies every item to one
    in-memory copy and saves once — one record write and one change
    row for the whole batch — and a batch refused at any item writes
    nothing at all: no write, no change row, the stored record and
    the change record exactly as they stood. (The SQLite backend,
    whose change record the counts are read from.)"""

    def setUp(self):
        from tests.unit.test_storage_backends import game_with

        self.root = game_with("sqlite")
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")
        self.writes = []
        original = self.store.backend.write

        def counting(doc, **kwargs):
            self.writes.append(doc["id"])
            return original(doc, **kwargs)

        self.store.backend.write = counting

    def test_a_five_item_batch_makes_one_write_and_one_change_row(self):
        changes_before = len(self.store.changes())
        answer = set_fields(self.store, "hero", "hero",
                            [{"path": "tags", "value": f"q{i}"} for i in range(5)])
        self.assertIsNone(answer["refused"])
        self.assertEqual(answer["applied"], ["tags"] * 5)
        self.assertEqual(self.writes, ["hero"])
        self.assertEqual(len(self.store.changes()) - changes_before, 1)
        self.assertEqual(self.store.load("hero")["facets"]["tags"], ["q4"])

    def test_a_batch_refused_at_item_five_writes_nothing(self):
        before = self.store.load("hero")
        changes_before = len(self.store.changes())
        items = [{"path": "tags", "value": f"q{i}"} for i in range(4)]
        items.append({"path": "lore.bogusfield", "value": "x"})
        answer = set_fields(self.store, "hero", "hero", items)
        self.assertEqual(answer["applied"], [])
        self.assertEqual(answer["refused"]["path"], "lore.bogusfield")
        self.assertEqual(answer["rolled_back"], ["tags"] * 4)
        self.assertEqual(self.writes, [])
        self.assertEqual(len(self.store.changes()) - changes_before, 0)
        self.assertEqual(self.store.load("hero"), before)


class PropGrammar(GameCase):
    """The object-form prop declaration (relation-model slice 2, #773;
    design §3.2): a choice kind with a declared list of values, `many`
    (the value is a list of the kind) and `required` (a link must carry
    the prop) — the grammar `stance` is built from. Bare-word
    declarations keep meaning exactly what they meant before."""

    RELATIONS = """schema: dd.relations/1
relations:
- id: guards
  from: [hero]
  to: [hero, slime]
  inverse: guarded_by
  props:
    stance: {kind: choice, values: [dutiful, lethal, devoted], many: true}
    oath: {kind: choice, values: [sworn, silent]}
    source: {kind: text, required: true}
    note: text
- {id: drops, from: [slime], to: [coin], inverse: dropped_by, props: {chance: number}}
"""

    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")
        self.store.create("slime", "Green Slime", "green-slime")
        self.store.create("coin", "Gold", "gold")
        (Path(self.root) / "depthdriver" / "relations.yaml").write_text(self.RELATIONS)
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))

    def link(self, props, target="slime/green-slime"):
        return add_link(self.store, "hero", "hero", "guards", target, props)

    def stored_link(self):
        return next(l for l in self.store.load("hero")["links"] if l["rel"] == "guards")

    def test_a_choice_list_round_trips_as_data(self):
        # The design's worked example shape: two opposed shades on one link.
        self.link({"stance": ["dutiful", "lethal"], "source": "audit"})
        self.assertEqual(self.stored_link()["stance"], ["dutiful", "lethal"])
        out = graph(self.store, "hero", "hero")
        shown = next(n for n in out["neighbours"] if n["rel"] == "guards")
        self.assertEqual(shown["props"]["stance"], ["dutiful", "lethal"])

    def test_one_value_for_a_many_prop_stores_as_a_list(self):
        self.link({"stance": "devoted", "source": "audit"})
        self.assertEqual(self.stored_link()["stance"], ["devoted"])

    def test_a_choice_outside_the_list_refuses_naming_the_list(self):
        with self.assertRaisesRegex(ValueError, "must be one of dutiful, lethal, devoted"):
            self.link({"stance": ["cuddly"], "source": "audit"})
        with self.assertRaisesRegex(ValueError, "must be one of sworn, silent"):
            self.link({"oath": "loud", "source": "audit"})
        self.assertEqual(self.store.load("hero")["links"], [], "a refused link writes nothing")

    def test_a_single_choice_prop_takes_one_word(self):
        self.link({"oath": "sworn", "source": "audit"})
        self.assertEqual(self.stored_link()["oath"], "sworn")

    def test_a_repeat_in_a_many_prop_refuses(self):
        with self.assertRaisesRegex(ValueError, "lists 'dutiful' twice"):
            self.link({"stance": ["dutiful", "dutiful"], "source": "audit"})

    def test_a_many_prop_wants_values_of_its_kind(self):
        with self.assertRaisesRegex(ValueError, "must be one of"):
            self.link({"stance": [5], "source": "audit"})
        with self.assertRaisesRegex(ValueError, "at least one value"):
            self.link({"stance": [], "source": "audit"})

    def test_a_list_for_a_single_prop_refuses(self):
        with self.assertRaisesRegex(ValueError, "wants words"):
            self.link({"note": ["two", "notes"], "source": "audit"})

    def test_a_required_prop_must_be_there(self):
        with self.assertRaisesRegex(ValueError, "needs its 'source' prop"):
            self.link({"stance": ["dutiful"]})
        self.assertEqual(self.store.load("hero")["links"], [], "a refused link writes nothing")
        self.link({"source": "audit"})
        self.assertEqual(self.stored_link()["source"], "audit")

    def test_bare_word_declarations_mean_what_they_meant(self):
        # The fixture's own bare-word file (the contest shape: bare
        # kinds throughout) loads unchanged, and its propped link still
        # validates the old way.
        doc = add_link(self.store, "slime", "green-slime", "drops", "coin/gold", {"chance": 0.25})
        self.assertIn({"rel": "drops", "id": "gold", "chance": 0.25}, doc["links"])
        with self.assertRaisesRegex(ValueError, "wants a number"):
            add_link(self.store, "slime", "green-slime", "drops", "coin/gold", {"chance": "often"})


class PropDeclarations(GameCase):
    """Malformed object-form declarations refuse at load, in plain words."""

    def load_with_props(self, props_yaml: str):
        (Path(self.root) / "depthdriver" / "relations.yaml").write_text(
            "schema: dd.relations/1\nrelations:\n"
            f"- {{id: guards, from: [hero], to: [hero], inverse: guarded_by, props: {props_yaml}}}\n")
        return load_relations(load_game(self.root))

    def test_a_bare_choice_word_asks_for_the_object_form(self):
        with self.assertRaisesRegex(ValueError, "declare it as an object"):
            self.load_with_props("{stance: choice}")

    def test_a_choice_without_values_refuses(self):
        with self.assertRaisesRegex(ValueError, "non-empty list of words"):
            self.load_with_props("{stance: {kind: choice}}")
        with self.assertRaisesRegex(ValueError, "any allowed shape"):
            self.load_with_props("{stance: {kind: choice, values: []}}")

    def test_values_on_a_plain_kind_refuse(self):
        with self.assertRaisesRegex(ValueError, "only a choice prop has a list of values"):
            self.load_with_props("{note: {kind: text, values: [a, b]}}")

    def test_a_choice_value_listed_twice_refuses(self):
        with self.assertRaisesRegex(ValueError, "lists a value twice"):
            self.load_with_props("{stance: {kind: choice, values: [dutiful, dutiful]}}")

    def test_an_unknown_declaration_key_refuses(self):
        with self.assertRaisesRegex(ValueError, "any allowed shape"):
            self.load_with_props("{note: {kind: text, bogus: true}}")

    def test_a_flag_that_is_not_yes_or_no_refuses(self):
        with self.assertRaisesRegex(ValueError, "any allowed shape"):
            self.load_with_props("{note: {kind: text, many: 3}}")

    def test_the_full_grammar_loads(self):
        relations = self.load_with_props(
            "{stance: {kind: choice, values: [dutiful, lethal], many: true}, "
            "source: {kind: text, required: true}, note: text}")
        rel = relations["relations"][0]
        self.assertEqual(rel["props"]["note"], "text")
        self.assertEqual(rel["props"]["stance"]["values"], ["dutiful", "lethal"])


class DataCli(GameCase):
    def setUp(self):
        super().setUp()
        game = load_game(self.root)
        store = Store(game, Layout.real(game))
        store.create("hero", "Hero", "hero")
        store.create("slime", "Green Slime", "green-slime")
        store.create("coin", "Gold", "gold")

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

    def test_cli_set_refuses_the_prompts_block(self):
        code, out = run("data", "set", "--game", str(self.root), "hero/hero",
                        "prompts.detail", "a tall keeper")
        self.assertEqual(code, 1)
        self.assertIn("prompts is not a facet", out)
        self.assertIn("a run does not read", out)
        code, out = run("data", "get", "--game", str(self.root), "hero/hero", "--json")
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)["prompts"], {"detail": "", "steps": {}})

    def test_cli_set_section_field(self):
        code, out = run("data", "set", "--game", str(self.root), "hero/hero",
                        "sections.animation.clips", '["idle", "jump"]')
        self.assertEqual(code, 0, out)
        code, out = run("data", "get", "--game", str(self.root), "hero/hero", "--json")
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)["sections"]["animation"]["data"]["clips"], ["idle", "jump"])
        code, out = run("data", "set", "--game", str(self.root), "hero/hero",
                        "sections.animation.clips", '["fly"]')
        self.assertEqual(code, 1)
        self.assertIn("is not in idle, walk, jump", out)
        code, out = run("data", "set", "--game", str(self.root), "hero/hero",
                        "sections.nope.clips", "[]")
        self.assertEqual(code, 1)
        self.assertIn("has no step 'nope'", out)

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

    def test_create_then_get(self):
        code, out = run("data", "create", "--game", str(self.root), "hero", "Brave Knight")
        self.assertEqual(code, 0, out)
        self.assertIn("created hero/brave-knight: Brave Knight", out)
        code, out = run("data", "get", "--game", str(self.root), "hero/brave-knight")
        self.assertEqual(code, 0, out)
        self.assertIn("hero/brave-knight: Brave Knight", out)
        code, out = run("data", "create", "--game", str(self.root), "hero", "Second Knight",
                        "--id", "knight-2", "--template", "hero", "--json")
        self.assertEqual(code, 0, out)
        doc = json.loads(out)
        self.assertEqual((doc["id"], doc["template_of"]), ("knight-2", "hero"))

    def test_create_refusals_are_plain_words(self):
        code, out = run("data", "create", "--game", str(self.root), "dragon", "Puff")
        self.assertEqual(code, 1)
        self.assertIn("unknown type 'dragon'", out)
        code, out = run("data", "create", "--game", str(self.root), "hero", "Hero")
        self.assertEqual(code, 1)
        self.assertIn("already exists", out)
        code, out = run("data", "create", "--game", str(self.root), "hero", "The Keeper", "--id", "keeper")
        self.assertEqual(code, 1)
        self.assertIn("is reserved in this game", out)
        code, out = run("data", "find", "--game", str(self.root), "--json")
        self.assertEqual(len(json.loads(out)["subjects"]), 3)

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


class DataCliReadParity(GameCase):
    """The CLI read presents the same record the MCP read returns (#736):
    facets, every step's section data, prompts and links in the
    plain read, and the stream `exclude` projection identical on both
    surfaces. The fixture record also carries an `assets` key, standing
    for a record written before that dict was removed (#771): the plain
    read names it on the closing line instead of presenting it."""

    STREAMS = """schema: dd.streams/1
streams:
  - id: words
    homes:
      hero: [facets.dialog, sections.animation]
  - id: relations
    homes:
      all: [links]
"""

    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")
        self.store.create("slime", "Green Slime", "green-slime")
        self.store.create("coin", "Gold", "gold")
        set_field(self.store, "hero", "hero", "lore.description", "A brave keeper.", by="Tester")
        set_field(self.store, "hero", "hero", "tags", ["brave", "keeper"])
        set_field(self.store, "hero", "hero", "dialog.lines",
                  [{"key": "greet", "text": "Hello.", "once": True, "when": ""}])
        set_field(self.store, "hero", "hero", "sections.animation.clips", ["idle", "jump"])
        set_field(self.store, "hero", "hero", "sections.details.summary", "A keeper of the gate.")
        add_link(self.store, "hero", "hero", "carries", "coin/gold")
        doc = self.store.load("hero")
        doc["prompts"]["detail"] = "a tall keeper"
        doc["assets"] = {"portrait": {"kind": "picture", "path": "art/hero.png"}}  # a pre-#771 record's key
        self.store.save(doc, propagate=False)
        self.backend = Backend(self.game)

    def mcp(self, name, args=None):
        from tests.helpers import mcp_route

        name, args = mcp_route(name, args)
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

    def test_plain_read_shows_the_whole_record(self):
        code, out = run("data", "get", "--game", str(self.root), "hero/hero")
        self.assertEqual(code, 0, out)
        for heading in ("Facets:", "Sections:", "Prompts:", "Links:"):
            self.assertIn(heading, out)
        for want in ("A brave keeper.", "brave, keeper", "Hello.", "idle, jump",
                     "A keeper of the gate.", "carries -> gold", "a tall keeper"):
            self.assertIn(want, out)
        self.assertIn("body: (no data)", out, "an empty section is named, not dropped")
        self.assertNotIn("Assets:", out, "the removed dict gets no presentation of its own")
        self.assertIn("assets (1 entries)", out,
                      "a pre-removal record's key is named on the closing line, not hidden")

    def test_plain_read_names_every_key_it_does_not_show(self):
        doc = self.mcp("get", {"type": "hero", "id": "hero"})
        code, out = run("data", "get", "--game", str(self.root), "hero/hero")
        self.assertEqual(code, 0, out)
        line = next(l for l in out.splitlines() if l.startswith("Also on the record:"))
        named = {part.split(" (")[0] for part in
                 line[len("Also on the record: "):].removesuffix(" (see them with --json)").split(", ")}
        shown = {"id", "type", "name", "facets", "sections", "prompts", "links"}
        self.assertEqual(named, set(doc) - shown)
        self.assertIn("updated_by", named)

    def test_json_read_is_the_mcp_record(self):
        code, out = run("data", "get", "--game", str(self.root), "hero/hero", "--json")
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out), self.mcp("get", {"type": "hero", "id": "hero"}))

    def test_exclude_projects_the_same_on_both_surfaces(self):
        (self.root / "depthdriver" / "streams.yaml").write_text(self.STREAMS, encoding="utf-8")
        code, out = run("data", "get", "--game", str(self.root), "hero/hero",
                        "--exclude", "words", "--exclude", "relations", "--json")
        self.assertEqual(code, 0, out)
        cli_doc = json.loads(out)
        mcp_out = self.mcp("get", {"type": "hero", "id": "hero",
                                   "exclude": ["words", "relations"]})
        self.assertEqual(cli_doc, mcp_out["subject"])
        self.assertEqual(mcp_out["excluded"], ["words", "relations"])
        self.assertNotIn("dialog", cli_doc["facets"])
        self.assertNotIn("animation", cli_doc["sections"])
        self.assertNotIn("links", cli_doc)
        stored = self.store.load("hero")
        self.assertIn("dialog", stored["facets"])
        self.assertIn("animation", stored["sections"])
        self.assertTrue(stored["links"], "the projection never touches the stored record")

    def test_exclude_plain_read_says_what_was_left_out(self):
        (self.root / "depthdriver" / "streams.yaml").write_text(self.STREAMS, encoding="utf-8")
        code, out = run("data", "get", "--game", str(self.root), "hero/hero", "--exclude", "words")
        self.assertEqual(code, 0, out)
        self.assertIn("left out of this read: words", out)
        self.assertNotIn("Hello.", out)
        self.assertNotIn("idle, jump", out)
        self.assertIn("A brave keeper.", out)
        code, out = run("data", "get", "--game", str(self.root), "hero/hero", "--exclude", "nope")
        self.assertEqual(code, 1)
        self.assertIn("unknown stream 'nope'", out)


class DataApi(GameCase):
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


class MirroredLinks(GameCase):
    """Records written before the data layer hold mirrored link copies: saving
    a subject copied each link onto the other record. The migration removes
    the copies; the link stays on the record that made it."""

    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")
        self.store.create("slime", "Green Slime", "green-slime")
        self.store.create("coin", "Gold", "gold")

    def write_links(self, sid, links):
        doc = self.store.load(sid)
        doc["links"] = links
        self.store.save(doc, propagate=False)

    def test_typed_mirror_is_found_and_removed(self):
        add_link(self.store, "slime", "green-slime", "drops", "coin/gold", {"chance": 0.25})
        self.write_links("gold", [{"rel": "drops", "id": "green-slime"}])  # the old store's copy
        self.assertEqual(find_mirrored_links(self.store),
                         [{"keep": "green-slime", "drop": "gold", "rel": "drops"}])
        removed = migrate_mirrored_links(self.store)
        self.assertEqual(len(removed), 1)
        self.assertIn("gold no longer holds a copy of the drops link from green-slime", removed[0])
        self.assertEqual(self.store.load("gold")["links"], [])
        self.assertIn({"rel": "drops", "id": "gold", "chance": 0.25},
                      self.store.load("green-slime")["links"])
        # the neighbour reads once now, under the inverse name
        neighbours = graph(self.store, "coin", "gold")["neighbours"]
        self.assertEqual([(n["rel"], n["id"], n["direction"]) for n in neighbours],
                         [("dropped_by", "green-slime", "in")])
        self.assertEqual(migrate_mirrored_links(self.store), [], "the migration is idempotent")

    def test_declared_relation_keeps_the_from_side(self):
        self.write_links("hero", [{"rel": "uses", "id": "gold"}])
        self.write_links("gold", [{"rel": "uses", "id": "hero"}])
        self.assertEqual(find_mirrored_links(self.store),
                         [{"keep": "hero", "drop": "gold", "rel": "uses"}])

    def test_untyped_mirror_keeps_the_first_id(self):
        self.write_links("hero", [{"rel": "owes", "id": "gold"}])
        self.write_links("gold", [{"rel": "owes", "id": "hero"}])
        self.assertEqual(find_mirrored_links(self.store),
                         [{"keep": "gold", "drop": "hero", "rel": "owes"}])
        migrate_mirrored_links(self.store)
        self.assertEqual(self.store.load("hero")["links"], [])
        self.assertEqual(self.store.load("gold")["links"], [{"rel": "owes", "id": "hero"}])

    def test_the_propped_side_is_the_original(self):
        self.write_links("green-slime", [{"rel": "drops", "id": "gold", "chance": 0.25}])
        self.write_links("gold", [{"rel": "drops", "id": "green-slime"}])
        self.assertEqual(find_mirrored_links(self.store),
                         [{"keep": "green-slime", "drop": "gold", "rel": "drops"}])

    def test_two_propped_links_are_not_a_mirror(self):
        self.write_links("hero", [{"rel": "trades", "id": "gold", "note": "swords"}])
        self.write_links("gold", [{"rel": "trades", "id": "hero", "note": "gems"}])
        self.assertEqual(find_mirrored_links(self.store), [])

    def test_one_way_and_dangling_links_are_left_alone(self):
        self.write_links("hero", [{"rel": "uses", "id": "gold"}, {"rel": "uses", "id": "nobody"}])
        self.assertEqual(find_mirrored_links(self.store), [])

    def test_a_qualified_link_first_on_the_copy_side_does_not_hide_the_copy(self):
        # The copy side's first link is a genuine about-qualified link and
        # the bare copy sits second: the finder must judge the bare identity
        # on its own, not read the pair through the first link it meets.
        self.write_links("hero", [{"rel": "owes", "id": "gold", "note": "lent in spring"}])
        self.write_links("gold", [{"rel": "owes", "id": "hero", "about": "slime/green-slime"},
                                  {"rel": "owes", "id": "hero"}])
        self.assertEqual(find_mirrored_links(self.store),
                         [{"keep": "hero", "drop": "gold", "rel": "owes"}])
        removed = migrate_mirrored_links(self.store)
        self.assertEqual(len(removed), 1)
        self.assertEqual(self.store.load("gold")["links"],
                         [{"rel": "owes", "id": "hero", "about": "slime/green-slime"}],
                         "the qualified link is a distinct link and survives; only the copy goes")
        self.assertEqual(self.store.load("hero")["links"],
                         [{"rel": "owes", "id": "gold", "note": "lent in spring"}])
        self.assertEqual(find_mirrored_links(self.store), [], "the migration is idempotent")

    def test_migration_deletes_only_the_copy_not_the_pairs_other_links(self):
        # The drop record holds a qualified link beside the bare identity
        # being migrated: the delete names one identity, so the qualified
        # link — a separate link under the model's identity rule — stays.
        self.write_links("hero", [{"rel": "owes", "id": "gold"},
                                  {"rel": "owes", "id": "gold", "about": "slime/green-slime"}])
        self.write_links("gold", [{"rel": "owes", "id": "hero"}])
        migrate_mirrored_links(self.store)
        self.assertEqual(self.store.load("hero")["links"],
                         [{"rel": "owes", "id": "gold", "about": "slime/green-slime"}],
                         "no qualified link is lost to the migration")
        self.assertEqual(self.store.load("gold")["links"], [{"rel": "owes", "id": "hero"}],
                         "the link itself stands, on the side the standing rule keeps")

    def test_a_phased_link_on_the_copy_side_survives(self):
        self.write_links("hero", [{"rel": "owes", "id": "gold", "note": "lent in spring"}])
        self.write_links("gold", [{"rel": "owes", "id": "hero", "phase": {"seq": 1}},
                                  {"rel": "owes", "id": "hero"}])
        self.assertEqual(find_mirrored_links(self.store),
                         [{"keep": "hero", "drop": "gold", "rel": "owes"}])
        migrate_mirrored_links(self.store)
        self.assertEqual(self.store.load("gold")["links"],
                         [{"rel": "owes", "id": "hero", "phase": {"seq": 1}}],
                         "the phase at seq 1 is a distinct link and survives")

    def test_an_about_qualified_mirror_is_found_by_its_identity(self):
        # The same qualified link stored on both records is one link and
        # its copy, judged under its own identity — the entry names the
        # about, and the migration removes the copy only.
        self.write_links("hero", [{"rel": "owes", "id": "gold", "about": "slime/green-slime"}])
        self.write_links("gold", [{"rel": "owes", "id": "hero", "about": "slime/green-slime"}])
        self.assertEqual(find_mirrored_links(self.store),
                         [{"keep": "gold", "drop": "hero", "rel": "owes",
                           "about": "slime/green-slime"}])
        migrate_mirrored_links(self.store)
        self.assertEqual(self.store.load("hero")["links"], [])
        self.assertEqual(self.store.load("gold")["links"],
                         [{"rel": "owes", "id": "hero", "about": "slime/green-slime"}])

    def test_two_propped_about_qualified_links_are_two_links(self):
        self.write_links("hero", [{"rel": "owes", "id": "gold", "about": "slime/green-slime",
                                   "note": "lent"}])
        self.write_links("gold", [{"rel": "owes", "id": "hero", "about": "slime/green-slime",
                                   "note": "borrowed"}])
        self.assertEqual(find_mirrored_links(self.store), [])

    def test_save_stores_once_and_flags_both_directions(self):
        self.store.link("hero", "uses", "gold")
        self.assertEqual(self.store.load("gold")["links"], [], "no mirror copy is written")
        soft = self.store.load("gold")["dirty"]["soft"]
        self.assertTrue(any(f.get("source") == "hero" for f in soft), soft)
        self.store.clear_flag("gold", kind="soft", all_soft=True)
        self.store.clear_flag("hero", kind="soft", all_soft=True)
        doc = self.store.load("gold")
        doc["name"] = "Gold Coin"
        self.store.save(doc)  # the subject linking here is told, though it stores no copy
        soft = self.store.load("hero")["dirty"]["soft"]
        self.assertTrue(any(f.get("source") == "gold" for f in soft), soft)

    def test_check_names_mirrored_links(self):
        from depthdriver.core.check import run_check

        self.write_links("hero", [{"rel": "uses", "id": "gold"}])
        self.write_links("gold", [{"rel": "uses", "id": "hero"}])
        problems = run_check(self.game, "test")["problems"]
        self.assertTrue(any("mirrored copy" in p and "dd migrate" in p for p in problems), problems)

    def test_migrate_cli(self):
        self.write_links("hero", [{"rel": "owes", "id": "gold"}])
        self.write_links("gold", [{"rel": "owes", "id": "hero"}])
        code, out = run("migrate", "--game", str(self.root))
        self.assertEqual(code, 0, out)
        self.assertIn("hero no longer holds a copy of the owes link from gold", out)
        code, out = run("migrate", "--game", str(self.root))
        self.assertIn("Nothing to migrate", out)


class StoredLinkSweep(GameCase):
    """The `dd check` stored-link sweep (relation-model slice 3, #774;
    design §4): reads never re-check a stored link, so a declaration
    narrowed after the fact — a type removed, a prop dropped, a choice
    list tightened, a relation renamed — stranded stored links flagged
    by nothing. The sweep names each misfit with subject, relation and
    target; a link whose relation is not declared, in a game that
    declares others, is a note (it reads as untyped), never a problem.
    Links are written by hand here, the way a stranded link exists:
    past the write path's own refusals."""

    GUARDS = """schema: dd.relations/1
relations:
- id: guards
  from: [hero]
  to: [hero, slime]
  inverse: guarded_by
  props:
    stance: {kind: choice, values: [dutiful, lethal, devoted], many: true}
    source: {kind: text, required: true}
    note: text
- {id: drops, from: [slime], to: [coin], inverse: dropped_by, props: {chance: number}}
"""

    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")
        self.store.create("slime", "Green Slime", "green-slime")
        self.store.create("coin", "Gold", "gold")

    def write_links(self, sid, links):
        doc = self.store.load(sid)
        doc["links"] = links
        self.store.save(doc, propagate=False)

    def rewrite_relations(self, text):
        path = Path(self.root) / "depthdriver" / "relations.yaml"
        path.write_text(text)
        game = load_game(self.root)
        return Store(game, Layout.real(game))

    def fit(self, store=None):
        from depthdriver.data import stored_link_fit
        return stored_link_fit(store or self.store)

    def test_a_link_its_declarations_refuse_is_named(self):
        # The design's acceptance shape (the pre-#728 shape): `drops`
        # starts from slime only, and this link — written by hand — sits
        # on the hero. `dd check` names subject, relation and target.
        from depthdriver.core.check import run_check

        self.write_links("hero", [{"rel": "drops", "id": "gold", "chance": 0.5}])
        problems, notes = self.fit()
        self.assertEqual(notes, [])
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("hero/hero", problems[0])
        self.assertIn("'drops'", problems[0])
        self.assertIn("coin/gold", problems[0])
        self.assertIn("does not start from hero", problems[0])
        self.assertTrue(any("does not start from hero" in p
                            for p in run_check(self.game, "test")["problems"]))

    def test_a_link_pointing_at_an_undeclared_type_is_named(self):
        self.write_links("hero", [{"rel": "carries", "id": "green-slime"}])
        problems, _ = self.fit()
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("does not point at slime", problems[0])
        self.assertIn("slime/green-slime", problems[0])

    def test_prop_misfits_are_each_named(self):
        store = self.rewrite_relations(self.GUARDS)
        cases = [
            ({"rel": "guards", "id": "green-slime", "source": "ch. 1", "mood": "calm"},
             "has no prop 'mood'"),
            ({"rel": "guards", "id": "green-slime", "source": "ch. 1",
              "stance": ["dutiful", "sneaky"]},
             "must be one of dutiful, lethal, devoted"),
            ({"rel": "guards", "id": "green-slime", "source": "ch. 1", "stance": "dutiful"},
             "stored as one value"),
            ({"rel": "guards", "id": "green-slime", "source": "ch. 1",
              "stance": ["dutiful", "dutiful"]},
             "lists 'dutiful' twice"),
            ({"rel": "guards", "id": "green-slime", "stance": ["dutiful"]},
             "needs its 'source' prop"),
            ({"rel": "drops", "id": "gold", "chance": "lots"},
             "wants a number"),
        ]
        for link, why in cases:
            holder = "green-slime" if link["rel"] == "drops" else "hero"
            self.write_links("hero", [link] if holder == "hero" else [])
            self.write_links("green-slime", [link] if holder == "green-slime" else [])
            problems, notes = self.fit(store)
            self.assertEqual(notes, [], (link, notes))
            self.assertTrue(any(why in p for p in problems), (link, problems))
            self.assertTrue(all(link["rel"] in p for p in problems), (link, problems))

    def test_more_links_than_max_is_a_problem(self):
        store = self.rewrite_relations(
            "schema: dd.relations/1\nrelations:\n"
            "- {id: uses, from: [hero], to: [slime, coin], inverse: used_by, max: 1}\n")
        self.write_links("hero", [{"rel": "uses", "id": "gold"},
                                  {"rel": "uses", "id": "green-slime"}])
        problems, _ = self.fit(store)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("allows at most 1", problems[0])

    def test_a_symmetric_max_counts_partners_from_either_side(self):
        store = self.rewrite_relations(
            "schema: dd.relations/1\nrelations:\n"
            "- {id: related, from: [lore], to: [lore], inverse: related, max: 1}\n")
        store.create("lore", "Fall of Ash", "fall-of-ash")
        store.create("lore", "Rise of Smoke", "rise-of-smoke")
        store.create("lore", "Ashes", "ashes")
        self.write_links("fall-of-ash", [{"rel": "related", "id": "rise-of-smoke"}])
        self.write_links("ashes", [{"rel": "related", "id": "fall-of-ash"}])
        problems, _ = self.fit(store)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("fall-of-ash", problems[0])
        self.assertIn("allows at most 1", problems[0])

    def test_an_undeclared_relation_is_a_note_not_a_problem(self):
        from depthdriver.core.check import run_check

        self.write_links("hero", [{"rel": "owes", "id": "gold"}])
        problems, notes = self.fit()
        self.assertEqual(problems, [])
        self.assertEqual(len(notes), 1, notes)
        self.assertIn("undeclared relation 'owes'", notes[0])
        self.assertIn("reads as untyped", notes[0])
        self.assertIn("coin/gold", notes[0])
        result = run_check(self.game, "test")
        self.assertTrue(any("undeclared relation 'owes'" in n for n in result["notes"]))
        self.assertFalse(any("owes" in p for p in result["problems"]))

    def test_a_game_declaring_no_relations_sweeps_clean(self):
        (Path(self.root) / "depthdriver" / "relations.yaml").unlink()
        game = load_game(self.root)
        store = Store(game, Layout.real(game))
        self.write_links("hero", [{"rel": "anything", "id": "gold", "note": "hi"}])
        self.assertEqual(self.fit(store), ([], []))

    def test_healthy_games_report_no_new_problems(self):
        from depthdriver.core.check import run_check

        before = run_check(self.game, "test")
        add_link(self.store, "slime", "green-slime", "drops", "coin/gold", {"chance": 0.25})
        add_link(self.store, "hero", "hero", "carries", "coin/gold")
        self.assertEqual(self.fit(), ([], []))
        after = run_check(self.game, "test")
        self.assertEqual(after["problems"], before["problems"])
        self.assertEqual(after["notes"], before["notes"])

    def test_a_starter_shaped_game_with_stance_links_is_clean(self):
        # The design's second acceptance leg: a contest-shaped game —
        # the shipped starter declarations and their audit cast, links
        # written through the data layer — reports no new problems.
        from depthdriver.core.check import run_check
        from tests.helpers import REPO

        root = fresh_game(REPO / "depthdriver" / "templates" / "game")
        try:
            cfg = root / "depthdriver.toml"
            cfg.write_text(cfg.read_text(encoding="utf-8").replace("{name}", "Sweep"),
                           encoding="utf-8")
            game = load_game(root)
            store = Store(game, Layout.real(game))
            for type_id, subject_id in (("character", "guardian"), ("character", "ward"),
                                        ("boss", "warlord"), ("enemy", "mimic"),
                                        ("lore", "company"), ("npc", "driver")):
                store.create(type_id, subject_id.title(), subject_id)
            before = run_check(game, "test")
            add_link(store, "character", "guardian", "protects", "character/ward",
                     {"stance": ["dutiful", "lethal"], "note": "her ward, and her target"})
            add_link(store, "boss", "warlord", "deploys", "enemy/mimic")
            add_link(store, "lore", "company", "employs", "npc/driver",
                     {"stance": "instrumental"})
            self.assertEqual(stored := self.fit(store), ([], []), stored)
            after = run_check(game, "test")
            self.assertEqual(after["problems"], before["problems"])
            self.assertEqual(after["notes"], before["notes"])
        finally:
            cleanup(root)


class FindLinks(GameCase):
    """Whole-game link queries (relation-model slice 4, #775; design
    §3.4): `find_links` in the data layer, wrapped by `dd data links`
    and the MCP `links` tool the way `graph` already is. The filters
    compose — relation, from/to subject or type, and one prop condition
    (presence, or a value: equality for a single-valued prop, membership
    for a `many` prop like stance)."""

    RELATIONS = """schema: dd.relations/1
relations:
- id: guards
  from: [hero]
  to: [hero, slime]
  inverse: guarded_by
  props:
    stance: {kind: choice, values: [dutiful, lethal, devoted], many: true}
    source: {kind: text, required: true}
    note: text
- {id: drops, from: [slime], to: [coin], inverse: dropped_by, props: {chance: number}}
"""

    def setUp(self):
        super().setUp()
        (Path(self.root) / "depthdriver" / "relations.yaml").write_text(self.RELATIONS)
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")
        self.store.create("hero", "Second Hero", "hero-2")
        self.store.create("slime", "Green Slime", "green-slime")
        self.store.create("coin", "Gold", "gold")
        add_link(self.store, "hero", "hero", "guards", "slime/green-slime",
                 {"stance": ["dutiful", "lethal"], "source": "audit", "note": "the night watch"})
        add_link(self.store, "hero", "hero-2", "guards", "hero/hero",
                 {"stance": ["dutiful"], "source": "audit"})
        add_link(self.store, "slime", "green-slime", "drops", "coin/gold", {"chance": 0.25})

    def pairs(self, rows):
        return [(r["from"]["id"], r["rel"], r["to"]["id"]) for r in rows]

    def test_stance_includes_lethal_returns_exactly_the_matching_links(self):
        rows = find_links(self.store, rel="guards", prop="stance", value="lethal")
        self.assertEqual(self.pairs(rows), [("hero", "guards", "green-slime")])
        self.assertEqual(rows[0]["props"],
                         {"stance": ["dutiful", "lethal"], "source": "audit", "note": "the night watch"})
        self.assertEqual((rows[0]["from"]["type"], rows[0]["from"]["name"]), ("hero", "Hero"))
        self.assertEqual((rows[0]["to"]["type"], rows[0]["to"]["name"]), ("slime", "Green Slime"))

    def test_a_relation_only_query_spans_the_whole_game(self):
        # Both guards links, held by different subjects — the question
        # `graph` alone cannot answer, being one subject at a time.
        rows = find_links(self.store, rel="guards")
        self.assertEqual(self.pairs(rows), [("hero", "guards", "green-slime"),
                                            ("hero-2", "guards", "hero")])
        self.assertEqual(len(find_links(self.store)), 3, "no filters: every stored link")

    def test_prop_presence_and_single_value_equality(self):
        self.assertEqual(self.pairs(find_links(self.store, prop="note")),
                         [("hero", "guards", "green-slime")])
        self.assertEqual(self.pairs(find_links(self.store, prop="source", value="audit")),
                         [("hero", "guards", "green-slime"), ("hero-2", "guards", "hero")])
        self.assertEqual(self.pairs(find_links(self.store, prop="chance", value=0.25)),
                         [("green-slime", "drops", "gold")])
        self.assertEqual(find_links(self.store, prop="chance", value=0.5), [])
        self.assertEqual(find_links(self.store, prop="stance", value="devoted"), [])

    def test_subject_and_type_filters_compose(self):
        self.assertEqual(self.pairs(find_links(self.store, from_ref="hero/hero-2")),
                         [("hero-2", "guards", "hero")])
        self.assertEqual(self.pairs(find_links(self.store, to_ref="hero/hero")),
                         [("hero-2", "guards", "hero")])
        self.assertEqual(self.pairs(find_links(self.store, from_type="slime")),
                         [("green-slime", "drops", "gold")])
        self.assertEqual(self.pairs(find_links(self.store, to_type="coin")),
                         [("green-slime", "drops", "gold")])
        self.assertEqual(self.pairs(find_links(self.store, rel="guards", from_type="hero",
                                               prop="stance", value="dutiful")),
                         [("hero", "guards", "green-slime"), ("hero-2", "guards", "hero")])
        self.assertEqual(find_links(self.store, rel="guards", to_type="coin"), [])

    def test_refusals_are_plain_words(self):
        with self.assertRaisesRegex(ValueError, "a value needs its prop"):
            find_links(self.store, value="lethal")
        with self.assertRaisesRegex(ValueError, "unknown type 'dragon'"):
            find_links(self.store, from_type="dragon")
        with self.assertRaisesRegex(ValueError, "as type/id"):
            find_links(self.store, from_ref="hero")

    def test_a_symmetric_link_is_returned_once_in_its_stored_direction(self):
        (Path(self.root) / "depthdriver" / "relations.yaml").write_text(
            "schema: dd.relations/1\nrelations:\n"
            "- {id: related, from: [lore], to: [lore], inverse: related}\n")
        game = load_game(self.root)
        store = Store(game, Layout.real(game))
        store.create("lore", "Fall of Ash", "fall-of-ash")
        store.create("lore", "Rise of Smoke", "rise-of-smoke")
        add_link(store, "lore", "fall-of-ash", "related", "lore/rise-of-smoke")
        rows = find_links(store, rel="related")
        self.assertEqual(self.pairs(rows), [("fall-of-ash", "related", "rise-of-smoke")])

    def test_the_designs_acceptance_on_a_starter_shaped_game(self):
        # "every protects link whose stance includes lethal" returns
        # exactly the one link, in a game shaped like the starter's
        # contest audit cast; a relation-only query returns the
        # relation's links across the whole game.
        from tests.helpers import REPO

        root = fresh_game(REPO / "depthdriver" / "templates" / "game")
        try:
            cfg = root / "depthdriver.toml"
            cfg.write_text(cfg.read_text(encoding="utf-8").replace("{name}", "Query"),
                           encoding="utf-8")
            game = load_game(root)
            store = Store(game, Layout.real(game))
            for type_id, subject_id in (("character", "runa"), ("character", "max"),
                                        ("boss", "warlord"), ("enemy", "mimic")):
                store.create(type_id, subject_id.title(), subject_id)
            add_link(store, "character", "runa", "protects", "character/max",
                     {"stance": ["dutiful", "lethal"]})
            add_link(store, "boss", "warlord", "protects", "enemy/mimic",
                     {"stance": ["dutiful"]})
            rows = find_links(store, rel="protects", prop="stance", value="lethal")
            self.assertEqual(self.pairs(rows), [("runa", "protects", "max")])
            rows = find_links(store, rel="protects")
            self.assertEqual(self.pairs(rows), [("warlord", "protects", "mimic"),
                                                ("runa", "protects", "max")])
        finally:
            cleanup(root)

    def test_cli_answers_the_same_on_the_same_store(self):
        code, out = run("data", "links", "--game", str(self.root),
                        "--rel", "guards", "--prop", "stance=lethal", "--json")
        self.assertEqual(code, 0, out)
        via_cli = json.loads(out)["links"]
        self.assertEqual(via_cli, find_links(self.store, rel="guards", prop="stance", value="lethal"))
        code, out = run("data", "links", "--game", str(self.root), "--rel", "guards")
        self.assertEqual(code, 0, out)
        self.assertIn("hero/hero guards -> slime/green-slime stance=[dutiful, lethal]", out)
        self.assertIn("hero/hero-2 guards -> hero/hero", out)
        code, out = run("data", "links", "--game", str(self.root), "--prop", "chance=0.25")
        self.assertEqual(code, 0, out)
        self.assertIn("slime/green-slime drops -> coin/gold chance=0.25", out)
        code, out = run("data", "links", "--game", str(self.root), "--rel", "hunts")
        self.assertEqual(code, 0, out)
        self.assertIn("No links match.", out)


class PairRecords(RootCase):
    """Pair records (relation-model extension slice 1, #838; design §1):
    checked statements about a pair of subjects that are NOT links. A
    link asserts; a pair record records that a pair was checked and what
    the check found, under the claim vocabulary closed in the model —
    absent, unattested, distinct, co-present. The fixture is the starter
    template game (the shipped declarations, `counterpart` among them)
    with a cast shaped like the design's five audit cases, under this
    repo's neutral stand-in names. The acceptance shape: the five
    records store and read back verbatim; planting a `counterpart` link
    between the stepped pair makes `dd check` name the contradiction
    with the `unattested` record; `find_links` returns none of the five.
    """

    FIVE = [
        ("character", "elder", {"with": "lore/void", "claim": "absent",
                                "scope": "the comics and the novel",
                                "note": "No link of any kind; the shared name is the whole connection.",
                                "source": "corpus audit, absence table"}),
        ("character", "stepper", {"with": "character/hauler", "claim": "unattested",
                                  "about_rel": "counterpart",
                                  "note": "Checked the full run; they never meet, merge, or share a scene.",
                                  "source": "corpus audit, counterpart table"}),
        ("character", "hauler", {"with": "character/lookalike", "claim": "distinct",
                                 "about_rel": "counterpart",
                                 "note": "Same face in the records, two different people.",
                                 "source": "corpus audit, counterpart table"}),
        ("character", "stepper", {"with": "npc/officer", "claim": "co-present",
                                  "scope": "the arrest story",
                                  "note": "Both appear in the arrest story; no relation is asserted by it.",
                                  "source": "the arrest story, p. 3"}),
        ("character", "watcher", {"with": "lore/hauling-company", "claim": "absent",
                                  "note": "Never tied to the company anywhere.",
                                  "source": "corpus audit, absence table"}),
    ]

    def setUp(self):
        from tests.helpers import REPO

        self.root = fresh_game(REPO / "depthdriver" / "templates" / "game")
        cfg = self.root / "depthdriver.toml"
        cfg.write_text(cfg.read_text(encoding="utf-8").replace("{name}", "Pairs"),
                       encoding="utf-8")
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        for type_id, subject_id in (("character", "elder"), ("lore", "void"),
                                    ("character", "stepper"), ("character", "hauler"),
                                    ("character", "lookalike"), ("npc", "officer"),
                                    ("character", "watcher"), ("lore", "hauling-company")):
            self.store.create(type_id, subject_id.replace("-", " ").title(), subject_id)
        self.backend = Backend(self.game)

    def add_five(self):
        for type_id, subject_id, record in self.FIVE:
            add_pair_record(self.store, type_id, subject_id, dict(record))

    def write_records(self, sid, records):
        doc = self.store.load(sid)
        doc["pair_records"] = records
        self.store.save(doc, propagate=False)

    def mcp(self, name, args=None, write=False):
        from tests.helpers import mcp_route

        name, args = mcp_route(name, args)
        req = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
               "params": {"name": name, "arguments": args or {}}}
        out = io.StringIO()
        serve(self.backend, write=write, inp=io.StringIO(json.dumps(req) + "\n"), out=out)
        row = json.loads(out.getvalue().splitlines()[0])
        if "error" in row:
            return {"error": row["error"]}
        content = row["result"]["content"]
        if row["result"].get("isError"):
            return {"isError": True, "text": content[0]["text"]}
        return json.loads(content[0]["text"])

    def test_the_five_records_store_and_read_back_verbatim(self):
        self.add_five()
        held: dict[str, list[dict]] = {}
        for _type_id, subject_id, record in self.FIVE:
            held.setdefault(subject_id, []).append(record)
        for subject_id, records in held.items():
            doc = self.store.load(subject_id)
            self.assertEqual(doc["pair_records"], records, subject_id)
            self.assertEqual(doc["links"], [], "a pair record is never stored as a link")
        rows = find_pair_records(self.store)
        self.assertEqual(len(rows), 5)
        by_pair = {(r["from"]["id"], r["with"]["id"]): r for r in rows}
        for _type_id, subject_id, record in self.FIVE:
            row = by_pair[(subject_id, record["with"].split("/")[1])]
            self.assertEqual(row["claim"], record["claim"])
            self.assertEqual(row["about_rel"], record.get("about_rel"))
            self.assertEqual(row["scope"], record.get("scope"))
            self.assertEqual(row["note"], record.get("note"))
            self.assertEqual(row["source"], record.get("source"))
            self.assertEqual((row["from"]["type"], row["with"]["type"]),
                             (_type_id, record["with"].split("/")[0]))

    def test_export_carries_all_five_pair_records_beside_links(self):
        self.add_five()
        doc = export_data(self.store)
        exported = {s["id"]: s for s in doc["subjects"]}
        held: dict[str, list[dict]] = {}
        for _type_id, subject_id, record in self.FIVE:
            held.setdefault(subject_id, []).append(record)
        for subject_id, records in held.items():
            self.assertEqual(exported[subject_id]["pair_records"], records, subject_id)
            self.assertEqual(exported[subject_id]["links"], [],
                             "a pair record exports beside links, never inside them")
        self.assertEqual(sum(len(s["pair_records"]) for s in doc["subjects"]), 5,
                         "five pair records in the store are five in the export")
        path, written = write_data_export(self.store)
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), written)
        self.assertEqual(export_problems(self.store), [])

    def test_the_clean_fixture_sweeps_clean(self):
        from depthdriver.core.check import run_check

        self.add_five()
        self.assertEqual(stored_pair_fit(self.store), ([], []))
        result = run_check(self.game, "test")
        self.assertFalse(any("pair record" in p for p in result["problems"]), result["problems"])
        self.assertFalse(any("pair record" in n for n in result["notes"]), result["notes"])

    def test_find_links_never_returns_a_pair_record(self):
        self.add_five()
        self.assertEqual(find_links(self.store), [])
        self.assertEqual(find_links(self.store, rel="counterpart"), [])
        add_link(self.store, "character", "stepper", "counterpart", "character/hauler")
        rows = find_links(self.store)
        self.assertEqual([(r["from"]["id"], r["rel"], r["to"]["id"]) for r in rows],
                         [("stepper", "counterpart", "hauler")],
                         "the one real link, and none of the five records beside it")

    def test_a_planted_link_makes_check_name_the_contradiction(self):
        from depthdriver.core.check import run_check

        self.add_five()
        add_link(self.store, "character", "stepper", "counterpart", "character/hauler")
        problems, _ = stored_pair_fit(self.store)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("'counterpart' is unattested between character/stepper and "
                      "character/hauler", problems[0])
        self.assertIn("a 'counterpart' link asserts it", problems[0])
        result = run_check(self.game, "test")
        self.assertTrue(any("unattested" in p and "counterpart" in p
                            for p in result["problems"]), result["problems"])
        # Neither record is trumped: both still stand after the sweep.
        self.assertEqual(len(self.store.load("stepper")["pair_records"]), 2)
        self.assertEqual(len(find_links(self.store, rel="counterpart")), 1)

    def test_an_absent_record_contradicts_a_link_in_either_direction(self):
        self.add_five()
        add_link(self.store, "lore", "void", "describes", "character/elder")
        problems, _ = stored_pair_fit(self.store)
        self.assertTrue(any("absent" in p and "describes" in p and "elder" in p
                            for p in problems), problems)

    def test_co_present_never_contradicts_a_link(self):
        self.add_five()
        add_link(self.store, "character", "stepper", "counterpart", "npc/officer")
        problems, _ = stored_pair_fit(self.store)
        self.assertEqual(problems, [], problems)

    def test_write_refusals_are_plain_words(self):
        with self.assertRaisesRegex(ValueError, "must be one of absent, unattested, distinct, co-present"):
            add_pair_record(self.store, "character", "stepper",
                            {"with": "character/hauler", "claim": "counterpart"})
        with self.assertRaisesRegex(ValueError, "not declared in relations.yaml"):
            add_pair_record(self.store, "character", "stepper",
                            {"with": "character/hauler", "claim": "unattested", "about_rel": "owes"})
        with self.assertRaisesRegex(ValueError, "two different subjects"):
            add_pair_record(self.store, "character", "stepper",
                            {"with": "character/stepper", "claim": "absent"})
        with self.assertRaisesRegex(ValueError, "no field 'mood'"):
            add_pair_record(self.store, "character", "stepper",
                            {"with": "character/hauler", "claim": "absent", "mood": "calm"})
        with self.assertRaises(ValueError):
            add_pair_record(self.store, "character", "stepper",
                            {"with": "character/ghost", "claim": "absent"})
        self.assertEqual(self.store.load("stepper")["pair_records"], [],
                         "a refused write stores nothing")

    def test_recording_the_same_check_twice_changes_nothing(self):
        record = {"with": "character/hauler", "claim": "unattested", "about_rel": "counterpart",
                  "note": "checked", "source": "audit"}
        add_pair_record(self.store, "character", "stepper", dict(record))
        add_pair_record(self.store, "character", "stepper", dict(record))
        self.assertEqual(self.store.load("stepper")["pair_records"], [record])
        with self.assertRaisesRegex(ValueError, "with different words"):
            add_pair_record(self.store, "character", "stepper",
                            {**record, "note": "checked again, differently"})

    def test_remove_from_either_side_and_refusals(self):
        self.add_five()
        # Named from the other side: the record lives on stepper's record.
        remove_pair_record(self.store, "character", "hauler", "character/stepper",
                           claim="unattested")
        self.assertEqual([r["claim"] for r in self.store.load("stepper")["pair_records"]],
                         ["co-present"])
        with self.assertRaisesRegex(ValueError, "holds no unattested pair record"):
            remove_pair_record(self.store, "character", "hauler", "character/stepper",
                               claim="unattested")
        # A pair holding several records refuses without a claim, naming them.
        add_pair_record(self.store, "character", "stepper",
                        {"with": "npc/officer", "claim": "absent", "scope": "the novels"})
        with self.assertRaisesRegex(ValueError, "say which claim"):
            remove_pair_record(self.store, "character", "stepper", "npc/officer")
        remove_pair_record(self.store, "character", "stepper", "npc/officer", claim="absent")
        self.assertEqual([r["claim"] for r in self.store.load("stepper")["pair_records"]],
                         ["co-present"])

    def test_find_pair_records_filters_compose(self):
        self.add_five()
        keys = [(r["from"]["id"], r["with"]["id"], r["claim"])
                for r in find_pair_records(self.store)]
        self.assertEqual(len(keys), 5)
        self.assertEqual([(r["from"]["id"], r["with"]["id"])
                          for r in find_pair_records(self.store, claim="absent")],
                         [("elder", "void"), ("watcher", "hauling-company")])
        self.assertEqual([(r["from"]["id"], r["with"]["id"])
                          for r in find_pair_records(self.store, about_rel="counterpart")],
                         [("hauler", "lookalike"), ("stepper", "hauler")])
        self.assertEqual(len(find_pair_records(self.store, from_ref="character/stepper")), 2)
        self.assertEqual(len(find_pair_records(self.store, with_ref="character/hauler")), 1)
        forward = find_pair_records(self.store, pair="character/stepper,character/hauler")
        backward = find_pair_records(self.store, pair="character/hauler,character/stepper")
        self.assertEqual(forward, backward)
        self.assertEqual([(r["from"]["id"], r["claim"]) for r in forward],
                         [("stepper", "unattested")])
        with self.assertRaisesRegex(ValueError, "two subjects"):
            find_pair_records(self.store, pair="character/stepper")

    def test_graph_carries_records_under_their_own_key(self):
        self.add_five()
        seen = graph(self.store, "character", "hauler")
        self.assertEqual(seen["neighbours"], [])
        self.assertEqual([(r["direction"], r["claim"]) for r in seen["pair_records"]],
                         [("in", "unattested"), ("out", "distinct")])
        self.assertEqual(seen["pair_records"][0]["from"]["id"], "stepper")
        self.assertEqual(seen["pair_records"][1]["with"]["id"], "lookalike")

    def test_the_sweep_names_hand_edited_misfits(self):
        self.write_records("stepper", [
            {"with": "character/hauler", "claim": "banana"},
            {"with": "character/ghost", "claim": "absent"},
            {"with": "character/lookalike", "claim": "unattested", "about_rel": "owes"},
            {"with": "hauler", "claim": "absent"},
        ])
        problems, _ = stored_pair_fit(self.store)
        self.assertTrue(any("claims 'banana'" in p and "must be one of" in p for p in problems),
                        problems)
        self.assertTrue(any("ghost" in p and "not there" in p for p in problems), problems)
        self.assertTrue(any("'owes'" in p and "not declared" in p for p in problems), problems)
        self.assertTrue(any("'hauler'" in p and "type/id" in p for p in problems), problems)

    def test_differing_claims_about_one_pair_are_a_note(self):
        self.add_five()
        add_pair_record(self.store, "character", "stepper",
                        {"with": "npc/officer", "claim": "absent", "scope": "the novels",
                         "note": "No relation anywhere in the novels.", "source": "audit"})
        problems, notes = stored_pair_fit(self.store)
        self.assertEqual(problems, [], problems)
        self.assertEqual(len(notes), 1, notes)
        self.assertIn("absent and co-present", notes[0])
        self.assertIn("officer", notes[0])

    def test_cli_and_mcp_answer_the_same_on_the_same_store(self):
        self.add_five()
        code, out = run("data", "pairs", "--game", str(self.root), "--json")
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)["pairs"], find_pair_records(self.store))
        via_mcp = self.mcp("pairs", {})
        self.assertEqual(via_mcp["pairs"], find_pair_records(self.store))
        self.assertEqual(via_mcp["total"], 5)
        code, out = run("data", "pairs", "--game", str(self.root), "--claim", "absent")
        self.assertEqual(code, 0, out)
        self.assertIn("character/elder absent — lore/void", out)
        self.assertNotIn("unattested", out)
        code, out = run("data", "links", "--game", str(self.root), "--json")
        self.assertEqual(json.loads(out)["links"], [], "the links read stays links only")

    def test_mcp_pair_writes_through_the_same_layer(self):
        refused = self.mcp("pair", {"type": "character", "id": "stepper",
                                    "target": "character/hauler", "claim": "sideways"}, write=True)
        self.assertIn("must be one of absent, unattested, distinct, co-present", refused["text"])
        doc = self.mcp("pair", {"type": "character", "id": "stepper", "target": "character/hauler",
                                "claim": "unattested", "about_rel": "counterpart",
                                "note": "checked", "source": "audit"}, write=True)
        self.assertEqual(doc["pair_records"], [{"with": "character/hauler", "claim": "unattested",
                                                "about_rel": "counterpart", "note": "checked",
                                                "source": "audit"}])
        removed = self.mcp("pair_remove", {"type": "character", "id": "hauler",
                                           "target": "character/stepper", "claim": "unattested"},
                           write=True)
        self.assertEqual(removed["id"], "hauler",
                         "the removal answers with the named subject's record")
        self.assertEqual(self.store.load("stepper")["pair_records"], [])

    def test_cli_pair_round_trip_and_get_shows_the_section(self):
        code, out = run("data", "pair", "--game", str(self.root), "character/stepper",
                        "character/hauler", "--claim", "unattested", "--about-rel", "counterpart",
                        "--note", "checked", "--source", "audit")
        self.assertEqual(code, 0, out)
        self.assertIn("recorded checked pair", out)
        code, out = run("data", "get", "--game", str(self.root), "character/stepper")
        self.assertEqual(code, 0, out)
        self.assertIn("Checked pairs — no link:", out)
        self.assertIn("unattested — character/hauler", out)
        code, out = run("data", "pair-remove", "--game", str(self.root), "character/stepper",
                        "character/hauler", "--claim", "unattested")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.store.load("stepper")["pair_records"], [])

    def test_the_studio_payload_carries_the_records_beside_the_links(self):
        self.add_five()
        payload = self.backend.show("stepper")
        self.assertEqual(payload["links"], [])
        self.assertEqual([(r["direction"], r["claim"]) for r in payload["pair_records"]],
                         [("out", "unattested"), ("out", "co-present")])
        payload = self.backend.show("hauler")
        self.assertEqual([(r["direction"], r["claim"]) for r in payload["pair_records"]],
                         [("in", "unattested"), ("out", "distinct")])


class AboutQualifier(GameCase):
    """The `about` qualifier (relation-model extension slice 2, #839;
    design §2): a link may name a third subject it is about — its subject
    matter, never an end of it. The reporter's shape drives the fixture:
    one herald links to one captain about three different subjects, and
    the three are three links, because `about` is part of link identity.
    Names are this repo's neutral stand-ins throughout."""

    RELATIONS = """schema: dd.relations/1
relations:
- id: reports
  from: [hero]
  to: [hero]
  inverse: reported_to
  props:
    note: text
    source: text
- {id: related, from: [hero], to: [hero], inverse: related, props: {note: text}}
- {id: carries, from: [hero], to: [coin], inverse: carried_by, max: 1}
"""

    def setUp(self):
        super().setUp()
        (Path(self.root) / "depthdriver" / "relations.yaml").write_text(self.RELATIONS)
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        for subject_id in ("herald", "captain", "scout", "lookout", "prisoner"):
            self.store.create("hero", subject_id.title(), subject_id)
        self.store.create("coin", "Gold", "gold")
        self.store.create("coin", "Silver", "silver")

    def report(self, about, note="a report"):
        return add_link(self.store, "hero", "herald", "reports", "hero/captain",
                        {"note": note}, about=f"hero/{about}")

    def test_three_reports_about_three_subjects_are_three_links(self):
        self.report("scout", "the scout came back late")
        self.report("lookout", "the lookout saw nothing")
        doc = self.report("prisoner", "the prisoner asked for water")
        self.assertEqual(
            [(l["rel"], l["id"], l.get("about")) for l in doc["links"]],
            [("reports", "captain", "hero/scout"), ("reports", "captain", "hero/lookout"),
             ("reports", "captain", "hero/prisoner")])
        rows = find_links(self.store, rel="reports", from_ref="hero/herald")
        self.assertEqual([r["about"]["id"] for r in rows], ["lookout", "prisoner", "scout"])
        self.assertEqual(rows[0]["props"], {"note": "the lookout saw nothing"},
                         "about rides beside the props, never among them")

    def test_the_same_about_link_twice_changes_nothing_and_restated_refuses(self):
        self.report("scout")
        doc = self.report("scout")
        self.assertEqual(len(doc["links"]), 1)
        with self.assertRaisesRegex(ValueError, "already links reports to captain about hero/scout "
                                                r"\(with different values\)"):
            self.report("scout", "a different report")
        # and the unqualified link is a different link again, not a restatement
        doc = add_link(self.store, "hero", "herald", "reports", "hero/captain", {"note": "in person"})
        self.assertEqual(len(doc["links"]), 2)

    def test_about_refusals_are_plain_words(self):
        with self.assertRaisesRegex(ValueError, "a link cannot be about hero/captain: that is the "
                                                "subject it points at"):
            self.report("captain")
        with self.assertRaisesRegex(ValueError, "a link cannot be about hero/herald: that is the "
                                                "subject holding it"):
            self.report("herald")
        with self.assertRaisesRegex(ValueError, "no subject"):
            add_link(self.store, "hero", "herald", "reports", "hero/captain",
                     about="hero/nobody")
        with self.assertRaisesRegex(ValueError, "say what the link is about, as type/id"):
            add_link(self.store, "hero", "herald", "reports", "hero/captain", about="scout")
        with self.assertRaisesRegex(ValueError, "unknown type 'dragon'"):
            add_link(self.store, "hero", "herald", "reports", "hero/captain",
                     about="dragon/scout")
        self.store.create("slime", "Green Slime", "green-slime")
        with self.assertRaisesRegex(ValueError, "is a slime, not a hero"):
            add_link(self.store, "hero", "herald", "reports", "hero/captain",
                     about="hero/green-slime")
        self.assertEqual(self.store.load("herald")["links"], [], "a refused link writes nothing")

    def test_about_is_not_a_prop(self):
        with self.assertRaisesRegex(ValueError, "link prop 'about' clashes with the link field "
                                                "of the same name"):
            add_link(self.store, "hero", "herald", "reports", "hero/captain",
                     {"about": "hero/scout"})
        self.report("scout")
        self.assertEqual(find_links(self.store, prop="about"), [],
                         "a prop query never matches the qualifier")
        self.assertEqual(stored_link_fit(self.store), ([], []),
                         "a declared relation sweeps an about link clean: no 'has no prop' problem")

    def test_about_links_count_toward_max(self):
        add_link(self.store, "hero", "herald", "carries", "coin/gold", about="hero/scout")
        with self.assertRaisesRegex(ValueError, "already has 1 carries"):
            add_link(self.store, "hero", "herald", "carries", "coin/silver", about="hero/lookout")

    def test_a_symmetric_about_link_is_the_one_link_from_both_sides(self):
        add_link(self.store, "hero", "herald", "related", "hero/captain",
                 {"note": "kin"}, about="hero/scout")
        doc = add_link(self.store, "hero", "captain", "related", "hero/herald",
                       {"note": "kin"}, about="hero/scout")
        self.assertEqual(doc["links"], [], "adding it back stores no second copy")
        with self.assertRaisesRegex(ValueError, "already links related to herald about hero/scout"):
            add_link(self.store, "hero", "captain", "related", "hero/herald",
                     {"note": "not kin"}, about="hero/scout")
        out = graph(self.store, "hero", "herald")
        self.assertEqual([(n["id"], n["about"]["id"]) for n in out["neighbours"]],
                         [("captain", "scout")])
        back = graph(self.store, "hero", "captain")
        self.assertEqual([(n["id"], n["direction"], n["about"]["id"]) for n in back["neighbours"]],
                         [("herald", "in", "scout")])

    def test_remove_and_update_name_the_link_by_its_about(self):
        self.report("scout", "first wording")
        self.report("lookout")
        self.report("prisoner")
        with self.assertRaisesRegex(ValueError, "say which link to update, with about"):
            update_link(self.store, "hero", "herald", "reports", "hero/captain",
                        {"note": "corrected"})
        doc = update_link(self.store, "hero", "herald", "reports", "hero/captain",
                          {"note": "corrected"}, about="hero/scout")
        scout = next(l for l in doc["links"] if l.get("about") == "hero/scout")
        self.assertEqual(scout["note"], "corrected")
        self.assertEqual(scout["about"], "hero/scout", "an update preserves the qualifier")
        with self.assertRaisesRegex(ValueError, "say which link to remove, with about"):
            remove_link(self.store, "hero", "herald", "reports", "hero/captain")
        doc = remove_link(self.store, "hero", "herald", "reports", "hero/captain",
                          about="hero/lookout")
        self.assertEqual(sorted(l["about"] for l in doc["links"]),
                         ["hero/prisoner", "hero/scout"], "only the named link goes")
        with self.assertRaisesRegex(ValueError, "does not link reports to captain about hero/lookout"):
            remove_link(self.store, "hero", "herald", "reports", "hero/captain",
                        about="hero/lookout")

    def test_the_qualifier_pass_names_hand_edits(self):
        def plant(about):
            doc = self.store.load("herald")
            doc["links"] = [{"rel": "reports", "id": "captain", "about": about}]
            self.store.save(doc, propagate=False)

        plant("hero/nobody")
        problems, notes = stored_qualifier_fit(self.store)
        self.assertEqual(notes, [])
        self.assertTrue(any("is about hero/nobody, which is not there" in p for p in problems),
                        problems)
        plant("hero/captain")
        problems, _ = stored_qualifier_fit(self.store)
        self.assertTrue(any("is about hero/captain — 'about' names a third subject, "
                            "not the one the link points at" in p for p in problems), problems)
        plant("hero/herald")
        problems, _ = stored_qualifier_fit(self.store)
        self.assertTrue(any("not the one holding the link" in p for p in problems), problems)
        plant("scout")
        problems, _ = stored_qualifier_fit(self.store)
        self.assertTrue(any("'about' must name a subject as type/id" in p for p in problems),
                        problems)
        plant("hero/scout")
        self.assertEqual(stored_qualifier_fit(self.store), ([], []))

    def test_a_declared_prop_named_for_a_qualifier_is_a_check_problem(self):
        (Path(self.root) / "depthdriver" / "relations.yaml").write_text(
            "schema: dd.relations/1\nrelations:\n"
            "- {id: reports, from: [hero], to: [hero], inverse: reported_to,"
            " props: {about: text, note: text}}\n")
        game = load_game(self.root)
        store = Store(game, Layout.real(game))
        problems, _ = stored_link_fit(store)
        self.assertIn("prop 'about' on relation 'reports' clashes with the link field "
                      "of the same name", problems)

    def test_graph_states_about_and_subject_of_apart(self):
        self.report("scout")
        add_link(self.store, "hero", "captain", "reports", "hero/scout", {"note": "in person"})
        out = graph(self.store, "hero", "herald")
        self.assertEqual([(n["rel"], n["id"], n["about"]["id"]) for n in out["neighbours"]],
                         [("reports", "captain", "scout")])
        scout = graph(self.store, "hero", "scout")
        self.assertEqual([(n["id"], n["direction"]) for n in scout["neighbours"]],
                         [("captain", "in")],
                         "the plain link to the scout is a neighbour; the report about her is not")
        self.assertEqual([(r["from"]["id"], r["rel"], r["to"]["id"]) for r in scout["subject_of"]],
                         [("herald", "reports", "captain")])


class AboutAcceptance(RootCase):
    """The design's §2.4 acceptance, on a starter-shaped game with this
    repo's neutral stand-in names: a commander's order to a courier about
    a captive, and two reporters to one captain about one scout."""

    def setUp(self):
        from tests.helpers import REPO

        self.root = fresh_game(REPO / "depthdriver" / "templates" / "game")
        cfg = self.root / "depthdriver.toml"
        cfg.write_text(cfg.read_text(encoding="utf-8").replace("{name}", "About"),
                       encoding="utf-8")
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        for type_id, subject_id in (("character", "herald"), ("character", "elder"),
                                    ("character", "captain"), ("character", "scout"),
                                    ("character", "captive"), ("character", "courier"),
                                    ("boss", "commander")):
            self.store.create(type_id, subject_id.title(), subject_id)
        add_link(self.store, "boss", "commander", "dispatches", "character/courier",
                 {"note": "by radio, never to her"}, about="character/captive")
        add_link(self.store, "character", "herald", "dispatches", "character/captain",
                 {"note": "the evening report"}, about="character/scout")
        add_link(self.store, "character", "elder", "dispatches", "character/captain",
                 {"note": "the morning report"}, about="character/scout")
        add_link(self.store, "character", "captain", "protects", "character/scout",
                 {"stance": ["dutiful"]})
        self.backend = Backend(self.game)

    def triples(self, rows):
        return [(r["from"]["id"], r["rel"], r["to"]["id"]) for r in rows]

    def test_the_acceptance_queries(self):
        rows = find_links(self.store, rel="dispatches", about_ref="character/captive")
        self.assertEqual(self.triples(rows), [("commander", "dispatches", "courier")],
                         "exactly the commander's order to the courier")
        rows = find_links(self.store, about_ref="character/scout")
        self.assertEqual(self.triples(rows), [("elder", "dispatches", "captain"),
                                              ("herald", "dispatches", "captain")])
        self.assertTrue(all(r["to"]["id"] != "scout" for r in rows),
                        "no link to the scout answers a mention query about her")
        self.assertEqual([r["about"]["name"] for r in rows], ["Scout", "Scout"])
        rows = find_links(self.store, to_ref="character/scout")
        self.assertEqual(self.triples(rows), [("captain", "protects", "scout")],
                         "the link pointing at her is a different query's answer")

    def mcp(self, name, args=None, write=False):
        from tests.helpers import mcp_route

        name, args = mcp_route(name, args)
        req = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
               "params": {"name": name, "arguments": args or {}}}
        out = io.StringIO()
        serve(self.backend, write=write, inp=io.StringIO(json.dumps(req) + "\n"), out=out)
        row = json.loads(out.getvalue().splitlines()[0])
        if "error" in row:
            return {"error": row["error"]}
        content = row["result"]["content"]
        if row["result"].get("isError"):
            return {"isError": True, "text": content[0]["text"]}
        return json.loads(content[0]["text"])

    def test_cli_and_mcp_answer_the_same(self):
        code, out = run("data", "links", "--game", str(self.root),
                        "--about", "character/scout", "--json")
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)["links"],
                         find_links(self.store, about_ref="character/scout"))
        code, out = run("data", "links", "--game", str(self.root), "--about", "character/scout")
        self.assertEqual(code, 0, out)
        self.assertIn("character/herald dispatches -> character/captain about character/scout", out)
        via_mcp = self.mcp("links", {"about": "character/scout"})
        self.assertEqual(via_mcp["links"], find_links(self.store, about_ref="character/scout"))
        code, out = run("data", "link", "--game", str(self.root), "character/courier",
                        "dispatches", "character/captain", "--about", "character/captive")
        self.assertEqual(code, 0, out)
        self.assertIn("linked character/courier dispatches -> character/captain "
                      "about character/captive", out)
        self.assertEqual(self.triples(find_links(self.store, about_ref="character/captive")),
                         [("commander", "dispatches", "courier"),
                          ("courier", "dispatches", "captain")])
        made = self.mcp("link", {"type": "character", "id": "elder", "rel": "dispatches",
                                 "target": "character/courier", "about": "character/captive",
                                 "props": {"note": "relayed"}}, write=True)
        self.assertIn({"rel": "dispatches", "id": "courier", "about": "character/captive",
                       "note": "relayed"}, made["links"])

    def test_the_studio_payload_carries_about_and_subject_of(self):
        payload = self.backend.show("herald")
        rows = [l for l in payload["links"] if l["id"] == "captain"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["about"], {"id": "scout", "type": "character", "name": "Scout"})
        scout = self.backend.show("scout")
        self.assertEqual([(r["from"]["id"], r["rel"], r["to"]["id"]) for r in scout["subject_of"]],
                         [("elder", "dispatches", "captain"),
                          ("herald", "dispatches", "captain")])
        self.assertEqual([(l["rel"], l["id"]) for l in scout["links"]],
                         [("protected_by", "captain")],
                         "her page's links are the real link to her, stated by its inverse side")

    def test_check_names_a_hand_edited_about(self):
        from depthdriver.core.check import run_check

        doc = self.store.load("herald")
        doc["links"] = [{"rel": "dispatches", "id": "captain", "about": "character/captain"}]
        self.store.save(doc, propagate=False)
        result = run_check(self.game, "test")
        self.assertTrue(any("is about character/captain" in p and "third subject" in p
                            for p in result["problems"]), result["problems"])


class PhasedLinks(GameCase):
    """The `phase` qualifier (relation-model extension slice 3, #840;
    design §3): a pair whose state changed over time stores one link
    per phase — each an ordinary link with its own relation, stance,
    note and source — carrying `phase: {seq, scope?}`. The pair's
    phased links share one sequence; the latest phase is the pair's
    present state. Names are this repo's neutral stand-ins throughout."""

    RELATIONS = """schema: dd.relations/1
relations:
- id: watches
  from: [hero]
  to: [hero]
  inverse: watched_by
  props:
    stance: {kind: choice, values: [hostile, dutiful], many: true}
    note: text
    source: text
- id: serves
  from: [hero]
  to: [hero]
  inverse: served_by
  props:
    stance: {kind: choice, values: [hostile, dutiful], many: true}
    note: text
    source: text
- {id: related, from: [hero], to: [hero], inverse: related, props: {note: text}}
- {id: carries, from: [hero], to: [coin], inverse: carried_by, max: 1}
"""

    def setUp(self):
        super().setUp()
        (Path(self.root) / "depthdriver" / "relations.yaml").write_text(self.RELATIONS)
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        for subject_id in ("elder", "stepper", "hauler"):
            self.store.create("hero", subject_id.title(), subject_id)
        self.store.create("coin", "Gold", "gold")
        self.store.create("coin", "Silver", "silver")

    def arc(self):
        add_link(self.store, "hero", "elder", "watches", "hero/stepper",
                 {"stance": ["hostile"], "note": "at first"},
                 phase={"seq": 1, "scope": "the early chapters"})
        return add_link(self.store, "hero", "elder", "serves", "hero/stepper",
                        {"stance": ["dutiful"], "note": "later"},
                        phase={"seq": 2, "scope": "the later chapters"})

    def test_two_phases_with_a_verb_change_are_two_links(self):
        doc = self.arc()
        self.assertEqual(doc["links"], [
            {"rel": "watches", "id": "stepper",
             "phase": {"seq": 1, "scope": "the early chapters"},
             "stance": ["hostile"], "note": "at first"},
            {"rel": "serves", "id": "stepper",
             "phase": {"seq": 2, "scope": "the later chapters"},
             "stance": ["dutiful"], "note": "later"}],
            "each phase is its own link, its verb and stance its own")
        rows = find_links(self.store, from_ref="hero/elder", to_ref="hero/stepper")
        self.assertEqual([(r["rel"], r["phase"]["seq"]) for r in rows],
                         [("watches", 1), ("serves", 2)],
                         "a pair's phases read in seq order, not relation order")
        self.assertEqual(rows[0]["props"], {"stance": ["hostile"], "note": "at first"},
                         "phase rides beside the props, never among them")

    def test_the_current_readings(self):
        self.arc()
        add_link(self.store, "hero", "elder", "watches", "hero/hauler",
                 {"stance": ["dutiful"], "note": "no arc, just standing"})
        pair = dict(from_ref="hero/elder", to_ref="hero/stepper")
        self.assertEqual([r["rel"] for r in find_links(self.store, phase="current", **pair)],
                         ["serves"], "only the latest phase holds now")
        self.assertEqual(find_links(self.store, rel="watches", phase="current",
                                    to_ref="hero/stepper"), [],
                         "the superseded phase does not answer even under its own relation")
        self.assertEqual([(r["to"]["id"], r["phase"]) for r in
                          find_links(self.store, rel="watches", phase="current")],
                         [("hauler", None)],
                         "across all pairs, the only current watches is the standing one")
        self.assertEqual(sorted(r["rel"] for r in find_links(self.store, phase="current")),
                         ["serves", "watches"],
                         "standing links always answer a current query")
        self.assertEqual([(r["rel"], r["phase"]["seq"])
                          for r in find_links(self.store, phase="phased")],
                         [("watches", 1), ("serves", 2)])
        self.assertEqual([r["rel"] for r in find_links(self.store, phase=1)], ["watches"])
        self.assertEqual(len(find_links(self.store, phase="any")), 3)
        self.assertEqual(len(find_links(self.store)), 3, "unstated is any, as it always was")
        with self.assertRaisesRegex(ValueError, "phase must be 'any', 'phased', 'current' "
                                                "or a phase number"):
            find_links(self.store, phase="earliest")

    def test_the_same_phase_twice_changes_nothing_and_restated_refuses(self):
        self.arc()
        doc = add_link(self.store, "hero", "elder", "watches", "hero/stepper",
                       {"stance": ["hostile"], "note": "at first"},
                       phase={"seq": 1, "scope": "the early chapters"})
        self.assertEqual(len(doc["links"]), 2, "the same phase stated again is the same link")
        with self.assertRaisesRegex(ValueError, r"already links watches to stepper "
                                                r"\(phase 1\) \(with different values\)"):
            add_link(self.store, "hero", "elder", "watches", "hero/stepper",
                     {"stance": ["hostile"], "note": "a different telling"},
                     phase={"seq": 1, "scope": "the early chapters"})

    def test_one_sequence_per_pair(self):
        self.arc()
        with self.assertRaisesRegex(ValueError, "elder and stepper already have a phase 2 "
                                                r"\(serves\); phases of a pair share "
                                                "one sequence"):
            add_link(self.store, "hero", "elder", "watches", "hero/stepper",
                     {"note": "a second second phase"}, phase={"seq": 2})
        with self.assertRaisesRegex(ValueError, "already have a phase 2"):
            add_link(self.store, "hero", "stepper", "watches", "hero/elder",
                     {"note": "from the other side"}, phase={"seq": 2})
        doc = add_link(self.store, "hero", "stepper", "watches", "hero/elder",
                       {"note": "the next chapter, told back"}, phase={"seq": 3})
        self.assertEqual(doc["links"][0]["phase"], {"seq": 3},
                         "a new seq from the other record extends the pair's one sequence")

    def test_phase_refusals_are_plain_words(self):
        def attempt(phase):
            return add_link(self.store, "hero", "elder", "watches", "hero/stepper",
                            {"note": "x"}, phase=phase)

        with self.assertRaisesRegex(ValueError, "a phase's seq must be a positive whole number"):
            attempt({"seq": 0})
        with self.assertRaisesRegex(ValueError, "a phase's seq must be a positive whole number"):
            attempt({"seq": "1"})
        with self.assertRaisesRegex(ValueError, "a phase's seq must be a positive whole number"):
            attempt({"seq": True})
        with self.assertRaisesRegex(ValueError, "a phase's seq must be a positive whole number"):
            attempt({"scope": "the early chapters"})
        with self.assertRaisesRegex(ValueError, "a phase's scope must be words"):
            attempt({"seq": 1, "scope": 3})
        with self.assertRaisesRegex(ValueError, "a phase has no field 'span'"):
            attempt({"seq": 1, "span": "the early chapters"})
        with self.assertRaisesRegex(ValueError, "a link's phase must be an object"):
            attempt("first")
        with self.assertRaisesRegex(ValueError, "link prop 'phase' clashes with the link "
                                                "field of the same name"):
            add_link(self.store, "hero", "elder", "watches", "hero/stepper",
                     {"phase": {"seq": 1}})
        self.assertEqual(self.store.load("elder")["links"], [], "a refused link writes nothing")

    def test_phases_count_toward_max(self):
        add_link(self.store, "hero", "elder", "carries", "coin/gold", phase={"seq": 1})
        with self.assertRaisesRegex(ValueError, "already has 1 carries"):
            add_link(self.store, "hero", "elder", "carries", "coin/silver", phase={"seq": 2})

    def test_a_symmetric_phased_link_is_the_one_link_from_both_sides(self):
        add_link(self.store, "hero", "elder", "related", "hero/stepper",
                 {"note": "bound"}, phase={"seq": 1, "scope": "the first telling"})
        doc = add_link(self.store, "hero", "stepper", "related", "hero/elder",
                       {"note": "bound"}, phase={"seq": 1, "scope": "the first telling"})
        self.assertEqual(doc["links"], [], "adding it back stores no second copy")
        out = graph(self.store, "hero", "elder")
        self.assertEqual([(n["id"], n["phase"]["seq"]) for n in out["neighbours"]],
                         [("stepper", 1)])
        back = graph(self.store, "hero", "stepper")
        self.assertEqual([(n["id"], n["direction"], n["phase"]["seq"])
                          for n in back["neighbours"]], [("elder", "in", 1)])

    def test_remove_and_update_name_the_link_by_its_phase(self):
        add_link(self.store, "hero", "elder", "watches", "hero/stepper",
                 {"note": "first"}, phase={"seq": 1})
        add_link(self.store, "hero", "elder", "watches", "hero/stepper",
                 {"note": "third"}, phase={"seq": 3})
        with self.assertRaisesRegex(ValueError, r"at more than one place in its phases "
                                                r"\(1, 3\)"):
            update_link(self.store, "hero", "elder", "watches", "hero/stepper",
                        {"note": "corrected"})
        doc = update_link(self.store, "hero", "elder", "watches", "hero/stepper",
                          {"note": "corrected"}, phase=3)
        third = next(l for l in doc["links"] if l["phase"]["seq"] == 3)
        self.assertEqual(third["note"], "corrected")
        self.assertEqual(third["phase"], {"seq": 3}, "an update preserves the qualifier")
        with self.assertRaisesRegex(ValueError, "say which link to remove, with phase"):
            remove_link(self.store, "hero", "elder", "watches", "hero/stepper")
        doc = remove_link(self.store, "hero", "elder", "watches", "hero/stepper", phase=1)
        self.assertEqual([l["phase"]["seq"] for l in doc["links"]], [3],
                         "only the named phase goes; the sequence is not renumbered")
        with self.assertRaisesRegex(ValueError, r"does not link watches to stepper \(phase 1\)"):
            remove_link(self.store, "hero", "elder", "watches", "hero/stepper", phase=1)

    def test_graph_states_each_phase_apart(self):
        self.arc()
        out = graph(self.store, "hero", "elder")
        self.assertEqual(sorted((n["rel"], n["phase"]["seq"]) for n in out["neighbours"]),
                         [("serves", 2), ("watches", 1)])
        back = graph(self.store, "hero", "stepper")
        self.assertEqual(sorted((n["rel"], n["phase"]["seq"]) for n in back["neighbours"]),
                         [("served_by", 2), ("watched_by", 1)],
                         "each phase reads from the other side under its inverse")

    def test_the_qualifier_pass_names_hand_edits(self):
        def plant(links, holder="elder"):
            doc = self.store.load(holder)
            doc["links"] = links
            self.store.save(doc, propagate=False)

        plant([{"rel": "watches", "id": "stepper", "phase": {"seq": 0}}])
        problems, _ = stored_qualifier_fit(self.store)
        self.assertTrue(any("a phase's seq must be a positive whole number" in p
                            for p in problems), problems)
        plant([{"rel": "watches", "id": "stepper", "phase": "first"}])
        problems, _ = stored_qualifier_fit(self.store)
        self.assertTrue(any("carries phase 'first'" in p for p in problems), problems)
        plant([{"rel": "watches", "id": "stepper", "phase": {"seq": 1, "span": "x"}}])
        problems, _ = stored_qualifier_fit(self.store)
        self.assertTrue(any("a phase's fields are seq and scope" in p for p in problems),
                        problems)
        plant([{"rel": "watches", "id": "stepper", "phase": {"seq": 2}}])
        plant([{"rel": "watches", "id": "elder", "phase": {"seq": 2}}], holder="stepper")
        problems, _ = stored_qualifier_fit(self.store)
        self.assertTrue(any("two phase 2 links for one pair" in p for p in problems),
                        problems)
        plant([{"rel": "watches", "id": "stepper", "phase": {"seq": 1}},
               {"rel": "serves", "id": "stepper", "phase": {"seq": 3}}])
        plant([], holder="stepper")
        problems, notes = stored_qualifier_fit(self.store)
        self.assertEqual(problems, [])
        self.assertTrue(any("phases run 1, 3 — phase 2 may be missing or may never "
                            "have existed" in n for n in notes), notes)
        plant([{"rel": "watches", "id": "stepper", "phase": {"seq": 1, "scope": "the start"}}])
        self.assertEqual(stored_qualifier_fit(self.store), ([], []))


class PhaseAcceptance(RootCase):
    """The design's §3.4 acceptance on a starter-shaped game with this
    repo's neutral stand-in names: a herald who first guarded the
    captain, then was dispatched by her — and the surfaces answering
    alike: the CLI, the MCP server, and the studio payload."""

    def setUp(self):
        from tests.helpers import REPO

        self.root = fresh_game(REPO / "depthdriver" / "templates" / "game")
        cfg = self.root / "depthdriver.toml"
        cfg.write_text(cfg.read_text(encoding="utf-8").replace("{name}", "Phases"),
                       encoding="utf-8")
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        for subject_id in ("herald", "captain"):
            self.store.create("character", subject_id.title(), subject_id)
        add_link(self.store, "character", "herald", "protects", "character/captain",
                 {"stance": ["dutiful"], "note": "the guard years"},
                 phase={"seq": 1, "scope": "the first telling"})
        add_link(self.store, "character", "herald", "dispatches", "character/captain",
                 {"note": "sent out with her orders"},
                 phase={"seq": 2, "scope": "the second telling"})
        self.backend = Backend(self.game)

    def mcp(self, name, args=None, write=False):
        from tests.helpers import mcp_route

        name, args = mcp_route(name, args)
        req = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
               "params": {"name": name, "arguments": args or {}}}
        out = io.StringIO()
        serve(self.backend, write=write, inp=io.StringIO(json.dumps(req) + "\n"), out=out)
        row = json.loads(out.getvalue().splitlines()[0])
        if "error" in row:
            return {"error": row["error"]}
        content = row["result"]["content"]
        if row["result"].get("isError"):
            return {"isError": True, "text": content[0]["text"]}
        return json.loads(content[0]["text"])

    def test_cli_and_mcp_answer_the_same(self):
        code, out = run("data", "links", "--game", str(self.root),
                        "--phase", "current", "--json")
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)["links"],
                         find_links(self.store, phase="current"))
        self.assertEqual([r["rel"] for r in json.loads(out)["links"]], ["dispatches"],
                         "the current reading across the CLI is the second phase alone")
        code, out = run("data", "links", "--game", str(self.root), "--phase", "phased")
        self.assertEqual(code, 0, out)
        self.assertIn("character/herald protects -> character/captain "
                      "(phase 1: the first telling)", out)
        self.assertIn("character/herald dispatches -> character/captain "
                      "(phase 2: the second telling)", out)
        via_mcp = self.mcp("links", {"phase": "current"})
        self.assertEqual(via_mcp["links"], find_links(self.store, phase="current"))
        code, out = run("data", "link", "--game", str(self.root), "character/captain",
                        "protects", "character/herald", "--phase", "3",
                        "--phase-scope", "the third telling", "--prop", "note=the later guard")
        self.assertEqual(code, 0, out)
        self.assertIn("linked character/captain protects -> character/herald "
                      "(phase 3: the third telling)", out)
        made = self.mcp("link", {"type": "character", "id": "captain", "rel": "dispatches",
                                 "target": "character/herald",
                                 "phase": {"seq": 4, "scope": "the fourth telling"},
                                 "props": {"note": "orders back"}}, write=True)
        self.assertIn({"rel": "dispatches", "id": "herald",
                       "phase": {"seq": 4, "scope": "the fourth telling"},
                       "note": "orders back"}, made["links"])
        code, out = run("data", "link-update", "--game", str(self.root), "character/captain",
                        "protects", "character/herald", "--phase", "3",
                        "--prop", "note=the later guard, corrected")
        self.assertEqual(code, 0, out)
        rows = find_links(self.store, from_ref="character/captain", phase=3)
        self.assertEqual(rows[0]["props"]["note"], "the later guard, corrected")

    def test_the_studio_payload_carries_the_phases(self):
        payload = self.backend.show("herald")
        rows = [l for l in payload["links"] if l["id"] == "captain"]
        self.assertEqual([(l["rel"], l["phase"]["seq"], l["direction"]) for l in rows],
                         [("dispatches", 2, "out"), ("protects", 1, "out")])
        self.assertEqual(rows[0]["phase"]["scope"], "the second telling")
        back = self.backend.show("captain")
        rows = [l for l in back["links"] if l["id"] == "herald"]
        self.assertEqual(sorted((l["phase"]["seq"], l["direction"]) for l in rows),
                         [(1, "in"), (2, "in")],
                         "the other side's page carries the same phases, pointing in")

    def test_check_names_a_gap_and_a_duplicate(self):
        from depthdriver.core.check import run_check

        doc = self.store.load("herald")
        doc["links"].append({"rel": "protects", "id": "captain",
                             "phase": {"seq": 4, "scope": "the fourth telling"}})
        self.store.save(doc, propagate=False)
        result = run_check(self.game, "test")
        self.assertTrue(any("phases run 1, 2, 4 — phase 3 may be missing or may never "
                            "have existed" in n for n in result["notes"]), result["notes"])
        doc["links"].append({"rel": "dispatches", "id": "captain", "phase": {"seq": 4}})
        self.store.save(doc, propagate=False)
        result = run_check(self.game, "test")
        self.assertTrue(any("two phase 4 links for one pair" in p
                            for p in result["problems"]), result["problems"])


class KindEndpoints(GameCase):
    """The kind-endpoint and participation qualifiers (relation-model
    extension slice 4, #841; design §4): an end of a link may name a
    kind rather than the individual, and a link may state that its
    claim is only part of the whole it belongs to. Two fields, kept
    apart — a kind may be a sole cause, an individual a partial one.
    Names are this repo's neutral stand-ins throughout."""

    RELATIONS = """schema: dd.relations/1
relations:
- id: hunts
  from: [hero, slime]
  to: [hero, slime]
  inverse: hunted_by
  props:
    stance: {kind: choice, values: [hostile, dutiful], many: true}
    note: text
    source: text
- {id: related, from: [hero], to: [hero], inverse: related, props: {note: text}}
- {id: carries, from: [hero], to: [coin], inverse: carried_by, max: 1}
"""

    def setUp(self):
        super().setUp()
        (Path(self.root) / "depthdriver" / "relations.yaml").write_text(self.RELATIONS)
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        for type_id, subject_id in (("hero", "sibling"), ("hero", "warden"),
                                    ("slime", "lurker"), ("slime", "prowler")):
            self.store.create(type_id, subject_id.title(), subject_id)
        for subject_id in ("gold", "silver"):
            self.store.create("coin", subject_id.title(), subject_id)

    def ambush(self):
        return add_link(self.store, "slime", "lurker", "hunts", "hero/sibling",
                        {"note": "a mixed ambush; not it alone",
                         "source": "the telling, part 1"},
                        from_kind=True, participation="partial")

    def test_the_corpus_record_stores(self):
        doc = self.ambush()
        self.assertEqual(doc["links"], [
            {"rel": "hunts", "id": "sibling", "from_kind": True,
             "participation": "partial",
             "note": "a mixed ambush; not it alone", "source": "the telling, part 1"}],
            "the kind flag and the partial share ride beside rel and id, "
            "never among the props")

    def test_flags_store_only_when_stated(self):
        doc = add_link(self.store, "slime", "lurker", "hunts", "hero/warden")
        self.assertEqual(doc["links"], [{"rel": "hunts", "id": "warden"}],
                         "an ordinary link stores neither field — absent is the individual")
        doc = add_link(self.store, "hero", "warden", "hunts", "slime/lurker", to_kind=True)
        self.assertEqual(doc["links"], [{"rel": "hunts", "id": "lurker", "to_kind": True}])

    def test_restating_changes_nothing_and_a_changed_share_refuses(self):
        self.ambush()
        doc = self.ambush()
        self.assertEqual(len(doc["links"]), 1, "the same link stated again is the same link")
        with self.assertRaisesRegex(ValueError, r"already links hunts to sibling "
                                                r"\(with different values\)"):
            add_link(self.store, "slime", "lurker", "hunts", "hero/sibling",
                     {"note": "a mixed ambush; not it alone", "source": "the telling, part 1"},
                     from_kind=True)
        with self.assertRaisesRegex(ValueError, "with different values"):
            add_link(self.store, "slime", "lurker", "hunts", "hero/sibling",
                     {"note": "a mixed ambush; not it alone", "source": "the telling, part 1"},
                     participation="partial")

    def test_shape_refusals_are_plain_words(self):
        def attempt(**kwargs):
            return add_link(self.store, "slime", "lurker", "hunts", "hero/sibling",
                            {"note": "x"}, **kwargs)

        with self.assertRaisesRegex(ValueError, "link field 'from_kind' must be true or false"):
            attempt(from_kind="yes")
        with self.assertRaisesRegex(ValueError, "link field 'to_kind' must be true or false"):
            attempt(to_kind=1)
        with self.assertRaisesRegex(ValueError, "a link's participation is 'partial' "
                                                "or unstated"):
            attempt(participation="half")
        with self.assertRaisesRegex(ValueError, "a link's participation is 'partial' "
                                                "or unstated"):
            attempt(participation=50)
        with self.assertRaisesRegex(ValueError, "link prop 'from_kind' clashes with the link "
                                                "field of the same name"):
            add_link(self.store, "slime", "lurker", "hunts", "hero/sibling",
                     {"from_kind": True})
        with self.assertRaisesRegex(ValueError, "link prop 'participation' clashes"):
            add_link(self.store, "slime", "lurker", "hunts", "hero/sibling",
                     {"participation": "partial"})
        self.assertEqual(self.store.load("lurker")["links"], [], "a refused link writes nothing")

    def test_the_qualifiers_compose_with_phase_and_about(self):
        add_link(self.store, "slime", "lurker", "hunts", "hero/sibling",
                 {"note": "its kind, at first"}, phase={"seq": 1},
                 from_kind=True, participation="partial")
        add_link(self.store, "slime", "lurker", "hunts", "hero/sibling",
                 {"note": "the creature itself, later"}, phase={"seq": 2})
        pair = dict(from_ref="slime/lurker", to_ref="hero/sibling")
        self.assertEqual([(r["phase"]["seq"], r["from_kind"])
                          for r in find_links(self.store, phase="current", **pair)],
                         [(2, False)], "the current phase is the individual one")
        self.assertEqual([(r["phase"]["seq"], r["participation"])
                          for r in find_links(self.store, endpoint_kind="from", **pair)],
                         [(1, "partial")], "the kind-level phase is the earlier one")
        add_link(self.store, "slime", "lurker", "hunts", "hero/warden",
                 {"note": "told of the sibling"}, about="hero/sibling",
                 participation="partial")
        rows = find_links(self.store, about_ref="hero/sibling", participation="partial")
        self.assertEqual([(r["from"]["id"], r["to"]["id"]) for r in rows],
                         [("lurker", "warden")],
                         "aboutness and partiality filter together, on their own axes")

    def test_kind_links_count_toward_max(self):
        add_link(self.store, "hero", "warden", "carries", "coin/gold", to_kind=True)
        with self.assertRaisesRegex(ValueError, "already has 1 carries"):
            add_link(self.store, "hero", "warden", "carries", "coin/silver")

    def test_the_filters(self):
        self.ambush()
        add_link(self.store, "slime", "lurker", "hunts", "hero/warden",
                 {"note": "it stalks the warden itself"})
        add_link(self.store, "hero", "warden", "hunts", "slime/lurker",
                 {"note": "she hunts its kind in turn"}, to_kind=True)
        ends = [(r["from"]["id"], r["to"]["id"]) for r in
                find_links(self.store, endpoint_kind="from")]
        self.assertEqual(ends, [("lurker", "sibling")])
        ends = [(r["from"]["id"], r["to"]["id"]) for r in
                find_links(self.store, endpoint_kind="to")]
        self.assertEqual(ends, [("warden", "lurker")])
        ends = [(r["from"]["id"], r["to"]["id"]) for r in
                find_links(self.store, endpoint_kind="any")]
        self.assertEqual(ends, [("warden", "lurker"), ("lurker", "sibling")],
                         "rows sort by from-subject, as every find_links answer does")
        rows = find_links(self.store, participation="partial")
        self.assertEqual([(r["from"]["id"], r["to"]["id"]) for r in rows],
                         [("lurker", "sibling")])
        rows = find_links(self.store, endpoint_kind="any", participation="partial")
        self.assertEqual([(r["from"]["id"], r["to"]["id"]) for r in rows],
                         [("lurker", "sibling")], "the filters compose")
        rows = {(r["from"]["id"], r["to"]["id"]): r for r in find_links(self.store)}
        self.assertEqual((rows[("lurker", "sibling")]["from_kind"],
                          rows[("lurker", "sibling")]["to_kind"],
                          rows[("lurker", "sibling")]["participation"]),
                         (True, False, "partial"))
        self.assertEqual((rows[("lurker", "warden")]["from_kind"],
                          rows[("lurker", "warden")]["participation"]),
                         (False, None),
                         "an unfiltered caller still sees the claim stated whole")
        self.assertEqual((rows[("warden", "lurker")]["from_kind"],
                          rows[("warden", "lurker")]["to_kind"]), (False, True))
        with self.assertRaisesRegex(ValueError, "endpoint_kind must be 'from', 'to' or 'any'"):
            find_links(self.store, endpoint_kind="both")
        with self.assertRaisesRegex(ValueError, "participation must be 'partial'"):
            find_links(self.store, participation="full")

    def test_graph_states_the_qualifiers(self):
        self.ambush()
        out = graph(self.store, "slime", "lurker")
        self.assertEqual([(n["id"], n["direction"], n["from_kind"], n["to_kind"],
                           n["participation"]) for n in out["neighbours"]],
                         [("sibling", "out", True, False, "partial")])
        back = graph(self.store, "hero", "sibling")
        self.assertEqual([(n["id"], n["rel"], n["direction"], n["from_kind"],
                           n["participation"]) for n in back["neighbours"]],
                         [("lurker", "hunted_by", "in", True, "partial")],
                         "the row states the link's own fields beside its direction")

    def test_a_symmetric_kind_link_is_the_one_link_from_both_sides(self):
        add_link(self.store, "hero", "warden", "related", "hero/sibling",
                 {"note": "bound"}, from_kind=True)
        doc = add_link(self.store, "hero", "sibling", "related", "hero/warden",
                       {"note": "bound"}, to_kind=True)
        self.assertEqual(doc["links"], [],
                         "stated back with the ends swapped, it is the same link")
        with self.assertRaisesRegex(ValueError, r"sibling already links related to warden "
                                                r"\(with different values\)"):
            add_link(self.store, "hero", "sibling", "related", "hero/warden",
                     {"note": "bound"})
        out = graph(self.store, "hero", "sibling")
        self.assertEqual([(n["id"], n["from_kind"], n["to_kind"]) for n in out["neighbours"]],
                         [("warden", True, False)])

    def test_update_preserves_and_remove_needs_no_qualifier(self):
        self.ambush()
        doc = update_link(self.store, "slime", "lurker", "hunts", "hero/sibling",
                          {"note": "a mixed ambush; not it alone, corrected"})
        self.assertEqual(doc["links"], [
            {"rel": "hunts", "id": "sibling", "from_kind": True,
             "participation": "partial",
             "note": "a mixed ambush; not it alone, corrected"}],
            "an update restates values only; the qualifiers stand")
        doc = remove_link(self.store, "slime", "lurker", "hunts", "hero/sibling")
        self.assertEqual(doc["links"], [])

    def test_the_qualifier_pass_names_hand_edits(self):
        def plant(links, holder="lurker"):
            doc = self.store.load(holder)
            doc["links"] = links
            self.store.save(doc, propagate=False)

        plant([{"rel": "hunts", "id": "sibling", "from_kind": "yes"}])
        problems, _ = stored_qualifier_fit(self.store)
        self.assertTrue(any("carries from_kind 'yes' — a kind field is true or false"
                            in p for p in problems), problems)
        plant([{"rel": "hunts", "id": "sibling", "to_kind": 1}])
        problems, _ = stored_qualifier_fit(self.store)
        self.assertTrue(any("carries to_kind 1 — a kind field is true or false"
                            in p for p in problems), problems)
        plant([{"rel": "hunts", "id": "sibling", "participation": "half"}])
        problems, _ = stored_qualifier_fit(self.store)
        self.assertTrue(any("carries participation 'half' — 'partial' is the one value "
                            "participation takes" in p for p in problems), problems)
        plant([{"rel": "hunts", "id": "sibling", "participation": "partial",
                "phase": {"seq": 1}},
               {"rel": "hunts", "id": "sibling", "phase": {"seq": 2}}])
        problems, notes = stored_qualifier_fit(self.store)
        self.assertEqual(problems, [])
        self.assertTrue(any("stated once with participation 'partial' and once without — "
                            "partiality usually colours the whole claim" in n
                            for n in notes), notes)
        plant([{"rel": "hunts", "id": "sibling", "from_kind": True,
                "participation": "partial"}])
        self.assertEqual(stored_qualifier_fit(self.store), ([], []))

    def test_the_export_carries_the_link_whole(self):
        self.ambush()
        doc = export_data(self.store)
        lurker = next(s for s in doc["subjects"] if s["id"] == "lurker")
        self.assertEqual(lurker["links"], [
            {"rel": "hunts", "id": "sibling", "from_kind": True,
             "participation": "partial",
             "note": "a mixed ambush; not it alone", "source": "the telling, part 1"}],
            "the export carries links whole, qualifiers with them")


class KindAcceptance(RootCase):
    """The design's §4.4/§4.5 acceptance on a starter-shaped game with
    this repo's neutral stand-in names: a beast whose kind ambushed a
    sibling in part — never the beast alone — and the surfaces
    answering alike: the data layer, the CLI, the MCP server, and the
    studio payload."""

    def setUp(self):
        from tests.helpers import REPO

        self.root = fresh_game(REPO / "depthdriver" / "templates" / "game")
        cfg = self.root / "depthdriver.toml"
        cfg.write_text(cfg.read_text(encoding="utf-8").replace("{name}", "Kinds"),
                       encoding="utf-8")
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        for type_id, subject_id in (("enemy", "lurker"), ("character", "sibling"),
                                    ("character", "warden")):
            self.store.create(type_id, subject_id.title(), subject_id)
        add_link(self.store, "enemy", "lurker", "hunts", "character/sibling",
                 {"note": "more creatures like it, and others besides",
                  "source": "the telling, part 1"},
                 from_kind=True, participation="partial")
        add_link(self.store, "enemy", "lurker", "hunts", "character/warden",
                 {"note": "it stalks the warden itself"})
        self.backend = Backend(self.game)

    def mcp(self, name, args=None, write=False):
        from tests.helpers import mcp_route

        name, args = mcp_route(name, args)
        req = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
               "params": {"name": name, "arguments": args or {}}}
        out = io.StringIO()
        serve(self.backend, write=write, inp=io.StringIO(json.dumps(req) + "\n"), out=out)
        row = json.loads(out.getvalue().splitlines()[0])
        if "error" in row:
            return {"error": row["error"]}
        content = row["result"]["content"]
        if row["result"].get("isError"):
            return {"isError": True, "text": content[0]["text"]}
        return json.loads(content[0]["text"])

    def test_the_acceptance_queries(self):
        rows = find_links(self.store, from_ref="enemy/lurker", participation="partial")
        self.assertEqual([r["to"]["id"] for r in rows], ["sibling"],
                         "the partial query returns the ambush link")
        rows = find_links(self.store, from_ref="enemy/lurker")
        self.assertEqual(len(rows), 2)
        by_target = {r["to"]["id"]: r for r in rows}
        self.assertEqual((by_target["sibling"]["from_kind"],
                          by_target["sibling"]["participation"]), (True, "partial"),
                         "unfiltered, the row still carries the qualifiers")
        self.assertEqual((by_target["warden"]["from_kind"],
                          by_target["warden"]["participation"]), (False, None))
        self.assertEqual([r["to"]["id"] for r in
                          find_links(self.store, endpoint_kind="from")], ["sibling"])
        self.assertEqual(find_links(self.store, endpoint_kind="to"), [])

    def test_cli_and_mcp_answer_the_same(self):
        code, out = run("data", "links", "--game", str(self.root),
                        "--endpoint-kind", "from", "--json")
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)["links"],
                         find_links(self.store, endpoint_kind="from"))
        code, out = run("data", "links", "--game", str(self.root),
                        "--participation", "partial")
        self.assertEqual(code, 0, out)
        self.assertIn("enemy/lurker hunts -> character/sibling "
                      "(from Lurker's kind; in part)", out)
        via_mcp = self.mcp("links", {"participation": "partial"})
        self.assertEqual(via_mcp["links"], find_links(self.store, participation="partial"))
        code, out = run("data", "link", "--game", str(self.root), "character/warden",
                        "hunts", "enemy/lurker", "--to-kind",
                        "--prop", "note=its kind is hunted in turn")
        self.assertEqual(code, 0, out)
        self.assertIn("linked character/warden hunts -> enemy/lurker (to lurker's kind)", out)
        made = self.mcp("link", {"type": "character", "id": "sibling", "rel": "hunts",
                                 "target": "enemy/lurker", "to_kind": True,
                                 "props": {"note": "she hunts its kind in turn"}}, write=True)
        self.assertIn({"rel": "hunts", "id": "lurker", "to_kind": True,
                       "note": "she hunts its kind in turn"}, made["links"])

    def test_the_studio_payload_carries_the_qualifiers(self):
        payload = self.backend.show("lurker")
        rows = [l for l in payload["links"] if l["id"] == "sibling"]
        self.assertEqual([(l["from_kind"], l["to_kind"], l["participation"], l["direction"])
                          for l in rows], [(True, False, "partial", "out")])
        rows = [l for l in payload["links"] if l["id"] == "warden"]
        self.assertEqual([(l["from_kind"], l["participation"]) for l in rows], [(False, None)],
                         "the plain link reads plain on the same page")
        back = self.backend.show("sibling")
        rows = [l for l in back["links"] if l["id"] == "lurker"]
        self.assertEqual([(l["rel"], l["from_kind"], l["participation"], l["direction"])
                          for l in rows], [("hunted_by", True, "partial", "in")],
                         "the other side's page carries the same claim, pointing in")

    def test_check_names_a_hand_edit(self):
        from depthdriver.core.check import run_check

        doc = self.store.load("lurker")
        for link in doc["links"]:
            if link["id"] == "sibling":
                link["participation"] = "half"
        self.store.save(doc, propagate=False)
        result = run_check(self.game, "test")
        self.assertTrue(any("carries participation 'half' — 'partial' is the one value "
                            "participation takes" in p for p in result["problems"]),
                        result["problems"])


class SymmetricRelations(GameCase):
    """A symmetric relation (its inverse is itself — the minigame's `related`,
    lore to lore) is the one link from both sides: adding it from the other
    side stores no second copy, reading shows the neighbour once from each
    side, and removing it clears both sides. Before this, the natural
    both-directions add wrote a mirrored copy that `dd check` flagged and
    `dd migrate` had to clean up (issue #723)."""

    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("lore", "Fall of Ash", "fall-of-ash")
        self.store.create("lore", "Rise of Smoke", "rise-of-smoke")
        self.store.create("hero", "Hero", "hero")
        self.store.create("coin", "Gold", "gold")
        self.store.create("slime", "Green Slime", "green-slime")

    def write_links(self, sid, links):
        doc = self.store.load(sid)
        doc["links"] = links
        self.store.save(doc, propagate=False)

    def rewrite_relations(self, text):
        path = Path(self.root) / "depthdriver" / "relations.yaml"
        path.write_text(text)
        game = load_game(self.root)
        return Store(game, Layout.real(game))

    def neighbours(self, type_id, sid):
        return [(n["rel"], n["id"], n["direction"])
                for n in graph(self.store, type_id, sid)["neighbours"]]

    def test_symmetric_link_is_stored_once_and_reads_from_both_sides(self):
        add_link(self.store, "lore", "fall-of-ash", "related", "lore/rise-of-smoke")
        self.assertEqual(self.store.load("fall-of-ash")["links"],
                         [{"rel": "related", "id": "rise-of-smoke"}])
        self.assertEqual(self.store.load("rise-of-smoke")["links"], [],
                         "no mirrored copy is stored on the other record")
        self.assertEqual(self.neighbours("lore", "fall-of-ash"),
                         [("related", "rise-of-smoke", "out")])
        self.assertEqual(self.neighbours("lore", "rise-of-smoke"),
                         [("related", "fall-of-ash", "in")])

    def test_adding_from_the_other_side_is_the_same_link(self):
        add_link(self.store, "lore", "fall-of-ash", "related", "lore/rise-of-smoke")
        add_link(self.store, "lore", "rise-of-smoke", "related", "lore/fall-of-ash")
        stored = (self.store.load("fall-of-ash")["links"]
                  + self.store.load("rise-of-smoke")["links"])
        self.assertEqual(stored, [{"rel": "related", "id": "rise-of-smoke"}],
                         "the second add stored nothing: the pair holds the one link")
        self.assertEqual(find_mirrored_links(self.store), [],
                         "nothing is left for dd check to flag or dd migrate to clean")

    def test_symmetric_add_with_different_values_is_refused(self):
        store = self.rewrite_relations(
            "schema: dd.relations/1\nrelations:\n"
            "- {id: allied, from: [hero], to: [hero], inverse: allied, props: {since: number}}\n")
        store.create("hero", "Second Hero", "hero-2")
        add_link(store, "hero", "hero", "allied", "hero/hero-2", {"since": 1})
        doc = add_link(store, "hero", "hero-2", "allied", "hero/hero", {"since": 1})
        self.assertEqual(doc["links"], [], "the same values from the other side add nothing")
        with self.assertRaisesRegex(ValueError, "already links allied to hero \\(with different values\\)"):
            add_link(store, "hero", "hero-2", "allied", "hero/hero", {"since": 2})
        self.assertEqual(store.load("hero")["links"],
                         [{"rel": "allied", "id": "hero-2", "since": 1}])

    def test_symmetric_max_counts_partners_on_either_side(self):
        store = self.rewrite_relations(
            "schema: dd.relations/1\nrelations:\n"
            "- {id: allied, from: [hero], to: [hero], inverse: allied, max: 1}\n")
        store.create("hero", "Second Hero", "hero-2")
        store.create("hero", "Third Hero", "hero-3")
        add_link(store, "hero", "hero", "allied", "hero/hero-2")
        with self.assertRaisesRegex(ValueError, "hero-2 already has 1 allied"):
            add_link(store, "hero", "hero-2", "allied", "hero/hero-3")

    def test_remove_link_clears_both_sides(self):
        add_link(self.store, "lore", "fall-of-ash", "related", "lore/rise-of-smoke")
        # named from the side that holds no copy: the stored link is the pair's link
        remove_link(self.store, "lore", "rise-of-smoke", "related", "lore/fall-of-ash")
        self.assertEqual(self.store.load("fall-of-ash")["links"], [])
        self.assertEqual(self.store.load("rise-of-smoke")["links"], [])
        self.assertEqual(self.neighbours("lore", "fall-of-ash"), [])
        self.assertEqual(self.neighbours("lore", "rise-of-smoke"), [])

    def test_remove_link_takes_a_legacy_mirrored_pair_down_whole(self):
        self.write_links("fall-of-ash", [{"rel": "related", "id": "rise-of-smoke"}])
        self.write_links("rise-of-smoke", [{"rel": "related", "id": "fall-of-ash"}])
        remove_link(self.store, "lore", "fall-of-ash", "related", "lore/rise-of-smoke")
        self.assertEqual(self.store.load("fall-of-ash")["links"], [])
        self.assertEqual(self.store.load("rise-of-smoke")["links"], [],
                         "the mirrored copy goes too: the pair ends unlinked, not half-linked")

    def test_remove_link_refuses_when_there_is_no_link(self):
        with self.assertRaisesRegex(ValueError, "does not link related to rise-of-smoke"):
            remove_link(self.store, "lore", "fall-of-ash", "related", "lore/rise-of-smoke")

    def test_remove_link_leaves_a_both_propped_pairs_other_side(self):
        self.write_links("hero", [{"rel": "trades", "id": "gold", "note": "swords"}])
        self.write_links("gold", [{"rel": "trades", "id": "hero", "note": "gems"}])
        remove_link(self.store, "hero", "hero", "trades", "coin/gold")
        self.assertEqual(self.store.load("hero")["links"], [])
        self.assertEqual(self.store.load("gold")["links"],
                         [{"rel": "trades", "id": "hero", "note": "gems"}],
                         "two links that both carry values are two links, not a copy")

    def test_legacy_symmetric_mirror_reads_once_from_each_side(self):
        self.write_links("fall-of-ash", [{"rel": "related", "id": "rise-of-smoke"}])
        self.write_links("rise-of-smoke", [{"rel": "related", "id": "fall-of-ash"}])
        self.assertEqual(self.neighbours("lore", "fall-of-ash"),
                         [("related", "rise-of-smoke", "out")])
        self.assertEqual(self.neighbours("lore", "rise-of-smoke"),
                         [("related", "fall-of-ash", "out")])
        # the stored copy is still migrate's to tidy, as part of its normal run
        self.assertEqual(find_mirrored_links(self.store),
                         [{"keep": "fall-of-ash", "drop": "rise-of-smoke", "rel": "related"}])
        migrate_mirrored_links(self.store)
        stored = (self.store.load("fall-of-ash")["links"]
                  + self.store.load("rise-of-smoke")["links"])
        self.assertEqual(len(stored), 1)
        self.assertEqual(self.neighbours("lore", "rise-of-smoke"),
                         [("related", "fall-of-ash", "in")])

    def test_asymmetric_mirror_reading_is_unchanged(self):
        self.write_links("green-slime", [{"rel": "drops", "id": "gold", "chance": 0.25}])
        self.write_links("gold", [{"rel": "drops", "id": "green-slime"}])
        self.assertEqual(self.neighbours("coin", "gold"),
                         [("dropped_by", "green-slime", "in"), ("drops", "green-slime", "out")],
                         "an asymmetric pair keeps reading exactly as it did")


class UpdateLink(GameCase):
    """A stored link's values are corrected in place (issue #828):
    `add_link` refuses different values on an existing link by design,
    and no surface exposed even the remove half of a remove-and-re-add —
    which would anyway lose the link entirely when the re-add refused.
    `update_link` states the link's whole new set of values, checked by
    the same `_check_props` before anything is written, so a refused
    correction leaves the link exactly as it was."""

    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")
        self.store.create("slime", "Green Slime", "green-slime")
        self.store.create("coin", "Gold", "gold")

    def rewrite_relations(self, text):
        (Path(self.root) / "depthdriver" / "relations.yaml").write_text(text)
        game = load_game(self.root)
        return Store(game, Layout.real(game))

    def write_links(self, sid, links):
        doc = self.store.load(sid)
        doc["links"] = links
        self.store.save(doc, propagate=False)

    def test_typed_values_are_replaced(self):
        add_link(self.store, "slime", "green-slime", "drops", "coin/gold", {"chance": 0.25})
        doc = update_link(self.store, "slime", "green-slime", "drops", "coin/gold", {"chance": 0.5})
        self.assertIn({"rel": "drops", "id": "gold", "chance": 0.5}, doc["links"])
        self.assertEqual(self.store.load("gold")["links"], [],
                         "the other side still holds no copy: the inverse is computed")
        out = graph(self.store, "coin", "gold")
        shown = next(n for n in out["neighbours"] if n["rel"] == "dropped_by")
        self.assertEqual(shown["props"], {"chance": 0.5})

    def test_a_note_correction_on_an_untyped_link(self):
        # The isekai shape (#828): no relations file, the note is the value.
        (Path(self.root) / "depthdriver" / "relations.yaml").unlink()
        game = load_game(self.root)
        store = Store(game, Layout.real(game))
        add_link(store, "hero", "hero", "owes", "coin/gold", {"note": "pre-correction phrasing"})
        doc = update_link(store, "hero", "hero", "owes", "coin/gold", {"note": "corrected phrasing"})
        self.assertIn({"rel": "owes", "id": "gold", "note": "corrected phrasing"}, doc["links"])
        self.assertEqual(get(store, "hero", "hero")["links"],
                         [{"rel": "owes", "id": "gold", "note": "corrected phrasing"}])

    def test_the_whole_set_is_replaced_not_merged(self):
        store = self.rewrite_relations(PropGrammar.RELATIONS)
        add_link(store, "hero", "hero", "guards", "slime/green-slime",
                 {"stance": ["dutiful"], "source": "audit", "note": "first wording"})
        doc = update_link(store, "hero", "hero", "guards", "slime/green-slime",
                          {"source": "audit", "note": "second wording"})
        link = next(l for l in doc["links"] if l["rel"] == "guards")
        self.assertEqual(link, {"rel": "guards", "id": "green-slime",
                                "source": "audit", "note": "second wording"},
                         "a value the update does not state is gone: the set is stated whole")

    def test_the_link_keeps_its_place_in_the_list(self):
        (Path(self.root) / "depthdriver" / "relations.yaml").unlink()
        game = load_game(self.root)
        store = Store(game, Layout.real(game))
        store.create("coin", "Silver", "silver")
        add_link(store, "hero", "hero", "owes", "coin/gold", {"note": "first"})
        add_link(store, "hero", "hero", "owes", "coin/silver", {"note": "second"})
        doc = update_link(store, "hero", "hero", "owes", "coin/gold", {"note": "corrected"})
        self.assertEqual([(l["id"], l["note"]) for l in doc["links"]],
                         [("gold", "corrected"), ("silver", "second")])

    def test_refusals_leave_the_link_as_it_was(self):
        add_link(self.store, "slime", "green-slime", "drops", "coin/gold", {"chance": 0.25})
        before = self.store.load("green-slime")["links"]
        for props, why in (({"chance": "often"}, "wants a number"),
                           ({"when": "soon"}, "has no prop 'when'")):
            with self.assertRaisesRegex(ValueError, why, msg=props):
                update_link(self.store, "slime", "green-slime", "drops", "coin/gold", props)
        with self.assertRaisesRegex(ValueError, "link props must be an object"):
            update_link(self.store, "slime", "green-slime", "drops", "coin/gold",
                        props=[("chance", 0.5)])
        with self.assertRaisesRegex(ValueError, "does not start from coin"):
            update_link(self.store, "coin", "gold", "drops", "slime/green-slime", {"chance": 0.5})
        self.assertEqual(self.store.load("green-slime")["links"], before,
                         "every refused update wrote nothing: the link stands as it was")

    def test_a_missing_required_prop_refuses_and_writes_nothing(self):
        store = self.rewrite_relations(PropGrammar.RELATIONS)
        add_link(store, "hero", "hero", "guards", "slime/green-slime", {"source": "audit"})
        with self.assertRaisesRegex(ValueError, "needs its 'source' prop"):
            update_link(store, "hero", "hero", "guards", "slime/green-slime", {"note": "x"})
        link = next(l for l in store.load("hero")["links"] if l["rel"] == "guards")
        self.assertEqual(link, {"rel": "guards", "id": "green-slime", "source": "audit"})

    def test_no_such_link_refuses(self):
        with self.assertRaisesRegex(ValueError, "does not link drops to gold"):
            update_link(self.store, "slime", "green-slime", "drops", "coin/gold", {"chance": 0.5})
        with self.assertRaisesRegex(ValueError, "say which relation"):
            update_link(self.store, "slime", "green-slime", " ", "coin/gold", {"chance": 0.5})

    def test_a_symmetric_link_updates_from_either_side(self):
        store = self.rewrite_relations(
            "schema: dd.relations/1\nrelations:\n"
            "- {id: allied, from: [hero], to: [hero], inverse: allied, props: {since: number}}\n")
        store.create("hero", "Second Hero", "hero-2")
        add_link(store, "hero", "hero", "allied", "hero/hero-2", {"since": 1})
        # named from the side that holds no copy: the stored copy is the link
        update_link(store, "hero", "hero-2", "allied", "hero/hero", {"since": 2})
        self.assertEqual(store.load("hero")["links"],
                         [{"rel": "allied", "id": "hero-2", "since": 2}])
        self.assertEqual(store.load("hero-2")["links"], [])
        out = graph(store, "hero", "hero-2")
        shown = next(n for n in out["neighbours"] if n["rel"] == "allied")
        self.assertEqual(shown["props"], {"since": 2})

    def test_a_mirrored_pair_updates_as_one_link(self):
        store = self.rewrite_relations(
            "schema: dd.relations/1\nrelations:\n"
            "- {id: allied, from: [hero], to: [hero], inverse: allied, props: {note: text}}\n")
        store.create("hero", "Second Hero", "hero-2")
        for sid, links in (("hero", [{"rel": "allied", "id": "hero-2", "note": "old"}]),
                           ("hero-2", [{"rel": "allied", "id": "hero", "note": "old"}])):
            doc = store.load(sid)
            doc["links"] = links
            store.save(doc, propagate=False)
        update_link(store, "hero", "hero", "allied", "hero/hero-2", {"note": "new"})
        self.assertEqual(store.load("hero")["links"],
                         [{"rel": "allied", "id": "hero-2", "note": "new"}])
        self.assertEqual(store.load("hero-2")["links"],
                         [{"rel": "allied", "id": "hero", "note": "new"}],
                         "both copies carry the corrected values: the pair stays one link")

    def test_a_both_propped_pair_updates_only_the_named_side(self):
        self.write_links("hero", [{"rel": "trades", "id": "gold", "note": "swords"}])
        self.write_links("gold", [{"rel": "trades", "id": "hero", "note": "gems"}])
        update_link(self.store, "hero", "hero", "trades", "coin/gold", {"note": "axes"})
        self.assertEqual(self.store.load("hero")["links"],
                         [{"rel": "trades", "id": "gold", "note": "axes"}])
        self.assertEqual(self.store.load("gold")["links"],
                         [{"rel": "trades", "id": "hero", "note": "gems"}],
                         "two links that both carry values are two links, not a copy")

    def test_check_stays_clean_through_a_correction(self):
        from depthdriver.data import stored_link_fit
        add_link(self.store, "slime", "green-slime", "drops", "coin/gold", {"chance": 0.25})
        self.assertEqual(stored_link_fit(self.store), ([], []))
        update_link(self.store, "slime", "green-slime", "drops", "coin/gold", {"chance": 0.5})
        self.assertEqual(stored_link_fit(self.store), ([], []),
                         "the sweep dd check runs finds nothing to name after the update")
        with self.assertRaisesRegex(ValueError, "wants a number"):
            update_link(self.store, "slime", "green-slime", "drops", "coin/gold", {"chance": "often"})
        self.assertEqual(stored_link_fit(self.store), ([], []))

    def test_cli_link_update_round_trip(self):
        code, out = run("data", "link", "--game", str(self.root),
                        "slime/green-slime", "drops", "coin/gold", "--prop", "chance=0.25")
        self.assertEqual(code, 0, out)
        code, out = run("data", "link-update", "--game", str(self.root),
                        "slime/green-slime", "drops", "coin/gold", "--prop", "chance=0.5")
        self.assertEqual(code, 0, out)
        self.assertIn("updated slime/green-slime drops -> coin/gold", out)
        code, out = run("data", "get", "--game", str(self.root), "slime/green-slime", "--json")
        self.assertEqual(code, 0, out)
        self.assertIn({"rel": "drops", "id": "gold", "chance": 0.5}, json.loads(out)["links"])
        code, out = run("data", "link-update", "--game", str(self.root),
                        "hero/hero", "drops", "coin/gold", "--prop", "chance=0.5")
        self.assertEqual(code, 1)
        self.assertIn("does not start from hero", out)
        code, out = run("data", "link-update", "--game", str(self.root),
                        "hero/hero", "carries", "coin/gold")
        self.assertEqual(code, 1)
        self.assertIn("does not link carries to gold", out)


class LinkedReviewFlags(GameCase):
    """The per-type opt-in (game-data.md §3.6): a description or lore change
    through the data layer marks linked subjects "Might need a look" only
    when the changed subject's type opted in (`flag_linked: true` in its
    type file — the minigame's hero and lore types do; slime and coin do
    not). Every data-layer edit path goes through `set_field`, so they all
    flag the same way."""

    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")
        self.store.create("slime", "Green Slime", "green-slime")
        self.store.create("coin", "Gold", "gold")
        self.store.create("lore", "The Fall", "the-fall")
        add_link(self.store, "hero", "hero", "carries", "coin/gold")
        add_link(self.store, "slime", "green-slime", "drops", "coin/gold", {"chance": 0.25})
        add_link(self.store, "lore", "the-fall", "describes", "hero/hero")
        self.clear_all()

    def clear_all(self):
        for sid in ("hero", "green-slime", "gold", "the-fall"):
            self.store.clear_flag(sid, kind="soft", all_soft=True)

    def soft_sources(self, sid):
        return [f.get("source") for f in self.store.load(sid)["dirty"]["soft"]]

    def test_opted_in_description_change_flags_both_directions(self):
        set_field(self.store, "hero", "hero", "lore.description", "A brave keeper.")
        self.assertEqual(self.soft_sources("gold"), ["hero"], "the subject it links to is told")
        self.assertEqual(self.soft_sources("the-fall"), ["hero"], "the subject linking here is told")
        self.assertEqual(self.soft_sources("green-slime"), [], "an unlinked subject is not told")

    def test_opted_in_lore_change_flags_linked(self):
        set_field(self.store, "lore", "the-fall", "lore.lore", "Ash covered the city.")
        self.assertEqual(self.soft_sources("hero"), ["the-fall"])

    def test_type_without_the_opt_in_flags_nothing(self):
        set_field(self.store, "slime", "green-slime", "lore.description", "It wobbles.")
        self.assertEqual(self.soft_sources("gold"), [])
        set_field(self.store, "slime", "green-slime", "lore.lore", "Born in a puddle.")
        self.assertEqual(self.soft_sources("gold"), [])

    def test_other_facets_and_same_words_flag_nothing(self):
        set_field(self.store, "hero", "hero", "lore.description", "A brave keeper.")
        self.clear_all()
        set_field(self.store, "hero", "hero", "lore.description", "A brave keeper.")  # same words again
        set_field(self.store, "hero", "hero", "tags", "brave, keeper")
        set_field(self.store, "hero", "hero", "dialog.lines",
                  [{"key": "greet", "text": "Hello.", "once": True, "when": ""}])
        self.assertEqual(self.soft_sources("gold"), [])
        self.assertEqual(self.soft_sources("the-fall"), [])

    def test_bulk_set_flags_like_a_single_set(self):
        out = set_many(self.store, type_id="hero", path="lore.description", value="A brave keeper.")
        self.assertEqual([r["id"] for r in out["applied"]], ["hero"])
        self.assertEqual(self.soft_sources("gold"), ["hero"])

    def test_cli_names_who_was_flagged(self):
        code, out = run("data", "set", "--game", str(self.root), "hero/hero",
                        "lore.description", "A brave keeper.")
        self.assertEqual(code, 0, out)
        self.assertIn("Gold might need a look: linked Hero changed", out)
        self.assertIn("The Fall might need a look: linked Hero changed", out)

    def test_api_answers_the_flagged_list(self):
        w = Walk(make_api(load_game(self.root), True), "data")
        code, saved = w.call("POST", "/data/hero/sim-hero",
                             {"path": "lore.description", "value": "A brave keeper."})
        self.assertEqual(code, 200, saved)
        self.assertEqual([f["id"] for f in saved["flagged"]], ["sim-coin", "sim-slime"])
        self.assertEqual(saved["flagged"][0]["name"], "Sim Coin")


class LinkedFlagAttribution(GameCase):
    """Issue #1248: in a multi-agent session every editor's changes flag the
    same linked records, so an unattributed "Might need a look" flag reads as
    noise on records the editor in front of it never touched. A propagated
    flag now names the editor whose change raised it (the writer the change
    was signed by, the `_sign` rule), a later change re-raising the same flag
    renames it to the latest raiser, and `linked_flags` can mark which of the
    flags it answers were raised by the editor asking. A flag written before
    attribution existed carries no name and still surfaces, unnamed."""

    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")
        self.store.create("slime", "Green Slime", "green-slime")
        self.store.create("coin", "Gold", "gold")
        self.store.create("lore", "The Fall", "the-fall")
        add_link(self.store, "hero", "hero", "carries", "coin/gold")
        add_link(self.store, "lore", "the-fall", "describes", "hero/hero")
        self.clear_all()

    def clear_all(self):
        for sid in ("hero", "green-slime", "gold", "the-fall"):
            self.store.clear_flag(sid, kind="soft", all_soft=True)

    def flags(self, sid):
        return self.store.load(sid)["dirty"]["soft"]

    def test_a_flag_names_the_editor_whose_change_raised_it(self):
        set_field(self.store, "hero", "hero", "lore.description", "A brave keeper.", by="Alice")
        (flag,) = self.flags("gold")
        self.assertEqual(flag["reason"], "linked hero changed")
        self.assertEqual(flag["source"], "hero")
        self.assertEqual(flag.get("by"), "Alice",
                         "the flag names the editor whose change raised it")
        (other,) = self.flags("the-fall")
        self.assertEqual(other.get("by"), "Alice")

    def test_a_second_editors_change_reraises_under_their_own_name(self):
        set_field(self.store, "hero", "hero", "lore.description", "A brave keeper.", by="Alice")
        set_field(self.store, "hero", "hero", "lore.description", "A tired keeper.", by="Bob")
        (flag,) = self.flags("gold")  # still the one flag, renamed to the latest raiser
        self.assertEqual(flag.get("by"), "Bob")

    def test_a_store_save_attributes_from_the_signed_record(self):
        doc = self.store.load("hero")
        doc["updated_by"] = "Alice"  # the _sign mark a data-layer write leaves
        self.store.save(doc)
        (flag,) = self.flags("gold")
        self.assertEqual(flag.get("by"), "Alice")

    def test_an_unsigned_change_raises_an_unnamed_flag(self):
        doc = self.store.load("hero")
        doc.pop("updated_by", None)
        self.store.save(doc)
        (flag,) = self.flags("gold")
        self.assertNotIn("by", flag, "no name known, none invented")

    def plant_unattributed_flag(self):
        doc = self.store.load("gold")
        doc["dirty"]["soft"].append({"reason": "linked hero changed", "source": "hero",
                                      "at": "2026-01-01T00:00:00Z"})
        self.store.save(doc, propagate=False)

    def test_a_flag_from_before_attribution_still_surfaces(self):
        self.plant_unattributed_flag()
        rows = linked_flags(self.store, "hero")
        self.assertEqual([r["id"] for r in rows], ["gold"])
        self.assertNotIn("by", rows[0]["soft"][0],
                         "a flag written before attribution carries no name and still surfaces")

    def test_linked_flags_marks_the_asking_editors_own_flags(self):
        set_field(self.store, "hero", "hero", "lore.description", "A brave keeper.", by="Alice")
        mine = linked_flags(self.store, "hero", by="Alice")
        self.assertEqual(mine[0]["soft"][0].get("by"), "Alice")
        self.assertTrue(mine[0]["soft"][0]["mine"], "Alice's view marks her own change set's flag")
        other = linked_flags(self.store, "hero", by="Bob")
        self.assertFalse(other[0]["soft"][0]["mine"], "the flag is not presented as Bob's")
        self.assertEqual(other[0]["soft"][0].get("by"), "Alice",
                         "another editor still sees the flag, clearly attributed")

    def test_linked_flags_marks_an_unnamed_flag_as_nobodys(self):
        self.plant_unattributed_flag()
        rows = linked_flags(self.store, "hero", by="Alice")
        self.assertFalse(rows[0]["soft"][0]["mine"])

    def test_cli_names_who_raised_the_flag(self):
        code, out = run("data", "set", "--game", str(self.root), "hero/hero",
                        "lore.description", "A brave keeper.", "--by", "Alice")
        self.assertEqual(code, 0, out)
        self.assertIn("Gold might need a look: linked Hero changed (raised by Alice)", out)

    def test_cli_names_an_unattributed_flag(self):
        self.plant_unattributed_flag()
        code, out = run("data", "set", "--game", str(self.root), "hero/hero",
                        "tags", "brave, keeper", "--by", "Alice")
        self.assertEqual(code, 0, out)
        self.assertIn("Gold might need a look: linked Hero changed (unattributed)", out)


class LinkedFlagSurfaceAnswers(GameCase):
    """Issue #1919: the flags are attributed correctly on every surface,
    but only the CLI with an explicit --by marked the answer's own flags
    `mine` — the Studio answers passed no signer at all, and MCP's set
    tools returned no flagged list. Every surface now answers with the
    signer its save used: the CLI's resolved [me] name, the Studio's
    body.by or who(), a section save's standing signature, and MCP's
    args.by or server.by — and MCP set/set_fields/set_many carry the
    flagged list the other surfaces already returned."""

    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")
        self.store.create("slime", "Green Slime", "green-slime")
        self.store.create("coin", "Gold", "gold")
        self.store.create("lore", "The Fall", "the-fall")
        add_link(self.store, "hero", "hero", "carries", "coin/gold")
        add_link(self.store, "lore", "the-fall", "describes", "hero/hero")
        for sid in ("hero", "green-slime", "gold", "the-fall"):
            self.store.clear_flag(sid, kind="soft", all_soft=True)

    def test_cli_marks_the_flags_the_me_name_raised(self):
        with mock.patch.dict(os.environ, {"DD_ME_NAME": "Alice"}):
            code, out = run("data", "set", "--game", str(self.root), "hero/hero",
                            "lore.description", "A brave keeper.")
        self.assertEqual(code, 0, out)
        self.assertIn("Gold might need a look: linked Hero changed (raised by Alice) — your change",
                      out, "the [me] fallback signs the save, so its flags are the answer's own")

    def test_cli_does_not_mark_another_editors_flags(self):
        with mock.patch.dict(os.environ, {"DD_ME_NAME": "Alice"}):
            code, out = run("data", "set", "--game", str(self.root), "hero/hero",
                            "lore.description", "A brave keeper.")
        self.assertEqual(code, 0, out)
        with mock.patch.dict(os.environ, {"DD_ME_NAME": "Bob"}):
            code, out = run("data", "set", "--game", str(self.root), "hero/hero",
                            "tags", "brave, keeper")
        self.assertEqual(code, 0, out)
        self.assertIn("Gold might need a look: linked Hero changed (raised by Alice)", out)
        self.assertNotIn("your change", out, "Alice's flag is not presented as Bob's own")

    def test_studio_api_marks_the_savers_own_flags(self):
        w = Walk(make_api(load_game(self.root), False), "data")
        code, saved = w.call("POST", "/data/hero/hero",
                             {"path": "lore.description", "value": "A brave keeper.",
                              "by": "Alice"})
        self.assertEqual(code, 200, saved)
        rows = {row["id"]: row for row in saved["flagged"]}
        self.assertEqual(rows["gold"]["soft"][0]["by"], "Alice")
        self.assertTrue(rows["gold"]["soft"][0]["mine"],
                        "the Studio answer marks the flag the saver raised as their own")
        # The same mark reads identically from the data layer.
        mine = linked_flags(self.store, "hero", by="Alice")
        self.assertTrue(mine[0]["soft"][0]["mine"])
        # Another editor's answer over the same standing flag marks nothing.
        code, saved = w.call("POST", "/data/hero/hero",
                             {"path": "tags", "value": "brave, keeper", "by": "Bob"})
        self.assertEqual(code, 200, saved)
        rows = {row["id"]: row for row in saved["flagged"]}
        self.assertEqual(rows["gold"]["soft"][0]["by"], "Alice")
        self.assertFalse(rows["gold"]["soft"][0]["mine"],
                         "Alice's flag is not presented as Bob's own")


class DataExport(GameCase):
    """`dd data export`: the game's data as one generated file the game loads."""

    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")
        self.store.create("slime", "Green Slime", "green-slime")
        self.store.create("coin", "Gold", "gold")

    def test_export_document(self):
        set_field(self.store, "hero", "hero", "lore.description", "A brave keeper.")
        set_field(self.store, "hero", "hero", "tags", "brave, keeper")
        add_link(self.store, "slime", "green-slime", "drops", "coin/gold", {"chance": 0.25})
        doc = export_data(self.store)
        self.assertEqual(doc["schema"], "dd.data-export/1")
        self.assertIn("do not edit", doc["generated"])
        self.assertEqual([s["id"] for s in doc["subjects"]], ["gold", "green-slime", "hero"])
        self.assertEqual(doc["decisions"], {},
                         "a game where no subject authors decisions exports an empty index")
        hero = [s for s in doc["subjects"] if s["id"] == "hero"][0]
        self.assertEqual(hero["facets"]["lore"]["description"], "A brave keeper.")
        self.assertEqual(hero["facets"]["tags"], ["brave", "keeper"])
        slime = [s for s in doc["subjects"] if s["id"] == "green-slime"][0]
        self.assertEqual(slime["links"], [{"rel": "drops", "id": "gold", "chance": 0.25}])
        self.assertEqual(export_data(self.store), doc, "an unchanged game exports the same document")

    def test_export_document_carries_pair_records_beside_links(self):
        record = {"with": "slime/green-slime", "claim": "absent",
                  "note": "Checked the whole game; no relation holds.",
                  "source": "export test audit"}
        add_pair_record(self.store, "hero", "hero", dict(record))
        doc = export_data(self.store)
        self.assertTrue(all("pair_records" in s for s in doc["subjects"]))
        hero = [s for s in doc["subjects"] if s["id"] == "hero"][0]
        self.assertEqual(hero["pair_records"], [record])
        self.assertEqual(hero["links"], [],
                         "a pair record exports beside links, never inside them")
        slime = [s for s in doc["subjects"] if s["id"] == "green-slime"][0]
        self.assertEqual(slime["pair_records"], [])

    def test_write_and_staleness(self):
        self.assertEqual(export_problems(self.store),
                         ["the game data has not been exported: run dd data export"])
        path, doc = write_data_export(self.store)
        self.assertTrue(path.is_file())
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), doc)
        self.assertEqual(export_problems(self.store), [])
        set_field(self.store, "hero", "hero", "tags", "brave")
        self.assertEqual(export_problems(self.store),
                         ["the data export is out of date: run dd data export"])
        write_data_export(self.store)
        self.assertEqual(export_problems(self.store), [])

    def test_a_game_with_no_subjects_needs_no_export(self):
        root = fresh_game()
        try:
            store = Store(load_game(root), Layout.real(load_game(root)))
            self.assertEqual(export_problems(store), [])
        finally:
            cleanup(root)

    def test_export_cli(self):
        code, out = run("data", "export", "--game", str(self.root))
        self.assertEqual(code, 0, out)
        self.assertIn("3 subjects", out)
        self.assertTrue(data_export_path(self.store).is_file())

    def test_check_reports_a_missing_export(self):
        from depthdriver.core.check import run_check

        problems = run_check(self.game, "test")["problems"]
        self.assertTrue(any(p.startswith("the game data has not been exported") for p in problems), problems)
        write_data_export(self.store)
        problems = run_check(self.game, "test")["problems"]
        self.assertFalse(any(p.startswith("the game data has not been exported")
                             or p.startswith("the data export is") for p in problems), problems)


class ChainEditsThroughData(GameCase):
    """`dd data set ... chain.edits`: a subject's step changes through the data layer."""

    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")
        self.store.create("coin", "Gold", "gold")

    def test_set_and_clear(self):
        edits = [{"op": "insert", "step": "extra-look", "kind": "generate", "to": "body"},
                 {"op": "bypass", "step": "details"}]
        doc = set_field(self.store, "hero", "hero", "chain.edits", edits)
        self.assertEqual(doc["chain"]["edits"], edits)
        doc = set_field(self.store, "hero", "hero", "chain.edits", [])
        self.assertNotIn("chain", doc)

    def test_bad_edits_are_refused_and_nothing_is_written(self):
        with self.assertRaisesRegex(ValueError, "there is no step 'nowhere' on a hero"):
            set_field(self.store, "hero", "hero", "chain.edits", [{"op": "bypass", "step": "nowhere"}])
        self.assertNotIn("chain", self.store.load("hero"))
        with self.assertRaisesRegex(ValueError, "chain edits must be a list"):
            set_field(self.store, "hero", "hero", "chain.edits", "bypass look")

    def test_cli_round_trip(self):
        code, out = run("data", "set", "--game", str(self.root), "hero/hero", "chain.edits",
                        '[{"op": "bypass", "step": "details"}]')
        self.assertEqual(code, 0, out)
        self.assertEqual(self.store.load("hero")["chain"]["edits"], [{"op": "bypass", "step": "details"}])
        code, out = run("data", "get", "--game", str(self.root), "hero/hero")
        self.assertEqual(code, 0, out)
        self.assertIn("chain edits: 1", out)

    def test_check_sweep_names_broken_edits_written_by_hand(self):
        from depthdriver.core.check import run_check

        # A record edited outside the tools: saving never checked its cables,
        # so only the sweep names what its inserted step cannot be fed.
        path = self.store.lay.subjects / "coin" / "gold.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        doc["chain"] = {"edits": [{"op": "insert", "step": "frames", "kind": "keyframes", "to": "art"}]}
        path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
        problems = run_check(self.game, "test")["problems"]
        self.assertTrue(any(p.startswith("coin/gold:") and "needs a clip" in p for p in problems), problems)

    def test_check_sweep_is_quiet_for_fitting_edits(self):
        from depthdriver.core.check import run_check

        set_field(self.store, "hero", "hero", "chain.edits", [{"op": "bypass", "step": "details"}])
        problems = run_check(self.game, "test")["problems"]
        self.assertFalse(any(p.startswith("hero/hero:") for p in problems), problems)


class ProjectIdentity(GameCase):
    """#1244: a record states its project; resolving a name binds within
    the caller's project or names the crossing — never silently."""

    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))

    def _pair(self):
        # One character, two projects' designs, one store: the home
        # record stamped with the store's own project at creation, the
        # foreign one stated through the set path.
        self.store.create("hero", "Warden", "warden")
        self.store.create("slime", "Warden", "warden-elsewhere")
        set_project(self.store, "slime", "warden-elsewhere", "Elsewhere")

    def test_new_records_are_stamped_with_the_stores_project(self):
        doc = self.store.create("hero", "Warden", "warden")
        self.assertEqual(doc["project"], "Minigame")
        self.assertEqual(self.store.load("warden")["project"], "Minigame")

    def test_set_project_states_clears_and_refuses(self):
        self.store.create("hero", "Warden", "warden")
        doc = set_field(self.store, "hero", "warden", "project", "Elsewhere")
        self.assertEqual(doc["project"], "Elsewhere")
        doc = set_project(self.store, "hero", "warden", None)
        self.assertIsNone(doc["project"])
        with self.assertRaisesRegex(ValueError, "project must be"):
            set_project(self.store, "hero", "warden", 5)

    def test_find_rows_state_each_records_project(self):
        self._pair()
        rows = {r["id"]: r["project"] for r in find(self.store, name="Warden")}
        self.assertEqual(rows, {"warden": "Minigame", "warden-elsewhere": "Elsewhere"})

    def test_resolve_binds_the_callers_project_and_names_the_passed_over(self):
        self._pair()
        out = resolve_subject(self.store, "Warden")
        self.assertEqual(out["record"]["id"], "warden")
        self.assertEqual(out["project"], "Minigame")
        self.assertIn("warden-elsewhere", out["note"])
        self.assertIn("Elsewhere", out["note"])
        out = resolve_subject(self.store, "Warden", project="Elsewhere")
        self.assertEqual(out["record"]["id"], "warden-elsewhere")
        self.assertIn("warden", out["note"])

    def test_resolve_a_lone_cross_project_match_binds_and_names_the_crossing(self):
        self.store.create("coin", "Token", "token")
        set_project(self.store, "coin", "token", "Elsewhere")
        out = resolve_subject(self.store, "Token")
        self.assertEqual(out["record"]["id"], "token")
        self.assertEqual(out["project"], "Elsewhere")
        self.assertIn("not the caller's project", out["note"])

    def test_resolve_refuses_when_no_candidate_is_the_callers(self):
        self.store.create("coin", "Twin", "twin-a")
        set_project(self.store, "coin", "twin-a", "Elsewhere")
        self.store.create("coin", "Twin", "twin-b")
        set_project(self.store, "coin", "twin-b", None)
        with self.assertRaisesRegex(ValueError, "refusing to choose silently"):
            resolve_subject(self.store, "Twin")

    def test_resolve_refuses_two_in_the_callers_own_project(self):
        self.store.create("coin", "Twin", "twin-a")
        self.store.create("coin", "Twin", "twin-b")
        with self.assertRaisesRegex(ValueError, "say which one by id"):
            resolve_subject(self.store, "Twin")

    def test_resolve_an_unstated_record_binds_as_unstated(self):
        self.store.create("coin", "Solo", "solo")
        set_project(self.store, "coin", "solo", None)
        out = resolve_subject(self.store, "Solo")
        self.assertEqual(out["record"]["id"], "solo")
        self.assertIsNone(out["project"])
        self.assertIn("no stated project", out["note"])

    def test_resolve_is_exact_name_or_nothing(self):
        self.store.create("hero", "Warden", "warden")
        with self.assertRaisesRegex(ValueError, "no subject named 'Ward'"):
            resolve_subject(self.store, "Ward")
        with self.assertRaisesRegex(ValueError, "no subject named 'Nobody'"):
            resolve_subject(self.store, "Nobody")

    def test_a_record_written_before_the_field_loads_and_resolves(self):
        # Back-compat: strip the field from the stored file, the way every
        # record written before #1244 sits on disk. It loads, its find row
        # states no project, and resolution binds it as unstated.
        self.store.create("coin", "Old Token", "old-token")
        path = self.store.lay.subjects / "coin" / "old-token.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        del doc["project"]
        path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
        loaded = self.store.load("old-token")
        self.assertNotIn("project", loaded)
        self.assertIsNone(find(self.store, name="Old Token")[0]["project"])
        out = resolve_subject(self.store, "Old Token")
        self.assertEqual(out["record"]["id"], "old-token")
        self.assertIsNone(out["project"])


class ProjectFixedId(GameCase):
    """#1959: the identity a record is stamped with is the project's
    fixed id, written once at setup — renaming the project (its display
    name in the config) moves no record's allegiance, and a record of a
    genuinely different project never reads as this one."""

    def setUp(self):
        super().setUp()
        cfg = self.root / "depthdriver.toml"
        cfg.write_text(cfg.read_text(encoding="utf-8").replace(
            'name = "Minigame"', 'name = "Minigame"\nid = "minigame-fixed"'),
            encoding="utf-8")
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))

    def _rename(self, name: str) -> None:
        cfg = self.root / "depthdriver.toml"
        cfg.write_text(cfg.read_text(encoding="utf-8").replace(
            'name = "Minigame"', f'name = "{name}"'), encoding="utf-8")
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))

    def test_new_records_are_stamped_with_the_fixed_id(self):
        self.assertEqual(self.game.project_id, "minigame-fixed")
        doc = self.store.create("hero", "Warden", "warden")
        self.assertEqual(doc["project"], "minigame-fixed")
        self.assertEqual(self.store.load("warden")["project"], "minigame-fixed")

    def test_rename_keeps_the_projects_own_records_bound(self):
        self.store.create("hero", "Warden", "warden")
        self.store.create("slime", "Warden", "warden-elsewhere")
        set_project(self.store, "slime", "warden-elsewhere", "elsewhere-fixed")
        self._rename("Renamed")
        self.assertEqual(self.game.name, "Renamed")
        self.assertEqual(self.game.project_id, "minigame-fixed")
        out = resolve_subject(self.store, "Warden")
        self.assertEqual(out["record"]["id"], "warden")
        self.assertEqual(out["project"], "minigame-fixed")
        self.assertIn("the caller's project", out["note"])
        self.assertIn("warden-elsewhere", out["note"])

    def test_rename_does_not_adopt_another_projects_record(self):
        # A record stamped with the words the project is renamed TO —
        # another project's display name, in a store whose project
        # carries a fixed id — is not this project's record, before the
        # rename or after it.
        self.store.create("coin", "Token", "token")
        set_project(self.store, "coin", "token", "Renamed")
        self._rename("Renamed")
        out = resolve_subject(self.store, "Token")
        self.assertEqual(out["record"]["id"], "token")
        self.assertEqual(out["project"], "Renamed")
        self.assertIn("not the caller's project", out["note"])

    def test_a_game_without_an_id_keeps_its_name_as_its_identity(self):
        # The transitional state #1948 migrates out of: no id in the
        # config, so the identity is the display name, as it always was.
        root = fresh_game()
        try:
            game = load_game(root)
            self.assertEqual(game.project_id, "Minigame")
            store = Store(game, Layout.real(game))
            self.assertEqual(store.create("hero", "Warden", "warden")["project"], "Minigame")
        finally:
            cleanup(root)


class CountingBackend:
    """A backend wrapper that counts record reads — the evidence shape
    issue #1962 names: a lookup is proved by how few records it loads,
    not by how the code reads. Everything but `read` delegates."""

    def __init__(self, inner):
        self.inner = inner
        self.reads = 0

    def read(self, subject_id):
        self.reads += 1
        return self.inner.read(subject_id)

    def __getattr__(self, name):
        return getattr(self.inner, name)


def _find_as_before(store, type_id=None, tag=None, name=None):
    """`find` as it stood before #1962: every record loaded, the filters
    read off the documents. The identity reference the fixed lookups are
    compared against, row for row."""
    out = []
    for entry in store.list_subjects():
        if type_id is not None and entry["type"] != type_id:
            continue
        doc = store.load(entry["id"])
        if tag is not None and tag not in ((doc.get("facets") or {}).get("tags") or []):
            continue
        if name is not None and name.lower() not in doc["name"].lower():
            continue
        out.append(row(doc))
    return out


class IndexLookups(unittest.TestCase):
    """Issue #1962: name, tag and type lookups answer from the index —
    the name compared on the index row, the tag from the backend's tag
    index — and load only the records they return, with results
    identical to the load-everything behaviour they replace."""

    def _store(self, kind: str, count: int):
        root = fresh_game()
        game = load_game(root)
        lay = Layout.real(game)
        inner = (SqliteBackend(db_path_for(game, lay)) if kind == "sqlite"
                 else FilesBackend(lay.subjects))
        counting = CountingBackend(inner)
        store = Store(game, lay, backend=counting)
        for i in range(count):
            doc = store.blank("hero", f"knight-{i:04d}", f"Knight {i:04d}")
            if i % 100 == 0:
                doc["facets"]["tags"] = ["guard", "royal"]
            elif i % 10 == 0:
                doc["facets"]["tags"] = ["guard"]
            inner.write(doc)
        counting.reads = 0
        return root, store, counting

    def test_lookups_load_only_the_matches_on_an_800_store(self):
        for kind in ("files", "sqlite"):
            with self.subTest(kind=kind):
                root, store, counting = self._store(kind, 800)
                try:
                    found = find(store, name="knight 042")
                    self.assertEqual([r["id"] for r in found],
                                     [f"knight-{i:04d}" for i in range(420, 430)])
                    self.assertEqual(counting.reads, len(found))

                    counting.reads = 0
                    found = find(store, tag="guard")
                    self.assertEqual(len(found), 80)
                    self.assertEqual(counting.reads, 80)

                    counting.reads = 0
                    found = find(store, tag="royal")
                    self.assertEqual(len(found), 8)
                    self.assertEqual(counting.reads, 8)

                    counting.reads = 0
                    bound = resolve_subject(store, "Knight 0420")
                    self.assertEqual(bound["record"]["id"], "knight-0420")
                    self.assertEqual(counting.reads, 1)

                    counting.reads = 0
                    found = find(store, type_id="hero", name="knight 042", tag="guard")
                    self.assertEqual([r["id"] for r in found], ["knight-0420"])
                    self.assertEqual(counting.reads, 1)

                    counting.reads = 0
                    self.assertEqual(find(store, name="no such words"), [])
                    self.assertEqual(counting.reads, 0)
                finally:
                    cleanup(root)

    def test_find_returns_the_rows_it_returned_before(self):
        combos = [
            {}, {"type_id": "hero"}, {"type_id": "slime"},
            {"name": "knight"}, {"name": "knight 01"}, {"name": "KNIGHT 011"},
            {"name": "absent"}, {"tag": "guard"}, {"tag": "royal"}, {"tag": "absent"},
            {"type_id": "hero", "name": "knight 01"}, {"type_id": "hero", "tag": "guard"},
            {"name": "knight 01", "tag": "guard"},
            {"type_id": "hero", "name": "knight 01", "tag": "guard"},
            {"type_id": "slime", "tag": "guard"},
        ]
        for kind in ("files", "sqlite"):
            with self.subTest(kind=kind):
                root, store, _counting = self._store(kind, 120)
                try:
                    for combo in combos:
                        self.assertEqual(find(store, **combo), _find_as_before(store, **combo),
                                         msg=f"{kind} {combo}")
                finally:
                    cleanup(root)

    def test_resolve_and_set_many_behave_as_before(self):
        for kind in ("files", "sqlite"):
            with self.subTest(kind=kind):
                root, store, counting = self._store(kind, 60)
                try:
                    # A second record with one name, in another project:
                    # resolution loads the two candidates and no others.
                    doc = store.blank("hero", "knight-0042-elsewhere", "Knight 0042")
                    doc["project"] = "Elsewhere"
                    store.backend.inner.write(doc)
                    counting.reads = 0
                    bound = resolve_subject(store, "Knight 0042")
                    self.assertEqual(bound["record"]["id"], "knight-0042")
                    self.assertIn("passed over", bound["note"])
                    self.assertEqual(counting.reads, 2)
                    with self.assertRaisesRegex(ValueError, "no subject named"):
                        resolve_subject(store, "Nobody")

                    expected = _find_as_before(store, tag="guard")
                    out = set_many(store, tag="guard", path="lore.description",
                                   value="On guard.")
                    self.assertEqual(out["applied"],
                                     [{"type": r["type"], "id": r["id"]} for r in expected])
                    self.assertIsNone(out["refused"])
                    for r in expected:
                        self.assertEqual(store.load(r["id"])["facets"]["lore"]["description"],
                                         "On guard.")
                    untouched = store.load("knight-0001")
                    self.assertEqual(untouched["facets"]["lore"], {})
                finally:
                    cleanup(root)


if __name__ == "__main__":
    unittest.main()
