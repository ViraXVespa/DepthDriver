"""The published subject schema and Store.validate(), pinned together (#927).

`schemas/subject.schema.json` is published as the subject record's shape —
the shape exports and external consumers trust — but until #927 nothing
validated a record against it: the hand-written `Store.validate()` was the
only law, and the two could drift apart silently. These tests hold the
division the measurement found:

- the schema is the structural floor: every record the store makes passes
  it, and a record that breaks it — while passing the hand law, saving and
  loading — is named by `dd check`'s subject-schema sweep;
- the shared structural core (required keys, the id pattern) is rejected
  by both laws, so an edit to either side that opens a gap fails here;
- the game-aware law stays the hand law's: a blank name, an empty link
  rel, an undeclared type are `Store.validate()`'s to refuse — a static
  schema cannot say them, and the sweep does not pretend to.

#1958 closed the declaration gap the division left: `pair_records`,
`chain` and `review` are now declared with their shapes, and a test
here fails if `Store.blank` ever gains a key the schema does not
declare. Unknown top-level keys are still not refused — that waits on
#1948's migration path — so the key test is the guard until then.
"""
from __future__ import annotations

import copy
import unittest

from depthdriver.config.load import load_game
from depthdriver.config.schema import schema as published_schema
from depthdriver.config.schema import validate as schema_validate
from depthdriver.core import chain as chain_mod
from depthdriver.core.check import run_check, subject_schema_problems
from depthdriver.core.store import Layout, Store
from depthdriver.data import add_pair_record, set_chain_edits
from tests.helpers import REPO, cleanup, fresh_game

TEMPLATE = REPO / "depthdriver" / "templates" / "game"


def template_game() -> "object":
    root = fresh_game(TEMPLATE)
    cfg = root / "depthdriver.toml"
    cfg.write_text(cfg.read_text(encoding="utf-8").replace("{name}", "Schemas"),
                   encoding="utf-8")
    return root


