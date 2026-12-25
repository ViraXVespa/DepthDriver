"""Progression flags and compound conditions (docs/design/interaction-history.md).

The authored half of story state: interaction kinds declared on relations,
flag and condition definitions in progression.yaml, validation of every
reference a condition makes, and the data export carrying the definitions
to the game. Runtime state (the log, the set flags) is the game's and is
never written here.
"""
import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from depthdriver import yamlio
from depthdriver.cli.main import main
from depthdriver.config.load import load_game
from depthdriver.config.schema import validate as validate_schema
from depthdriver.core.check import run_check
from depthdriver.core.store import Layout, Store
from depthdriver.data import (condition_key_notes, dialog_decisions, export_data,
                              export_problems, load_relations, write_data_export)
from depthdriver.data.progression import (check_condition, condition_for, load_progression,
                                          progression_problems)
from tests.helpers import REPO, RootCase, cleanup, fresh_game, template_game

RELATIONS = """schema: dd.relations/1
relations:
- {id: drops, from: [slime], to: [coin], inverse: dropped_by, props: {chance: number}}
- {id: knows, from: [hero], to: [hero], inverse: known_by, interactions: [met, talked, sparred]}
"""

PROGRESSION = """schema: dd.progression/1
flags:
- {id: town-alarmed}
- id: main-quest
  stages: [started, guild-joined, first-delve]
conditions:
- id: rivalry-scene-ready
  all:
  - all:
    - {history: {rel: knows, interaction: talked, from: hero/ash, to: hero/bryn, times: 2}}
    - {history: {rel: knows, interaction: sparred, from: hero/ash, to: hero/bryn}}
  - all:
    - {history: {rel: knows, interaction: met, from: hero/bryn, to: hero/ash}}
    - {flag: main-quest, stage: guild-joined}
  - not: {flag: town-alarmed}
"""


def run(*argv):
    out = io.StringIO()
    with redirect_stdout(out):
        code = main(list(argv))
    return code, out.getvalue()


def game_with(backend: str = "files", relations: str | None = RELATIONS,
              progression: str | None = PROGRESSION):
    """A fresh fake game with the story-state catalogs written into it."""
    root = fresh_game()
    if backend != "files":
        toml = root / "depthdriver.toml"
        toml.write_text(toml.read_text(encoding="utf-8").replace(
            'backend = "files"', f'backend = "{backend}"'), encoding="utf-8")
    if relations is not None:
        (root / "depthdriver" / "relations.yaml").write_text(relations, encoding="utf-8")
    if progression is not None:
        (root / "depthdriver" / "progression.yaml").write_text(progression, encoding="utf-8")
    game = load_game(root)
    store = Store(game, Layout.real(game))
    store.create("hero", "Ash", "ash")
    store.create("hero", "Bryn", "bryn")
    return root, game, store


