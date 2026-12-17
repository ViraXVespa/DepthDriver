"""The bricks rename: old records still load, and no live `subflow` name remains."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from depthdriver.catalog import bricks
from depthdriver import yamlio
from depthdriver.config.load import load_game
from depthdriver.core import flow
from tests.helpers import cleanup, fresh_game

OLD_SCHEMA = "dd." + "subflow/1"  # spelled out so this file does not itself trip the grep test
NEW_SCHEMA = "dd.bricks/1"


class TestBrickAlias(unittest.TestCase):
    def test_old_brick_file_loads_as_new_name(self):
        old = {"schema": OLD_SCHEMA, "id": "paperdoll", "version": "1.2.0",
               "blocks": {"doll": "paperdoll@1.2.0"}}
        new = bricks.normalize_brick(old)
        self.assertEqual(new["schema"], NEW_SCHEMA)
        self.assertEqual(new["bricks"], {"doll": "paperdoll@1.2.0"})
        self.assertNotIn("blocks", new)
        self.assertEqual(new["id"], "paperdoll")

    def test_new_brick_file_passes_through(self):
        doc = {"schema": NEW_SCHEMA, "id": "paperdoll", "version": "1.2.0",
               "bricks": {"doll": "paperdoll@1.2.0"}}
        self.assertEqual(bricks.normalize_brick(doc), doc)

    def test_both_keys_new_spelling_wins(self):
        doc = {"schema": OLD_SCHEMA, "id": "paperdoll",
               "bricks": {"doll": "paperdoll@1.2.0"}, "blocks": {"doll": "paperdoll@0.9.0"}}
        self.assertEqual(bricks.normalize_brick(doc)["bricks"], {"doll": "paperdoll@1.2.0"})

    def test_unknown_schema_refused_in_plain_words(self):
        with self.assertRaisesRegex(ValueError, "unknown brick schema"):
            bricks.normalize_brick({"schema": "dd.type/1", "id": "x"})

    def test_non_mapping_refused(self):
        with self.assertRaisesRegex(ValueError, "must be a mapping"):
            bricks.normalize_brick(["dd.bricks/1"])

    def test_old_brick_file_loads_from_disk(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "brick.yaml"
            path.write_text(yamlio.dumps({"schema": OLD_SCHEMA, "id": "paperdoll",
                                          "blocks": {"doll": "paperdoll@1.2.0"}}), encoding="utf-8")
            loaded = bricks.load_brick(path)
            self.assertEqual(loaded["schema"], NEW_SCHEMA)
            self.assertEqual(loaded["bricks"], {"doll": "paperdoll@1.2.0"})

    def test_no_subject_record_pin_migration_is_offered(self):
        # Issue #1282: normalize_brick_refs promised a load-time
        # migration of a subject record's per-brick pins from
        # `blocks:` to `bricks:`, but no load path called it, no
        # production code reads or writes such pins, and the subject
        # schema carries no such key. The function is gone; a
        # re-added copy would resurrect the false promise.
        self.assertFalse(hasattr(bricks, "normalize_brick_refs"))


class TestBrickRegistry(unittest.TestCase):
    def _brick(self, root, rel, doc):
        path = Path(root) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yamlio.dumps(doc), encoding="utf-8")
        return path

    def test_lists_game_bricks(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._brick(tmp, "depthdriver/bricks/paperdoll/brick.yaml",
                        {"schema": NEW_SCHEMA, "id": "paperdoll", "version": "1.2.0",
                         "label": "Layered paper-doll", "about": "Pieces on one pose.",
                         "steps": [{"id": "pieces"}, {"id": "offsets"}]})
            found = bricks.list_bricks(tmp)
            game = [b for b in found["bricks"] if b["source"] == "game"]
            self.assertEqual([b["id"] for b in game], ["paperdoll"])
            self.assertEqual(found["bricks"][0]["id"], "paperdoll")  # game bricks are found first
            row = game[0]
            self.assertEqual(row["source"], "game")
            self.assertEqual(row["path"], "depthdriver/bricks/paperdoll/brick.yaml")
            self.assertEqual(row["version"], "1.2.0")
            self.assertEqual(row["steps"], ["pieces", "offsets"])
            self.assertEqual(found["broken"], [])

    def test_a_broken_brick_file_is_listed_not_fatal(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._brick(tmp, "depthdriver/bricks/broken/brick.yaml", {"schema": "dd.nope/1"})
            self._brick(tmp, "depthdriver/bricks/good/brick.yaml",
                        {"schema": NEW_SCHEMA, "id": "good", "label": "Good"})
            found = bricks.list_bricks(tmp)
            game = [b for b in found["bricks"] if b["source"] == "game"]
            self.assertEqual([b["id"] for b in game], ["good"])
            self.assertEqual(len(found["broken"]), 1)
            self.assertEqual(found["broken"][0]["path"], "depthdriver/bricks/broken/brick.yaml")
            self.assertIn("unknown brick schema", found["broken"][0]["problem"])

    def test_a_yaml_syntax_error_is_listed_not_fatal(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "depthdriver" / "bricks" / "broken" / "brick.yaml"
            path.parent.mkdir(parents=True)
            path.write_text("schema: [\n", encoding="utf-8")
            found = bricks.list_bricks(tmp)
            game = [b for b in found["bricks"] if b["source"] == "game"]
            self.assertEqual(game, [])
            self.assertEqual(len(found["broken"]), 1)
            self.assertEqual(found["broken"][0]["path"], "depthdriver/bricks/broken/brick.yaml")
            self.assertIn("not valid YAML", found["broken"][0]["problem"])

    def test_no_bricks_dir_lists_only_the_builtin_bricks(self):
        # the shipped layout cleanup bricks (the first real bricks) are
        # always listed; a game with no bricks of its own adds none
        with tempfile.TemporaryDirectory() as tmp:
            found = bricks.list_bricks(tmp)
            self.assertTrue(found["bricks"])
            self.assertTrue(all(b["source"] == "builtin" for b in found["bricks"]))
            self.assertEqual(found["broken"], [])

    def test_old_spelling_lists_in_the_new_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._brick(tmp, "depthdriver/bricks/paperdoll/brick.yaml",
                        {"schema": OLD_SCHEMA, "id": "paperdoll", "version": "0.9.0"})
            found = bricks.list_bricks(tmp)
            self.assertEqual(found["bricks"][0]["id"], "paperdoll")
            self.assertEqual(found["bricks"][0]["version"], "0.9.0")

    def test_game_brick_shadows_the_same_builtin_id(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as builtin:
            self._brick(builtin, "paperdoll/brick.yaml",
                        {"schema": NEW_SCHEMA, "id": "paperdoll", "version": "1.0.0", "label": "Built-in"})
            self._brick(tmp, "depthdriver/bricks/paperdoll/brick.yaml",
                        {"schema": NEW_SCHEMA, "id": "paperdoll", "version": "2.0.0", "label": "Game fork"})
            with mock.patch.object(bricks, "shared", return_value=Path(builtin)):
                found = bricks.list_bricks(tmp)
            self.assertEqual(len(found["bricks"]), 1)
            self.assertEqual(found["bricks"][0]["source"], "game")
            self.assertEqual(found["bricks"][0]["version"], "2.0.0")

    def test_a_document_id_that_differs_from_the_folder_is_broken(self):
        # Listing the document id would offer a brick resolve_brick cannot
        # load: it looks the brick up by the folder name, then refuses the
        # mismatch. The builtin of that id still fills in.
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as builtin:
            self._brick(builtin, "paperdoll/brick.yaml",
                        {"schema": NEW_SCHEMA, "id": "paperdoll", "version": "1.0.0", "label": "Built-in"})
            self._brick(tmp, "depthdriver/bricks/renamed/brick.yaml",
                        {"schema": NEW_SCHEMA, "id": "paperdoll", "version": "2.0.0", "label": "Mislabeled"})
            with mock.patch.object(bricks, "shared", return_value=Path(builtin)):
                found = bricks.list_bricks(tmp)
                got = bricks.resolve_brick(tmp, "paperdoll")
            self.assertEqual([b["id"] for b in found["bricks"]], ["paperdoll"])
            self.assertEqual(found["bricks"][0]["source"], "builtin")
            self.assertEqual(found["broken"][0]["path"], "depthdriver/bricks/renamed/brick.yaml")
            self.assertIn("paperdoll", found["broken"][0]["problem"])
            self.assertIn("renamed", found["broken"][0]["problem"])
            self.assertEqual(got["_source"], "builtin")


class TestIncludeExpansion(unittest.TestCase):
    """A type's `include:` lines expand into steps at load (bricks.md §1.3)."""

    BRICK = """schema: dd.bricks/1
id: gadget
version: 1.2.0
label: Gadget making
params:
  sizes: {kind: list, default: [small, big]}
  clips_list: {kind: list, from_list: clips}
  must_have: {kind: text, required: true}
steps:
- id: parts
  label: Parts
  fields:
  - {key: parts, label: Parts, kind: multi, options: {param: sizes}}
- id: moves
  label: Moves
  fields:
  - {key: clips, label: Clips, kind: multi, options: {param: clips_list}}
  actions: [sheet]
  needs: [clips]
"""

    def _game(self, type_steps: str, brick: str | None = None) -> Path:
        root = fresh_game()
        brick_dir = root / "depthdriver" / "bricks" / "gadget"
        brick_dir.mkdir(parents=True)
        (brick_dir / "brick.yaml").write_text(brick if brick is not None else self.BRICK, encoding="utf-8")
        (root / "depthdriver" / "types" / "gadgeteer.yaml").write_text(
            "schema: dd.type/1\nid: gadgeteer\nlabel: Gadgeteer\nsteps:\n"
            "- id: details\n  fields:\n  - {key: note, label: Note, kind: text}\n"
            + type_steps
            + "- id: final\n  fields:\n  - {key: done, label: Done, kind: bool}\n",
            encoding="utf-8")
        return root

    def test_include_expands_in_place_with_prefixed_ids(self):
        root = self._game('- include: gadget@1\n  as: gad\n  with: {must_have: sprockets}\n')
        try:
            game = load_game(root)
            self.assertEqual(game.problems, [], game.problems)
            self.assertEqual(game.steps("gadgeteer"), ["details", "gad.parts", "gad.moves", "final"])
            spec = game.step_spec("gadgeteer", "gad.parts")
            self.assertEqual(spec["brick"], "gadget@1.2.0")
            self.assertEqual(spec["as"], "gad")
            self.assertEqual(spec["fields"][0]["options"], ["small", "big"])  # the param default
            moves = game.step_spec("gadgeteer", "gad.moves")
            self.assertEqual(moves["fields"][0]["options"], ["idle", "walk", "jump"])  # from_list
            self.assertEqual(moves["actions"], ["sheet"])
            rows = flow.plan(game, "gadgeteer")
            self.assertEqual([r["brick"] for r in rows], [None, None, "gadget@1.2.0", "gadget@1.2.0", None, None])
        finally:
            cleanup(root)

    def test_after_moves_the_steps_and_with_overrides_a_param(self):
        root = self._game('- include: gadget@1\n  as: gad\n  after: final\n  with: {must_have: x, sizes: [tiny]}\n')
        try:
            game = load_game(root)
            self.assertEqual(game.problems, [], game.problems)
            self.assertEqual(game.steps("gadgeteer"), ["details", "final", "gad.parts", "gad.moves"])
            self.assertEqual(game.step_spec("gadgeteer", "gad.parts")["fields"][0]["options"], ["tiny"])
        finally:
            cleanup(root)

    def test_the_same_brick_twice_under_two_names(self):
        root = self._game('- include: gadget@1\n  as: one\n  with: {must_have: x}\n'
                          '- include: gadget@1\n  as: two\n  with: {must_have: y}\n')
        try:
            game = load_game(root)
            self.assertEqual(game.problems, [], game.problems)
            self.assertEqual(game.steps("gadgeteer"),
                             ["details", "one.parts", "one.moves", "two.parts", "two.moves", "final"])
        finally:
            cleanup(root)

    def test_override_relabels_adds_fields_and_tightens(self):
        root = self._game('- include: gadget@1\n  as: gad\n  with: {must_have: x}\n'
                          '  override:\n    gad.parts:\n      label: Bits and pieces\n'
                          '      fields: [{key: extra, label: Extra, kind: text}]\n'
                          '      required: {parts: true}\n')
        try:
            game = load_game(root)
            self.assertEqual(game.problems, [], game.problems)
            spec = game.step_spec("gadgeteer", "gad.parts")
            self.assertEqual(spec["label"], "Bits and pieces")
            self.assertEqual([f["key"] for f in spec["fields"]], ["parts", "extra"])
            self.assertTrue(spec["fields"][0]["required"])
        finally:
            cleanup(root)

    def test_override_help_lands_on_the_step_and_on_added_fields(self):
        root = self._game('- include: gadget@1\n  as: gad\n  with: {must_have: x}\n'
                          '  override:\n    gad.parts:\n      help: Mind the sizes\n'
                          '      fields: [{key: extra, label: Extra, kind: text, help: Say it plainly}]\n')
        try:
            game = load_game(root)
            self.assertEqual(game.problems, [], game.problems)
            spec = game.step_spec("gadgeteer", "gad.parts")
            self.assertEqual(spec["help"], "Mind the sizes")
            self.assertEqual(spec["fields"][1]["help"], "Say it plainly")
        finally:
            cleanup(root)

    def test_override_keys_it_cannot_set_are_named(self):
        root = self._game('- include: gadget@1\n  as: gad\n  with: {must_have: x}\n'
                          '  override:\n    gad.moves:\n      actions: []\n      kind: text\n      labl: Moves\n')
        try:
            game = load_game(root)
            for bad in ("'actions'", "'kind'", "'labl'"):
                self.assertTrue(any(bad in p and "cannot do" in p for p in game.problems),
                                (bad, game.problems))
            self.assertEqual(game.step_spec("gadgeteer", "gad.moves")["actions"], ["sheet"])
        finally:
            cleanup(root)

    def test_override_adding_a_field_the_step_already_has_is_refused(self):
        cases = [
            # a different kind: both kinds are named — a kind change through the back door
            ('fields: [{key: parts, label: Parts again, kind: text}]\n',
             ("'parts'", "'text'", "'multi'", "cannot change a field's kind")),
            # the same kind: the key alone is the refusal
            ('fields: [{key: parts, label: Parts again, kind: multi}]\n',
             ("'parts'", "already has a field with that key")),
        ]
        for fields_yaml, want in cases:
            root = self._game('- include: gadget@1\n  as: gad\n  with: {must_have: x}\n'
                              '  override:\n    gad.parts:\n      ' + fields_yaml)
            try:
                game = load_game(root)
                for bit in want:
                    self.assertTrue(any(bit in p for p in game.problems), (bit, game.problems))
                spec = game.step_spec("gadgeteer", "gad.parts")
                self.assertEqual([(f["key"], f["kind"]) for f in spec["fields"]], [("parts", "multi")])
            finally:
                cleanup(root)

    def test_override_adding_the_same_new_field_twice_keeps_one(self):
        root = self._game('- include: gadget@1\n  as: gad\n  with: {must_have: x}\n'
                          '  override:\n    gad.parts:\n'
                          '      fields: [{key: extra, label: Extra, kind: text}, '
                          '{key: extra, label: Extra again, kind: bool}]\n')
        try:
            game = load_game(root)
            self.assertTrue(any("'extra'" in p and "'text'" in p and "'bool'" in p
                                for p in game.problems), game.problems)
            spec = game.step_spec("gadgeteer", "gad.parts")
            self.assertEqual([f["key"] for f in spec["fields"]], ["parts", "extra"])
        finally:
            cleanup(root)

    def test_override_adding_a_preset_the_step_already_uses_is_refused(self):
        brick = ("schema: dd.bricks/1\nid: gadget\nversion: 1.2.0\nlabel: Gadget making\n"
                 "steps:\n- id: parts\n  label: Parts\n  fields:\n  - {use: summary}\n")
        for added in ('{use: summary}', '{key: summary, label: Summary, kind: long}'):
            root = self._game('- include: gadget@1\n  as: gad\n'
                              '  override:\n    gad.parts:\n'
                              f'      fields: [{added}]\n', brick=brick)
            try:
                game = load_game(root)
                self.assertTrue(any("'summary'" in p and "already has" in p for p in game.problems),
                                (added, game.problems))
                spec = game.step_spec("gadgeteer", "gad.parts")
                self.assertEqual([f["key"] for f in spec["fields"]], ["summary"])
            finally:
                cleanup(root)

    def test_a_yaml_syntax_error_in_an_include_is_a_load_problem(self):
        root = self._game('- include: gadget@1\n  as: gad\n  with: {must_have: x}\n',
                          brick="schema: [\n")
        try:
            game = load_game(root)
            self.assertTrue(any("not valid YAML" in p for p in game.problems), game.problems)
        finally:
            cleanup(root)

    def test_include_problems_in_plain_words(self):
        cases = [
            ('- include: gadget@2\n  as: gad\n  with: {must_have: x}\n', "matches @2"),
            ('- include: nosuch@1\n  as: gad\n', "no brick called 'nosuch'"),
            ('- include: gadget@1\n  as: gad\n', "needs a value for 'must_have'"),
            ('- include: gadget@1\n  as: gad\n  with: {must_have: x, bogus: 1}\n', "no setting called 'bogus'"),
            ('- include: gadget@1\n  as: gad\n  with: {must_have: x}\n'
             '- include: gadget@1\n  as: gad\n  with: {must_have: y}\n', "already used by another include"),
            ('- include: gadget@1\n  as: gad\n  after: nowhere\n  with: {must_have: x}\n', "not a step of this type"),
        ]
        for steps_yaml, want in cases:
            root = self._game(steps_yaml)
            try:
                game = load_game(root)
                self.assertTrue(any(want in p for p in game.problems), (steps_yaml, game.problems))
            finally:
                cleanup(root)

    def test_builtin_brick_expands_and_the_game_shadows_it(self):
        with tempfile.TemporaryDirectory() as builtin:
            path = Path(builtin) / "gadget" / "brick.yaml"
            path.parent.mkdir(parents=True)
            path.write_text(self.BRICK.replace("1.2.0", "1.0.0"), encoding="utf-8")
            root = self._game('- include: gadget@1\n  as: gad\n  with: {must_have: x}\n', brick="")
            try:
                (root / "depthdriver" / "bricks" / "gadget" / "brick.yaml").unlink()
                with mock.patch.object(bricks, "shared", return_value=Path(builtin)):
                    game = load_game(root)
                self.assertEqual(game.problems, [], game.problems)
                self.assertEqual(game.step_spec("gadgeteer", "gad.parts")["brick"], "gadget@1.0.0")
            finally:
                cleanup(root)