class SubjectSchemaLaws(unittest.TestCase):
    def setUp(self):
        self.root = template_game()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))

    def tearDown(self):
        cleanup(self.root)

    def test_blank_and_created_records_pass_both_laws(self):
        for type_id in sorted(self.game.types):
            slug = type_id.replace("_", "-")
            blank = self.store.blank(type_id, f"blank-{slug}", "Blank")
            self.assertEqual(schema_validate(blank, "subject"), [],
                             f"blank {type_id} breaks the published schema")
            self.store.validate(copy.deepcopy(blank))
            self.store.create(type_id, f"Made {type_id}", f"made-{slug}")
            doc = self.store.load_raw(f"made-{slug}")
            self.assertEqual(schema_validate(doc, "subject"), [],
                             f"created {type_id} breaks the published schema")
        self.assertEqual(subject_schema_problems(self.store), [])

    def test_exercised_record_passes_both_laws(self):
        self.store.create("npc", "Mara", "mara")
        doc = self.store.load("mara")
        doc["refs"]["pool"].append({"path": "refs/a.png", "family": "identity",
                                    "slot": "front", "source": "provided",
                                    "from": "shoot", "kind": "video"})
        doc["refs"]["fills"].append({"family": "identity", "slot": "side",
                                     "state": "proposed", "path": "fills/x.png",
                                     "from": "gen", "auto": False, "simulated": False,
                                     "at": "2026-01-01T00:00:00+00:00"})
        doc["refs"]["ref_rules"].append({"when": {"step": "portrait"}, "use": ["identity"]})
        doc["links"].append({"rel": "knows", "id": "mara"})
        doc["pair_records"] = [{"rel": "knows", "a": "mara", "b": "mara"}]
        self.store.save(doc)
        saved = self.store.load_raw("mara")
        self.assertEqual(schema_validate(saved, "subject"), [])
        self.assertEqual(subject_schema_problems(self.store), [])

    def test_check_names_schema_only_violations_the_hand_law_passes(self):
        """Each of these saves and loads — Store.validate() accepts them all —
        and only the published-schema sweep names them."""
        self.store.create("npc", "Mara", "mara")
        doc = self.store.load("mara")
        doc["draw_scale"] = "2"
        doc["refs"]["pool"].append({"path": "refs/a.png", "source": "bogus"})
        doc["refs"]["fills"].append({"family": "identity", "slot": "side", "state": "bogus"})
        doc["refs"]["ref_rules"].append({"when": {}, "use": ["identity"]})
        self.store.save(doc)  # the hand law accepts every line above
        problems = subject_schema_problems(self.store)
        named = "\n".join(problems)
        self.assertIn("npc/mara", named)
        self.assertIn("draw_scale", named)
        self.assertIn("source", named)
        self.assertIn("state", named)
        self.assertIn("ref_rules", named)
        result = run_check(self.game)
        self.assertFalse(result["ok"])
        self.assertTrue(any(p.startswith("npc/mara") for p in result["problems"]),
                        "run_check does not carry the sweep's naming")

    def test_shared_structural_rejections_fail_both_laws(self):
        self.store.create("npc", "Mara", "mara")
        base = self.store.load_raw("mara")
        for label, mutate in (
            ("missing links", lambda d: d.pop("links")),
            ("missing dirty", lambda d: d.pop("dirty")),
            ("missing sections", lambda d: d.pop("sections")),
            ("bad id", lambda d: d.update(id="Mara")),
            ("wrong schema tag", lambda d: d.update(schema="dd.subject/2")),
        ):
            doc = copy.deepcopy(base)
            mutate(doc)
            with self.assertRaises(ValueError, msg=f"hand law accepts {label}"):
                self.store.validate(copy.deepcopy(doc))
            self.assertNotEqual(schema_validate(doc, "subject"), [],
                                f"published schema accepts {label}")

    def test_every_blank_key_is_declared(self):
        """The drift guard (#1958): a key Store.blank writes that the
        published schema does not declare fails here, so the write path
        and the published shape cannot drift apart again silently.
        Unknown top-level keys are not refused — additionalProperties
        stays unset until #1948's migration path exists — so this test,
        not the schema, is what holds the two together until then."""
        declared = set(published_schema("subject")["properties"])
        for key in ("pair_records", "chain", "review"):
            self.assertIn(key, declared, f"{key} is not declared in the published schema")
        for type_id in sorted(self.game.types):
            slug = type_id.replace("_", "-")
            blank = self.store.blank(type_id, f"blank-{slug}", "Blank")
            undeclared = set(blank) - declared
            self.assertEqual(undeclared, set(),
                             f"Store.blank writes undeclared keys for {type_id}: {undeclared}")

    def test_record_built_through_write_paths_passes_both_laws(self):
        """A record exercised through the write paths that own the keys
        #1958 declares — the pair-record path and the chain-edits path —
        validates against the published schema as saved."""
        self.store.create("npc", "Mara", "mara")
        self.store.create("npc", "Jonas", "jonas")
        add_pair_record(self.store, "npc", "mara",
                        {"with": "npc/jonas", "claim": "distinct",
                         "scope": "silhouette", "note": "checked side by side",
                         "source": "the pair pass"})
        step = next(i["id"] for i in chain_mod.base_instances(self.game, "npc")
                    if i["id"] not in ("start", "export"))
        set_chain_edits(self.store, "npc", "mara", [{"op": "bypass", "step": step}])
        saved = self.store.load_raw("mara")
        self.assertEqual(saved["pair_records"][0]["claim"], "distinct")
        self.assertEqual(saved["chain"]["edits"], [{"op": "bypass", "step": step}])
        self.assertEqual(schema_validate(saved, "subject"), [],
                         "a record built through the write paths breaks the published schema")
        self.assertEqual(subject_schema_problems(self.store), [])

    def test_sweep_names_the_newly_declared_shape_breaks(self):
        """Breaks of the shapes #1958 declares that the hand law passes —
        a pair row whose claim is not words (the hand law enforces only
        list-of-objects, so the claim's own vocabulary stays the pair
        pass's to name) and a review block that is not an object (the
        hand law is silent on review) — are named by the sweep."""
        self.store.create("npc", "Mara", "mara")
        doc = self.store.load("mara")
        doc["pair_records"] = [{"with": "npc/mara", "claim": 5}]
        doc["review"] = "not a block"
        self.store.save(doc)  # the hand law accepts both lines above
        problems = subject_schema_problems(self.store)
        named = "\n".join(problems)
        self.assertIn("pair_records", named)
        self.assertIn("review", named)

    def test_hand_law_only_refusals_stay_the_hand_laws(self):
        """A static schema cannot say these; Store.validate() refuses them and
        the schema sweep honestly does not — the division is pinned, not
        papered over."""
        self.store.create("npc", "Mara", "mara")
        base = self.store.load_raw("mara")
        for label, mutate in (
            ("whitespace name", lambda d: d.update(name="   ")),
            ("empty link rel", lambda d: d.update(links=[{"rel": "", "id": "mara"}])),
            ("empty pool path", lambda d: d["refs"].update(pool=[{"path": ""}])),
            ("undeclared type", lambda d: d.update(type="no-such-type")),
        ):
            doc = copy.deepcopy(base)
            mutate(doc)
            with self.assertRaises(ValueError, msg=f"hand law accepts {label}"):
                self.store.validate(copy.deepcopy(doc))
            self.assertEqual(schema_validate(doc, "subject"), [],
                             f"published schema unexpectedly speaks on {label}")


if __name__ == "__main__":
    unittest.main()