class ProgressionFiles(unittest.TestCase):
    def tearDown(self):
        if getattr(self, "root", None):
            cleanup(self.root)

    def test_no_file_means_no_definitions(self):
        self.root, game, _store = game_with(relations=None, progression=None)
        self.assertEqual(load_progression(game), {"schema": "dd.progression/1",
                                                  "flags": [], "conditions": []})

    def test_definitions_load(self):
        self.root, game, _store = game_with()
        doc = load_progression(game)
        self.assertEqual([f["id"] for f in doc["flags"]], ["town-alarmed", "main-quest"])
        self.assertEqual(doc["flags"][1]["stages"], ["started", "guild-joined", "first-delve"])
        self.assertIsNotNone(condition_for(doc, "rivalry-scene-ready"))

    def test_repeated_ids_and_stages_refused(self):
        for text, needle in (
            ("schema: dd.progression/1\nflags:\n- {id: a}\n- {id: a}\n", "flag 'a' is listed twice"),
            ("schema: dd.progression/1\nconditions:\n- {id: c, flag: a}\n- {id: c, flag: a}\nflags:\n- {id: a}\n",
             "condition 'c' is listed twice"),
            ("schema: dd.progression/1\nflags:\n- {id: a, stages: [x, x]}\n", "lists a stage twice"),
        ):
            self.root, game, _store = game_with(relations=None, progression=text)
            with self.assertRaisesRegex(ValueError, needle):
                load_progression(game)
            cleanup(self.root)
            self.root = None

    def test_malformed_file_refused(self):
        self.root, game, _store = game_with(
            relations=None, progression="schema: dd.progression/1\nflags:\n- {stages: [x]}\n")
        with self.assertRaises(ValueError):
            load_progression(game)

    def test_template_file_is_valid(self):
        template = (REPO / "depthdriver" / "templates" / "project" / "depthdriver"
                    / "progression.yaml")
        self.root, game, _store = game_with(relations=None, progression=None)
        (self.root / "depthdriver" / "progression.yaml").write_text(
            template.read_text(encoding="utf-8"), encoding="utf-8")
        self.assertEqual(load_progression(game)["flags"], [])
        doc = yamlio.load(self.root / "depthdriver" / "progression.yaml")
        self.assertEqual(validate_schema(doc, "progression", "template progression.yaml"), [])


class RelationsInteractions(unittest.TestCase):
    def tearDown(self):
        if getattr(self, "root", None):
            cleanup(self.root)

    def test_interactions_load(self):
        self.root, game, _store = game_with(progression=None)
        rel = [r for r in load_relations(game)["relations"] if r["id"] == "knows"][0]
        self.assertEqual(rel["interactions"], ["met", "talked", "sparred"])

    def test_repeated_interaction_refused(self):
        bad = RELATIONS.replace("interactions: [met, talked, sparred]",
                                "interactions: [met, met]")
        self.root, game, _store = game_with(relations=bad, progression=None)
        with self.assertRaisesRegex(ValueError, "lists an interaction twice"):
            load_relations(game)


class ConditionChecks(RootCase):
    """check_condition against the worked example's catalogs, no store needed
    until subject existence is asked about."""

    def setUp(self):
        self.root, self.game, self.store = game_with()
        self.progression = load_progression(self.game)
        self.relations = load_relations(self.game)

    def check(self, definition, subjects=None):
        check_condition(self.game, definition, self.progression, self.relations, subjects)

    def test_the_worked_example_holds_together(self):
        # The want text's example: the scene plays only if character A's story
        # has reached its requirements AND character B's has reached its own.
        definition = condition_for(self.progression, "rivalry-scene-ready")
        subjects = {("hero", "ash"), ("hero", "bryn")}
        self.check(definition, subjects)  # no refusal

    def test_flag_leaves(self):
        self.check({"id": "c", "flag": "town-alarmed"})
        self.check({"id": "c", "flag": "main-quest", "stage": "guild-joined"})
        self.check({"id": "c", "flag": "main-quest", "at": "started"})
        with self.assertRaisesRegex(ValueError, "no progression flag called 'nope'"):
            self.check({"id": "c", "flag": "nope"})
        with self.assertRaisesRegex(ValueError, "is a plain flag with no stages"):
            self.check({"id": "c", "flag": "town-alarmed", "stage": "x"})
        with self.assertRaisesRegex(ValueError, "has no stage 'nope'"):
            self.check({"id": "c", "flag": "main-quest", "stage": "nope"})
        with self.assertRaisesRegex(ValueError, "not both"):
            self.check({"id": "c", "flag": "main-quest", "stage": "started", "at": "started"})

    def test_history_leaves(self):
        leaf = {"rel": "knows", "interaction": "talked", "from": "hero/ash", "to": "hero/bryn"}
        self.check({"id": "c", "history": leaf})
        self.check({"id": "c", "history": {**leaf, "times": 3}})
        with self.assertRaisesRegex(ValueError, "no relation called 'owes'"):
            self.check({"id": "c", "history": {**leaf, "rel": "owes"}})
        with self.assertRaisesRegex(ValueError, "does not record 'bribed'"):
            self.check({"id": "c", "history": {**leaf, "interaction": "bribed"}})
        with self.assertRaisesRegex(ValueError, "does not point at slime subjects"):
            self.check({"id": "c", "history": {**leaf, "to": "slime/bryn"}})
        with self.assertRaisesRegex(ValueError, "times must be a whole number"):
            self.check({"id": "c", "history": {**leaf, "times": 0}})
        with self.assertRaisesRegex(ValueError, "no subject 'hero/carol'"):
            self.check({"id": "c", "history": {**leaf, "to": "hero/carol"}},
                       subjects={("hero", "ash"), ("hero", "bryn")})

    def test_key_leaves_and_condition_references(self):
        self.check({"id": "c", "key": "something-only-the-game-knows"})
        with self.assertRaisesRegex(ValueError, "conditions cannot build on other conditions"):
            self.check({"id": "c", "key": "rivalry-scene-ready"})

    def test_tree_shapes(self):
        self.check({"id": "c", "all": [{"flag": "town-alarmed"},
                                       {"any": [{"key": "k"}, {"not": {"flag": "town-alarmed"}}]}]})
        with self.assertRaisesRegex(ValueError, "at least one check"):
            self.check({"id": "c", "all": []})
        with self.assertRaisesRegex(ValueError, "exactly one of"):
            self.check({"id": "c", "all": [{"flag": "town-alarmed"}], "flag": "town-alarmed"})
        with self.assertRaisesRegex(ValueError, "has no banana"):
            self.check({"id": "c", "flag": "town-alarmed", "banana": 1})
        with self.assertRaisesRegex(ValueError, "no checks"):
            self.check({"id": "c"})


