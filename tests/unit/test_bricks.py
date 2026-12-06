"""The bricks rename: old records still load, and no live `subflow` name remains."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from depthdriver.catalog import bricks
from depthdriver import yamlio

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

    def test_old_subject_record_pins_move_to_bricks(self):
        old = {"schema": "dd.subject/1", "id": "hero", "type": "character",
               "blocks": {"doll": "paperdoll@1.2.0"}}
        new = bricks.normalize_brick_refs(old)
        self.assertEqual(new["bricks"], {"doll": "paperdoll@1.2.0"})
        self.assertNotIn("blocks", new)

    def test_new_subject_record_pins_unchanged(self):
        record = {"schema": "dd.subject/1", "id": "hero", "type": "character",
                  "bricks": {"doll": "paperdoll@1.2.0"}}
        self.assertEqual(bricks.normalize_brick_refs(record), record)

    def test_non_mapping_record_refused(self):
        with self.assertRaisesRegex(ValueError, "must be a mapping"):
            bricks.normalize_brick_refs("hero")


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
            self.assertEqual([b["id"] for b in found["bricks"]], ["paperdoll"])
            row = found["bricks"][0]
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
            self.assertEqual([b["id"] for b in found["bricks"]], ["good"])
            self.assertEqual(len(found["broken"]), 1)
            self.assertEqual(found["broken"][0]["path"], "depthdriver/bricks/broken/brick.yaml")
            self.assertIn("unknown brick schema", found["broken"][0]["problem"])

    def test_no_bricks_dir_is_an_empty_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(bricks.list_bricks(tmp), {"bricks": [], "broken": []})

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


class TestNoSubflowNames(unittest.TestCase):
    def test_repo_is_grep_clean_apart_from_alias_and_migration_note(self):
        from tests.helpers import repo_files

        root = Path(__file__).resolve().parents[2]
        allowed = {
            root / "depthdriver" / "catalog" / "bricks.py",  # the alias itself
            # the migration note: "subflow" survives in the bricks doc header
            # and in the MCP spec's `brick` tool row.
            root / "docs" / "design" / "bricks.md",
            root / "docs" / "design" / "mcp-server.md",
            Path(__file__).resolve(),  # this test must spell the old name to test the alias
        }
        # The done spec item's title names the rename itself; it is history, not a live name.
        spec_title = "title: Rename subflows to bricks in code"
        bad = []
        for path in repo_files(root):
            if path in allowed:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            if path == root / "depthdriver" / "catalog" / "spec.yaml":
                text = "\n".join(ln for ln in text.splitlines() if spec_title not in ln)
            if "subflow" in text.lower():
                bad.append(str(path.relative_to(root)))
        self.assertEqual(bad, [], f"live subflow names remain in: {bad}")


if __name__ == "__main__":
    unittest.main()