class TestBrickDeclarations(unittest.TestCase):
    """bricks.md §1.2: a brick's `requires`, `inputs` and `gates` are read.

    Issue #1914: before this, none of the three was read anywhere — a
    brick naming an unknown action, op, workflow kind or node pack in
    `requires` passed `dd check`, an input could read from a step that
    does not exist, and a gate could name a step the brick does not have.
    """

    # The filing's probe brick, in the minigame's shape: every name in it
    # that does not exist must be named by the load.
    PROBE = """schema: dd.bricks/1
id: probe
version: 1.0.0
label: Probe
requires: {workflow_kinds: [no-such-kind], ops: [no-such-op], nodes: [NoSuchNode], actions: [no-such-action]}
inputs:
- {name: body_mesh, kind: mesh, from: "step:nosuchstep"}
gates:
- {step: nope, needs_input: body_mesh, says: "x"}
steps:
- id: one
  label: One
  stage: finish
  fields: [{key: note, label: Note, kind: text}]
  actions: [pixel]
"""

    def _game(self, brick_yaml: str, steps_yaml: str, brick_id: str = "probe",
              extra_bricks: dict | None = None) -> Path:
        root = fresh_game()
        for bid, text in {brick_id: brick_yaml, **(extra_bricks or {})}.items():
            folder = root / "depthdriver" / "bricks" / bid
            folder.mkdir(parents=True)
            (folder / "brick.yaml").write_text(text, encoding="utf-8")
        (root / "depthdriver" / "types" / "prober.yaml").write_text(
            "schema: dd.type/1\nid: prober\nlabel: Prober\nsteps:\n"
            "- id: text\n  fields:\n  - {key: note, label: Note, kind: text}\n"
            + steps_yaml, encoding="utf-8")
        return root

    def _problems(self, brick_yaml: str, steps_yaml: str = "- include: probe@1\n  as: probe\n",
                  **kw) -> tuple[Path, list]:
        root = self._game(brick_yaml, steps_yaml, **kw)
        return root, load_game(root).problems

    def test_the_filings_probe_brick_names_every_unknown(self):
        root, problems = self._problems(self.PROBE)
        try:
            for want in ("brick 'probe' requires action 'no-such-action'",
                         "brick 'probe' requires op 'no-such-op'",
                         "brick 'probe' requires workflow kind 'no-such-kind'",
                         "brick 'probe' requires node pack 'NoSuchNode'",
                         "input 'body_mesh' reads from step:nosuchstep",
                         "gates step 'nope', which is not one of the brick's steps"):
                self.assertTrue(any(want in p for p in problems), (want, problems))
            # the brick's own step action is a real one: nothing names it
            self.assertFalse(any("unknown action 'pixel'" in p for p in problems), problems)
        finally:
            cleanup(root)

    def test_a_conforming_brick_checks_exactly_as_before(self):
        brick = """schema: dd.bricks/1
id: doll
version: 1.2.0
label: Layered paper-doll
requires: {workflow_kinds: [mesh], ops: [layout-rules], nodes: [], actions: [overlay, review]}
inputs:
- {name: body_mesh, kind: mesh, from: "step:text"}
- {name: kin, kind: link, from: "link:describes"}
outputs:
- {name: layers, kind: sheet_set}
steps:
- id: offsets
  label: Where worn things sit
  fields: [{key: note, label: Note, kind: text}]
  actions: [overlay]
gates:
- {step: offsets, needs_input: body_mesh, says: "Approve the 3D model first."}
"""
        root = self._game(brick, "- include: doll@1\n  as: doll\n", brick_id="doll")
        try:
            game = load_game(root)
            self.assertEqual(game.problems, [], game.problems)
            self.assertEqual(game.steps("prober"), ["text", "doll.offsets"])
            self.assertEqual(list(game.brick_uses), ["doll"])
            self.assertEqual(game.brick_uses["doll"]["types"], ["prober"])
            self.assertEqual(bricks.setup_rows(game), [])
        finally:
            cleanup(root)

    def test_input_from_an_earlier_bricks_output(self):
        maker = """schema: dd.bricks/1
id: maker
version: 1.0.0
label: Maker
outputs:
- {name: layers, kind: sheet_set}
steps:
- id: make
  label: Make
  fields: [{key: note, label: Note, kind: text}]
"""
        user = """schema: dd.bricks/1
id: user
version: 1.0.0
label: User
inputs:
- {name: sheets, kind: sheet_set, from: "brick:mk.{output}"}
steps:
- id: use
  label: Use
  fields: [{key: note, label: Note, kind: text}]
"""
        steps = "- include: maker@1\n  as: mk\n- include: user@1\n  as: us\n"
        for output, want in (("layers", None), ("nope", "declares no output 'nope'")):
            root = self._game(user.replace("{output}", output), steps,
                              brick_id="user", extra_bricks={"maker": maker})
            try:
                problems = load_game(root).problems
                if want is None:
                    self.assertEqual(problems, [], problems)
                else:
                    self.assertTrue(any(want in p for p in problems), problems)
            finally:
                cleanup(root)

    def test_input_from_a_later_include_is_named(self):
        maker = """schema: dd.bricks/1
id: maker
version: 1.0.0
label: Maker
outputs:
- {name: layers, kind: sheet_set}
steps:
- id: make
  label: Make
  fields: [{key: note, label: Note, kind: text}]
"""
        user = """schema: dd.bricks/1
id: user
version: 1.0.0
label: User
inputs:
- {name: sheets, kind: sheet_set, from: "brick:mk.layers"}
steps:
- id: use
  label: Use
  fields: [{key: note, label: Note, kind: text}]
"""
        # the user comes first: at its line, no earlier include is named mk
        steps = "- include: user@1\n  as: us\n- include: maker@1\n  as: mk\n"
        root = self._game(user, steps, brick_id="user", extra_bricks={"maker": maker})
        try:
            problems = load_game(root).problems
            self.assertTrue(any("no earlier include in this type is named 'mk'" in p
                                for p in problems), problems)
        finally:
            cleanup(root)

    def test_input_from_forms_that_do_not_resolve(self):
        cases = [
            ('- {name: body_mesh, kind: mesh, from: "link:wears"}',
             "declares no relation 'wears'"),
            ('- {name: body_mesh, kind: mesh, from: "pocket:lint"}',
             "must name step:"),
            ('- {name: body_mesh, kind: mesh, from: "step:text"}\n'
             '- {name: body_mesh, kind: mesh, from: "step:text"}',
             "declares input 'body_mesh' twice"),
        ]
        for inputs_yaml, want in cases:
            brick = ("schema: dd.bricks/1\nid: probe\nversion: 1.0.0\nlabel: Probe\n"
                     "inputs:\n" + inputs_yaml + "\n"
                     "steps:\n- {id: one, label: One}\n")
            root, problems = self._problems(brick)
            try:
                self.assertTrue(any(want in p for p in problems), (inputs_yaml, problems))
            finally:
                cleanup(root)

    def test_a_gate_naming_an_undeclared_input_is_named(self):
        brick = """schema: dd.bricks/1
id: probe
version: 1.0.0
label: Probe
inputs:
- {name: body_mesh, kind: mesh, from: "step:text"}
steps:
- {id: one, label: One}
gates:
- {step: one, needs_input: soul, says: "x"}
"""
        root, problems = self._problems(brick)
        try:
            self.assertTrue(any("needs input 'soul', which the brick does not declare" in p
                                for p in problems), problems)
        finally:
            cleanup(root)

    def test_an_unknown_top_key_is_refused_and_listed_broken(self):
        brick = self.PROBE.replace("label: Probe\n", "label: Probe\nbogus_top_key: 1\n")
        root = fresh_game()
        try:
            folder = root / "depthdriver" / "bricks" / "probe"
            folder.mkdir(parents=True)
            (folder / "brick.yaml").write_text(brick, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "unknown key bogus_top_key"):
                bricks.load_brick(folder / "brick.yaml")
            found = bricks.list_bricks(root)
            self.assertEqual(len(found["broken"]), 1)
            self.assertIn("unknown key bogus_top_key", found["broken"][0]["problem"])
        finally:
            cleanup(root)

    def test_check_names_a_broken_game_brick_once_included_or_not(self):
        from depthdriver.core.check import run_check

        brick = self.PROBE.replace("label: Probe\n", "label: Probe\nbogus_top_key: 1\n")
        for steps_yaml in ("", "- include: probe@1\n  as: probe\n"):
            root = self._game(brick, steps_yaml)
            try:
                texts = run_check(load_game(root), "test")["problems"]
                hits = [t for t in texts if "unknown key bogus_top_key" in t]
                self.assertEqual(len(hits), 1, (steps_yaml, texts))
            finally:
                cleanup(root)

    def test_the_shipped_bricks_pass_the_schema(self):
        repo = Path(__file__).resolve().parents[2]
        files = sorted((repo / "bricks").glob("*/brick.yaml"))
        self.assertTrue(files)
        for path in files:
            doc = bricks.load_brick(path)  # a refusal here fails the test
            self.assertEqual(doc["schema"], NEW_SCHEMA)

    def test_setup_rows_doctor_and_the_build_list_agree(self):
        import io
        from contextlib import redirect_stdout

        from depthdriver.catalog import bricks as bricks_mod
        from depthdriver.cli import main as cli_main
        from depthdriver.core import buildlist

        brick = """schema: dd.bricks/1
id: probe
version: 1.0.0
label: Probe
requires: {workflow_kinds: [no-such-kind], ops: [no-such-op], nodes: [NoSuchNode], actions: []}
steps:
- {id: one, label: One}
"""
        root = self._game(brick, "- include: probe@1\n  as: probe\n")
        try:
            game = load_game(root)
            with mock.patch.object(bricks_mod, "_installed_packs", return_value={}):
                rows = bricks_mod.setup_rows(game)
                self.assertEqual([r["id"] for r in rows], ["probe"])
                words = [m["words"] for m in rows[0]["missing"]]
                self.assertTrue(any("op 'no-such-op'" in w for w in words), words)
                self.assertTrue(any("node pack 'NoSuchNode'" in w for w in words), words)
                self.assertTrue(any("no saved workflow of kind 'no-such-kind'" in w for w in words), words)
                # the doctor speaks the same read, as things to fix
                cli_main._FIX[0] = 0
                out = io.StringIO()
                with redirect_stdout(out):
                    cli_main._doctor_bricks(game)
                self.assertIn("brick 'probe' (Probe) is not set up yet", out.getvalue())
                self.assertEqual(cli_main._FIX[0], 1)
                # and the Build list carries the same row, once, with its types
                data = buildlist.game_rows(game, {})
                section = next(s for s in data["sections"] if s["id"] == "bricks")
                self.assertEqual(section["title"], "Bricks not set up")
                self.assertEqual(len(section["rows"]), 1)
                self.assertIn("included by Prober", section["rows"][0]["md"])
                self.assertEqual(data["counts"]["bricks"], 1)
            # an unread installed state judges no node pack
            with mock.patch.object(bricks_mod, "_installed_packs", return_value=None):
                rows = bricks_mod.setup_rows(game)
                words = [m["words"] for m in rows[0]["missing"]]
                self.assertFalse(any("node pack" in w for w in words), words)
        finally:
            cleanup(root)


