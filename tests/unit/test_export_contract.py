"""The export contract (docs/EXPORT.md), pinned.

The export folder is what a game reads, so its shape is a contract, not an
implementation detail. These tests pin it three ways: the schema files and
the code agree on the schema strings; the writers refuse a document that
breaks its schema; and a whole export of the minigame, produced end to end,
matches the golden tree under tests/fixtures/export-golden/ (timestamps
aside). To refresh the golden after an intentional contract change, run an
export of the minigame subjects below by hand, replace every exported_at
value with "<stamp>", and copy the files over the golden ones.
"""
import json
import unittest
from pathlib import Path
from unittest import mock

from depthdriver.config.load import load_game
from depthdriver.config.schema import schema as load_schema
from depthdriver.config.schema import validate as validate_schema
from depthdriver.core.store import (EXPORT_INDEX_SCHEMA, EXPORT_SCHEMA,
                                    Layout, Store, pack_contract)
from depthdriver.data import (DATA_EXPORT_SCHEMA, PAIR_CLAIMS, PAIR_RECORD_FIELDS,
                              add_link, export_data, set_field, write_data_export)
import depthdriver.core.store as store_module
import depthdriver.data as data_module
from tests.helpers import GameCase, REPO, cleanup, fresh_game, template_game

GOLDEN = REPO / "tests" / "fixtures" / "export-golden"
STAMP = "<stamp>"


def _normalized(doc):
    """The document with every exported_at replaced: stamps are the
    producer's clock, not part of the pinned shape."""
    if isinstance(doc, dict):
        return {k: (STAMP if k == "exported_at" else _normalized(v)) for k, v in doc.items()}
    if isinstance(doc, list):
        return [_normalized(v) for v in doc]
    return doc


def build_export(root):
    """The minigame, exported end to end: three subjects (one with a link
    and a facet payload), every subject document, the index, data.json."""
    game = load_game(root)
    store = Store(game, Layout.real(game))
    store.create("hero", "Hero", "hero")
    store.create("slime", "Green Slime", "green-slime")
    store.create("coin", "Gold", "gold")

    gold = store.load("gold")
    gold["sections"]["stats"]["data"] = {
        "value": 5,
        "sounds": [{"cue": "pick", "describe": "clink"}],
        "art_note": {"nested": True},
    }
    store.save(gold)
    hero = store.load("hero")
    hero["sections"]["animation"]["data"] = {"frames": {"idle": [0, 1, 2]},
                                             "sheets": ["hero-sheet"]}
    hero["sections"]["details"]["data"] = {"place": "the gate"}
    store.save(hero)

    set_field(store, "hero", "hero", "lore.description", "A brave keeper.")
    set_field(store, "coin", "gold", "lore.description", "Spendable anywhere.")
    set_field(store, "coin", "gold", "tags", "currency, shiny")
    add_link(store, "slime", "green-slime", "drops", "coin/gold", {"chance": 0.25})

    for subject_id in ("gold", "green-slime", "hero"):
        store.export(subject_id)
    write_data_export(store)
    return store


