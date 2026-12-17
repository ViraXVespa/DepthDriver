import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from depthdriver import yamlio
from depthdriver.config.find import GameNotFound, find_game
from depthdriver.config.load import load_game
from depthdriver.core import catalog
from depthdriver.config.schema import validate
from tests.helpers import MINIGAME, REPO, cleanup, fresh_game, template_game

TEMPLATE = REPO / "depthdriver" / "templates" / "game"


class Discovery(unittest.TestCase):
    def setUp(self):
        self.game = fresh_game()

    def tearDown(self):
        cleanup(self.game)

    def test_explicit_wins(self):
        root, how = find_game(str(self.game), cwd=Path("/"), env={"DD_GAME": "/nowhere"})
        self.assertEqual((root, how), (self.game.resolve(), "--game"))

    def test_env_next(self):
        root, how = find_game(None, cwd=Path("/"), env={"DD_GAME": str(self.game)})
        self.assertEqual(how, "DD_GAME")

    def test_walk_up(self):
        deep = self.game / "depthdriver" / "types"
        root, how = find_game(None, cwd=deep, env={})
        self.assertEqual(root, self.game.resolve())

    def test_superproject(self):
        from depthdriver.config.find import _superproject
        dd = self.game.parent / "dd-src"
        dd.mkdir()
        (dd / "README.md").write_text("x")
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "protocol.file.allow=always"]
        try:
            for args, cwd in ((["init", "-q"], dd), (["add", "."], dd), (["commit", "-qm", "x"], dd), (["init", "-q"], self.game),
                              (["submodule", "add", "-q", str(dd), "tools/depthdriver"], self.game)):
                subprocess.run(git + args, cwd=cwd, check=True, capture_output=True)
        except (OSError, subprocess.CalledProcessError) as exc:
            self.skipTest(f"git submodule not available: {exc}")
        self.assertEqual(_superproject(self.game / "tools" / "depthdriver").resolve(), self.game.resolve())

    def test_not_found(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(GameNotFound):
            find_game(None, cwd=Path(tmp), env={})

    def test_explicit_non_store_names_the_remedy(self):
        # Issue #2061: the refusal a caller meets first must name the
        # state and the next step, not only the missing file.
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(GameNotFound) as caught:
                find_game(tmp, cwd=Path("/"), env={})
        words = str(caught.exception)
        self.assertIn("not a DepthDriver store", words)
        self.assertIn("dd init", words)


class Loading(unittest.TestCase):
    def test_minigame_clean(self):
        g = load_game(MINIGAME)
        self.assertEqual(g.problems, [])
        self.assertEqual(g.type_ids(), ["hero", "slime", "coin", "lore"])
        self.assertEqual(g.steps("slime"), ["details", "look", "big", "small"])
        self.assertTrue(g.protected("keeper", "body"))
        self.assertFalse(g.protected("keeper", "generate"))
        self.assertEqual(g.reserved, ["keeper"])
        self.assertTrue(g.hidden("secret.png") and g.hidden("x-deadbeef.png"))
        self.assertEqual(len(g.coverage_slots()), 2)

    def test_presets_and_lists_resolve(self):
        g = load_game(MINIGAME)
        details = g.step_spec("hero", "details")["fields"][0]
        self.assertEqual(details["key"], "summary")
        clips = next(f for f in g.step_spec("hero", "animation")["fields"] if f["key"] == "clips")
        self.assertEqual(clips["options"], ["idle", "walk", "jump"])

    def test_style_extend_and_replace(self):
        g = load_game(MINIGAME)
        self.assertEqual(g.style_for("coin")["prompt"], "One shiny coin.")
        self.assertIn("Tiny test sprite.", g.style_for("hero")["prompt"])

    def test_template_game_clean(self):
        game = fresh_game(TEMPLATE)
        try:
            cfg = game / "depthdriver.toml"
            cfg.write_text(cfg.read_text().replace("{name}", "T"))
            g = load_game(game)
            self.assertEqual(g.problems, [])
            self.assertGreaterEqual(len(g.type_ids()), 8)
        finally:
            cleanup(game)

    def test_template_steps_have_their_recipes(self):
        # A step whose actions read a recipe is unwired in the studio until
        # recipes/<type>/<step>.yaml exists (flow.available's recipe gap).
        # The starter template must ship every such recipe — no exceptions:
        # #323 made character's traits step declaration-only (no recipe-reading
        # actions) and gave customization its piece recipe, emptying this pin.
        from depthdriver.core import flow
        game = fresh_game(TEMPLATE)
        try:
            cfg = game / "depthdriver.toml"
            cfg.write_text(cfg.read_text().replace("{name}", "T"))
            g = load_game(game)
            acts = catalog.actions()
            missing = {(t, st["id"]) for t in g.type_ids() for st in flow.plan(g, t)
                       for a in st["actions"]
                       if (acts.get(a) or {}).get("wired") and (acts.get(a) or {}).get("recipe")
                       and g.recipe(t, st["id"]) is None}
            self.assertEqual(missing, set())
        finally:
            cleanup(game)

    def test_starter_animation_steps_ship_their_own_recipes(self):
        # An animation step with no recipe composes a packet of the style
        # lock and the type line only (issue #1021). Every starter type
        # that declares the step ships its own words: the shared negative
        # and the flat magenta stage, and a pose that is not another
        # type's pose.
        game = fresh_game(TEMPLATE)
        try:
            cfg = game / "depthdriver.toml"
            cfg.write_text(cfg.read_text().replace("{name}", "T"))
            g = load_game(game)
            types = ["character", "boss", "enemy", "sub-boss", "npc"]
            prompts = {}
            for type_id in types:
                self.assertIn("animation", g.steps(type_id), type_id)
                recipe = g.recipe(type_id, "animation")
                self.assertIsNotNone(recipe, type_id)
                self.assertEqual(validate(recipe, "recipe", type_id), [])
                self.assertEqual(recipe["role"], "isolated")
                self.assertIn("flat magenta background", recipe["prompt"])
                self.assertIn("even light", recipe["prompt"])
                self.assertEqual(
                    recipe["negative"],
                    "extra subject, crowd, collage, scenery, white background, "
                    "text, letters, watermark, border, frame, blurry")
                prompts[type_id] = recipe["prompt"]
            self.assertEqual(len(set(prompts.values())), len(types))
            self.assertIn("plain proportions", prompts["character"])
            self.assertIn("ready stance", prompts["boss"])
            self.assertIn("crouched", prompts["enemy"])
            self.assertIn("Larger than a normal foe", prompts["sub-boss"])
        finally:
            cleanup(game)

    def test_template_smooth_steps_have_views(self):
        # smooth reads its per-view prompts from the step recipe's `views:`
        # block and refuses in plain words without one (drivers/views).
        # Every starter step that offers smooth must ship a recipe whose
        # views compose into the four body pictures — #278: the enemy, boss
        # and sub-boss model recipes shipped without a block, so smooth
        # could never run for those types in a fresh game.
        from depthdriver.core import flow
        from depthdriver.drivers import views
        game = fresh_game(TEMPLATE)
        try:
            cfg = game / "depthdriver.toml"
            cfg.write_text(cfg.read_text().replace("{name}", "T"))
            g = load_game(game)
            bad = []
            for t in g.type_ids():
                for st in flow.plan(g, t):
                    if "smooth" not in st["actions"]:
                        continue
                    recipe = g.recipe(t, st["id"])
                    if recipe is None:
                        bad.append(f"{t}/{st['id']}: no recipe")
                        continue
                    try:
                        rows = views.view_rows(recipe)
                    except ValueError as e:
                        bad.append(f"{t}/{st['id']}: {e}")
                        continue
                    if [r["slot"] for r in rows] != ["front", "left", "right", "back"]:
                        bad.append(f"{t}/{st['id']}: views do not make the four body pictures")
            self.assertEqual(bad, [])
        finally:
            cleanup(game)

    def test_template_reaches_every_wired_action(self):
        # A wired action no step offers is a dead end in the studio: every
        # wired action must be offered on some step of a fresh template
        # game's plans (type steps plus the synthetic start and export
        # steps), run on pictures through the finish chain, or be named
        # here as deliberately step-less. #286: guide-redraw was wired but
        # offered on no starter step, so the guide loop's redraw half was
        # unreachable out of the box.
        from depthdriver.core import chain, flow
        game = fresh_game(TEMPLATE)
        try:
            cfg = game / "depthdriver.toml"
            cfg.write_text(cfg.read_text().replace("{name}", "T"))
            g = load_game(game)
            offered = {a for t in g.type_ids() for st in flow.plan(g, t) for a in st["actions"]}
            # correct is a prepare action for the review flow: it takes a
            # review (not a step's fields) and makes no picture of its own.
            step_less = {"correct"}
            unreachable = {a for a, s in catalog.actions().items() if s.get("wired")}
            unreachable -= offered | set(chain.FINISH_ACTIONS) | step_less
            self.assertEqual(unreachable, set())
        finally:
            cleanup(game)

    def test_problems_are_listed_not_raised(self):
        game = fresh_game()
        try:
            (game / "depthdriver" / "types" / "slime.yaml").write_text("schema: dd.type/1\nid: slime\nlabel: Slime\nsteps:\n- id: look\n  fields:\n  - {use: nope}\n")
            (game / "depthdriver" / "recipes" / "ghost").mkdir()
            (game / "depthdriver" / "recipes" / "ghost" / "art.yaml").write_text("schema: dd.recipe/1\nprompt: x\n")
            g = load_game(game)
            text = "\n".join(g.problems)
            self.assertIn("nope", text)
            self.assertIn("ghost", text)
        finally:
            cleanup(game)

    def test_two_fields_with_one_key_in_a_step_are_a_problem(self):
        game = fresh_game()
        try:
            (game / "depthdriver" / "types" / "slime.yaml").write_text(
                "schema: dd.type/1\nid: slime\nlabel: Slime\nsteps:\n- id: look\n  fields:\n"
                "  - {key: note, label: Note, kind: text}\n"
                "  - {key: note, label: Note again, kind: number}\n")
            g = load_game(game)
            text = "\n".join(g.problems)
            self.assertIn("'note'", text)
            self.assertIn("'text'", text)
            self.assertIn("'number'", text)
            self.assertIn("listed twice", text)
        finally:
            cleanup(game)

    def test_two_fields_with_one_key_and_one_kind_are_a_problem(self):
        game = fresh_game()
        try:
            (game / "depthdriver" / "types" / "slime.yaml").write_text(
                "schema: dd.type/1\nid: slime\nlabel: Slime\nsteps:\n- id: look\n  fields:\n"
                "  - {key: note, label: Note, kind: text}\n"
                "  - {key: note, label: Note once more, kind: text}\n")
            g = load_game(game)
            self.assertTrue(any("'note'" in p and "listed twice" in p for p in g.problems), g.problems)
        finally:
            cleanup(game)

    def test_a_preset_and_a_plain_field_landing_on_one_key_are_a_problem(self):
        game = fresh_game()
        try:
            (game / "depthdriver" / "types" / "slime.yaml").write_text(
                "schema: dd.type/1\nid: slime\nlabel: Slime\nsteps:\n- id: look\n  fields:\n"
                "  - {use: summary}\n"
                "  - {key: summary, label: Summary, kind: long}\n")
            g = load_game(game)
            self.assertTrue(any("'summary'" in p and "listed twice" in p for p in g.problems), g.problems)
        finally:
            cleanup(game)

    def test_two_fields_with_one_key_in_a_facet_are_a_problem(self):
        game = fresh_game()
        try:
            (game / "depthdriver" / "types" / "slime.yaml").write_text(
                "schema: dd.type/1\nid: slime\nlabel: Slime\nsteps:\n- id: look\n  fields:\n"
                "  - {key: note, label: Note, kind: text}\n"
                "facets:\n- id: lore\n  fields:\n"
                "  - {key: tale, label: Tale, kind: long}\n"
                "  - {key: tale, label: Tale again, kind: long}\n")
            g = load_game(game)
            self.assertTrue(any("'tale'" in p and "listed twice" in p for p in g.problems), g.problems)
        finally:
            cleanup(game)

    def test_unreadable_content_is_a_problem_not_a_crash(self):
        game = fresh_game()
        try:
            (game / "depthdriver" / "lists.yaml").write_text("[\n")
            (game / "depthdriver" / "types" / "_fields.yaml").write_text("- not-a-mapping\n")
            (game / "depthdriver" / "types" / "broken.yaml").write_text("schema: [\n")
            g = load_game(game)
            text = "\n".join(g.problems)
            self.assertIn("lists.yaml", text)
            self.assertIn("_fields.yaml", text)
            self.assertIn("broken.yaml", text)
            self.assertIsInstance(g.lists, dict)
        finally:
            cleanup(game)

    def test_a_non_map_lists_file_is_a_problem_not_a_crash(self):
        game = fresh_game()
        try:
            (game / "depthdriver" / "lists.yaml").write_text("- just-a-list\n")
            g = load_game(game)
            text = "\n".join(g.problems)
            self.assertIn("lists.yaml", text)
            self.assertIsInstance(g.lists, dict)
            self.assertNotIn("just-a-list", g.lists)
        finally:
            cleanup(game)

    @unittest.skipUnless(os.environ.get("DD_EXTRA_GAME"), "set DD_EXTRA_GAME to also load a real game's config")
    def test_extra_game_clean(self):
        self.assertEqual(load_game(Path(os.environ["DD_EXTRA_GAME"])).problems, [])


class Encodings(unittest.TestCase):
    """Issue #1855: files saved by ordinary Windows tools carry a
    byte-order mark (UTF-8 from Out-File -Encoding utf8 and older Notepad,
    UTF-16 from PowerShell's `>` and Out-File defaults). A marked file is
    the same file and loads as its unmarked twin; a file in an encoding no
    mark explains is a problem in plain words — never a traceback, and
    never the silently emptied game the BOM config once produced."""

    def test_a_bom_config_loads_as_its_unmarked_twin(self):
        game = fresh_game()
        try:
            cfg = game / "depthdriver.toml"
            plain = load_game(game)
            cfg.write_bytes(b"\xef\xbb\xbf" + cfg.read_bytes())
            marked = load_game(game)
            self.assertEqual(marked.problems, [])
            self.assertEqual(marked.config, plain.config)
            self.assertEqual(marked.type_ids(), plain.type_ids())
        finally:
            cleanup(game)

    def test_a_utf16_config_is_a_problem_in_plain_words(self):
        game = fresh_game()
        try:
            cfg = game / "depthdriver.toml"
            cfg.write_bytes(b"\xff\xfe" + cfg.read_bytes().decode("utf-8").encode("utf-16-le"))
            g = load_game(game)
            self.assertEqual(len(g.problems), 1)
            self.assertIn("depthdriver.toml: is not UTF-8 text (saved as UTF-16?)", g.problems[0])
        finally:
            cleanup(game)

    def test_a_malformed_config_still_refuses_plainly(self):
        game = fresh_game()
        try:
            (game / "depthdriver.toml").write_text("name = = not toml\n")
            g = load_game(game)
            self.assertEqual(len(g.problems), 1)
            self.assertIn("depthdriver.toml", g.problems[0])
        finally:
            cleanup(game)

    def test_a_marked_type_file_loads_as_its_unmarked_twin(self):
        for bom, encoding in ((b"\xef\xbb\xbf", "utf-8"), (b"\xff\xfe", "utf-16-le"),
                              (b"\xfe\xff", "utf-16-be"), (b"\xff\xfe\x00\x00", "utf-32-le")):
            game = fresh_game()
            try:
                path = game / "depthdriver" / "types" / "hero.yaml"
                text = path.read_bytes().decode("utf-8")
                path.write_bytes(bom + text.encode(encoding))
                g = load_game(game)
                self.assertEqual(g.problems, [], f"{encoding} mark: {g.problems}")
                self.assertIn("hero", g.type_ids())
            finally:
                cleanup(game)

    def test_undecodable_content_is_a_problem_not_a_crash(self):
        game = fresh_game()
        try:
            (game / "depthdriver" / "lists.yaml").write_bytes(b"\x80\x81\x82\x83")
            g = load_game(game)
            text = "\n".join(g.problems)
            self.assertIn("lists.yaml: is not UTF-8 text (saved as UTF-16?)", text)
            self.assertIsInstance(g.lists, dict)
        finally:
            cleanup(game)

    def test_a_mark_inside_a_yaml_value_is_content_not_a_signature(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "doc.yaml"
            path.write_text('name: "a\ufeffb"\n', encoding="utf-8")
            self.assertEqual(yamlio.load(path), {"name": "a\ufeffb"})

    def test_an_edit_reads_a_bom_config(self):
        from depthdriver.config.load import read_config, set_model_pick

        root = fresh_game()
        try:
            toml = root / "depthdriver.toml"
            toml.write_bytes(b"\xef\xbb\xbf" + toml.read_bytes())
            self.assertTrue(set_model_pick(root, "picture", "flux-klein"))
            self.assertEqual(read_config(root)["models"]["picture"], "flux-klein")
            self.assertFalse(toml.read_bytes().startswith(b"\xef\xbb\xbf"),
                             "the edit writes plain UTF-8, retiring the mark")
        finally:
            cleanup(root)
class HiddenNameCase(unittest.TestCase):
    """Issue #1859: the [[hide]] gate judged the name as typed, with
    case-sensitive matching, so on a case-insensitive host a hidden
    file could be read by spelling its name in different letter case.
    The comparison now follows the host's case rules; each host's rule
    is simulated here in turn. The minigame hides the file
    "secret.png" and the token "deadbeef"."""

    def test_folding_host_judges_case_variants_as_the_hidden_file(self):
        from unittest import mock

        from depthdriver.config import load as load_mod

        g = load_game(MINIGAME)
        with mock.patch.object(load_mod, "host_folds_name_case", lambda: True):
            self.assertTrue(g.hidden("SECRET.PNG"))
            self.assertTrue(g.hidden("Secret.Png"))
            self.assertTrue(g.hidden("x-DEADBEEF.png"))
            # Folding widens nothing else: a different name that merely
            # resembles a hidden one stays visible.
            self.assertFalse(g.hidden("secrets.png"))
            self.assertFalse(g.hidden("ordinary.png"))

    def test_exact_host_keeps_the_standing_comparison(self):
        from unittest import mock

        from depthdriver.config import load as load_mod

        g = load_game(MINIGAME)
        with mock.patch.object(load_mod, "host_folds_name_case", lambda: False):
            self.assertTrue(g.hidden("secret.png"))
            self.assertTrue(g.hidden("x-deadbeef.png"))
            # On an exact host a case-variant name is a different file,
            # and a visible one: it is not hidden.
            self.assertFalse(g.hidden("SECRET.PNG"))
            self.assertFalse(g.hidden("Secret.png"))
            self.assertFalse(g.hidden("secrets.png"))


class SchemaKeywords(unittest.TestCase):
    """Issue #1268: the validator silently ignored minProperties and
    propertyNames, both of which shipped schemas rely on."""

    def test_an_empty_ref_rule_when_fails_min_properties(self):
        doc = {"schema": "dd.type/1", "id": "t", "steps": [{"include": "base"}],
               "ref_rules": [{"when": {}, "use": ["identity"]}]}
        problems = validate(doc, "type")
        self.assertTrue(any("needs at least 1" in p for p in problems), problems)
        doc["ref_rules"][0]["when"] = {"kind": "still"}
        self.assertEqual(validate(doc, "type"), [])

    def test_an_unknown_model_kind_fails_property_names(self):
        doc = {"schema": "dd.profile/1", "id": "p", "label": "P",
               "status": "reference", "vram_gb": 16, "ram_gb": 32,
               "models": {"bogus-kind": "some-workflow"}}
        problems = validate(doc, "profile")
        self.assertTrue(any("bogus-kind" in p for p in problems), problems)

    def test_denoise_and_segment_models_validate(self):
        doc = {"schema": "dd.profile/1", "id": "p", "label": "P",
               "status": "reference", "vram_gb": 16, "ram_gb": 32,
               "models": {"denoise": "a", "segment": "b", "still": "c"}}
        self.assertEqual(validate(doc, "profile"), [])


class ListsSchema(unittest.TestCase):
    """#1417: lists.schema.json pinned only the container — every value
    could be any array or any object, so a list of integers or a nested
    object passed load and failed later, away from the file that caused
    it. The shipped lists are arrays of strings and the type fields
    consume them as string option lists, so the schema pins that shape."""

    def test_shipped_lists_validate(self):
        for path in (TEMPLATE / "depthdriver" / "lists.yaml",
                     MINIGAME / "depthdriver" / "lists.yaml"):
            doc = yamlio.load(path)
            self.assertEqual(validate(doc, "lists", "lists.yaml"), [], path)

    def test_a_list_of_integers_fails(self):
        doc = {"schema": "dd.lists/1", "slots": [1, 2, 3]}
        self.assertTrue(validate(doc, "lists", "lists.yaml"))

    def test_an_object_value_fails(self):
        doc = {"schema": "dd.lists/1", "slots": {"weapon": "Weapon"}}
        self.assertTrue(validate(doc, "lists", "lists.yaml"))

    def test_a_bad_list_fails_at_load(self):
        game = fresh_game()
        try:
            (game / "depthdriver" / "lists.yaml").write_text(
                "schema: dd.lists/1\nclips: [1, 2]\n")
            g = load_game(game)
            self.assertIn("lists.yaml", "\n".join(g.problems))
        finally:
            cleanup(game)


class StarterFacets(unittest.TestCase):
    # The starter's cast: the types whose subjects are written about and
    # spoken for. #721: they shipped facetless, so a fresh game's cast
    # could not hold a description, lore, dialog lines or tags until the
    # blocks were hand-added per type.
    CAST = ["character", "npc", "boss", "enemy", "sub-boss"]


    def test_cast_types_declare_the_writing_facets(self):
        game = template_game("T")
        try:
            g = load_game(game)
            self.assertEqual(g.problems, [])
            for t in self.CAST:
                self.assertEqual(g.facets(t), ["lore", "tags"], t)
                lore = g.facet_spec(t, "lore")
                self.assertEqual([f["key"] for f in lore["fields"]], ["description", "lore"], t)
                self.assertEqual(g.facet_spec(t, "tags")["kind"], "list", t)
                # Dialog lines are not a facet (issue #1952): their one
                # home is the dialog step, whose lines table keeps the
                # columns the facet's table had.
                dialog = g.step_spec(t, "dialog")
                lines = next(f for f in dialog["fields"] if f["key"] == "lines")
                self.assertEqual(lines["kind"], "table", t)
                self.assertEqual([c["key"] for c in lines["columns"]],
                                 ["key", "text", "once", "when"], t)
        finally:
            cleanup(game)

    def test_fresh_starter_cast_subjects_round_trip_facets(self):
        from depthdriver.core.store import Layout, Store
        from depthdriver.data import set_field
        game = template_game("T")
        try:
            g = load_game(game)
            store = Store(g, Layout.real(g))
            lines = [{"key": "greet", "text": "Hello.", "once": True, "when": ""}]
            for t in self.CAST:
                sid = f"test-{t}"
                store.create(t, f"Test {t}", sid)
                blank = store.load(sid)
                self.assertEqual(blank["facets"], {"lore": {}, "tags": []}, t)
                set_field(store, t, sid, "lore.description", "A description.")
                set_field(store, t, sid, "lore.lore", "Some lore.")
                set_field(store, t, sid, "sections.dialog.lines", lines)
                set_field(store, t, sid, "tags", "one, two")
                back = store.load(sid)
                self.assertEqual(back["facets"]["lore"],
                                 {"description": "A description.", "lore": "Some lore."}, t)
                self.assertEqual(back["sections"]["dialog"]["data"]["lines"], lines, t)
                self.assertEqual(back["facets"]["tags"], ["one", "two"], t)
        finally:
            cleanup(game)

    def test_every_starter_type_declares_the_baseline_facets(self):
        # #1579: the cast declared facets but the other twelve starter
        # types shipped with no facets block at all, so on a virgin
        # store `set tags` (and any facet write) failed with "<type>
        # has no facet 'tags'" for most types. The baseline every
        # starter type declares is lore + tags, in the same shape the
        # cast's lore and the lore type's tags already use.
        game = template_game("T")
        try:
            g = load_game(game)
            self.assertEqual(g.problems, [])
            for t in g.type_ids():
                facets = g.facets(t)
                self.assertIn("lore", facets, t)
                self.assertIn("tags", facets, t)
                lore = g.facet_spec(t, "lore")
                self.assertEqual([f["key"] for f in lore["fields"]],
                                 ["description", "lore"], t)
                self.assertEqual(g.facet_spec(t, "tags")["kind"], "list", t)
        finally:
            cleanup(game)

    def test_fresh_starter_subjects_round_trip_the_baseline_facets(self):
        # #1579, the virgin-store path end to end: a subject of any
        # starter type accepts the standard writes from its first day.
        from depthdriver.core.store import Layout, Store
        from depthdriver.data import set_field
        game = template_game("T")
        try:
            g = load_game(game)
            store = Store(g, Layout.real(g))
            for t in g.type_ids():
                sid = f"test-{t}"
                store.create(t, f"Test {t}", sid)
                blank = store.load(sid)
                self.assertEqual(blank["facets"]["lore"], {}, t)
                self.assertEqual(blank["facets"]["tags"], [], t)
                set_field(store, t, sid, "lore.description", "A description.")
                set_field(store, t, sid, "lore.lore", "Some lore.")
                set_field(store, t, sid, "tags", "one, two")
                back = store.load(sid)
                self.assertEqual(back["facets"]["lore"],
                                 {"description": "A description.", "lore": "Some lore."}, t)
                self.assertEqual(back["facets"]["tags"], ["one", "two"], t)
        finally:
            cleanup(game)

    def test_dialog_steps_have_no_dialog_facet(self):
        # #735 pinned the opposite shape: npc shipped a dialog step but
        # no dialog facet, and the facet was added so its lines had a
        # facet home — the facet being data.json's vehicle for them.
        # #1952's ruling (2026-12-13) retires that shape: the Dialog
        # step is the lines' one home, data.json lifts the step's
        # lines directly, and no starter type declares a dialog facet.
        game = template_game("T")
        try:
            g = load_game(game)
            for t in g.type_ids():
                self.assertNotIn("dialog", g.facets(t), t)
            for t in self.CAST:
                self.assertIn("dialog", g.steps(t), t)
        finally:
            cleanup(game)


class StarterShapes(unittest.TestCase):
    # #724: the starter's declarations presumed a walking town-RPG
    # person — the character portrait crop offered only head/bust (the
    # contest audit's truck subject had to crop its portrait to
    # its cab), the animation clips fields hard-required a walk clip,
    # and the npc role list stopped at the town set (the audit's cast
    # needed dispatcher, officer and roommate, hand-added). The
    # declarations below are the shape-neutral starter these tests pin.


    def test_character_portrait_crop_offers_the_whole_subject(self):
        game = template_game("T")
        try:
            g = load_game(game)
            self.assertEqual(g.problems, [])
            portrait = g.step_spec("character", "portrait")
            crop = next(f for f in portrait["fields"] if f["key"] == "crop")
            self.assertEqual(crop["options"], ["head", "bust", "full"])
        finally:
            cleanup(game)

    def test_no_starter_clips_field_hard_requires_a_clip(self):
        # Walk stays in the clip defaults — a subject that walks gets
        # it seeded — but no starter type may demand it of every
        # subject: enemy and sub-boss declare per-subject movement
        # (walk / hop / fly / float) in their own behaviour steps, a
        # character may be a vehicle, and the npc clips field never
        # carried a requirement. A `must` on any clips field puts the
        # presumption back, so the pin covers every starter type.
        game = template_game("T")
        try:
            g = load_game(game)
            offenders = []
            for t in g.type_ids():
                for step in g.steps(t):
                    for f in g.step_spec(t, step)["fields"]:
                        if f.get("key") == "clips" and f.get("must"):
                            offenders.append((t, step, f["must"]))
            self.assertEqual(offenders, [])
        finally:
            cleanup(game)

    def test_npc_roles_cover_the_audit_cast(self):
        game = template_game("T")
        try:
            g = load_game(game)
            details = g.step_spec("npc", "details")
            role = next(f for f in details["fields"] if f["key"] == "role")
            self.assertEqual(role["options"],
                             ["vendor", "quest giver", "townsperson", "guard",
                              "dispatcher", "officer", "roommate"])
        finally:
            cleanup(game)

    def test_a_character_that_does_not_walk_finishes_its_animation_step(self):
        # The audit's truck, end to end on the data layer: its portrait
        # crop is the whole vehicle, and its animation step is complete
        # with no walk clip in sight — it rolls.
        from depthdriver.core import flow
        from depthdriver.core.store import Layout, Store
        from depthdriver.data import set_field
        game = template_game("T")
        try:
            g = load_game(game)
            store = Store(g, Layout.real(g))
            store.create("character", "Truck", "truck")
            set_field(store, "character", "truck", "sections.portrait.crop", "full")
            set_field(store, "character", "truck", "sections.animation.clips", ["idle"])
            back = store.load("truck")
            self.assertEqual(back["sections"]["portrait"]["data"]["crop"], "full")
            self.assertEqual(back["sections"]["animation"]["data"]["clips"], ["idle"])
            row = next(r for r in flow.plan(g, "character") if r["id"] == "animation")
            self.assertEqual(flow.missing_fields(row["fields"], {"clips": ["idle"]}), [])
        finally:
            cleanup(game)


class StarterOptionalStats(unittest.TestCase):
    # #725: the boss/enemy/sub-boss stats steps and the equipment stats
    # step declared their numbers required, so a narrative subject — a
    # boss who is story, not a fight — could never finish the step, and
    # every later step (and the export) stayed blocked behind it until
    # placeholder stats were invented. The item type's stats step
    # already declared its numbers optional; these types now follow
    # the same pattern. The requirement lived only in the declarations:
    # Store.validate, dd check and the data layer never check a step
    # field's requiredness, and the export already guards an empty
    # stats section. What consumed the declaration is
    # flow.missing_fields: a required field left blank blocks the
    # step's finish. A step left entirely empty still reads as
    # unfinished — the standing rule every optional step lives under
    # (the equipment hooks step included) — with the subject's chain
    # bypass as the route when a step does not apply at all.


    def test_stats_steps_declare_their_numbers_optional(self):
        game = template_game("T")
        try:
            g = load_game(game)
            self.assertEqual(g.problems, [])
            for t, keys in (("boss", ["hp", "damage"]),
                            ("enemy", ["hp", "damage", "speed"]),
                            ("sub-boss", ["hp", "damage", "speed"])):
                fields = g.step_spec(t, "stats")["fields"]
                self.assertEqual([f["key"] for f in fields], keys, t)
                self.assertTrue(all(f["kind"] == "number" for f in fields), t)
                self.assertEqual([f for f in fields if f.get("required")], [], t)
            fields = g.step_spec("equipment", "stats")["fields"]
            self.assertEqual([f["key"] for f in fields], ["primary", "bonus_pool"])
            self.assertEqual([f for f in fields if f.get("required")], [])
            # The numbers themselves are untouched: same mins, same steps.
            hp = g.step_spec("boss", "stats")["fields"][0]
            self.assertEqual((hp["min"], hp["step"]), (1, 1))
            speed = g.step_spec("enemy", "stats")["fields"][2]
            self.assertEqual((speed["min"], speed["step"]), (0, 0.05))
            # And the rest of these types keeps its requirements: only
            # the stat block changed.
            look = next(f for f in g.step_spec("boss", "description")["fields"] if f["key"] == "look")
            self.assertTrue(look["required"])
            family = next(f for f in g.step_spec("enemy", "details")["fields"] if f["key"] == "family")
            self.assertTrue(family["required"])
            slot = next(f for f in g.step_spec("equipment", "details")["fields"] if f["key"] == "slot")
            self.assertTrue(slot["required"])
        finally:
            cleanup(game)

    def narrative_boss(self, store):
        from depthdriver.data import set_field
        store.create("boss", "Officer Jenkins", "jenkins")
        set_field(store, "boss", "jenkins", "lore.description", "An unkillable officer.")
        set_field(store, "boss", "jenkins", "lore.lore", "The story needs him alive.")
        set_field(store, "boss", "jenkins", "sections.dialog.lines",
                  [{"key": "meet", "text": "Stop right there.", "once": True, "when": ""}])
        doc = store.load("jenkins")
        doc["sections"]["details"]["data"] = {"summary": "The officer.", "draw_scale": "4"}
        doc["sections"]["description"]["data"] = {"look": "Tall, grey coat, tired eyes."}
        doc["sections"]["phases"]["data"] = {"phases": [{"name": "calm", "at_health": 1, "changes": "nothing"}]}
        store.save(doc)
        return store.load("jenkins")

    def test_narrative_boss_finishes_and_exports_with_no_stats(self):
        from depthdriver.core import flow
        from depthdriver.core.store import Layout, Store
        game = template_game("T")
        try:
            g = load_game(game)
            store = Store(g, Layout.real(g))
            doc = self.narrative_boss(store)
            # Validates and reads back clean with the stats section empty.
            self.assertEqual(doc["sections"]["stats"]["data"], {})
            st = {r["id"]: r for r in flow.states(g, doc, [])}
            self.assertIsNone(st["stats"]["finish_blocker"])
            self.assertEqual(st["stats"]["finish_missing"], [])
            # With the steps before it finished, the stats step itself
            # can finish — the walk opens end to end, and the export is
            # reachable with no stat ever written.
            for sid in ("start", "details", "description", "model", "phases"):
                doc.setdefault("studio", {}).setdefault("steps", {})[sid] = {"done_at": "2026-01-01T00:00:00"}
            st = {r["id"]: r for r in flow.states(g, doc, [])}
            self.assertTrue(st["stats"]["can_finish"])
            doc["studio"]["steps"]["stats"] = {"done_at": "2026-01-01T00:00:00"}
            # The dialog step stands between stats and animation (issue
            # #1952 gave boss one); walk it too — it asks for no lines.
            doc["studio"]["steps"]["dialog"] = {"done_at": "2026-01-01T00:00:00"}
            st = {r["id"]: r for r in flow.states(g, doc, [])}
            self.assertTrue(st["animation"]["available"])
            doc["studio"]["steps"]["animation"] = {"done_at": "2026-01-01T00:00:00"}
            st = {r["id"]: r for r in flow.states(g, doc, [])}
            self.assertTrue(st["export"]["available"])
            out = store.export("jenkins")
            self.assertEqual(out["stats"], {})
            self.assertEqual(out["sections"]["stats"]["data"], {})
        finally:
            cleanup(game)

    def test_statted_boss_is_unchanged(self):
        from depthdriver.core import flow
        from depthdriver.core.store import Layout, Store
        from depthdriver.data import set_section_field
        game = template_game("T")
        try:
            g = load_game(game)
            store = Store(g, Layout.real(g))
            store.create("boss", "The Brute", "brute")
            set_section_field(store, "boss", "brute", "stats", "hp", 40)
            set_section_field(store, "boss", "brute", "stats", "damage", 6)
            doc = store.load("brute")
            self.assertEqual(doc["sections"]["stats"]["data"], {"hp": 40, "damage": 6})
            st = {r["id"]: r for r in flow.states(g, doc, [])}
            self.assertIsNone(st["stats"]["finish_blocker"])
            for sid in ("start", "details", "description", "model", "phases"):
                doc.setdefault("studio", {}).setdefault("steps", {})[sid] = {"done_at": "2026-01-01T00:00:00"}
            st = {r["id"]: r for r in flow.states(g, doc, [])}
            self.assertTrue(st["stats"]["can_finish"])
            out = store.export("brute")
            self.assertEqual(out["stats"], {"hp": 40, "damage": 6})
        finally:
            cleanup(game)

    def test_narrative_equipment_needs_no_main_stat(self):
        from depthdriver.core import flow
        from depthdriver.core.store import Layout, Store
        game = template_game("T")
        try:
            g = load_game(game)
            store = Store(g, Layout.real(g))
            store.create("equipment", "Plasma Handgun", "handgun")
            doc = store.load("handgun")
            doc["sections"]["details"]["data"] = {
                "summary": "A story gun.", "slot": "hand",
                "place": {"mesh": "", "parent": "grip", "facing": "", "scale": 1}}
            doc["sections"]["skin"]["data"] = {"look": "Scuffed chrome, taped grip.", "carry": True}
            doc["sections"]["offsets"]["data"] = {
                "offsets": [{"body": "slim", "facing": "down", "x": 0, "y": 0, "layer": 1, "scale": 1}]}
            store.save(doc)
            doc = store.load("handgun")
            st = {r["id"]: r for r in flow.states(g, doc, [])}
            # No stat is named as missing any more: the empty stats step
            # stands exactly where the all-optional hooks step stands.
            self.assertEqual(st["stats"]["finish_missing"], [])
            self.assertEqual(st["stats"]["finish_blocker"], st["hooks"]["finish_blocker"])
            self.assertEqual(st["stats"]["finish_blocker"], "empty")
            # The bypass route (a step that does not apply) opens the way.
            doc["chain"] = {"edits": [{"op": "bypass", "step": "stats"}]}
            store.save(doc)
            doc = store.load("handgun")
            for sid in ("start", "details", "skin", "offsets"):
                doc.setdefault("studio", {}).setdefault("steps", {})[sid] = {"done_at": "2026-01-01T00:00:00"}
            st = {r["id"]: r for r in flow.states(g, doc, [])}
            self.assertTrue(st["hooks"]["available"])
            out = store.export("handgun")
            self.assertEqual(out["stats"], {})
            # A piece with a main stat behaves exactly as before.
            store.create("equipment", "War Axe", "axe")
            doc = store.load("axe")
            doc["sections"]["stats"]["data"] = {"primary": "damage"}
            store.save(doc)
            doc = store.load("axe")
            st = {r["id"]: r for r in flow.states(g, doc, [])}
            self.assertIsNone(st["stats"]["finish_blocker"])
            for sid in ("start", "details", "skin", "offsets"):
                doc.setdefault("studio", {}).setdefault("steps", {})[sid] = {"done_at": "2026-01-01T00:00:00"}
            st = {r["id"]: r for r in flow.states(g, doc, [])}
            self.assertTrue(st["stats"]["can_finish"])
            out = store.export("axe")
            self.assertEqual(out["stats"], {"primary": "damage"})
        finally:
            cleanup(game)


class StyleLoras(unittest.TestCase):
    def test_fixture_lock_names_a_lora(self):
        g = load_game(MINIGAME)
        self.assertEqual(g.style_for("hero")["loras"], [{"name": "tiny-test-style.safetensors", "strength": 0.7}])

    def test_style_lora_extend_and_replace(self):
        root = fresh_game()
        try:
            toml = root / "depthdriver.toml"
            text = toml.read_text(encoding="utf-8")
            text = text.replace('loras = [{name = "tiny-test-style.safetensors", strength = 0.7}]',
                                'loras = [{name = "tiny-test-style.safetensors", strength = 0.7},\n'
                                '         {name = "second-style.safetensors", strength = 0.4}]')
            text = text.replace('[style.types.coin]\nmode = "replace"',
                                '[style.types.coin]\nmode = "replace"\nloras = [{name = "coin-only.safetensors"}]')
            toml.write_text(text, encoding="utf-8")
            g = load_game(root)
            self.assertEqual(g.problems, [], g.problems)
            self.assertEqual([l["name"] for l in g.style_for("hero")["loras"]],
                             ["tiny-test-style.safetensors", "second-style.safetensors"])
            self.assertEqual(g.style_for("coin")["loras"], [{"name": "coin-only.safetensors", "strength": 1.0}])
        finally:
            cleanup(root)

    def test_duplicate_lora_name_is_a_problem(self):
        root = fresh_game()
        try:
            toml = root / "depthdriver.toml"
            toml.write_text(toml.read_text(encoding="utf-8").replace(
                'loras = [{name = "tiny-test-style.safetensors", strength = 0.7}]',
                'loras = [{name = "tiny-test-style.safetensors", strength = 0.7},\n'
                '         {name = "tiny-test-style.safetensors", strength = 0.2}]'), encoding="utf-8")
            g = load_game(root)
            self.assertIn("LoRA 'tiny-test-style.safetensors' is listed twice", "\n".join(g.problems))
        finally:
            cleanup(root)

    def test_schema_refuses_bad_loras(self):
        from depthdriver.config.load import validate_loras

        base = {"schema": "dd.config/1", "name": "x", "style": {}}
        for bad in ([{"name": "dir/a.safetensors"}], [{"name": "a.safetensors", "strength": 1.5}],
                    [{"strength": 0.5}], [{"name": "a.safetensors", "file": "x"}]):
            self.assertTrue(validate(dict(base, style={"loras": bad}), "config"))
        for bad, words in (([{"name": "dir/a.safetensors"}], "not a path"),
                           ([{"name": "a.safetensors", "strength": 2}], "0 to 1"),
                           ([{"name": "a.safetensors"}, {"name": "a.safetensors"}], "listed twice"),
                           ([{"name": ""}], "must name a file")):
            with self.assertRaisesRegex(ValueError, words):
                validate_loras(bad)
        self.assertEqual(validate_loras([{"name": "a.safetensors"}]),
                         [{"name": "a.safetensors", "strength": 1.0}])

    def test_set_style_loras_writes_and_clears(self):
        from depthdriver.config.load import set_style_loras

        root = fresh_game()
        try:
            toml = root / "depthdriver.toml"
            before = toml.read_text(encoding="utf-8")
            self.assertTrue(set_style_loras(root, [{"name": "new-style.safetensors", "strength": 0.5}]))
            text = toml.read_text(encoding="utf-8")
            self.assertIn("# A tiny fake game", text, "the game's own file keeps its comments")
            self.assertIn('loras = [{name = "new-style.safetensors", strength = 0.5}]', text)
            self.assertEqual(load_game(root).style_for("hero")["loras"],
                             [{"name": "new-style.safetensors", "strength": 0.5}])
            self.assertTrue(set_style_loras(root, []))
            self.assertNotIn("loras", toml.read_text(encoding="utf-8"))
            self.assertFalse(set_style_loras(root, []), "clearing an empty lock changes nothing")
            self.assertEqual(load_game(root).problems, [])
            self.assertIn('prompt = "Tiny test sprite."', toml.read_text(encoding="utf-8"))
            self.assertNotEqual(before, toml.read_text(encoding="utf-8"))
        finally:
            cleanup(root)

    def test_set_style_loras_refuses_bad_entries(self):
        from depthdriver.config.load import set_style_loras

        root = fresh_game()
        try:
            toml = root / "depthdriver.toml"
            before = toml.read_text(encoding="utf-8")
            for bad in ([{"name": "dir/a.safetensors"}], [{"name": "a.safetensors", "strength": 2}]):
                with self.assertRaises(ValueError):
                    set_style_loras(root, bad)
            self.assertEqual(toml.read_text(encoding="utf-8"), before, "a refused write leaves the file alone")
        finally:
            cleanup(root)


class ModelPicks(unittest.TestCase):
    def test_set_model_pick_quotes_a_workflow_id_and_clears(self):
        from depthdriver.config.load import read_config, set_model_pick

        root = fresh_game()
        try:
            toml = root / "depthdriver.toml"
            before = toml.read_text(encoding="utf-8")
            wid = 'qwen-"image"\\edit'
            self.assertTrue(set_model_pick(root, "picture", wid))
            text = toml.read_text(encoding="utf-8")
            self.assertIn("# A tiny fake game", text, "the game's own file keeps its comments")
            self.assertEqual(read_config(root)["models"]["picture"], wid)
            self.assertTrue(set_model_pick(root, "picture", None))
            self.assertNotIn("picture", read_config(root).get("models") or {})
            self.assertFalse(set_model_pick(root, "picture", None),
                             "clearing an absent pick changes nothing")
            self.assertIn('prompt = "Tiny test sprite."', toml.read_text(encoding="utf-8"))
            self.assertNotEqual(before, toml.read_text(encoding="utf-8"))
        finally:
            cleanup(root)


class Catalogs(unittest.TestCase):
    def test_actions_and_workflows_validate(self):
        # The files as written, schema line included (issue #1418).
        # Rebuilding the wrapper and stamping the const would hide a move.
        from depthdriver.core.check import catalog_problems

        self.assertEqual(catalog_problems(), [])

    def test_a_moved_catalog_schema_const_is_a_check_problem(self):
        from depthdriver.core import check

        real = catalog.read_catalog

        def moved(name):
            doc = dict(real(name))
            if name == "actions":
                doc["schema"] = "dd.actions/9"
            return doc

        catalog.read_catalog = moved
        try:
            problems = check.catalog_problems()
        finally:
            catalog.read_catalog = real
        self.assertTrue(
            any("actions catalog.schema: must be 'dd.actions/1'" in p for p in problems),
            problems)
        self.assertFalse(any("workflows catalog" in p for p in problems), problems)

    def test_roadmap_source_is_sound(self):
        # spec.yaml's replacement (issue #588): the roadmap's source of
        # truth is design/roadmap.yaml, read through core.roadmap. The
        # reader itself refuses a broken source, so a sound read is the
        # validation: milestones exist, every item carries an id and a
        # title, every status is in the vocabulary, and the open list
        # is exactly the not-done items, derived from the source here
        # rather than pinned (the derive-don't-pin rule, issue #350).
        from depthdriver.core import roadmap

        self.assertTrue(roadmap.milestones())
        items = roadmap.items()
        self.assertTrue(items)
        for i in items:
            self.assertTrue(i["id"])
            self.assertTrue(i["title"])
            self.assertIn(i["status"], roadmap.STATUSES, i["id"])
        self.assertEqual([i["id"] for i in roadmap.open_items()],
                         [i["id"] for i in items if i["status"] != "done"])
        # The holding pen is exactly the items with no milestone.
        self.assertEqual([i["id"] for i in items if i.get("milestone") is None],
                         [i["id"] for i in roadmap.source()["items"] if i.get("milestone") is None])

    def test_roadmap_reader_refuses_a_broken_source(self):
        # The checks spec_problems and the spec schema used to run, in
        # the reader's own shape: an unknown status, an item on an
        # unknown milestone, and a duplicate id each fail loudly.
        from depthdriver.core import roadmap

        base = {"milestones": {"M1": "x"},
                "items": [{"id": "a", "title": "A", "milestone": "M1"}]}
        self.assertEqual(roadmap.items(base)[0]["status"], "planned")  # absent means planned
        for bad in ({"milestones": {"M1": "x"},
                     "items": [{"id": "a", "title": "A", "milestone": "M9"}]},
                    {"milestones": {"M1": "x"},
                     "items": [{"id": "a", "title": "A", "milestone": "M1", "status": "halfway"}]},
                    {"milestones": {"M1": "x"},
                     "items": [{"id": "a", "title": "A"}, {"id": "a", "title": "A again"}]}):
            with self.assertRaises(ValueError, msg=str(bad)):
                roadmap.items(bad)

    def test_every_catalog_entry_carries_a_hardware_need(self):
        from depthdriver.core import buildlist

        # Every workflow runs a model in ComfyUI, so every one needs a card to run or confirm.
        for w in catalog.workflows():
            self.assertEqual(buildlist.needs_of(w, "workflow", w["id"]), "gpu", w["id"])
        # Actions follow their gpu flag (the job lock) unless needs is set outright; only the four
        # where gpu does not answer the question carry one.
        self.assertEqual(sorted(a for a, s in catalog.actions().items() if "needs" in s),
                         ["i2v", "preview", "preview-run", "wang"])
        self.assertEqual(sorted(a for a, s in catalog.actions().items()
                                if buildlist.needs_of(s, "action", a) == "gpu"),
                         ["animate", "body", "correct", "cutout", "edit", "flatanim", "generate", "guide-redraw", "i2v", "icon",
                          "overlay", "preview", "preview-run", "reference", "review", "smooth", "sound", "tile", "tune",
                          "turnaround", "variant", "wang"])
        self.assertEqual(sorted(a for a, s in catalog.actions().items()
                                if buildlist.needs_of(s, "action", a) == "none"),
                         ["export", "frame", "ingest", "keyframes", "lone-cleanup", "majority-vote", "material-maps", "mesh", "normal-map", "outline",
                          "palette-snap", "pixel", "proportion", "rig", "shade-steps", "sheet", "unfake"])
        # Roadmap items (design/roadmap.yaml, the spec's replacement —
        # issue #588): `needs` is optional in the new model, and in
        # DepthDriver's modelling it is the hardware marker — an item
        # carries it only to say the work needs a GPU, so the only
        # value the field may carry here is "gpu" (no marker says the
        # work needs no hardware, the way the spec's "none" did).
        from depthdriver.core import roadmap

        for i in roadmap.items():
            if i.get("needs") is not None:
                self.assertEqual(i["needs"], "gpu", i["id"])
        self.assertEqual(validate({"schema": "dd.workflows/1", "workflows": catalog.workflows()},
                                  "workflows"), [])
        self.assertEqual(validate({"schema": "dd.actions/1", "actions": catalog.actions()},
                                  "actions"), [])
        with self.assertRaises(ValueError):
            buildlist.needs_of({"id": "x"}, "workflow", "x")

    def test_holding_pen_replaces_unscheduled_items(self):
        # The spec's unscheduled items (milestone: None, ordered by the
        # area/priority fields the schema required on them) became the
        # holding pen in the new model (issue #587): an item with no
        # milestone waits there, and area / priority / roadmap_only
        # have no home in design/roadmap.yaml by the field-fate decision
        # recorded there — pinned here so the retired fields cannot
        # creep back onto an item.
        from depthdriver.core import roadmap

        for i in roadmap.source()["items"]:
            for field in ("area", "priority", "roadmap_only"):
                self.assertNotIn(field, i, i["id"])
        # The 8/12/24 GB profile measurements are not roadmap items in
        # either model (they need hardware the baseline machine does
        # not have); they live in docs/FUTURE-WORK.md.
        ids = {i["id"] for i in roadmap.items()}
        for gone in ("profile-8gb", "profile-12gb", "profile-24gb"):
            self.assertNotIn(gone, ids)

    def test_rendered_roadmap_matches_the_source(self):
        # The rendering is GameRight's now (issue #587): the root
        # ROADMAP.md is generated from design/roadmap.yaml and the
        # roadmap gate (tools/roadmap_check.py) fails when it is stale.
        # Since the derivation adoption (issue #898, GameRight #260)
        # the render claims the progress the BOARD holds — a cited
        # item's state is computed from its issues' live states, and
        # the source's stored status is only the offline fallback —
        # so the old in-suite read (recompute the headline from the
        # stored statuses) would be checking a claim the render no
        # longer makes. Board agreement is the deriving gate's job
        # (the pinned roadmap check, run by the CI roadmap job with
        # the board readable). What a hermetic suite can honestly
        # hold is the render's agreement with itself and with the
        # source's structure (derive, don't pin — #350): the
        # headline against the milestone table it summarises, the
        # pen split against the source's pen membership, the
        # still-open arithmetic, and every item the source carries
        # appearing in the render.
        import re

        from depthdriver.core import roadmap

        road = (REPO / "ROADMAP.md").read_text(encoding="utf-8")
        items = roadmap.items()
        milestoned = [i for i in items if i.get("milestone") is not None]
        pen = [i for i in items if i.get("milestone") is None]

        head = re.search(
            r"\*\*(\d+) of (\d+) pieces done \((\d+)%\), "
            r"and (\d+) in the holding pen(?: \((\d+) done\))?\.\*\*", road)
        self.assertIsNotNone(head, "headline progress line")
        done, total, pct, pen_open, pen_done = (
            int(g) if g is not None else 0 for g in head.groups())
        self.assertEqual(total, len(milestoned))
        self.assertEqual(pct, int(done * 100 / total + 0.5) if total else 0)
        # The headline pen count follows the renderer's split
        # (GameRight 0.2.0, its #130): the pen's unfinished work is
        # the number, finished pen items are noted beside it once
        # any exist. The split itself is derived now; its sum is
        # the source's pen membership either way.
        self.assertEqual(pen_open + pen_done, len(pen))

        rows = re.findall(
            r"^\| (M\d+) \| .+? \| (?:Planned|Audited|In Progress|Done) \| "
            r"[^|]*?(\d+) of (\d+) done \|", road, re.M)
        self.assertEqual(len(rows), len(roadmap.milestones()))
        self.assertEqual(sum(int(d) for _m, d, _t in rows), done)
        self.assertEqual(sum(int(t) for _m, _d, t in rows), total)

        open_line = re.search(
            r"- Still open: (\d+) \((\d+) in progress, "
            r"(\d+) pending verification, (\d+) planned\)\.", road)
        self.assertIsNotNone(open_line, "still-open line")
        still, in_prog, pend, planned = (int(g) for g in open_line.groups())
        self.assertEqual(still, total - done)
        self.assertEqual(in_prog + pend + planned, still)
        self.assertIn(f"## What remains ({still})", road)

        for i in items:
            self.assertIn(f"(`{i['id']}`", road, i["id"])

    def test_milestone_states_follow_the_derived_rule(self):
        # A milestone's state is DERIVED from its items, never written
        # in the source (the rule design/roadmap.yaml's header states):
        # planned = no items yet, audited = items exist and none has
        # started, in-progress = some pieces done or started but not
        # all done, done = every piece done; pending-verification does
        # not count as done. The items' states the rule reads are the
        # derived ones now (issue #898): the render's table is checked
        # against the rule applied to the table's own per-milestone
        # counts — the part of the rule counts decide — with each
        # row's total held against the source's membership. (Whether
        # a zero-done milestone has started is not in the counts; the
        # deriving gate owns that agreement against the board.)
        import re

        from depthdriver.core import roadmap

        road = (REPO / "ROADMAP.md").read_text(encoding="utf-8")
        items = roadmap.items()
        rows = {m: (state, int(d), int(t)) for m, _title, state, d, t in
                re.findall(
                    r"^\| (M\d+) \| (.+?) \| "
                    r"(Planned|Audited|In Progress|Done) \| "
                    r"[^|]*?(\d+) of (\d+) done \|", road, re.M)}
        self.assertEqual(sorted(rows), sorted(roadmap.milestones()))
        for m, title in roadmap.milestones().items():
            state, done, total = rows[m]
            mine = [i for i in items if i.get("milestone") == m]
            self.assertEqual(total, len(mine), m)
            self.assertIn(f"| {m} | {title} | {state} |", road, m)
            if total == 0:
                self.assertEqual(state, "Planned", m)
            elif done == total:
                self.assertEqual(state, "Done", m)
            elif done > 0:
                self.assertEqual(state, "In Progress", m)
            else:
                self.assertIn(state, ("Audited", "In Progress"), m)

    def test_wired_actions_are_the_ported_ones(self):
        # Every action flipped to wired has a real driver behind it; flip this list
        # deliberately when the next action lands (M3: pixel, frame, generate, variant, icon;
        # M1: export; M4: review, correct, tune, reference; M5: mesh, proportion, body, edit, smooth;
        # M6: tile, wang; M7: keyframes, rig, animate, flatanim, i2v, overlay; M8: sheet, sound, preview, preview-run, ingest;
        # M10: palette-snap, normal-map, material-maps, unfake, majority-vote, lone-cleanup, outline, shade-steps;
        # the M5 guide loop: guide-redraw; M7's cutout rig: cutout).
        self.assertEqual(sorted(a for a, s in catalog.actions().items() if s.get("wired")),
                         ["animate", "body", "correct", "cutout", "edit", "export", "flatanim", "frame", "generate", "guide-redraw", "i2v", "icon", "ingest", "keyframes", "lone-cleanup", "majority-vote",
                          "material-maps", "mesh", "normal-map", "outline", "overlay", "palette-snap", "pixel", "preview", "preview-run", "proportion", "reference", "review",
                          "rig", "shade-steps", "sheet", "smooth", "sound", "tile", "tune", "turnaround", "unfake", "variant", "wang"])

    def test_every_action_kind_has_a_workflow(self):
        kinds = {w["kind"] for w in catalog.workflows()}
        for a, s in catalog.actions().items():
            if s.get("workflow_kind"):
                self.assertIn(s["workflow_kind"], kinds, a)


class RefRulesTypeSchema(unittest.TestCase):
    """#1408: a type declaration's ref_rules, through the real
    validate() entry. The item shape is the twin of the subject
    record's refs.ref_rules (parity pinned in test_schema_parity.py).
    A `when: {}` rule was accepted while the validator never enforced
    minProperties; #1268's fix landed that enforcement, and the case
    below pins the refused behaviour now."""

    RULE = {"when": {"kind": "look"}, "use": ["hero"]}

    def doc(self, rules):
        return {"schema": "dd.type/1", "id": "hero",
                "steps": [{"id": "look", "fields": []}], "ref_rules": rules}

    def test_a_valid_rule_is_accepted(self):
        self.assertEqual(validate(self.doc([self.RULE]), "type"), [])

    def test_an_empty_use_is_refused(self):
        bad = {"when": {"kind": "look"}, "use": []}
        self.assertTrue(validate(self.doc([bad]), "type"))

    def test_a_when_with_an_unknown_key_is_refused(self):
        bad = {"when": {"kind": "look", "zzz": 1}, "use": ["hero"]}
        self.assertTrue(validate(self.doc([bad]), "type"))

    def test_a_rule_missing_use_is_refused(self):
        self.assertTrue(validate(self.doc([{"when": {"kind": "look"}}]), "type"))

    def test_an_empty_when_is_refused(self):
        problems = validate(self.doc([{"when": {}, "use": ["hero"]}]), "type")
        self.assertTrue(any("needs at least 1" in p for p in problems), problems)


class FieldFloorsSchema(unittest.TestCase):
    """#1414: the same field, the same definition, in every schema
    that declares it (parity pinned in test_schema_parity.py).
    draw_scale is an integer with minimum 1 — or "exempt", the
    per-subject scale exemption (#1247) — in type as in subject and
    export; canvas_px/source_px floor at 8 in style's sizes as in
    config's export block — the shipped-pack inventory behind the
    floor is named in the PR (no shipped pack or template uses a
    size below 64, so style's floor of 1 was the outlier)."""

    def type_doc(self, draw_scale):
        return {"schema": "dd.type/1", "id": "hero",
                "steps": [{"id": "look", "fields": []}],
                "draw_scale": draw_scale}

    def test_type_draw_scale_accepts_an_integer(self):
        self.assertEqual(validate(self.type_doc(2), "type"), [])

    def test_type_draw_scale_accepts_the_exemption(self):
        self.assertEqual(validate(self.type_doc("exempt"), "type"), [])

    def test_type_draw_scale_refuses_zero_and_fractions(self):
        self.assertTrue(validate(self.type_doc(0), "type"))
        self.assertTrue(validate(self.type_doc(1.5), "type"))

    def test_type_draw_scale_refuses_other_words(self):
        self.assertTrue(validate(self.type_doc("large"), "type"))

    def config_doc(self, sizes):
        return {"schema": "dd.config/1", "name": "x", "export": sizes}

    def test_config_sizes_accept_the_shipped_range(self):
        self.assertEqual(validate(self.config_doc(
            {"canvas_px": 64, "source_px": 128}), "config"), [])

    def test_config_sizes_refuse_below_the_floor(self):
        self.assertTrue(validate(self.config_doc({"canvas_px": 4}), "config"))
        self.assertTrue(validate(self.config_doc({"source_px": 4}), "config"))

    def style_doc(self, sizes):
        return {"schema": "dd.style/1", "id": "x", "sizes": sizes}

    def test_style_sizes_accept_the_shipped_range(self):
        self.assertEqual(validate(self.style_doc(
            {"canvas_px": 64, "source_px": 512}), "style"), [])

    def test_style_sizes_refuse_below_the_aligned_floor(self):
        # 4 and 7 both validated while style's floor was 1.
        self.assertTrue(validate(self.style_doc({"canvas_px": 4}), "style"))
        self.assertTrue(validate(self.style_doc({"source_px": 7}), "style"))


class FacetKindSchema(unittest.TestCase):
    """#1415: a facet is a list of words or an object of fields. The
    store builds a list only when kind is "list" and an object
    otherwise, and the studio names that default "object". The type
    schema has to accept the word the studio already shows."""

    def doc(self, facet):
        return {"schema": "dd.type/1", "id": "hero",
                "steps": [{"id": "look", "fields": []}],
                "facets": [facet]}

    def test_list_and_object_are_the_facet_kinds(self):
        self.assertEqual(validate(self.doc({"id": "tags", "kind": "list"}), "type"), [])
        self.assertEqual(validate(self.doc({
            "id": "about", "kind": "object",
            "fields": [{"key": "description", "label": "Description", "kind": "long"}],
        }), "type"), [])
        # Shipped types omit kind on an object facet. That stays valid.
        self.assertEqual(validate(self.doc({
            "id": "about",
            "fields": [{"key": "description", "label": "Description", "kind": "long"}],
        }), "type"), [])

    def test_a_third_facet_kind_is_refused(self):
        problems = validate(self.doc({"id": "about", "kind": "map"}), "type")
        self.assertTrue(any("kind" in p and "map" in p for p in problems), problems)


class ShippedSchemaKeywords(unittest.TestCase):
    def test_no_shipped_schema_uses_the_removed_conditional_keywords(self):
        # The validator's if/then/else engine came out (issue #1420): no
        # shipped schema used it, and the validator does not speak the
        # keywords. If a schema ever adopts one, this fails here instead
        # of the keyword being silently ignored at validation time.
        import json

        from depthdriver.config.schema import SCHEMAS

        def keys(node):
            if isinstance(node, dict):
                for key, value in node.items():
                    yield key
                    yield from keys(value)
            elif isinstance(node, list):
                for value in node:
                    yield from keys(value)

        for path in sorted(SCHEMAS.glob("*.schema.json")):
            used = set(keys(json.loads(path.read_text(encoding="utf-8"))))
            self.assertTrue(used.isdisjoint({"if", "then", "else"}), path.name)


class LoraEntrySchema(unittest.TestCase):
    """#1409: the LoRA entry shape, through the real validate() entry
    at all three sites it is declared: config's style block, config's
    per-type style layer (both now $ref config's $defs/loras), and
    the style pack schema (whose copy the parity test pins)."""

    GOOD = [{"name": "hero.safetensors", "strength": 0.5}, {"name": "x"}]
    BAD = [{"name": "a/b"}, {"name": "x", "strength": 1.5},
           {"name": "x", "zzz": 1}]

    def docs(self, loras):
        return {
            "config style": ({"schema": "dd.config/1", "name": "g",
                              "style": {"loras": loras}}, "config"),
            "config type layer": ({"schema": "dd.config/1", "name": "g",
                                   "style": {"types": {"hero": {"loras": loras}}}}, "config"),
            "style pack": ({"schema": "dd.style/1", "id": "p",
                            "loras": loras}, "style"),
        }

    def test_good_entries_accepted_at_every_site(self):
        for site, (doc, name) in self.docs(self.GOOD).items():
            self.assertEqual(validate(doc, name), [], site)

    def test_bad_entries_refused_at_every_site(self):
        for entry in self.BAD:
            for site, (doc, name) in self.docs([entry]).items():
                self.assertTrue(validate(doc, name), f"{site}: {entry}")


if __name__ == "__main__":
    unittest.main()