class TestNoSubflowNames(unittest.TestCase):
    def test_repo_is_grep_clean_apart_from_alias_and_migration_note(self):
        from tests.helpers import repo_files

        root = Path(__file__).resolve().parents[2]
        allowed = {
            root / "depthdriver" / "catalog" / "bricks.py",  # the alias itself
            # the migration note: "subflow" survives in the bricks doc header
            # and in the MCP spec's `brick` tool row.
            root / "design" / "bricks.md",
            root / "design" / "mcp-server.md",
            Path(__file__).resolve(),  # this test must spell the old name to test the alias
        }
        # The done spec item's title names the rename itself; it is history, not a live name.
        # The title lived in spec.yaml and the generated roadmap's What's done list; both
        # are gone (the 0.2.0 cleanout, issue #513; spec.yaml retired, issue #588), so its
        # only remaining home is the frozen archive, docs/ROADMAP-0.2.0.md, filtered here.
        bad = []
        for path in repo_files(root):
            if path in allowed:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            if path in (root / "docs" / "ROADMAP.md", root / "docs" / "ROADMAP-0.2.0.md"):
                text = "\n".join(ln for ln in text.splitlines()
                                 if "Rename subflows to bricks in code" not in ln)
            if "subflow" in text.lower():
                bad.append(str(path.relative_to(root)))
        self.assertEqual(bad, [], f"live subflow names remain in: {bad}")


if __name__ == "__main__":
    unittest.main()