class ExportContractTests(GameCase):
    def setUp(self):
        super().setUp()
        self.store = build_export(self.root)
        self.export_dir = self.root / "export"

    def test_golden_tree(self):
        got = {}
        for path in sorted(self.export_dir.rglob("*.json")):
            rel = path.relative_to(self.export_dir).as_posix()
            got[rel] = _normalized(json.loads(path.read_text(encoding="utf-8")))
        want = {}
        for path in sorted(GOLDEN.rglob("*.json")):
            rel = path.relative_to(GOLDEN).as_posix()
            want[rel] = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(got, want)

    def test_emitted_documents_fit_their_schemas(self):
        for path in sorted(self.export_dir.rglob("*.json")):
            doc = json.loads(path.read_text(encoding="utf-8"))
            name = {"index.json": "export-index", "data.json": "data-export"}.get(
                path.name, "export")
            self.assertEqual(validate_schema(doc, name, path.name), [],
                             f"{path.name} does not fit schemas/{name}.schema.json")

    def test_index_rows_match_the_subject_documents(self):
        index = json.loads((self.export_dir / "index.json").read_text(encoding="utf-8"))
        self.assertEqual([r["id"] for r in index["subjects"]],
                         sorted(r["id"] for r in index["subjects"]))
        for row in index["subjects"]:
            doc = json.loads((self.export_dir / row["type"] / f"{row['id']}.json")
                             .read_text(encoding="utf-8"))
            self.assertEqual((doc["id"], doc["type"], doc["name"]),
                             (row["id"], row["type"], row["name"]))
            self.assertEqual(doc["exported_at"], row["exported_at"])
            self.assertEqual(sorted(doc["sections"]), sorted(doc["areas"]))

    def test_data_document_covers_subjects_the_index_does_not(self):
        # A subject the store holds but whose export never ran is in
        # data.json and not in the index: the two legitimately differ
        # until a complete export is landed (docs/EXPORT.md).
        self.store.create("lore", "Old Map", "old-map")
        write_data_export(self.store)
        data = json.loads((self.export_dir / "data.json").read_text(encoding="utf-8"))
        index = json.loads((self.export_dir / "index.json").read_text(encoding="utf-8"))
        self.assertIn("old-map", [s["id"] for s in data["subjects"]])
        self.assertNotIn("old-map", [r["id"] for r in index["subjects"]])
        self.store.export("old-map")
        index = json.loads((self.export_dir / "index.json").read_text(encoding="utf-8"))
        self.assertEqual([s["id"] for s in data["subjects"]],
                         [r["id"] for r in index["subjects"]])

    def test_subset_export_carries_only_the_named_areas(self):
        out = self.store.export("gold", ["stats"])
        self.assertEqual(out["areas"], ["stats"])
        self.assertEqual(list(out["sections"]), ["stats"])
        self.assertEqual(out["stats"], {"value": 5})

    def test_reexport_replaces_the_index_row(self):
        before = json.loads((self.export_dir / "index.json").read_text(encoding="utf-8"))
        self.store.export("gold")
        after = json.loads((self.export_dir / "index.json").read_text(encoding="utf-8"))
        self.assertEqual(len(after["subjects"]), len(before["subjects"]))
        self.assertEqual([r["id"] for r in after["subjects"]],
                         [r["id"] for r in before["subjects"]])


class ExportDrawScaleSchema(GameCase):
    """#1414: the export schema's draw_scale was {type: number} while
    the type and subject schemas declare an integer with minimum 1 —
    and the writer behind it (core/store.py) builds the value with
    int(...), so no fraction ever legitimately reaches an export
    document. The export copy is now the same definition,
    including #1247's one other
    value: "exempt", the per-subject scale exemption, which the
    exporter emits verbatim from the record."""

    def setUp(self):
        super().setUp()
        self.store = build_export(self.root)
        self.export_dir = self.root / "export"

    def emitted_subject_doc(self):
        for path in sorted(self.export_dir.rglob("*.json")):
            if path.name in ("index.json", "data.json"):
                continue
            doc = json.loads(path.read_text(encoding="utf-8"))
            if "draw_scale" in doc:
                return doc
        self.fail("no emitted subject document carries draw_scale")


    def test_a_fractional_draw_scale_is_refused(self):
        doc = self.emitted_subject_doc()
        doc["draw_scale"] = 1.5
        self.assertTrue(validate_schema(doc, "export", "export"))

    def test_a_zero_draw_scale_is_refused(self):
        doc = self.emitted_subject_doc()
        doc["draw_scale"] = 0
        self.assertTrue(validate_schema(doc, "export", "export"))

    def test_the_exemption_fits_the_export_contract(self):
        doc = self.emitted_subject_doc()
        doc["draw_scale"] = "exempt"
        self.assertEqual(validate_schema(doc, "export", "export"), [])

    def test_another_word_is_refused(self):
        doc = self.emitted_subject_doc()
        doc["draw_scale"] = "large"
        self.assertTrue(validate_schema(doc, "export", "export"))


