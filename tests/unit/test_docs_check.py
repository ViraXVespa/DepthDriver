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
field_notes = load_tool("field_notes")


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

    def test_cli_docstring_matches_the_parser(self):
        # Issue #1289: the docstring in the module that defines the CLI
        # is a guarded copy too, not just the docs table.
        self.assertEqual(cli_doc.check_docstring(), 0)
        self.assertEqual(cli_doc.docstring_commands(),
                         [name for name, _help in cli_doc.commands()])

    def test_field_notes_routes_match_the_folder(self):
        self.assertEqual(docs_check.check_field_notes(), [])

    def test_workflow_title_table_matches_the_catalog(self):
        self.assertEqual(docs_check.check_workflow_titles(), [])

    def test_telemetry_event_list_matches_the_code(self):
        self.assertEqual(docs_check.check_telemetry(), [])

    def test_the_shipped_checklist_matches_the_fixture(self):
        self.assertEqual(docs_check.check_checks_copy(), [])

    def test_relative_links_resolve(self):
        # Issue #1865: every relative Markdown link in the tree must
        # land on a tracked file — the guard the one broken link (a
        # design doc pointing at ../EXPORT.md) slipped past.
        self.assertEqual(docs_check.check_links(), [])

    def test_env_override_list_matches_the_code(self):
        # Issue #1929: every DD_* variable the code reads is named in
        # docs/CONFIG.md's environment-override list or in the doc home
        # the guard assigns it, and the list names nothing unread.
        self.assertEqual(docs_check.check_env_overrides(), [])

    def test_clip_tool_lists_match_the_registry(self):
        # Issue #1927: every dd clip tool has a row in TOOLS.md's
        # Clips table and its edit function a place in the section's
        # Python list, neither list names a tool that does not exist,
        # and the section makes no stale sound claim.
        self.assertEqual(docs_check.check_clip_tools(), [])


