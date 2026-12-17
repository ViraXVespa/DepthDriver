"""Scenarios: contributable routes to an outcome (dd.scenario/1, scenarios.md §5.6-§5.11)."""
import unittest
from pathlib import Path

from depthdriver import yamlio
from depthdriver.catalog import scenarios as sc
from depthdriver.config.load import load_game
from depthdriver.core.store import Layout, Store
from tests.helpers import GameCase, LoadedGameCase

FIXTURE = Path("tests/fixtures/minigame")

BASE = {"schema": "dd.scenario/1", "id": "coin-route", "version": "1.0.0",
        "label": "A shiny coin", "asks": ["shiny coin"],
        "makes": [{"type": "coin", "as": "coin"}],
        "uses": {"types": ["coin@1"], "kinds": ["still"]}}


def write_scenario(game_root: Path, doc: dict, tier: str = "game") -> Path:
    folder = (game_root / "depthdriver" / "scenarios") if tier == "game" else None
    assert folder is not None
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{doc['id']}.yaml"
    path.write_text(yamlio.dumps(doc), encoding="utf-8")
    return path


class TestScenarioFiles(LoadedGameCase):
    def test_fixture_scenario_lists_from_the_game_tier(self):
        found = sc.list_scenarios(self.root)
        self.assertEqual([s["id"] for s in found["scenarios"]], ["hero-and-coin"])
        self.assertEqual(found["scenarios"][0]["_source"], "game")
        self.assertEqual(found["broken"], [])

    def test_shipped_catalog_is_empty(self):
        # OQ3: no shipped scenarios until the first bricks land; only
        # game-tier files list. The committed empty directory was a
        # placeholder (issue #965). A missing tier lists nothing.
        from depthdriver import REPO_DIR
        self.assertFalse((REPO_DIR / "scenarios").exists())
        found = sc.list_scenarios(Path("/nonexistent-game"))
        self.assertEqual(found["scenarios"], [])
        self.assertEqual(found["broken"], [])

    def test_broken_file_is_listed_and_never_breaks_the_list(self):
        bad = self.root / "depthdriver" / "scenarios" / "broken-one.yaml"
        bad.write_text("schema: dd.scenario/1\nid: [unclosed\n", encoding="utf-8")
        found = sc.list_scenarios(self.root)
        self.assertEqual([s["id"] for s in found["scenarios"]], ["hero-and-coin"])
        self.assertEqual(len(found["broken"]), 1)
        self.assertIn("broken-one.yaml", found["broken"][0]["path"])

    def test_bad_shape_is_refused_in_plain_words(self):
        doc = dict(BASE, schema="dd.scenario/2")
        with self.assertRaises(ValueError):
            sc.normalize_scenario(doc)

    def test_a_bad_id_is_refused_by_the_schema(self):
        with self.assertRaises(ValueError) as cm:
            sc.normalize_scenario({**BASE, "id": "Bad_Id"})
        self.assertIn("does not match ^[a-z0-9][a-z0-9-]*$", str(cm.exception))


