"""The starter relation vocabulary (relation-model slice 1; design §1.4/§1.5,
issues #728, #727, #731).

The shipped template used to declare exactly three relations, so every story
game re-derived its cast vocabulary — and first attempts guessed narrow (a
verb fenced to the caste where it was first imagined). These tests pin the
new starter set on a fresh game scaffolded from the shipped template: every
pair the Stankyverse audit found blocked (the design's §1.5 table, restated
here as bare type pairs) links through the normal link surfaces with no
declaration edits, and the gates the design calls load-bearing still refuse.
Slice 2 (#773) adds the `stance` declarations: a list-valued choice prop on
the cast dynamics relations, carrying a link's opposed shades as data.
"""
from __future__ import annotations

import io
import unittest
from contextlib import redirect_stdout

from depthdriver.cli.main import main
from depthdriver.config.load import load_game
from depthdriver.core.store import Layout, Store
from depthdriver.data import add_link, export_data, graph, load_relations, relation_for
from tests.helpers import REPO, cleanup, fresh_game

TEMPLATE = REPO / "depthdriver" / "templates" / "game"
ALL_TYPES = ["area", "biome", "boss", "building", "character", "customization",
             "decoration", "enemy", "equipment", "item", "lore", "npc",
             "projectile", "resource", "story-scene", "sub-boss", "ui", "vfx"]
CAST = ["character", "npc", "boss", "sub-boss", "enemy"]

# The audit cast, in bare types: a driver and her truck, the dispatcher who
# sends her out, an officer, a roommate, a ward and the one who guards him,
# a hunter, a warlord, his deployed mimic, the company that employs them
# all, and the things they made, hold and appear with.
CAST_SUBJECTS = [
    ("character", "driver"), ("character", "runaway"), ("character", "ward"),
    ("character", "guardian"), ("character", "hunter"),
    ("npc", "dispatcher"), ("npc", "officer"), ("npc", "roommate"),
    ("boss", "warlord"), ("enemy", "mimic"),
    ("lore", "company"), ("lore", "dossier"), ("lore", "sister-org"),
    ("equipment", "truck"), ("equipment", "sidearm"),
    ("decoration", "diorama"), ("story-scene", "opening"),
    ("item", "key"), ("area", "depot"), ("ui", "coin-icon"),
    ("customization", "uniform"),
]


def template_game():
    root = fresh_game(TEMPLATE)
    cfg = root / "depthdriver.toml"
    cfg.write_text(cfg.read_text(encoding="utf-8").replace("{name}", "Relations"),
                   encoding="utf-8")
    return root


