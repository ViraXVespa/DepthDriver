"""The SQLite change record and the readable changelog rendered from it.

The files store's history is its record files' git history; the SQLite store
keeps an append-only change record instead, and `dd data changelog` renders
it as deterministic markdown (monthly files, yearly archives after roll-up).
The pre-commit hook that keeps the changelog committed is opt-in only.
"""
from __future__ import annotations

import io
import subprocess
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from depthdriver.cli.main import main
from depthdriver.config.load import load_game
from depthdriver.core.store import Layout, Store
from depthdriver.data import add_link, set_field
from depthdriver.data.changelog import write_changelog
from tests.helpers import cleanup
from tests.unit.test_storage_backends import game_with


def run(*argv):
    out = io.StringIO()
    with redirect_stdout(out):
        code = main(list(argv))
    return code, out.getvalue()


class ChangeRecord(unittest.TestCase):
    def setUp(self):
        self.root = game_with("sqlite")
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))

    def tearDown(self):
        cleanup(self.root)

    def test_every_save_appends_a_plain_words_entry(self):
        self.store.create("hero", "Hero", "hero")
        self.store.create("coin", "Gold", "gold")
        set_field(self.store, "hero", "hero", "lore.description", "A brave keeper.", by="Muse")
        add_link(self.store, "hero", "hero", "carries", "coin/gold")
        changes = self.store.changes()
        self.assertEqual(changes[0]["lines"], ["created"])
        self.assertEqual(changes[0]["subject"], "hero")
        edit = next(c for c in changes if any("lore.description" in line for line in c["lines"]))
        self.assertEqual(edit["by"], "Muse")
        self.assertIn("A brave keeper.", edit["lines"][0])
        link = changes[-1]
        self.assertIn("linked carries -> gold", link["lines"])

    def test_marks_land_in_the_change_record(self):
        from depthdriver.core.status import Status

        status = Status(self.game, self.store)
        status.mark("workflows", "qwen-int8", state="broken", note="Hands melt.", by="Vira")
        status.mark("workflows", "qwen-int8", state="working", by="Vira")
        marks = [c for c in self.store.changes() if c["type"] == "marks"]
        self.assertEqual(len(marks), 2)
        self.assertIn("workflows/qwen-int8 marked broken", marks[0]["lines"])
        self.assertIn("note added on workflows/qwen-int8", marks[0]["lines"])
        self.assertIn("workflows/qwen-int8 marked working (was broken)", marks[1]["lines"])
        self.assertEqual(marks[0]["by"], "Vira")
        status.mark("workflows", "zimage-turbo", state="working", by="Vira")
        status.mark("workflows", "zimage-turbo", state="broken")
        unnamed = [c for c in self.store.changes() if c["type"] == "marks"][-1]
        self.assertIn("zimage-turbo marked broken", unnamed["lines"][0])
        self.assertIsNone(unnamed["by"])

    def test_the_files_store_refuses_a_change_record(self):
        root = game_with("files")
        try:
            store = Store(load_game(root), Layout.real(load_game(root)))
            with self.assertRaisesRegex(ValueError, "keeps no change record"):
                store.changes()
        finally:
            cleanup(root)


class ChangelogExport(unittest.TestCase):
    def setUp(self):
        self.root = game_with("sqlite")
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")
        set_field(self.store, "hero", "hero", "lore.description", "A brave keeper.", by="Muse")

    def tearDown(self):
        cleanup(self.root)

    def test_the_changelog_covers_marks(self):
        from depthdriver.core.status import Status

        Status(self.game, self.store).mark("kinds", "pixelate", state="broken", by="Vira")
        result = write_changelog(self.store)
        folder = self.root / "depthdriver" / "changelog"
        month = next(iter(result["files"]))
        text = (folder / month).read_text(encoding="utf-8")
        self.assertIn("**Marks**", text)
        self.assertIn("kinds/pixelate marked broken", text)

    def test_render_is_deterministic_and_readable(self):
        first = write_changelog(self.store)
        folder = self.root / "depthdriver" / "changelog"
        month = next(iter(first["files"]))
        text1 = (folder / month).read_text(encoding="utf-8")
        second = write_changelog(self.store)
        self.assertEqual(second["written"], [], "a second render of the same record changed a file")
        self.assertEqual((folder / month).read_text(encoding="utf-8"), text1)
        self.assertIn("**Hero** (hero/hero), by Muse", text1)
        self.assertIn("lore.description", text1)
        self.assertNotIn("Generated at", text1)

    def test_cli_and_roll_up_into_a_yearly_archive(self):
        # A change recorded in 2024, written straight through the backend the
        # way an old save would have landed.
        doc = self.store.load("hero")
        doc["updated"] = "2024-03-05T10:00:00+00:00"
        self.store.backend.write(doc)
        code, out = run("data", "changelog", "--roll-up", "--game", str(self.root))
        self.assertEqual(code, 0)
        self.assertIn("rolled 2024 into its archive file", out)
        folder = self.root / "depthdriver" / "changelog"
        self.assertTrue((folder / "archive-2024.md").is_file())
        self.assertFalse((folder / "2024-03.md").exists(), "the rolled month file stayed behind")
        archive = (folder / "archive-2024.md").read_text(encoding="utf-8")
        self.assertIn("## 2024-03-05", archive)

    def test_cli_refuses_the_files_store_in_plain_words(self):
        root = game_with("files")
        try:
            code, out = run("data", "changelog", "--game", str(root))
            self.assertEqual(code, 1)
            self.assertIn("keeps no change record", out)
        finally:
            cleanup(root)


class HookInstall(unittest.TestCase):
    def setUp(self):
        self.root = game_with("sqlite")
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)

    def tearDown(self):
        cleanup(self.root)

    def test_installs_once_and_names_the_database(self):
        code, out = run("data", "install-changelog-hook", "--game", str(self.root))
        self.assertEqual(code, 0)
        hook = Path(self.root) / ".git" / "hooks" / "pre-commit"
        self.assertTrue(hook.is_file())
        text = hook.read_text(encoding="utf-8")
        self.assertIn("depthdriver/subjects.sqlite", text)
        self.assertIn("depthdriver changelog hook", text)
        code, out = run("data", "install-changelog-hook", "--game", str(self.root))
        self.assertEqual(code, 0)
        self.assertIn("already installed", out)
        self.assertEqual(hook.read_text(encoding="utf-8"), text)

    def test_refuses_outside_a_git_repo(self):
        plain = game_with("sqlite")
        try:
            code, out = run("data", "install-changelog-hook", "--game", str(plain))
            self.assertEqual(code, 1)
            self.assertIn("not a git repository", out)
        finally:
            cleanup(plain)


if __name__ == "__main__":
    unittest.main()