class SchemaAgreementTests(unittest.TestCase):

    def test_data_export_schema_carries_pair_records_beside_links(self):
        subject = load_schema("data-export")["properties"]["subjects"]["items"]
        self.assertIn("pair_records", subject["required"])
        self.assertNotIn("pair_records", subject["properties"]["links"]["items"]["properties"])
        record = subject["properties"]["pair_records"]["items"]
        self.assertEqual(record["required"], ["with", "claim"])
        self.assertEqual(sorted(record["properties"]), sorted(PAIR_RECORD_FIELDS))
        self.assertEqual(record["properties"]["claim"]["enum"], list(PAIR_CLAIMS))

    def test_subject_writer_refuses_a_document_off_contract(self):
        root = fresh_game()
        try:
            game = load_game(root)
            store = Store(game, Layout.real(game))
            store.create("coin", "Gold", "gold")
            real_pack = store_module.pack_contract

            def broken_pack(doc, exported, chosen):
                real_pack(doc, exported, chosen)
                del exported["stats"]  # a guaranteed key goes missing

            with mock.patch.object(store_module, "pack_contract", broken_pack):
                with self.assertRaisesRegex(ValueError, "export contract"):
                    store.export("gold")
            self.assertFalse((root / "export" / "coin" / "gold.json").exists())
        finally:
            cleanup(root)

    def test_data_writer_refuses_a_document_off_contract(self):
        root = fresh_game()
        try:
            game = load_game(root)
            store = Store(game, Layout.real(game))
            store.create("coin", "Gold", "gold")

            def broken_export(store_):
                doc = export_data(store_)
                del doc["subjects"]
                return doc

            with mock.patch.object(data_module, "export_data", broken_export):
                with self.assertRaisesRegex(ValueError, "export contract"):
                    write_data_export(store)
            self.assertFalse((root / "export" / "data.json").exists())
        finally:
            cleanup(root)