class StarterRelations(unittest.TestCase):
    def setUp(self):
        self.root = template_game()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        for type_id, subject_id in CAST_SUBJECTS:
            self.store.create(type_id, subject_id.replace("-", " ").title(), subject_id)

    def tearDown(self):
        cleanup(self.root)

    def link(self, type_id, subject_id, rel, target, props=None):
        return add_link(self.store, type_id, subject_id, rel, target, props)

    # --- The declaration set itself -------------------------------------------

    def test_the_template_declares_the_whole_vocabulary(self):
        rels = load_relations(self.game)["relations"]
        self.assertEqual({r["id"] for r in rels}, {
            "describes", "related", "features",
            "drops", "lives_in", "uses_icon", "has",
            "counterpart", "drives", "dispatches", "protects", "hunts",
            "deploys", "opposes", "impersonates", "wields", "employs", "builds"})

    def test_describes_points_at_every_type(self):  # #727
        rel = relation_for(load_relations(self.game), "describes")
        self.assertEqual(rel["from"], ["lore"])
        self.assertEqual(sorted(rel["to"]), sorted(ALL_TYPES))

    def test_related_is_the_one_whole_graph_generic(self):  # Vira: "One generic."
        rel = relation_for(load_relations(self.game), "related")
        self.assertEqual(sorted(rel["from"]), sorted(ALL_TYPES))
        self.assertEqual(sorted(rel["to"]), sorted(ALL_TYPES))
        self.assertEqual(rel["inverse"], "related")

    def test_cast_relations_are_cast_wide(self):
        relations = load_relations(self.game)
        for rel_id in ("counterpart", "dispatches", "protects", "hunts",
                       "deploys", "opposes", "impersonates"):
            rel = relation_for(relations, rel_id)
            self.assertEqual(sorted(rel["from"]), sorted(CAST), rel_id)
            self.assertEqual(sorted(rel["to"]), sorted(CAST), rel_id)

    # The stance words are the ruled defaults (Vira, 2026-12-09): the
    # researched set, ordered as a disposition scale from lowest to
    # highest like Arcanum's reaction words — the order is part of the
    # ruling, so the declaration carries the list in scale sequence.
    STANCE_WORDS = ["lethal", "hostile", "resentful", "wary",
                    "instrumental", "dutiful", "fond", "devoted"]
    STANCE_RELATIONS = ("drives", "dispatches", "protects", "hunts",
                        "opposes", "employs")

    def test_stance_is_declared_on_the_cast_dynamics(self):
        # Design §2: stance rides the cast dynamics relations. (§1.4's
        # per-relation listing names it on four; §2 and the stance
        # research name six — this follows §2.)
        relations = load_relations(self.game)
        for rel_id in self.STANCE_RELATIONS:
            decl = (relation_for(relations, rel_id).get("props") or {}).get("stance")
            self.assertEqual(decl, {"kind": "choice", "values": self.STANCE_WORDS,
                                    "many": True}, rel_id)
        for rel in relations["relations"]:
            if rel["id"] not in self.STANCE_RELATIONS:
                self.assertNotIn("stance", rel.get("props") or {}, rel["id"])

    def test_stance_rides_a_link_as_validated_data(self):
        # The design's worked example (#729), in bare types: the guardian
        # guards the ward as a duty and means to shoot him — one link,
        # both shades as data, not a "DUAL VALENCE:" prose note.
        self.link("character", "guardian", "protects", "character/ward",
                  {"stance": ["dutiful", "lethal"],
                   "note": "her ward, and her intended target", "source": "audit"})
        doc = self.store.load("guardian")
        link = next(l for l in doc["links"] if l["rel"] == "protects")
        self.assertEqual(link["stance"], ["dutiful", "lethal"])
        g = graph(self.store, "character", "guardian")
        shown = next(n for n in g["neighbours"] if n["rel"] == "protects")
        self.assertEqual(shown["props"]["stance"], ["dutiful", "lethal"])
        # The export carries the link whole, stance included.
        doc = export_data(self.store)
        guardian = next(s for s in doc["subjects"] if s["id"] == "guardian")
        exported = next(l for l in guardian["links"] if l["rel"] == "protects")
        self.assertEqual(exported["stance"], ["dutiful", "lethal"])

    def test_one_stance_word_stores_as_a_list(self):
        self.link("character", "ward", "protects", "character/guardian",
                  {"stance": "devoted"})
        doc = self.store.load("ward")
        link = next(l for l in doc["links"] if l["rel"] == "protects")
        self.assertEqual(link["stance"], ["devoted"])

    def test_a_stance_outside_the_declared_words_refuses(self):
        with self.assertRaisesRegex(ValueError, "must be one of"):
            self.link("character", "guardian", "protects", "character/ward",
                      {"stance": ["cuddly"]})
        self.assertEqual(self.store.load("guardian")["links"], [])

    def test_the_cli_writes_and_shows_stance(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["data", "link", "character/guardian", "protects", "character/ward",
                         "--prop", 'stance=["dutiful", "lethal"]',
                         "--game", str(self.root)])
        self.assertEqual(code, 0, out.getvalue())
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["data", "get", "character/guardian", "--game", str(self.root)])
        self.assertEqual(code, 0, out.getvalue())
        self.assertIn("stance=[dutiful, lethal]", out.getvalue())

    # --- The audit's blocked pairs (design §1.5), as bare type pairs ---------

    def test_every_blocked_pair_from_the_audit_links(self):
        pairs = [
            # The deployed mimic was graph-isolated: no enemy->character word.
            ("enemy", "mimic", "hunts", "character/driver"),
            ("enemy", "mimic", "impersonates", "character/runaway"),
            # A boss could not link to the enemy he deploys.
            ("boss", "warlord", "deploys", "enemy/mimic"),
            # An npc drives — the verb was fenced to characters.
            ("npc", "dispatcher", "drives", "equipment/truck"),
            # No npc->npc word: the stop, and the cooperation around it,
            # stand as the generic association (the events ride history).
            ("npc", "dispatcher", "related", "npc/officer"),
            ("npc", "officer", "related", "character/driver"),
            ("character", "runaway", "related", "npc/officer"),
            # No character->boss word: standing enmity is `opposes`.
            ("character", "runaway", "opposes", "boss/warlord"),
            # A character built a thing: no character->decoration word.
            ("character", "driver", "builds", "decoration/diorama"),
            # Roommates: the cast had no generic association at all.
            ("npc", "roommate", "related", "character/driver"),
            # The employer was a lore subject with no `employs` (#731).
            ("lore", "company", "employs", "character/driver"),
            ("lore", "company", "employs", "npc/dispatcher"),
            # Lore documenting lore could only ever say `related` (#727).
            ("lore", "dossier", "describes", "lore/company"),
            ("lore", "dossier", "describes", "story-scene/opening"),
            # A boss holds the sidearm: `wields` was fenced to characters.
            ("boss", "warlord", "wields", "equipment/sidearm"),
            # Loyalty between two characters had no word but counterpart.
            ("character", "guardian", "protects", "character/ward"),
            ("character", "hunter", "hunts", "character/runaway"),
        ]
        for type_id, subject_id, rel, target in pairs:
            with self.subTest(rel=rel, target=target):
                self.link(type_id, subject_id, rel, target,
                          {"note": "canon", "source": "audit"} if rel in
                          ("hunts", "impersonates", "deploys", "drives", "opposes",
                           "builds", "employs", "wields", "protects") else None)

    def test_the_new_links_read_back_under_their_inverses(self):
        self.link("boss", "warlord", "deploys", "enemy/mimic")
        self.link("lore", "company", "employs", "character/driver")
        self.link("character", "driver", "builds", "decoration/diorama")
        self.link("lore", "dossier", "describes", "lore/company")

        def incoming(type_id, subject_id):
            g = graph(self.store, type_id, subject_id)
            return {(n["rel"], n["id"]) for n in g["neighbours"]
                    if n["direction"] == "in"}

        self.assertIn(("deployed_by", "warlord"), incoming("enemy", "mimic"))
        self.assertIn(("employed_by", "company"), incoming("character", "driver"))
        self.assertIn(("built_by", "driver"), incoming("decoration", "diorama"))
        self.assertIn(("described_by", "dossier"), incoming("lore", "company"))

    # --- The rest of the vocabulary --------------------------------------------

    def test_the_world_family_links(self):
        self.link("enemy", "mimic", "drops", "item/key", {"chance": 0.25})
        self.link("npc", "dispatcher", "lives_in", "area/depot")
        self.link("item", "key", "uses_icon", "ui/coin-icon")
        self.link("character", "driver", "has", "customization/uniform",
                  {"slot": "outfit"})
        # uses_icon is max 1: a second icon for the same item refuses.
        self.store.create("ui", "Second Icon", "second-icon")
        with self.assertRaisesRegex(ValueError, "already has 1"):
            self.link("item", "key", "uses_icon", "ui/second-icon")

    def test_features_points_at_anything_that_can_appear(self):
        self.link("story-scene", "opening", "features", "boss/warlord")
        self.link("story-scene", "opening", "features", "item/key")
        self.link("story-scene", "opening", "features", "area/depot")

    def test_dispatches_carries_its_register_prop(self):
        self.link("npc", "dispatcher", "dispatches", "character/driver",
                  {"register": "two-word radio orders", "source": "audit"})
        g = graph(self.store, "npc", "dispatcher")
        link = next(n for n in g["neighbours"] if n["rel"] == "dispatches")
        self.assertEqual(link["props"]["register"], "two-word radio orders")

    def test_drives_also_points_at_a_cast_member(self):
        # Vehicles are cast members in one game, equipment in another.
        self.link("character", "driver", "drives", "character/runaway")

    def test_counterpart_is_symmetric(self):
        self.link("character", "runaway", "counterpart", "character/driver")
        g = graph(self.store, "character", "driver")
        self.assertIn(("counterpart", "runaway"),
                      {(n["rel"], n["id"]) for n in g["neighbours"]})

    # --- The kept gates ----------------------------------------------------------

    def test_the_load_bearing_gates_still_refuse(self):
        # describes still starts from lore only — the direction is the meaning.
        with self.assertRaisesRegex(ValueError, "does not start from character"):
            self.link("character", "driver", "describes", "lore/company")
        # A scene still cannot feature what cannot appear in one.
        with self.assertRaisesRegex(ValueError, "does not point at lore"):
            self.link("story-scene", "opening", "features", "lore/company")
        # An enemy does not employ: `employs` was not widened past its meaning.
        with self.assertRaisesRegex(ValueError, "does not start from enemy"):
            self.link("enemy", "mimic", "employs", "character/driver")
        # Declared props are still validated: no undeclared names, no wrong kinds.
        with self.assertRaisesRegex(ValueError, "no prop"):
            self.link("boss", "warlord", "deploys", "enemy/mimic", {"mood": "smug"})
        with self.assertRaisesRegex(ValueError, "wants a number"):
            self.link("enemy", "mimic", "drops", "item/key", {"chance": "lots"})

    # --- The surfaces --------------------------------------------------------------

    def test_the_cli_link_surface_accepts_the_blocked_pairs(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["data", "link", "boss/warlord", "deploys", "enemy/mimic",
                         "--game", str(self.root)])
        self.assertEqual(code, 0, out.getvalue())
        with redirect_stdout(out):
            code = main(["data", "link", "lore/company", "employs", "character/driver",
                         "--prop", "note=on the books", "--game", str(self.root)])
        self.assertEqual(code, 0, out.getvalue())

    def test_check_is_clean_on_a_fresh_template_game(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["data", "export", "--game", str(self.root)])
        self.assertEqual(code, 0, out.getvalue())
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["check", "--game", str(self.root)])
        self.assertEqual(code, 0, out.getvalue())
        self.assertIn("OK", out.getvalue())


if __name__ == "__main__":
    unittest.main()