class DocsGuardCatchesDrift(unittest.TestCase):
    def test_a_broken_relative_link_fails(self):
        # Issue #1865: the filed shape — from design/, ../EXPORT.md
        # resolves to a root EXPORT.md that does not exist.
        tracked = {"design/dialogue-choices.md", "docs/EXPORT.md"}
        problems = docs_check._link_problems(
            "design/dialogue-choices.md",
            "the export contract ([docs/EXPORT.md](../EXPORT.md)) rules",
            tracked)
        self.assertEqual(len(problems), 1)
        self.assertIn("EXPORT.md", problems[0])
        # The corrected link, an anchor, an absolute URL and a folder
        # link all pass.
        ok = docs_check._link_problems(
            "design/dialogue-choices.md",
            "([docs/EXPORT.md](../docs/EXPORT.md)) [top](#delivery) "
            "[site](https://example.com/x.md) [folder](../docs)",
            tracked)
        self.assertEqual(ok, [])

    def test_a_drifted_checklist_copy_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            template = root / "depthdriver/templates/game/depthdriver/style/checks.yaml"
            fixture = root / "tests/fixtures/minigame/depthdriver/style/checks.yaml"
            template.parent.mkdir(parents=True)
            fixture.parent.mkdir(parents=True)
            template.write_bytes(b"schema: dd.checks/1\nroles: {}\n")
            fixture.write_bytes(b"schema: dd.checks/1\nroles:\n  extra: true\n")
            saved = docs_check.REPO
            docs_check.REPO = root
            try:
                problems = docs_check.check_checks_copy()
            finally:
                docs_check.REPO = saved
        self.assertEqual(len(problems), 1)
        self.assertIn("checks.yaml", problems[0])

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

    def test_a_drifted_cli_docstring_fails(self):
        # Issue #1289: the drift this guard exists for — a docstring
        # list missing most of the parser's commands.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "main.py"
            path.write_text(
                '"""The `dd` command: init, check, version."""\n',
                encoding="utf-8")
            saved = cli_doc.MAIN_PY
            cli_doc.MAIN_PY = path
            try:
                self.assertEqual(cli_doc.docstring_commands(),
                                 ["init", "check", "version"])
                self.assertEqual(cli_doc.check_docstring(), 1)
            finally:
                cli_doc.MAIN_PY = saved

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

    def _titles_problems(self, root: Path) -> list[str]:
        saved = docs_check.REPO
        docs_check.REPO = root
        try:
            return docs_check.check_workflow_titles()
        finally:
            docs_check.REPO = saved

    def test_a_declared_title_with_no_doc_row_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "workflows").mkdir(parents=True)
            (root / "workflows" / "catalog.yaml").write_text(
                "workflows:\n  - id: x\n    inputs: [DD:prompt, DD:lora]\n")
            (root / "docs").mkdir()
            (root / "docs" / "WORKFLOWS.md").write_text(
                "| Title | Filled with |\n|---|---|\n| `DD:prompt` | the words |\n")
            problems = self._titles_problems(root)
        self.assertEqual(len(problems), 1)
        self.assertIn("DD:lora", problems[0])

    def test_a_doc_row_no_workflow_declares_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "workflows").mkdir(parents=True)
            (root / "workflows" / "catalog.yaml").write_text(
                "workflows:\n  - id: x\n    inputs: [DD:prompt]\n")
            (root / "docs").mkdir()
            (root / "docs" / "WORKFLOWS.md").write_text(
                "| Title | Filled with |\n|---|---|\n| `DD:prompt` | the words |\n"
                "| `DD:flavour` | made up |\n")
            problems = self._titles_problems(root)
        self.assertEqual(len(problems), 1)
        self.assertIn("DD:flavour", problems[0])

    def test_numbered_picture_slots_are_one_family(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "workflows").mkdir(parents=True)
            (root / "workflows" / "catalog.yaml").write_text(
                "workflows:\n  - id: x\n    inputs: [DD:image, DD:image2, DD:image3]\n")
            (root / "docs").mkdir()
            (root / "docs" / "WORKFLOWS.md").write_text(
                "| Title | Filled with |\n|---|---|\n| `DD:image`, `DD:image2`... | pictures |\n")
            problems = self._titles_problems(root)
        self.assertEqual(problems, [])

    def _telemetry_problems(self, root: Path) -> list[str]:
        saved = docs_check.REPO
        docs_check.REPO = root
        try:
            return docs_check.check_telemetry()
        finally:
            docs_check.REPO = saved

    def test_a_sent_event_the_doc_never_names_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pkg = root / "depthdriver"
            pkg.mkdir(parents=True)
            (pkg / "x.py").write_text('telemetry.report("mystery", {})\n')
            (root / "docs").mkdir()
            (root / "docs" / "TELEMETRY.md").write_text(
                "## What is sent\n\n- `model_run` — numbers.\n\n## Next\n")
            problems = self._telemetry_problems(root)
        self.assertTrue(any("mystery" in p for p in problems))
        self.assertTrue(any("model_run" in p for p in problems))

    def test_the_measured_run_report_counts_as_sent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pkg = root / "depthdriver"
            pkg.mkdir(parents=True)
            (pkg / "telemetry.py").write_text('report("model_run", props)\n')
            (root / "docs").mkdir()
            (root / "docs" / "TELEMETRY.md").write_text(
                "## What is sent\n\n- `model_run` — numbers.\n\n## Next\n")
            problems = self._telemetry_problems(root)
        self.assertEqual(problems, [])

    def _field_notes_tree(self, root: Path, routes: str, notes: dict[str, str],
                          indexed: list[str] | None = None) -> None:
        folder = root / "docs" / "field-notes"
        folder.mkdir(parents=True)
        (folder / "routes.yaml").write_text(routes)
        for name, text in notes.items():
            path = folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        listed = indexed if indexed is not None else sorted(notes)
        (folder / "README.md").write_text(
            "# Field notes index\n\n" + "".join(f"| `{name}` |\n" for name in listed))

    def _field_notes_problems(self, root: Path) -> list[str]:
        saved = docs_check.REPO
        docs_check.REPO = root
        try:
            return docs_check.check_field_notes()
        finally:
            docs_check.REPO = saved

    def test_an_unrouted_field_note_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._field_notes_tree(root, "notes: []\n",
                                   {"practice/orphan.md": "# Orphan\n\nStatus: current\nRead when: never\n"})
            problems = self._field_notes_problems(root)
        self.assertTrue(any("orphan.md" in p for p in problems))

    def test_a_route_to_a_missing_field_note_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._field_notes_tree(
                root,
                "notes:\n  - file: practice/ghost.md\n    read_when: nothing\n    status: current\n",
                {})
            problems = self._field_notes_problems(root)
        self.assertTrue(any("ghost.md" in p for p in problems))

    def test_a_field_note_without_its_header_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._field_notes_tree(
                root,
                "notes:\n  - file: practice/bare.md\n    read_when: nothing\n    status: current\n",
                {"practice/bare.md": "# Bare\n\nNo header lines here.\n"})
            problems = self._field_notes_problems(root)
        self.assertTrue(any("bare.md" in p for p in problems))

    def test_an_index_that_omits_a_routed_note_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._field_notes_tree(
                root,
                "notes:\n  - file: practice/kept.md\n    read_when: nothing\n    status: current\n",
                {"practice/kept.md": "# Kept\n\nStatus: current\nRead when: nothing\n"},
                indexed=[])
            problems = self._field_notes_problems(root)
        self.assertTrue(any("kept.md" in p and "does not list" in p for p in problems))

    def test_an_index_that_lists_an_unrouted_note_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._field_notes_tree(root, "notes: []\n", {}, indexed=["practice/extra.md"])
            problems = self._field_notes_problems(root)
        self.assertTrue(any("extra.md" in p and "no route" in p for p in problems))

    _ENV_HOME_VARS = ["DD_HOST_FILE", "DD_GAME", "DD_BENCH_FILE",
                      "DD_SIZES_FILE", "DD_GOLDEN_FILE", "DD_SMOKE_FILE"]

    def _env_tree(self, root: Path, code_vars: list[str], listed: list[str],
                  home_texts: dict[str, str] | None = None) -> None:
        pkg = root / "depthdriver"
        pkg.mkdir(parents=True)
        (pkg / "x.py").write_text(
            "".join(f'READS = "{var}"\n' for var in code_vars))
        docs = root / "docs"
        docs.mkdir()
        (docs / "CONFIG.md").write_text(
            "# Config\n\nThe host file is found through `DD_HOST_FILE`; "
            "the game through `DD_GAME`.\n\nEnvironment overrides: "
            + ", ".join(f"`{var}`" for var in listed) + ".\n")
        for var, rel in docs_check.ENV_DOC_HOMES.items():
            path = root / rel
            if path == docs / "CONFIG.md":
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text((home_texts or {}).get(
                var, f"The path comes from `{var}`.\n"))

    def _env_problems(self, root: Path) -> list[str]:
        saved = docs_check.REPO
        docs_check.REPO = root
        try:
            return docs_check.check_env_overrides()
        finally:
            docs_check.REPO = saved

    def test_the_env_override_list_covers_its_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._env_tree(root, ["DD_ALPHA", *self._ENV_HOME_VARS], ["DD_ALPHA"])
            self.assertEqual(self._env_problems(root), [])

    def test_an_undocumented_env_var_fails(self):
        # Issue #1929's shape: a variable the code honours that no doc
        # names — it silently wins over the documented configuration.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._env_tree(root, ["DD_ALPHA", "DD_SECRET", *self._ENV_HOME_VARS],
                           ["DD_ALPHA"])
            problems = self._env_problems(root)
        self.assertEqual(len(problems), 1)
        self.assertIn("DD_SECRET", problems[0])

    def test_a_listed_var_no_code_reads_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._env_tree(root, ["DD_ALPHA", *self._ENV_HOME_VARS],
                           ["DD_ALPHA", "DD_GHOST"])
            problems = self._env_problems(root)
        self.assertEqual(len(problems), 1)
        self.assertIn("DD_GHOST", problems[0])

    def test_a_home_doc_that_drops_its_var_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._env_tree(root, ["DD_ALPHA", *self._ENV_HOME_VARS], ["DD_ALPHA"],
                           home_texts={"DD_SMOKE_FILE": "No variable named here.\n"})
            problems = self._env_problems(root)
        self.assertEqual(len(problems), 1)
        self.assertIn("DD_SMOKE_FILE", problems[0])

    # The clip tree: a clip registry literal and a TOOLS.md whose
    # Clips section carries a tool table and a Python list.
    def _clip_tree(self, root: Path, tools: list[str], table: list[str],
                   python_list: list[str],
                   intro: str = "Clips are written as H.264 MP4."):
        clip = root / "depthdriver" / "clip"
        clip.mkdir(parents=True)
        registry = ",\n".join(f'    ("{name}", "help", None, None)' for name in tools)
        (clip / "cli.py").write_text(f"TOOLS = [\n{registry},\n]\n")
        rows = "\n".join(f"| `{name}` | what it does |" for name in table)
        listed = ", ".join(f"`{name}`" for name in python_list)
        docs = root / "docs"
        docs.mkdir()
        (docs / "TOOLS.md").write_text(
            f"## Clips: `dd clip`\n\n{intro}\n\n| Tool | What it does |\n|---|---|\n"
            f"{rows}\n\nFrom Python: `from depthdriver.clip import edit` ({listed}); "
            "every function raises.\n\n## Next section\n")

    def _clip_problems(self, root: Path) -> list[str]:
        saved = docs_check.REPO
        docs_check.REPO = root
        try:
            return docs_check.check_clip_tools()
        finally:
            docs_check.REPO = saved

    def test_the_clip_lists_cover_their_tree(self):
        # `verify` stands in the Python list under its edit function,
        # verify_join (the guard's CLIP_EDIT_FUNCTIONS table).
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._clip_tree(root, ["info", "verify"], ["info", "verify"],
                            ["info", "verify_join"])
            self.assertEqual(self._clip_problems(root), [])

    def test_a_clip_tool_with_no_row_fails(self):
        # Issue #1927's shape: a tool in --help with no row in the
        # reference — the four verification tools stood so for months.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._clip_tree(root, ["info", "sigscan"], ["info"],
                            ["info", "sigscan"])
            problems = self._clip_problems(root)
        self.assertEqual(len(problems), 1)
        self.assertIn("sigscan", problems[0])

    def test_a_row_naming_no_clip_tool_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._clip_tree(root, ["info"], ["info", "ghost"],
                            ["info"])
            problems = self._clip_problems(root)
        self.assertEqual(len(problems), 1)
        self.assertIn("ghost", problems[0])

    def test_a_python_list_missing_a_function_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._clip_tree(root, ["info", "verify"], ["info", "verify"],
                            ["info"])
            problems = self._clip_problems(root)
        self.assertEqual(len(problems), 1)
        self.assertIn("verify_join", problems[0])

    def test_a_python_list_naming_no_function_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._clip_tree(root, ["info"], ["info"], ["info", "ghost"])
            problems = self._clip_problems(root)
        self.assertEqual(len(problems), 1)
        self.assertIn("ghost", problems[0])

    def test_the_stale_sound_claim_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._clip_tree(root, ["info"], ["info"], ["info"],
                            intro="Clips are written as H.264 MP4 without "
                                  "sound under `./dd-clip-out/`.")
            problems = self._clip_problems(root)
        self.assertEqual(len(problems), 1)
        self.assertIn("without sound", problems[0])