class TestValidate(LoadedGameCase):
    def test_fixture_scenario_is_valid(self):
        scenario = sc.get_scenario(self.root, "hero-and-coin")
        self.assertEqual(sc.validate_scenario(self.game, scenario), [])

    def test_unknown_pin_and_kind_are_named(self):
        doc = sc.normalize_scenario({**BASE, "uses": {"types": ["coin@1", "ghost@1"], "kinds": ["nope"]}})
        problems = sc.validate_scenario(self.game, doc)
        self.assertTrue(any("ghost" in p for p in problems), problems)
        self.assertTrue(any("nope" in p for p in problems), problems)

    def test_type_and_op_pin_majors_are_checked(self):
        # Issue #1281: the @major half of a type or op pin was parsed, then
        # discarded — coin@99 validated exactly like coin@1. Bricks were
        # the only features whose pins were checked against a version.
        doc = sc.normalize_scenario({**BASE, "uses": {
            "types": ["coin@99"], "ops": ["align@99"], "kinds": ["still"]}})
        problems = sc.validate_scenario(self.game, doc)
        self.assertTrue(any("coin" in p and "no version @99" in p for p in problems), problems)
        self.assertTrue(any("align" in p and "no version @99" in p for p in problems), problems)

    def test_a_versioned_type_satisfies_its_own_major(self):
        path = self.root / "depthdriver" / "types" / "coin.yaml"
        doc = yamlio.load(path)
        doc["version"] = "2.0.0"
        path.write_text(yamlio.dumps(doc), encoding="utf-8")
        game = load_game(self.root)
        ok = sc.normalize_scenario({**BASE, "uses": {"types": ["coin@2"], "kinds": ["still"]}})
        self.assertEqual(sc.validate_scenario(game, ok), [])
        old = sc.normalize_scenario({**BASE, "uses": {"types": ["coin@1"], "kinds": ["still"]}})
        problems = sc.validate_scenario(game, old)
        self.assertTrue(any("coin" in p and "no version @1" in p for p in problems), problems)

    def test_makes_type_must_be_pinned(self):
        doc = sc.normalize_scenario({**BASE, "makes": [{"type": "slime", "as": "slime"}]})
        problems = sc.validate_scenario(self.game, doc)
        self.assertTrue(any("does not pin" in p for p in problems), problems)

    def test_link_to_unknown_outline_is_named(self):
        doc = sc.normalize_scenario({**BASE, "makes": [
            {"type": "coin", "as": "coin", "link": {"rel": "carried_by", "to": "hero"}}]})
        problems = sc.validate_scenario(self.game, doc)
        self.assertTrue(any("does not make" in p for p in problems), problems)


class TestResolveAndFind(GameCase):
    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.scenario = sc.get_scenario(self.root, "hero-and-coin")

    def test_resolve_sorts_features_into_the_four_buckets(self):
        report = sc.resolve_scenario(self.game, self.scenario)
        have_ids = {(f["kind"], f["id"]) for f in report["have"]}
        self.assertIn(("type", "hero"), have_ids)
        self.assertIn(("type", "coin"), have_ids)
        self.assertEqual(report["would_add"], [])
        self.assertEqual(report["conflicts"], [])
        self.assertEqual(report["not_available"], [])
        self.assertEqual(report["styles"], "Works with any style pack")
        self.assertIn("Makes a hero", report["makes_words"])

    def test_kind_words_are_plain_not_ids(self):
        # The route card read "still work (Picture from a description (Qwen
        # Image))" — a raw kind id and nested parentheses. Kind rows and the
        # have-list name the kind in plain words and the setup by its label.
        report = sc.resolve_scenario(self.game, self.scenario)
        (row,) = report["kinds"]
        self.assertEqual(row["kind"], "still")
        self.assertFalse(row["words"].startswith("still"), row["words"])
        self.assertNotIn(" work", row["words"])
        kind_feats = [f for f in report["have"] if f["kind"] == "kind"]
        self.assertTrue(kind_feats)
        for feat in kind_feats:
            self.assertTrue(feat["words"].startswith("Pictures"), feat["words"])
            self.assertNotIn(" work (", feat["words"])

    def test_type_and_op_pins_at_the_wrong_major_conflict(self):
        # Issue #1281: a present feature at the wrong major is a conflict
        # ("Different version"), not a silent "You have this" — the brick
        # path's behaviour, now the type and op paths' too.
        doc = sc.normalize_scenario({**BASE, "id": "future-route", "uses": {
            "types": ["coin@99"], "ops": ["align@99"], "kinds": ["still"]}})
        report = sc.resolve_scenario(self.game, doc)
        conflicts = {(f["kind"], f["id"]) for f in report["conflicts"]}
        self.assertIn(("type", "coin"), conflicts)
        self.assertIn(("op", "align"), conflicts)
        have = {(f["kind"], f["id"]) for f in report["have"]}
        self.assertNotIn(("type", "coin"), have)
        self.assertNotIn(("op", "align"), have)
        words = {f["id"]: f["words"] for f in report["conflicts"]}
        self.assertIn("you have version 1.0.0", words["coin"])
        self.assertEqual(report["route_label"], sc.UNTESTED_LABEL)

    def test_starter_pin_at_the_wrong_major_conflicts(self):
        # npc is a starter the minigame does not have: at @1 it would-add;
        # at @2 the available starter is a different version, not a promise.
        doc = sc.normalize_scenario({**BASE, "id": "npc-future",
                                     "makes": [{"type": "npc", "as": "guide"}],
                                     "uses": {"types": ["npc@2"], "kinds": ["still"]}})
        problems = sc.validate_scenario(self.game, doc)
        self.assertTrue(any("npc" in p and "no version @2" in p for p in problems), problems)
        report = sc.resolve_scenario(self.game, doc)
        self.assertEqual([f["id"] for f in report["would_add"]], [])
        (conflict,) = [f for f in report["conflicts"] if f["id"] == "npc"]
        self.assertIn("version 1.0.0 is available", conflict["words"])

    def test_missing_brick_resolves_not_available(self):
        doc = sc.normalize_scenario({**BASE, "id": "needs-brick",
                                     "uses": {"types": ["coin@1"], "bricks": ["paperdoll@1"]}})
        report = sc.resolve_scenario(self.game, doc)
        self.assertEqual([f["id"] for f in report["not_available"]], ["paperdoll"])

    def test_find_matches_asks_phrases_deterministically(self):
        matches = sc.find_scenarios(self.game, "please, a hero with a coin")
        self.assertEqual([m["scenario"]["id"] for m in matches], ["hero-and-coin"])
        self.assertEqual(sc.find_scenarios(self.game, "unrelated words entirely"), [])

    def test_find_asks_match_whole_words_not_substrings(self):
        # Issue #1912's repro: the ask "hero and coin" must not fire
        # inside "superhero and coins", and filler-word overlap alone
        # ("a", "who") must not carry a label match.
        for query in ("who is a cat", "a dragon who breathes fire",
                      "superhero and coins"):
            self.assertEqual(sc.find_scenarios(self.game, query), [], query)

    def test_find_whole_word_ask_still_matches(self):
        matches = sc.find_scenarios(self.game, "i want a hero and coin, please")
        self.assertEqual([m["scenario"]["id"] for m in matches], ["hero-and-coin"])

    def test_find_label_match_counts_content_words_only(self):
        # No ask phrase stands whole in this request; the label's
        # content words do, across different filler words.
        matches = sc.find_scenarios(self.game, "the hero carries the coin")
        self.assertEqual([m["scenario"]["id"] for m in matches], ["hero-and-coin"])
        # One shared content word is not a label match.
        self.assertEqual(sc.find_scenarios(self.game, "hero villain"), [])


