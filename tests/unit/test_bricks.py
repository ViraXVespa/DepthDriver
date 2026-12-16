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