class LiftedKeyTests(unittest.TestCase):
    """pack_contract: the well-known keys lifted out of sections, pinned
    branch by branch (docs/EXPORT.md, "The lifted keys")."""

    def lift(self, sections, chosen=None):
        doc = {"sections": sections}
        exported = {"frames": {}, "sheets": [], "paperdoll": [], "rules": [],
                    "dialog": [], "audio": [], "stats": {}}
        pack_contract(doc, exported, chosen or list(sections))
        return exported

    def test_stats_lifts_scalars_only(self):
        out = self.lift({"stats": {"data": {"value": 5, "name": "Gold",
                                            "alive": True, "tags": ["x"],
                                            "note": {"a": 1}}}})
        self.assertEqual(out["stats"], {"value": 5, "name": "Gold", "alive": True})

    def test_dialog_lifts_lines_of_words_and_objects(self):
        lines = ["Halt.", {"speaker": "guard", "text": "Who goes there?"}]
        out = self.lift({"dialog": {"data": {"lines": lines}}})
        self.assertEqual(out["dialog"], lines)

    def test_dialog_lines_with_a_wrong_item_lift_nothing(self):
        out = self.lift({"dialog": {"data": {"lines": ["Fine.", 3]}}})
        self.assertEqual(out["dialog"], [])

    def test_audio_collects_sounds_and_names_their_section(self):
        out = self.lift({
            "stats": {"data": {"sounds": [{"cue": "pick"}]}},
            "art": {"data": {"sounds": [{"cue": "shine", "section": "elsewhere"}]}},
        })
        general = {"seconds": {"min": 0.1, "max": 10.0}, "loudness_lufs": -18.0, "varied": False}
        self.assertEqual(out["audio"], [{"cue": "pick", "section": "stats",
                                         "class": "general", "class_fields": general},
                                        {"cue": "shine", "section": "elsewhere",
                                         "class": "general", "class_fields": general}])

    def test_audio_states_a_named_class_with_its_fields(self):
        """#2702: a cue that names a shipped class is delivered stating
        that class and the class's fields — its length range, its
        loudness target, its variation standing."""
        out = self.lift({
            "stats": {"data": {"sounds": [{"cue": "creak", "class": "mechanism"}]}},
        })
        self.assertEqual(out["audio"], [{"cue": "creak", "section": "stats", "class": "mechanism",
                                         "class_fields": {"seconds": {"min": 0.5, "max": 4.0},
                                                          "loudness_lufs": -18.0, "varied": False}}])

    def test_audio_carries_an_unshipped_class_as_stated(self):
        """A class DepthDriver does not ship is the game's own word: it
        rides as stated, and no fields are invented for it."""
        out = self.lift({
            "stats": {"data": {"sounds": [{"cue": "zap", "class": "arcane"}]}},
        })
        self.assertEqual(out["audio"], [{"cue": "zap", "section": "stats", "class": "arcane"}])

    def test_rules_concatenate_across_sections(self):
        out = self.lift({"a": {"data": {"rules": [{"when": "night"}]}},
                         "b": {"data": {"rules": [{"when": "rain"}]}}})
        self.assertEqual(out["rules"], [{"when": "night"}, {"when": "rain"}])

    def test_paperdoll_joins_equipment_and_offsets(self):
        out = self.lift({"equipment": {"data": {"paperdoll": [{"slot": "hand"}]}},
                         "offsets": {"data": {"offsets": [{"slot": "hat", "dx": 1}]}}})
        self.assertEqual(out["paperdoll"], [{"slot": "hand"}, {"slot": "hat", "dx": 1}])

    def test_frames_and_sheets_fall_back_to_another_section(self):
        out = self.lift({"animation": {"data": {}},
                         "body": {"data": {"frames": {"idle": [0]},
                                           "sheets": ["body-sheet"]}}})
        self.assertEqual(out["frames"], {"idle": [0]})
        self.assertEqual(out["sheets"], ["body-sheet"])

    def test_timing_lifts_beside_frames_and_sheets(self):
        # Issue #2704 (DD #2699's G2): the timing the frames play by —
        # fps, loop, blend — is stated by the type that states the
        # frames (the VFX type states all three as fields of its art
        # step) and lifts the same way, so the document a game reads
        # can time a clip from the contract's headline data.
        out = self.lift({"art": {"data": {"frames": {"burst": {"count": 6}},
                                          "sheets": ["burst-sheet"],
                                          "fps": 12, "loop": True, "blend": "add"}}})
        self.assertEqual(out["fps"], 12)
        self.assertEqual(out["loop"], True)
        self.assertEqual(out["blend"], "add")

    def test_timing_lifts_from_the_animation_section_first(self):
        out = self.lift({"animation": {"data": {"fps": 24, "loop": False,
                                                "blend": "normal"}},
                         "art": {"data": {"fps": 12, "loop": True, "blend": "add"}}})
        self.assertEqual((out["fps"], out["loop"], out["blend"]), (24, False, "normal"))

    def test_timing_falls_back_to_the_first_section_stating_each(self):
        out = self.lift({"animation": {"data": {}},
                         "art": {"data": {"fps": 8}},
                         "body": {"data": {"loop": True, "blend": "add"}}})
        self.assertEqual(out["fps"], 8)
        self.assertEqual(out["loop"], True)
        self.assertEqual(out["blend"], "add")

    def test_timing_of_the_wrong_shape_stays_out(self):
        out = self.lift({"art": {"data": {"fps": "fast", "loop": "yes", "blend": 3}}})
        for key in ("fps", "loop", "blend"):
            self.assertNotIn(key, out)

    def test_no_timing_keys_when_no_section_states_them(self):
        out = self.lift({"stats": {"data": {"value": 5}}})
        for key in ("fps", "loop", "blend"):
            self.assertNotIn(key, out)

    def test_unchosen_sections_lift_no_timing(self):
        out = self.lift({"art": {"data": {"fps": 12, "loop": True, "blend": "add"}},
                         "details": {"data": {"place": "the gate"}}},
                        chosen=["details"])
        for key in ("fps", "loop", "blend"):
            self.assertNotIn(key, out)

    def test_unchosen_sections_lift_nothing(self):
        out = self.lift({"stats": {"data": {"value": 5}},
                         "art": {"data": {"sounds": [{"cue": "pick"}]}}},
                        chosen=["art"])
        self.assertEqual(out["stats"], {})
        self.assertEqual(out["audio"], [{"cue": "pick", "section": "art", "class": "general",
                                         "class_fields": {"seconds": {"min": 0.1, "max": 10.0},
                                                          "loudness_lufs": -18.0, "varied": False}}])