class TestApply(GameCase):
    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.scenario = sc.get_scenario(self.root, "hero-and-coin")
        self.store = Store(self.game, Layout.sim(self.game))

    def test_plan_writes_nothing(self):
        before = self.store.list_subjects()
        plan = sc.plan_apply(self.game, self.scenario, "Wren")
        self.assertEqual(len(plan["subjects"]), 2)
        self.assertEqual(self.store.list_subjects(), before)
        self.assertFalse(self.store.exists("wren"))

    def test_a_skipped_first_outline_does_not_take_the_bare_name(self):
        doc = sc.normalize_scenario({
            **BASE, "id": "ghost-then-hero",
            "makes": [{"type": "ghost", "as": "gone"},
                      {"type": "hero", "as": "hero"},
                      {"type": "coin", "as": "coin"}],
            "uses": {"types": ["ghost@1", "hero@1", "coin@1"], "kinds": ["still"]}})
        plan = sc.plan_apply(self.game, doc, "Wren")
        result = sc.apply_scenario(self.game, self.store, doc, "Wren")
        self.assertEqual([s["name"] for s in plan["subjects"]], ["Wren", "Wren coin"])
        self.assertEqual([c["name"] for c in result["created"]], ["Wren", "Wren coin"])
        self.assertEqual([s["type"] for s in result["skipped"]], ["ghost"])
        self.assertEqual([s["name"] for s in result["subjects"]],
                         [c["name"] for c in result["created"]])

    def test_a_would_add_type_is_not_promised_as_a_file(self):
        # npc is a starter the minigame does not have, so resolve calls it
        # would-add. Apply never writes that type file and skips its outline.
        doc = sc.normalize_scenario({
            **BASE, "id": "npc-and-hero",
            "makes": [{"type": "npc", "as": "guide"},
                      {"type": "hero", "as": "hero"}],
            "uses": {"types": ["npc@1", "hero@1"], "kinds": ["still"]}})
        report = sc.resolve_scenario(self.game, doc)
        self.assertIn("npc", [f["id"] for f in report["would_add"]])
        plan = sc.plan_apply(self.game, doc, "Wren")
        self.assertFalse(any("types/" in f["path"] for f in plan["files"]), plan["files"])
        self.assertEqual([(s["type"], s["name"]) for s in plan["subjects"]], [("hero", "Wren")])
        result = sc.apply_scenario(self.game, self.store, doc, "Wren")
        self.assertFalse((self.root / "depthdriver" / "types" / "npc.yaml").exists())
        self.assertFalse(any(str(p).startswith("depthdriver/types/") for p in result["files_written"]))
        self.assertEqual([c["type"] for c in result["created"]], ["hero"])
        self.assertEqual([s["type"] for s in result["skipped"]], ["npc"])

    def test_apply_creates_stamped_linked_subjects(self):
        plan = sc.plan_apply(self.game, self.scenario, "Wren")
        self.assertEqual(plan["links_not_made"], [])
        result = sc.apply_scenario(self.game, self.store, self.scenario, "Wren")
        self.assertEqual(result["links_not_made"], [])
        self.assertEqual([c["id"] for c in result["created"]], ["wren", "wren-coin"])
        hero = self.store.load("wren")
        self.assertEqual(hero["scenario"], "hero-and-coin@1.0.0")
        self.assertEqual(hero["links"], [{"rel": "carries", "id": "wren-coin"}])
        coin = self.store.load("wren-coin")
        self.assertEqual(coin["scenario"], "hero-and-coin@1.0.0")

    def test_a_refused_link_is_named_not_silently_dropped(self):
        # Issue #1917: the coin outline links {rel: drops, to: hero}, but
        # this game's drops goes slime->coin. Apply still creates both
        # subjects; the link it cannot make is a named row on the plan and
        # on the result, with the reason — never a silent drop.
        doc = sc.normalize_scenario({
            **BASE, "id": "typo-link",
            "makes": [{"type": "hero", "as": "hero"},
                      {"type": "coin", "as": "coin", "link": {"rel": "drops", "to": "hero"}}],
            "uses": {"types": ["hero@1", "coin@1"], "kinds": ["still"]}})
        plan = sc.plan_apply(self.game, doc, "Kip")
        result = sc.apply_scenario(self.game, self.store, doc, "Kip")
        self.assertEqual([c["id"] for c in result["created"]], ["kip", "kip-coin"])
        for rows in (plan["links_not_made"], result["links_not_made"]):
            (row,) = rows
            self.assertEqual((row["as"], row["rel"], row["to"]), ("coin", "drops", "hero"))
            self.assertIn("'drops' goes from a slime to a coin", row["reason"])
        self.assertEqual(self.store.load("kip")["links"], [])
        self.assertEqual(self.store.load("kip-coin")["links"], [])

    def test_show_card_names_the_problem(self):
        # Issue #1917: the resolve report already carries the problem;
        # the route card `dd scenarios show` prints must name it too.
        from depthdriver.cli.scenarios import _report_lines
        doc = sc.normalize_scenario({
            **BASE, "id": "typo-link",
            "makes": [{"type": "hero", "as": "hero"},
                      {"type": "coin", "as": "coin", "link": {"rel": "drops", "to": "hero"}}],
            "uses": {"types": ["hero@1", "coin@1"], "kinds": ["still"]}})
        lines = _report_lines(sc.resolve_scenario(self.game, doc))
        self.assertTrue(any(line.startswith("  Problem:") and "drops" in line
                            for line in lines), lines)