class PickedLeaves(RootCase):
    """check_condition on picked leaves (docs/design/dialogue-choices.md):
    the leaf's shape, and its references resolving against the named
    subject's authored decisions and options when the index is given."""

    DIALOGS = {("hero", "ash"): {"join-the-guild": ["yes", "not-yet", "never"]}}
    SUBJECTS = {("hero", "ash"), ("hero", "bryn")}
    LEAF = {"subject": "hero/ash", "decision": "join-the-guild", "option": "yes"}

    def setUp(self):
        self.root, self.game, self.store = game_with()
        self.progression = load_progression(self.game)
        self.relations = load_relations(self.game)

    def check(self, definition, subjects=None, dialogs=None):
        check_condition(self.game, definition, self.progression, self.relations,
                        subjects, dialogs)

    def test_the_leaf_holds_together(self):
        self.check({"id": "c", "picked": self.LEAF}, self.SUBJECTS, self.DIALOGS)
        self.check({"id": "c", "all": [{"picked": self.LEAF},
                                        {"not": {"picked": {**self.LEAF, "option": "never"}}}]},
                   self.SUBJECTS, self.DIALOGS)

    def test_the_leaf_shape(self):
        with self.assertRaisesRegex(ValueError, "a picked check is an object"):
            self.check({"id": "c", "picked": "hero/ash"})
        with self.assertRaisesRegex(ValueError, "does not say option"):
            self.check({"id": "c", "picked": {"subject": "hero/ash",
                                              "decision": "join-the-guild"}})
        with self.assertRaisesRegex(ValueError, "has no banana"):
            self.check({"id": "c", "picked": {**self.LEAF, "banana": 1}})
        with self.assertRaisesRegex(ValueError, "must name a subject as type/id"):
            self.check({"id": "c", "picked": {**self.LEAF, "subject": "ash"}})
        with self.assertRaisesRegex(ValueError, "unknown type 'npc'"):
            self.check({"id": "c", "picked": {**self.LEAF, "subject": "npc/mara"}})
        with self.assertRaisesRegex(ValueError, "must be an id"):
            self.check({"id": "c", "picked": {**self.LEAF, "decision": 3}})

    def test_the_leaf_references(self):
        with self.assertRaisesRegex(ValueError, "no subject 'hero/carol'"):
            self.check({"id": "c", "picked": {**self.LEAF, "subject": "hero/carol"}},
                       self.SUBJECTS, self.DIALOGS)
        with self.assertRaisesRegex(ValueError, "declares no decisions"):
            self.check({"id": "c", "picked": {**self.LEAF, "subject": "hero/bryn"}},
                       self.SUBJECTS, self.DIALOGS)
        with self.assertRaisesRegex(ValueError, "declares no decision 'rob-the-guild'"):
            self.check({"id": "c", "picked": {**self.LEAF, "decision": "rob-the-guild"}},
                       self.SUBJECTS, self.DIALOGS)
        with self.assertRaisesRegex(ValueError, "offers no option 'maybe'"):
            self.check({"id": "c", "picked": {**self.LEAF, "option": "maybe"}},
                       self.SUBJECTS, self.DIALOGS)

    def test_without_the_index_only_the_shape_is_judged(self):
        # The export's read: references are dd check's to refuse, so the
        # export stays writable for a game mid-edit — a leaf naming a
        # decision nobody has authored yet passes here, as a history
        # check naming a missing subject does.
        self.check({"id": "c", "picked": {**self.LEAF, "decision": "not-authored-yet"}})


