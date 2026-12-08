import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from tests.helpers import REPO


def load_tool(name: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


docs_check = load_tool("docs_check")
cli_doc = load_tool("cli_doc")


class DocsCopiesAgree(unittest.TestCase):
    """The guards pass on the repo as committed: no drifted copy exists today.
    A failure here is the guard doing its job — fix the copy it names."""

    def test_workflow_notes_carry_no_run_status(self):
        self.assertEqual(docs_check.check_notes(), [])

    def test_every_catalog_family_has_a_license_row(self):
        self.assertEqual(docs_check.check_models(), [])

    def test_starter_counts_agree_with_the_templates(self):
        self.assertEqual(docs_check.check_starters(), [])

    def test_cli_table_matches_the_parser(self):
        self.assertEqual(cli_doc.check(), 0)

    def test_field_notes_routes_match_the_folder(self):
        self.assertEqual(docs_check.check_field_notes(), [])


class DocsGuardCatchesDrift(unittest.TestCase):
    def test_a_status_phrase_in_a_note_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wf = root / "workflows" / "still"
            wf.mkdir(parents=True)
            (wf / "x.json").write_text(json.dumps({"nodes": [
                {"type": "MarkdownNote", "widgets_values": ["A note. Not run yet."]},
                {"type": "KSampler", "widgets_values": []},
            ]}))
            saved = docs_check.REPO
            docs_check.REPO = root
            try:
                problems = docs_check.check_notes()
            finally:
                docs_check.REPO = saved
        self.assertEqual(len(problems), 1)
        self.assertIn("not run yet", problems[0])

    def test_a_missing_cli_row_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "CLI.md"
            lines = cli_doc.render_table()
            path.write_text("\n".join(lines[:-1]) + "\n")  # last command's row dropped
            saved = cli_doc.CLI_MD
            cli_doc.CLI_MD = path
            try:
                self.assertEqual(cli_doc.check(), 1)
            finally:
                cli_doc.CLI_MD = saved

    def test_every_family_has_an_alias(self):
        # A new catalog family without a MODELS.md alias must fail loudly,
        # not slip past the license-row check.
        from depthdriver import yamlio

        catalog = yamlio.load(REPO / "workflows" / "catalog.yaml")
        families = {row.get("family") for row in catalog["workflows"] if row.get("family")}
        self.assertLessEqual(families, set(docs_check.MODEL_ROWS))

    def test_cli_table_lists_every_parser_command(self):
        names = [name for name, _help in cli_doc.commands()]
        self.assertEqual(len(names), len(set(names)))
        table = "\n".join(cli_doc.render_table())
        for name in names:
            self.assertIn(f"`dd {name}`", table)

    def _field_notes_tree(self, root: Path, routes: str, notes: dict[str, str]) -> None:
        folder = root / "docs" / "field-notes"
        folder.mkdir(parents=True)
        (folder / "routes.yaml").write_text(routes)
        for name, text in notes.items():
            (folder / name).write_text(text)

    def test_an_unrouted_field_note_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._field_notes_tree(root, "notes: []\n",
                                   {"orphan.md": "# Orphan\n\nStatus: current\nRead when: never\n"})
            saved = docs_check.REPO
            docs_check.REPO = root
            try:
                problems = docs_check.check_field_notes()
            finally:
                docs_check.REPO = saved
        self.assertTrue(any("orphan.md" in p for p in problems))

    def test_a_route_to_a_missing_field_note_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._field_notes_tree(
                root,
                "notes:\n  - file: ghost.md\n    read_when: nothing\n    status: current\n",
                {})
            saved = docs_check.REPO
            docs_check.REPO = root
            try:
                problems = docs_check.check_field_notes()
            finally:
                docs_check.REPO = saved
        self.assertTrue(any("ghost.md" in p for p in problems))

    def test_a_field_note_without_its_header_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._field_notes_tree(
                root,
                "notes:\n  - file: bare.md\n    read_when: nothing\n    status: current\n",
                {"bare.md": "# Bare\n\nNo header lines here.\n"})
            saved = docs_check.REPO
            docs_check.REPO = root
            try:
                problems = docs_check.check_field_notes()
            finally:
                docs_check.REPO = saved
        self.assertTrue(any("bare.md" in p for p in problems))


if __name__ == "__main__":
    unittest.main()