class TestStarterGeneration(LoadedGameCase):
    """Setup generates one starter scenario per type the game is set up
    to make, from the project's configuration (issue #1935)."""

    def test_one_starter_per_type_in_config_order(self):
        docs = sc.starter_scenarios(self.game)
        self.assertEqual([d["id"] for d in docs],
                         ["starter-hero", "starter-slime", "starter-coin", "starter-lore"])
        hero = docs[0]
        self.assertEqual(hero["label"], "One hero")
        self.assertEqual(hero["makes"], [{"type": "hero", "as": "hero"}])
        self.assertEqual(hero["uses"]["types"], ["hero@1"])
        self.assertEqual(hero["uses"]["bricks"], [])
        self.assertEqual(hero["uses"]["ops"], [])
        self.assertNotIn("fits", hero)  # evidence is measured, never generated

    def test_kinds_come_from_the_types_declared_capabilities(self):
        by_id = {d["id"]: d for d in sc.starter_scenarios(self.game)}
        # hero's steps need mesh and clips; the kinds stand in KINDS order.
        self.assertEqual(by_id["starter-hero"]["uses"]["kinds"], ["mesh", "video"])
        # coin's steps need pictures, which still workflows make.
        self.assertEqual(by_id["starter-coin"]["uses"]["kinds"], ["still"])
        # lore declares no capabilities, so its starter names no kinds.
        self.assertEqual(by_id["starter-lore"]["uses"]["kinds"], [])

    def test_generated_starters_validate_clean_against_the_game(self):
        for doc in sc.starter_scenarios(self.game):
            candidate = sc.normalize_scenario(doc)
            self.assertEqual(sc.validate_scenario(self.game, candidate), [], doc["id"])

    def test_no_pack_named_defaults_to_any(self):
        for doc in sc.starter_scenarios(self.game):
            self.assertEqual(doc["styles"], ["any"])
        report = sc.write_starters(self.game)
        self.assertIsNone(report["pack"])
        self.assertFalse(report["pack_missing"])

    def test_the_config_named_pack_is_written_for(self):
        cfg = self.root / "depthdriver.toml"
        cfg.write_text(cfg.read_text(encoding="utf-8").replace(
            "[style]\n", "[style]\npack = \"pixel-art@1\"\n", 1), encoding="utf-8")
        game = load_game(self.root)
        self.assertIsNotNone(game.pack)
        for doc in sc.starter_scenarios(game):
            self.assertEqual(doc["styles"], ["pixel-art@1"])
        report = sc.write_starters(game)
        self.assertEqual(report["pack"], "pixel-art@1")
        self.assertFalse(report["pack_missing"])

    def test_a_pack_named_but_missing_defaults_in_the_open(self):
        cfg = self.root / "depthdriver.toml"
        cfg.write_text(cfg.read_text(encoding="utf-8").replace(
            "[style]\n", "[style]\npack = \"nope@1\"\n", 1), encoding="utf-8")
        game = load_game(self.root)
        self.assertIsNone(game.pack)
        for doc in sc.starter_scenarios(game):
            self.assertEqual(doc["styles"], ["any"])
        report = sc.write_starters(game)
        self.assertIsNone(report["pack"])
        self.assertTrue(report["pack_missing"])

    def test_write_starters_lands_in_the_game_tier_and_never_overwrites(self):
        report = sc.write_starters(self.game)
        self.assertEqual(sorted(report["written"]),
                         ["starter-coin", "starter-hero", "starter-lore", "starter-slime"])
        self.assertEqual(report["kept"], [])
        found = sc.list_scenarios(self.root)
        self.assertEqual({s["id"] for s in found["scenarios"]},
                         {"hero-and-coin", "starter-hero", "starter-slime",
                          "starter-coin", "starter-lore"})
        self.assertEqual(found["broken"], [])
        # An edited starter is the game's own: a second write keeps it.
        path = self.root / "depthdriver" / "scenarios" / "starter-coin.yaml"
        path.write_text(path.read_text(encoding="utf-8") + "# my own edit\n", encoding="utf-8")
        settled = path.read_bytes()
        report = sc.write_starters(self.game)
        self.assertEqual(report["written"], [])
        self.assertEqual(sorted(report["kept"]),
                         ["starter-coin", "starter-hero", "starter-lore", "starter-slime"])
        self.assertEqual(path.read_bytes(), settled)


class TestDamagedMarks(LoadedGameCase):
    """A damaged marks file must not take down the Scenarios door (issue #1330)."""

    def test_damaged_marks_degrade_to_no_marks(self):
        from depthdriver.studio.backend import ApiError, Backend

        backend = Backend(self.game)
        path = backend.status.store.backend.marks_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            '{"schema": "dd.status/1", "workflows": {"qwen-int8": {"state": "fine"}}}\n',
            encoding="utf-8")
        with self.assertRaises(ApiError):
            backend.marks()
        self.assertEqual(backend._scenario_marks(), {})
        found = backend.find_scenarios("hero")
        self.assertIn("matches", found)


if __name__ == "__main__":
    unittest.main()