PICKED_PROGRESSION = """schema: dd.progression/1
flags:
- {id: town-alarmed}
conditions:
- id: ash-joined-the-guild
  picked: {subject: hero/ash, decision: join-the-guild, option: "yes"}
- id: ash-refused-while-alarmed
  all:
  - {picked: {subject: hero/ash, decision: join-the-guild, option: never}}
  - {flag: town-alarmed}
"""

ASH_DIALOG = {
    "lines": [{"key": "pitch", "text": "The guild needs delvers. Interested?",
               "once": False, "when": ""}],
    "decisions": [{"id": "join-the-guild", "after": "pitch", "when": ""}],
    "options": [{"decision": "join-the-guild", "id": "yes"},
                {"decision": "join-the-guild", "id": "not-yet"},
                {"decision": "join-the-guild", "id": "never", "when": "heard-the-rumour"}],
}


class PickedRoundTrip(RootCase):
    """Authored tables + a condition using the leaf: dd check is quiet,
    the export carries the tree, and a dangling reference is refused."""

    def setUp(self):
        self.root, self.game, self.store = game_with(progression=PICKED_PROGRESSION)
        doc = self.store.load("ash")
        doc["facets"]["dialog"] = dict(ASH_DIALOG)
        self.store.save(doc)

    def rewrite(self, text):
        (self.root / "depthdriver" / "progression.yaml").write_text(text, encoding="utf-8")

    def test_the_index_reads_the_authored_tables(self):
        self.assertEqual(dialog_decisions(self.store),
                         {("hero", "ash"): {"join-the-guild": ["yes", "not-yet", "never"]}})

    def test_check_is_quiet_and_the_export_carries_the_leaf(self):
        self.assertEqual(progression_problems(self.store), [])
        _path, doc = write_data_export(self.store)
        self.assertEqual(validate_schema(doc, "data-export", "data export"), [])
        by_id = {c["id"]: c for c in doc["conditions"]}
        self.assertEqual(by_id["ash-joined-the-guild"]["picked"],
                         {"subject": "hero/ash", "decision": "join-the-guild",
                          "option": "yes"})
        result = run_check(self.game, "test")
        self.assertFalse(any("picked" in p or "condition" in p
                             for p in result["problems"]), result["problems"])

    def test_a_dangling_option_is_refused(self):
        self.rewrite(PICKED_PROGRESSION.replace('option: "yes"', "option: maybe"))
        problems = progression_problems(self.store)
        self.assertTrue(any("offers no option 'maybe'" in p for p in problems), problems)

    def test_a_dangling_decision_is_refused(self):
        self.rewrite(PICKED_PROGRESSION.replace("decision: join-the-guild, option: never",
                                                "decision: rob-the-guild, option: never"))
        problems = progression_problems(self.store)
        self.assertTrue(any("declares no decision 'rob-the-guild'" in p
                            for p in problems), problems)

    def test_a_subject_without_decisions_is_refused(self):
        doc = self.store.load("ash")
        doc["facets"]["dialog"] = {"lines": ASH_DIALOG["lines"]}
        self.store.save(doc)
        problems = progression_problems(self.store)
        self.assertTrue(any("declares no decisions" in p for p in problems), problems)

    def test_the_cli_carries_the_leaf(self):
        code, out = run("data", "conditions", "--game", str(self.root), "--json")
        self.assertEqual(code, 0)
        self.assertIn('"picked"', out)
        self.assertIn("join-the-guild", out)


