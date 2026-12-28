import unittest
from unittest import mock

from depthdriver.config.load import load_game
from depthdriver import flow
from depthdriver.core import pictures as picreg
from depthdriver.core.store import Layout, Store
from depthdriver.grammar import slug
from depthdriver.data import add_link
from tests.helpers import GameCase


class StoreTests(GameCase):
    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))

    def test_accented_names_fold_and_stay_distinct(self):
        # Zoë used to become "zo", and Hé and Hà both became "h".
        self.assertEqual(slug("Zoë"), "zoe")
        self.assertEqual(slug("Hé"), "he")
        self.assertEqual(slug("Hà"), "ha")
        zoe = self.store.create("slime", "Zoë")
        he = self.store.create("slime", "Hé")
        ha = self.store.create("slime", "Hà")
        self.assertEqual(zoe["id"], "zoe")
        self.assertEqual(zoe["name"], "Zoë")
        self.assertEqual(he["id"], "he")
        self.assertEqual(ha["id"], "ha")

    def test_a_non_latin_name_asks_for_an_id(self):
        with self.assertRaisesRegex(ValueError, r"Pass --id"):
            self.store.create("slime", "龍")
        with self.assertRaisesRegex(ValueError, "letter or number"):
            slug("!!!")

    def test_create_and_index(self):
        doc = self.store.create("slime", "Green Slime")
        self.assertEqual(doc["id"], "green-slime")
        self.assertEqual(set(doc["sections"]), {"details", "look", "big", "small"})
        self.assertTrue((self.root / "depthdriver/subjects/slime/green-slime.json").is_file())
        self.assertEqual([r["id"] for r in self.store.list_subjects()], ["green-slime"])

    def test_reserved_and_duplicate(self):
        with self.assertRaisesRegex(ValueError, "reserved"):
            self.store.create("hero", "Keeper")
        self.store.create("coin", "Gold")
        with self.assertRaisesRegex(ValueError, "already exists"):
            self.store.create("coin", "Gold")

    def test_link_stores_once_and_flags_nothing(self):
        self.store.create("hero", "Hero")
        self.store.create("coin", "Gold")
        add_link(self.store, "hero", "hero", "carries", "coin/gold")
        gold = self.store.load("gold")
        # The link is stored once, on hero; gold holds no copy. The link
        # write itself flags nothing (DD #2872: the typed writer is the
        # one link writer; flagging is a later save's rule, proved in
        # test_data's save test).
        self.assertEqual(gold["links"], [])
        self.assertIn({"rel": "carries", "id": "gold"}, self.store.load("hero")["links"])
        self.assertFalse(gold["dirty"]["soft"])

    def test_export_gate_and_contract(self):
        doc = self.store.create("coin", "Gold")
        doc["sections"]["stats"]["data"] = {"value": 5, "sounds": [{"cue": "pick", "describe": "clink"}]}
        self.store.save(doc)
        self.store.mark_hard("gold", "look")
        with self.assertRaisesRegex(ValueError, "redo"):
            self.store.export("gold")
        out = self.store.export("gold", bypass_hard=True)
        self.assertEqual(out["schema"], "dd.export/1")
        self.assertEqual(out["canvas"], 64)
        self.assertEqual(out["bypassed"], ["look"])
        self.assertEqual(out["audio"][0]["section"], "stats")
        self.assertTrue((self.root / "export/coin/gold.json").is_file())
        self.assertEqual(self.store.coverage()["open"], 1)  # silver is still open
        # "all" carries every slot, the filled one included, so a surface
        # can render each slot's state (the studio's Coverage page, §7.9).
        all_slots = {s["id"]: s for s in self.store.coverage()["all"]}
        self.assertEqual(set(all_slots), {"gold", "silver"})
        self.assertTrue(all_slots["gold"]["exported"])
        self.assertFalse(all_slots["silver"]["exported"])

    def test_a_bad_export_index_writes_no_export_file(self):
        # The index is refused before the subject's export file exists.
        # A schema the reader does not know, and a row the contract refuses,
        # each leave the disk as it was.
        doc = self.store.create("coin", "Gold")
        doc["sections"]["stats"]["data"] = {"value": 5}
        self.store.save(doc)
        index = self.store.lay.export / "index.json"
        index.parent.mkdir(parents=True)
        index.write_text('{"schema": "dd.nope/1", "subjects": []}\n', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "invalid export index"):
            self.store.export("gold")
        self.assertFalse((self.root / "export/coin/gold.json").exists())
        self.assertEqual(index.read_text(encoding="utf-8"),
                         '{"schema": "dd.nope/1", "subjects": []}\n')
        self.assertIsNone(self.store.load("gold")["exported_at"])
        index.write_text(
            '{"schema": "dd.export.index/1", "subjects": '
            '[{"id": "other", "type": "coin", "name": "Old"}]}\n',
            encoding="utf-8")
        before = index.read_text(encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "export index does not fit"):
            self.store.export("gold")
        self.assertFalse((self.root / "export/coin/gold.json").exists())
        self.assertEqual(index.read_text(encoding="utf-8"), before)

    def test_sim_layout_is_separate(self):
        sim = Store(self.game, Layout.sim(self.game))
        sim.create("coin", "Gold")
        sim.export("gold")
        self.assertFalse((self.root / "export").exists())
        self.assertEqual(self.store.list_subjects(), [])
        self.assertTrue((self.root / "depthdriver/wip/_sim/export/coin/gold.json").is_file())

    def test_parent_field(self):
        cfg = self.root / "depthdriver.toml"
        hero = self.root / "depthdriver/types/hero.yaml"
        hero.write_text(hero.read_text().replace("note: Body, then animation", "note: Body, then animation\nparent_field: details.place.parent").replace(
            "  - {use: summary}\n", "  - {use: summary}\n  - {key: place, label: Placement, kind: group, fields: [{key: mesh, label: Mesh, kind: text}, {key: parent, label: Parent, kind: text}]}\n", 1))
        store = Store(load_game(self.root), Layout.real(load_game(self.root)))
        doc = store.create("hero", "Hat")
        doc["sections"]["details"]["data"] = {"place": {"mesh": "", "parent": ""}}
        store.save(doc)  # an empty form is not placed yet
        doc["sections"]["details"]["data"] = {"place": {"mesh": "hat.glb", "parent": ""}}
        with self.assertRaisesRegex(ValueError, "missing a parent"):
            store.save(doc)
        doc["sections"]["details"]["data"] = {"place": {"mesh": "hat.glb", "parent": "head"}}
        store.save(doc)

    def test_lock(self):
        self.store.acquire_lock("still", "a")
        with self.assertRaisesRegex(ValueError, "held"):
            self.store.acquire_lock("mesh", "b")
        self.store.release_lock("a")
        self.store.acquire_lock("mesh", "b")