class VfxTimingExportTests(unittest.TestCase):
    """Issue #2704: an exported VFX subject's document carries its
    timing — fps, loop, blend — beside frames and sheets, read back
    from the export the store wrote (the acceptance's live read;
    DD #2699's G2 is the finding cured)."""

    def test_the_export_carries_the_timing_beside_frames_and_sheets(self):
        root = template_game("timing")
        try:
            game = load_game(root)
            store = Store(game, Layout.real(game))
            store.create("vfx", "Hit Spark", "hit-spark")
            doc = store.load("hit-spark")
            doc["sections"]["art"]["data"] = {
                "look": "a burst of sparks",
                "frames": {"burst": {"count": 6, "columns": 3, "w": 32,
                                     "h": 32, "origin": [0, 0]}},
                "sheets": ["hit-spark-sheet-burst"],
                "fps": 12, "loop": False, "blend": "add",
            }
            store.save(doc)
            store.export("hit-spark")
            written = json.loads(store.export_path(store.load("hit-spark"))
                                 .read_text(encoding="utf-8"))
            self.assertEqual(written["fps"], 12)
            self.assertEqual(written["loop"], False)
            self.assertEqual(written["blend"], "add")
            self.assertIn("burst", written["frames"])
            self.assertEqual(written["sheets"], ["hit-spark-sheet-burst"])
            self.assertEqual(validate_schema(written, "export", "hit-spark export"), [])
            # The art section's own statement stands untouched beside
            # the lift: the keys are copied up, not moved.
            self.assertEqual(written["sections"]["art"]["data"]["fps"], 12)
            self.assertEqual(written["sections"]["art"]["data"]["blend"], "add")
        finally:
            cleanup(root)


class ExportRelationsSchema(unittest.TestCase):
    """#1412: relations in a data-export document, through the real
    validate() entry. The export's items definition is now the
    relations schema's strict definition verbatim; each refusal below validated under
    data-export before the alignment and is refused by relations."""

    REL = {"id": "knows", "from": ["hero"], "to": ["hero"],
           "inverse": "known_by", "interactions": ["met"],
           "props": {"chance": "number"}, "max": 2}

    def doc(self, rel):
        return {"schema": "dd.data-export/1", "generated": "t",
                "subjects": [], "relations": [rel]}

    def test_a_well_formed_relation_is_accepted(self):
        self.assertEqual(validate_schema(self.doc(self.REL), "data-export"), [])


    def test_refusals(self):
        cases = {
            "max below 1": dict(self.REL, max=0),
            "empty from": dict(self.REL, **{"from": []}),
            "uppercase id": dict(self.REL, id="Knows"),
            "props kind outside the enum": dict(self.REL, props={"when": "date"}),
            "an extra key": dict(self.REL, zzz=1),
        }
        for label, rel in cases.items():
            self.assertTrue(validate_schema(self.doc(rel), "data-export"), label)


if __name__ == "__main__":
    unittest.main()