BOOL_PROGRESSION = """schema: dd.progression/1
flags:
- {id: on}
- id: off
  stages: [no, yes]
conditions:
- id: ash-joined-the-guild
  picked: {subject: hero/ash, decision: join-the-guild, option: yes}
"""

BOOL_RELATIONS = """schema: dd.relations/1
relations:
- {id: knows, from: [hero], to: [hero], inverse: known_by, interactions: [yes, no]}
"""


class BoolWordIds(RootCase):
    """The YAML 1.1 boolean words as ids (issue #1902): the documented
    option id is `yes`, and PyYAML's 1.1 resolver loaded it as a bool,
    so the documented leaf failed dd check as 'should be string, got
    bool'. yamlio's loader keeps only true/false as booleans, so the
    1.1 words load as the strings the author wrote."""

    def test_the_documented_yes_pick_loads_and_checks_clean(self):
        self.root, game, store = game_with(relations=BOOL_RELATIONS,
                                           progression=BOOL_PROGRESSION)
        doc = store.load("ash")
        doc["facets"]["dialog"] = dict(ASH_DIALOG)
        store.save(doc)
        loaded = load_progression(game)
        leaf = condition_for(loaded, "ash-joined-the-guild")["picked"]
        self.assertEqual(leaf["option"], "yes")
        self.assertIsInstance(leaf["option"], str)
        self.assertEqual(progression_problems(store), [])
        result = run_check(game, "test")
        self.assertFalse(any("progression" in p for p in result["problems"]),
                         result["problems"])

    def test_bool_word_ids_load_as_strings_everywhere(self):
        self.root, game, _store = game_with(relations=BOOL_RELATIONS,
                                            progression=BOOL_PROGRESSION)
        loaded = load_progression(game)
        self.assertEqual([f["id"] for f in loaded["flags"]], ["on", "off"])
        self.assertEqual(loaded["flags"][1]["stages"], ["no", "yes"])
        relations = load_relations(game)
        self.assertEqual(relations["relations"][0]["interactions"], ["yes", "no"])

    def test_a_genuine_boolean_stays_a_boolean(self):
        self.root, _game, _store = game_with(relations=None, progression=None)
        path = self.root / "mixed.yaml"
        path.write_text("id: yes\nrequired: true\narchived: FALSE\n", encoding="utf-8")
        doc = yamlio.load(path)
        self.assertEqual(doc["id"], "yes")
        self.assertIs(doc["required"], True)
        self.assertIs(doc["archived"], False)

    def test_a_quoted_id_is_untouched(self):
        self.root, game, _store = game_with(
            relations=None,
            progression='schema: dd.progression/1\nflags:\n- {id: "true"}\n'
                        '- {id: "yes"}\n')
        loaded = load_progression(game)
        self.assertEqual([f["id"] for f in loaded["flags"]], ["true", "yes"])
        self.assertTrue(all(isinstance(f["id"], str) for f in loaded["flags"]))