class FlowTests(GameCase):
    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))

    def mark(self, doc, *steps, at="2026-01-01T00:00:00"):
        for s in steps:
            doc.setdefault("studio", {}).setdefault("steps", {})[s] = {"done_at": at}

    def test_plan_labels_and_kinds(self):
        rows = flow.plan(self.game, "hero")
        self.assertEqual([r["id"] for r in rows], ["start", "details", "body", "animation", "export"])
        self.assertEqual(rows[-1]["label"], "Send to the project")
        self.assertEqual([r["kind"] for r in rows], ["start", "fields", "pictures", "pictures", "export"])

    def test_sequential_gates(self):
        doc = self.store.create("hero", "Hero")
        st = {r["id"]: r for r in flow.states(self.game, doc, [], pictures=picreg)}
        self.assertTrue(st["start"]["available"])
        self.assertFalse(st["details"]["available"])
        self.assertEqual(st["body"]["blocked_by"], "start")

    def test_group_any_order(self):
        doc = self.store.create("slime", "Slime")
        self.mark(doc, "start", "details", "look")
        st = {r["id"]: r for r in flow.states(self.game, doc, [], pictures=picreg)}
        self.assertTrue(st["big"]["available"] and st["small"]["available"])
        self.assertEqual(st["export"]["blocked_by"], "big")
        self.mark(doc, "small")
        st = {r["id"]: r for r in flow.states(self.game, doc, [], pictures=picreg)}
        self.assertEqual(st["export"]["blocked_by"], "big")
        self.mark(doc, "big")
        self.assertTrue({r["id"]: r for r in flow.states(self.game, doc, [], pictures=picreg)}["export"]["available"])

    def test_stale_after_earlier_change(self):
        doc = self.store.create("coin", "Gold")
        self.mark(doc, "start", "art", at="2026-01-01T00:00:00")
        self.mark(doc, "stats", at="2026-01-02T00:00:00")
        self.mark(doc, "art", at="2026-01-03T00:00:00")
        st = {r["id"]: r for r in flow.states(self.game, doc, [], pictures=picreg)}
        self.assertTrue(st["stats"]["stale"])
        self.assertEqual(st["stats"]["stale_because"], "Art")

    def test_finish_blockers(self):
        doc = self.store.create("coin", "Gold")
        self.mark(doc, "start")
        art = {r["id"]: r for r in flow.states(self.game, doc, [], pictures=picreg)}["art"]
        self.assertEqual(art["finish_blocker"], "fields")
        doc["sections"]["art"]["data"] = {"look": "round"}
        art = {r["id"]: r for r in flow.states(self.game, doc, [{"step": "art", "state": "pending", "kind": "still"}], pictures=picreg)}["art"]
        self.assertEqual(art["finish_blocker"], "pending")
        art = {r["id"]: r for r in flow.states(self.game, doc, [{"step": "art", "state": "approved", "kind": "still"}], pictures=picreg)}["art"]
        self.assertIsNone(art["finish_blocker"])

    def test_lore_text_step_is_empty_until_something_is_written(self):
        # A writing-only subject's step has only optional notes; the lore text
        # itself is the content, so the step is not empty when the facet holds words.
        doc = self.store.create("lore", "The Fall")
        self.mark(doc, "start")
        text = {r["id"]: r for r in flow.states(self.game, doc, [], pictures=picreg)}["text"]
        self.assertEqual(text["finish_blocker"], "empty")
        doc["facets"]["lore"]["lore"] = "# The Fall\n\nAsh covered the city."
        text = {r["id"]: r for r in flow.states(self.game, doc, [], pictures=picreg)}["text"]
        self.assertIsNone(text["finish_blocker"])

    def test_real_mode_availability(self):
        self.assertEqual(flow.available(self.game, "generate", "coin", "art", False), (True, None))
        self.assertEqual(flow.available(self.game, "generate", "coin", "art", True), (True, None))
        self.assertEqual(flow.available(self.game, "generate", "slime", "look", False), (True, None))
        self.assertEqual(flow.available(self.game, "generate", "hero", "body", False),
                         (False, "recipe:hero/body"))
        self.assertEqual(flow.available(self.game, "reference", "coin", "start", False), (True, None))
        self.assertEqual(flow.available(self.game, "export", "coin", "export", False), (True, None))