class FieldNotesReader(unittest.TestCase):
    """The route-card reader (tools/field_notes.py) reads the real routes."""

    def test_the_listing_names_every_routed_note(self):
        lines = field_notes.listing_lines()
        for entry in field_notes.entries():
            self.assertTrue(any(entry["file"].removesuffix(".md") in line for line in lines))

    def test_a_card_carries_the_notes_status_and_read_when(self):
        lines, ok = field_notes.card_lines("practice/traps")
        self.assertTrue(ok)
        self.assertTrue(any(line.startswith("status\tcurrent") for line in lines))
        self.assertTrue(any("read" in line and "traps.md" in line for line in lines))

    def test_a_bare_name_finds_its_note(self):
        lines, ok = field_notes.card_lines("traps")
        self.assertTrue(ok)
        self.assertIn("practice/traps", lines[0])

    def test_an_unknown_note_is_refused_plainly(self):
        lines, ok = field_notes.card_lines("no-such-note")
        self.assertFalse(ok)
        self.assertTrue(any("do not guess" in line for line in lines))

    def test_the_digest_covers_every_note(self):
        lines, ok = field_notes.digest_lines()
        self.assertTrue(ok)
        self.assertEqual(len(lines), len(field_notes.entries()))


if __name__ == "__main__":
    unittest.main()