class ExportAndCheck(unittest.TestCase):
    def tearDown(self):
        if getattr(self, "root", None):
            cleanup(self.root)

    def test_export_carries_the_definitions_on_both_backends(self):
        docs = {}
        for backend in ("files", "sqlite"):
            self.root, game, store = game_with(backend=backend)
            path, doc = write_data_export(store)
            self.assertEqual(validate_schema(doc, "data-export", "data export"), [])
            self.assertEqual([f["id"] for f in doc["flags"]], ["town-alarmed", "main-quest"])
            self.assertEqual(doc["conditions"],
                             load_progression(game)["conditions"])
            knows = [r for r in doc["relations"] if r["id"] == "knows"][0]
            self.assertEqual(knows["interactions"], ["met", "talked", "sparred"])
            docs[backend] = {k: doc[k] for k in ("flags", "conditions", "relations")}
            cleanup(self.root)
            self.root = None
        self.assertEqual(docs["files"], docs["sqlite"])

    def test_progression_edit_makes_the_export_stale(self):
        self.root, game, store = game_with()
        write_data_export(store)
        self.assertEqual(export_problems(store), [])
        (self.root / "depthdriver" / "progression.yaml").write_text(
            PROGRESSION + "\n# edited\n", encoding="utf-8")
        # A comment alone changes nothing parsed; add a real flag instead.
        (self.root / "depthdriver" / "progression.yaml").write_text(
            PROGRESSION.replace("- {id: town-alarmed}",
                                "- {id: town-alarmed}\n- {id: bridge-down}"),
            encoding="utf-8")
        self.assertTrue(any("out of date" in p for p in export_problems(store)))

    def test_export_refuses_a_broken_condition(self):
        self.root, game, store = game_with()
        (self.root / "depthdriver" / "progression.yaml").write_text(
            "schema: dd.progression/1\nflags: []\nconditions:\n- {id: c, flag: ghost}\n",
            encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "no progression flag called 'ghost'"):
            export_data(store)

    def test_check_names_a_missing_subject(self):
        self.root, game, store = game_with()
        problems = progression_problems(store)
        self.assertEqual(problems, [])
        # Bryn never existed in this store's world once removed from the set:
        # point a history leaf at a subject that is not there.
        (self.root / "depthdriver" / "progression.yaml").write_text(
            PROGRESSION.replace("hero/bryn", "hero/nobody"), encoding="utf-8")
        problems = progression_problems(store)
        self.assertTrue(any("no subject 'hero/nobody'" in p for p in problems))

    def test_run_check_reports_progression_problems(self):
        self.root, game, store = game_with()
        (self.root / "depthdriver" / "progression.yaml").write_text(
            "schema: dd.progression/1\nflags: []\nconditions:\n- {id: c, flag: ghost}\n",
            encoding="utf-8")
        result = run_check(game, "test")
        self.assertTrue(any("no progression flag called 'ghost'" in p
                            for p in result["problems"]))

    def test_run_check_is_quiet_for_the_worked_example(self):
        self.root, game, store = game_with()
        write_data_export(store)
        result = run_check(game, "test")
        self.assertFalse(any("progression" in p or "condition" in p
                             for p in result["problems"]), result["problems"])

    def test_cli_flags_and_conditions(self):
        self.root, game, store = game_with()
        code, out = run("data", "flags", "--game", str(self.root))
        self.assertEqual(code, 0)
        self.assertIn("main-quest: stages started, guild-joined, first-delve", out)
        self.assertIn("town-alarmed: a plain flag", out)
        code, out = run("data", "conditions", "--game", str(self.root), "--json")
        self.assertEqual(code, 0)
        self.assertIn("rivalry-scene-ready", out)


