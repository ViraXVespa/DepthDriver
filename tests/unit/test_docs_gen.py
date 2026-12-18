"""The docs copies are generated from their sources (issue #2109):
tools/docs_gen.py renders what tools/docs_check.py guards, so a copy is
never again kept by hand as if derived. These tests prove the render
reproduces the standing copies byte for byte, that a source move is
carried into the copy by the render (and so is caught by the standing
freshness read when it is not), and that a source entry with no prose
yet gets a stub the check refuses."""
import importlib.util
import unittest
from pathlib import Path

from tests.helpers import REPO


def load_tool(name: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


docs_gen = load_tool("docs_gen")
docs_check = load_tool("docs_check")


class StandingCopiesAreTheRender(unittest.TestCase):
    """The equivalence bar: regeneration from the sources reproduces
    every standing copy byte for byte, and no stub stands anywhere."""

    def test_every_copy_matches_its_render(self):
        self.assertEqual(docs_gen.check(), 0)

    def test_no_stub_stands_in_the_guarded_copies(self):
        self.assertEqual(docs_check.check_stubs(), [])

    def test_the_stub_marker_is_one_constant(self):
        self.assertEqual(docs_gen.STUB, docs_check.STUB_MARK)


class CountsRender(unittest.TestCase):
    def test_wrong_digits_are_rewritten(self):
        text = "The game ships 13 starter types, and pixel is in 12 of the 13 starter types."
        self.assertEqual(
            docs_gen.render_counts(text, 14, 13),
            "The game ships 14 starter types, and pixel is in 13 of the 14 starter types.")

    def test_bold_claims_keep_their_formatting(self):
        self.assertEqual(
            docs_gen.render_counts("**9 starter types** in all", 14, 13),
            "**14 starter types** in all")

    def test_true_claims_are_untouched(self):
        text = "14 starter types, pixel in 13 of the 14 starter types."
        self.assertEqual(docs_gen.render_counts(text, 14, 13), text)


class TitlesRender(unittest.TestCase):
    def setUp(self):
        self.text = (REPO / "docs" / "WORKFLOWS.md").read_text(encoding="utf-8")
        self.declared = docs_gen.declared_title_families()

    def test_standing_table_is_the_render(self):
        self.assertEqual(docs_gen.render_titles(self.text, self.declared), self.text)

    def test_a_family_that_left_the_catalog_loses_its_mention(self):
        rendered = docs_gen.render_titles(self.text, self.declared - {"steps"})
        self.assertNotIn("DD:steps", rendered)
        self.assertIn("`DD:seed` | run settings", rendered)

    def test_a_family_with_no_row_gets_a_stub(self):
        rendered = docs_gen.render_titles(self.text, self.declared | {"hologram"})
        self.assertIn("`DD:hologram`", rendered)
        self.assertIn(docs_check.STUB_MARK, rendered)
        self.assertEqual(
            docs_check.stub_problems("docs/WORKFLOWS.md", rendered)[0].count("stub"), 1)


class TelemetryRender(unittest.TestCase):
    def setUp(self):
        self.text = (REPO / "docs" / "TELEMETRY.md").read_text(encoding="utf-8")
        self.sent = docs_gen.telemetry_kinds()

    def test_standing_list_is_the_render(self):
        self.assertEqual(docs_gen.render_telemetry(self.text, self.sent), self.text)

    def test_a_kind_the_code_stopped_sending_loses_its_entry(self):
        rendered = docs_gen.render_telemetry(self.text, self.sent - {"test"})
        self.assertNotIn("- `test`", rendered)
        self.assertIn("- `model_run`", rendered)

    def test_a_kind_the_code_gained_gets_a_stub(self):
        rendered = docs_gen.render_telemetry(self.text, self.sent | {"heartbeat"})
        self.assertIn("- `heartbeat`", rendered)
        self.assertIn(docs_check.STUB_MARK, rendered)


class ModelsRender(unittest.TestCase):
    def setUp(self):
        self.text = (REPO / "docs" / "MODELS.md").read_text(encoding="utf-8")
        self.families = docs_gen.catalog_families()

    def test_standing_table_is_the_render(self):
        self.assertEqual(docs_gen.render_models(self.text, self.families), self.text)

    def test_a_family_whose_row_was_lost_gets_a_stub(self):
        lines = [line for line in self.text.split("\n")
                 if "SAM 3.1" not in line]
        rendered = docs_gen.render_models("\n".join(lines), self.families)
        self.assertIn("| SAM 3.1 |", rendered)
        self.assertIn(docs_check.STUB_MARK, rendered)


class RoutesRender(unittest.TestCase):
    def test_order_keeps_standing_and_appends_by_area(self):
        standing = ["models/a.md", "practice/b.md", "practice/c.md"]
        found = ["models/a.md", "models/new.md", "practice/c.md", "lab/d.md"]
        self.assertEqual(
            docs_gen.order_routes(standing, found),
            ["models/a.md", "models/new.md", "practice/c.md", "lab/d.md"])

    def test_render_is_parseable_and_carries_the_headers(self):
        import yaml
        headers = {"models/a.md": ("reading a", "current"),
                   "practice/b.md": ("reading b: with a colon", "superseded")}
        text = docs_gen.render_routes([], headers)
        doc = yaml.safe_load(text)
        self.assertEqual([n["file"] for n in doc["notes"]],
                         ["models/a.md", "practice/b.md"])
        self.assertEqual(doc["notes"][1]["read_when"], "reading b: with a colon")
        self.assertTrue(text.startswith("# Machine-readable index"))

    def test_standing_routes_are_the_render(self):
        standing = [entry.get("file") for entry in
                    (docs_gen.yamlio.load(docs_gen.ROUTES_YAML).get("notes") or [])]
        headers = {name: docs_gen.note_header(name)
                   for name in docs_gen.note_files()}
        self.assertEqual(docs_gen.render_routes(standing, headers),
                         docs_gen.ROUTES_YAML.read_text(encoding="utf-8"))


class NotesIndexRender(unittest.TestCase):
    def setUp(self):
        self.text = docs_gen.NOTES_INDEX.read_text(encoding="utf-8")
        self.status = {name: docs_gen.note_header(name)[1]
                       for name in docs_gen.note_files()}

    def test_standing_index_is_the_render(self):
        self.assertEqual(docs_gen.render_notes_index(self.text, self.status),
                         self.text)

    def test_a_status_move_rewrites_the_row(self):
        moved = dict(self.status)
        moved["models/models.md"] = "superseded"
        rendered = docs_gen.render_notes_index(self.text, moved)
        row = next(line for line in rendered.split("\n")
                   if "`models/models.md`" in line)
        self.assertTrue(row.endswith("| superseded |"))

    def test_a_note_that_left_the_routes_loses_its_row(self):
        shrunk = {k: v for k, v in self.status.items()
                  if k != "practice/traps.md"}
        rendered = docs_gen.render_notes_index(self.text, shrunk)
        self.assertNotIn("`practice/traps.md`", rendered)

    def test_a_new_note_gets_a_stub_row_in_its_area(self):
        grown = dict(self.status)
        grown["practice/queues.md"] = "current"
        rendered = docs_gen.render_notes_index(self.text, grown)
        self.assertIn("`practice/queues.md`", rendered)
        self.assertIn(docs_check.STUB_MARK, rendered)


class StubRefusal(unittest.TestCase):
    def test_stub_problems_name_the_line(self):
        text = "fine\nfine\n| x | docs-gen stub — unwritten |\nfine"
        problems = docs_check.stub_problems("docs/WORKFLOWS.md", text)
        self.assertEqual(len(problems), 1)
        self.assertIn(":3:", problems[0])

    def test_clean_text_has_no_stub_problems(self):
        self.assertEqual(docs_check.stub_problems("docs/MODELS.md", "rows"), [])


if __name__ == "__main__":
    unittest.main()