class ProjectFieldTests(GameCase):
    """#1244 at the store: the stamp, the template copy, the validation."""

    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))

    def test_blank_stamps_the_games_name(self):
        self.assertEqual(self.store.blank("hero", "new-hero", "New Hero")["project"], "Minigame")

    def test_a_template_copy_keeps_the_templates_project(self):
        # A copy is a copy of that project's design until someone states
        # otherwise — copying does not silently re-home it.
        base = self.store.create("coin", "Token", "token")
        base["project"] = "Elsewhere"
        self.store.save(base, propagate=False)
        copy_doc = self.store.create("coin", "Token Two", "token-two", template="token")
        self.assertEqual(copy_doc["project"], "Elsewhere")

    def test_validate_refuses_a_project_that_is_not_words(self):
        doc = self.store.create("coin", "Gold", "gold")
        doc["project"] = 5
        with self.assertRaisesRegex(ValueError, "project must be"):
            self.store.save(doc, propagate=False)
        doc["project"] = "  "
        with self.assertRaisesRegex(ValueError, "project must be"):
            self.store.save(doc, propagate=False)

    def test_validate_accepts_an_absent_project(self):
        doc = self.store.create("coin", "Gold", "gold")
        del doc["project"]
        saved = self.store.save(doc, propagate=False)
        self.assertNotIn("project", saved)


class CreationProvenanceTests(GameCase):
    """#2547 at the store: the creation stamp — when, who, and its
    stillness under everything that happens to the record afterwards."""

    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))

    def test_create_stamps_when_and_who(self):
        doc = self.store.create("coin", "Gold", "gold", by="isekai-setup")
        self.assertEqual(doc["created_by"], "isekai-setup")
        self.assertEqual(doc["created"], doc["updated"])
        read = self.store.load("gold")
        self.assertEqual(read["created"], doc["created"])
        self.assertEqual(read["created_by"], "isekai-setup")

    def test_create_with_no_name_known_records_none(self):
        with mock.patch("depthdriver.core.store.who", return_value=None):
            doc = self.store.create("coin", "Gold", "gold")
        self.assertIn("created", doc)
        self.assertNotIn("created_by", doc)

    def test_create_falls_back_to_the_host_name(self):
        with mock.patch("depthdriver.core.store.who", return_value="host-me"):
            doc = self.store.create("coin", "Gold", "gold")
        self.assertEqual(doc["created_by"], "host-me")

    def test_a_template_copy_takes_a_fresh_stamp(self):
        # The contrast with `project` is the point: a copy keeps the
        # template's design home, but its creation is its own act.
        base = self.store.create("coin", "Token", "token", by="first-writer")
        base["created"] = "2020-01-01T00:00:00+00:00"
        self.store.save(base, propagate=False)
        copy_doc = self.store.create("coin", "Token Two", "token-two",
                                     template="token", by="second-writer")
        self.assertEqual(copy_doc["created_by"], "second-writer")
        self.assertNotEqual(copy_doc["created"], "2020-01-01T00:00:00+00:00")

    def test_a_template_copy_sheds_the_templates_actor_when_none_is_known(self):
        self.store.create("coin", "Token", "token", by="first-writer")
        with mock.patch("depthdriver.core.store.who", return_value=None):
            copy_doc = self.store.create("coin", "Token Two", "token-two", template="token")
        self.assertNotIn("created_by", copy_doc)

    def test_validate_refuses_a_stamp_that_is_not_words(self):
        doc = self.store.create("coin", "Gold", "gold")
        doc["created_by"] = 5
        with self.assertRaisesRegex(ValueError, "created_by must be"):
            self.store.save(doc, propagate=False)

    def test_a_record_written_before_the_fields_loads_and_gains_none(self):
        doc = self.store.create("coin", "Gold", "gold", by="isekai-setup")
        del doc["created"], doc["created_by"]
        saved = self.store.save(doc, propagate=False)
        self.assertNotIn("created", saved)
        saved["name"] = "Gold Piece"
        saved = self.store.save(saved, propagate=False)
        self.assertNotIn("created", saved)
        self.assertNotIn("created_by", saved)


if __name__ == "__main__":
    unittest.main()