class ConditionGrammarSchemaParity(unittest.TestCase):
    """#1407: one condition grammar, enforced identically by the
    progression schema (authoring) and the data-export schema
    (contract). Every case runs through the real validate() entry for
    BOTH schema names, so a renamed or unloaded schema fails the case
    instead of passing it vacuously."""

    HISTORY = {"rel": "knows", "interaction": "talked",
               "from": "hero/ash", "to": "hero/bryn"}
    GOOD = [
        {"id": "compound", "all": [{"flag": "main-quest", "stage": "started"},
                                   {"not": {"flag": "town-alarmed"}}]},
        {"id": "met-twice", "history": HISTORY},
        {"id": "chose", "picked": {"subject": "hero/ash",
                                   "decision": "join-the-guild",
                                   "option": "yes"}},
        {"id": "keyed", "key": "ash.mood"},
    ]

    def doc(self, name, conditions, flags=None):
        doc = {"flags": [{"id": "main-quest", "stages": ["started"]}] if flags is None else flags,
               "conditions": conditions}
        if name == "progression":
            doc["schema"] = "dd.progression/1"
        else:
            doc.update({"schema": "dd.data-export/1", "generated": "now",
                        "subjects": []})
        return doc

    def check_both(self, conditions, flags=None):
        return {name: validate_schema(self.doc(name, conditions, flags), name)
                for name in ("progression", "data-export")}

    def test_well_formed_conditions_accepted_by_both(self):
        for name, errors in self.check_both(self.GOOD).items():
            self.assertEqual(errors, [], name)

    def test_uppercase_condition_id_refused_by_both(self):
        for name, errors in self.check_both([{"id": "Bad", "flag": "a"}]).items():
            self.assertTrue(errors, name)

    def test_history_with_an_extra_key_refused_by_both(self):
        bad = {"id": "h", "history": dict(self.HISTORY, zzz=1)}
        for name, errors in self.check_both([bad]).items():
            self.assertTrue(errors, name)

    def test_history_with_an_uppercase_rel_refused_by_both(self):
        bad = {"id": "h", "history": dict(self.HISTORY, rel="Knows")}
        for name, errors in self.check_both([bad]).items():
            self.assertTrue(errors, name)

    def test_zero_stage_flag_refused_by_both(self):
        flags = [{"id": "a", "stages": []}]
        for name, errors in self.check_both([], flags).items():
            self.assertTrue(errors, name)

    def test_combined_flag_all_not_refused_by_both(self):
        bad = {"id": "c", "flag": "a", "all": [{"flag": "a"}],
               "not": {"flag": "a"}}
        for name, errors in self.check_both([bad]).items():
            self.assertTrue(errors, name)


KEYS_PROGRESSION = """schema: dd.progression/1
flags:
- {id: met-ikael}
conditions:
- id: has-met-ikael
  flag: met-ikael
"""

SCENE_PANELS = [
    {"id": "bins", "description": "A figure crouched by the refuse bins at dawn.",
     "cast": [], "player": "from-behind", "framing": "wide establishing shot"},
]


def _beat(when, lines):
    return {"panel": "bins", "speaker": "", "player": False, "lines": lines,
            "decision": "", "when": when, "variant": ""}


class ConditionKeyNotes(RootCase):
    """Content keys against the declared conditions (issue #2121).

    A key naming a declared condition is exact and silent; a key
    naming nothing DepthDriver declares is the game's own and equally
    silent — the game may name things of its own. A key one letter
    from a declared condition is that condition mistyped, and dd check
    names it, as a note, on the content that carries it.
    """

    def setUp(self):
        self.root = template_game("Condition keys")
        (self.root / "depthdriver" / "progression.yaml").write_text(
            KEYS_PROGRESSION, encoding="utf-8")
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))

    def add_scene(self, subject_id="caught-at-the-bins", script=None,
                  details=None, variants=None):
        self.store.create("story-scene", "Caught at the Bins", subject_id)
        doc = self.store.load(subject_id)
        doc["sections"]["panels"]["data"] = {"panels": SCENE_PANELS}
        if script is not None:
            doc["sections"]["script"]["data"] = script
        if details is not None:
            doc["sections"]["details"]["data"] = details
        if variants is not None:
            doc["sections"]["variants"]["data"] = {"variants": variants}
        self.store.save(doc)

    def notes_about(self, needle):
        return [n for n in condition_key_notes(self.store) if needle in n]

    def test_a_mistyped_beat_key_is_named_on_its_scene(self):
        self.add_scene(script={"beats": [
            _beat("has-met-ikael", ["scene.bins.1"]),
            _beat("has-met-ikaell", ["scene.bins.2"]),
            _beat("the-bell-tolls", ["scene.bins.3"]),
        ]})
        notes = condition_key_notes(self.store)
        self.assertEqual(len(notes), 1, notes)
        note = notes[0]
        self.assertIn("story-scene/caught-at-the-bins", note)
        self.assertIn("beat 2", note)
        self.assertIn("'has-met-ikaell'", note)
        self.assertIn("'has-met-ikael'", note)

    def test_declared_and_game_keys_are_silent(self):
        self.add_scene(script={"beats": [
            _beat("has-met-ikael", ["scene.bins.1"]),
            _beat("heard-the-rumour", ["scene.bins.2"]),
            _beat("", ["scene.bins.3"]),
        ]})
        self.assertEqual(condition_key_notes(self.store), [])

    def test_the_note_is_a_note_not_a_problem(self):
        self.add_scene(script={"beats": [_beat("has-met-ikaell", ["scene.bins.1"])]})
        result = run_check(self.game, "test")
        self.assertTrue(any("has-met-ikaell" in n for n in result["notes"]),
                        result["notes"])
        self.assertFalse(any("has-met-ikaell" in p for p in result["problems"]),
                         result["problems"])

    def test_every_content_home_is_judged(self):
        self.add_scene(
            script={
                "beats": [_beat("has-met-ikae", ["scene.bins.1"])],
                "decisions": [{"id": "caught", "when": "has-met-ikale"}],
                "options": [{"decision": "caught", "id": "run",
                             "when": "has-met-ikael"},
                            {"decision": "caught", "id": "stay",
                             "when": "has-met-ikael"}],
            },
            details={"summary": "Caught.", "plays_once": True,
                     "skippable": True, "trigger": "has-met-ikaell"},
            variants=[{"name": "with-bread", "when": "has-met-ikaem",
                       "panels": ["bins"]}])
        self.store.create("npc", "Ikael", "ikael")
        doc = self.store.load("ikael")
        doc["sections"]["dialog"]["data"] = {
            "lines": [{"key": "greeting", "text": "You came.", "once": False,
                       "when": "Has-Met-Ikael"},
                      {"key": "farewell", "text": "Go.", "once": False,
                       "when": "has-met-ikael"}],
            "decisions": [{"id": "join", "after": "greeting", "when": ""}],
            "options": [{"decision": "join", "id": "yes", "when": ""},
                        {"decision": "join", "id": "no", "when": ""}],
        }
        self.store.save(doc)
        notes = condition_key_notes(self.store)
        self.assertEqual(len(notes), 5, notes)
        for needle in ("beat 1", "decision 'caught'", "the scene's trigger",
                       "variant set 'with-bread'", "line 'greeting'"):
            self.assertTrue(any(needle in n for n in notes), (needle, notes))
        for key in ("'has-met-ikae'", "'has-met-ikale'", "'has-met-ikaell'",
                    "'has-met-ikaem'", "'Has-Met-Ikael'"):
            self.assertTrue(any(key in n for n in notes), (key, notes))
        self.assertFalse(any("option" in n for n in notes), notes)

    def test_a_scene_with_no_condition_keys_is_untouched(self):
        self.add_scene(
            script={"beats": [_beat("", ["scene.bins.1"]),
                              _beat("", ["scene.bins.2"])]},
            details={"summary": "Caught.", "plays_once": True,
                     "skippable": True, "trigger": ""},
            variants=[{"name": "with-bread", "when": "", "panels": ["bins"]}])
        self.assertEqual(condition_key_notes(self.store), [])

    def test_no_declared_conditions_means_no_registry_to_miss(self):
        (self.root / "depthdriver" / "progression.yaml").unlink()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.add_scene(script={"beats": [_beat("has-met-ikaell", ["scene.bins.1"])]})
        self.assertEqual(condition_key_notes(self.store), [])


if __name__ == "__main__":
    unittest.main()
