"""The what-it-does index (tools/index_doc.py, issue #562).

docs/INDEX.md is generated from the CLI parser, the feature tour, and
the MCP registry. These tests hold the committed page to that, and hold
a drifted page to a failing check. Main carries the page (issue
#2103): a push that changes one of its sources regenerates it there,
so a source-changing pull request no longer rides the regeneration.
"""
import importlib.util
import tempfile
import unittest
from pathlib import Path

from tests.helpers import REPO


def load_tool(name: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


index_doc = load_tool("index_doc")
cli_doc = load_tool("cli_doc")
mcp_doc = load_tool("mcp_doc")
showcase = load_tool("build_showcase")


class IndexAgrees(unittest.TestCase):
    def test_the_page_matches_its_sources(self):
        self.assertEqual(index_doc.check(), 0)

    def test_the_page_names_every_command_feature_and_tool(self):
        text = index_doc.PAGE.read_text(encoding="utf-8")
        for name, _help in cli_doc.commands():
            self.assertIn(f"`dd {name}`", text, name)
        for row in showcase.features():
            self.assertIn(row["text"], text, row["text"][:40])
        for name, _description in mcp_doc.registry_tools():
            self.assertIn(f"`{name}`", text, name)


class IndexCarry(unittest.TestCase):
    def test_main_carries_the_page_and_does_not_retrigger(self):
        # The carry is the pages-demo shape: main regenerates the page
        # when one of its sources changes, commits only the page, and
        # leaves the page out of its own path filter so the commit
        # cannot start the workflow again. The guard's input list is
        # the source of those paths (issue #2103).
        import yaml

        text = (REPO / ".github" / "workflows" / "index-doc.yml").read_text(encoding="utf-8")
        doc = yaml.safe_load(text)
        trigger = doc["on"] if "on" in doc else doc[True]
        paths = trigger["push"]["paths"]
        self.assertEqual(trigger["push"]["branches"], ["main"])
        self.assertNotIn("docs/INDEX.md", paths)
        self.assertIn("workflow_dispatch", trigger)

        spec = importlib.util.spec_from_file_location(
            "affected_tests", REPO / "tools" / "affected_tests.py")
        affected = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(affected)
        expected = []
        for item in affected.GUARD_INPUTS["index_doc"]:
            if item == "docs/INDEX.md":
                continue
            expected.append(item + "**" if item.endswith("/") else item)
        expected.append(".github/workflows/index-doc.yml")
        self.assertEqual(paths, expected)

        self.assertEqual(doc["permissions"], {"contents": "write"})
        self.assertFalse(doc["concurrency"]["cancel-in-progress"])
        steps = doc["jobs"]["carry"]["steps"]
        write = next(step for step in steps if step.get("name") == "Regenerate the index page")
        commit = next(step for step in steps if step.get("name") == "Commit the page if it changed")
        check = next(step for step in steps if step.get("name") == "The page still matches its sources")
        self.assertEqual(write["run"], "python tools/index_doc.py --write")
        self.assertIn("git add -- docs/INDEX.md", commit["run"])
        self.assertIn('git commit -m "What-it-does index rebuild"', commit["run"])
        checkout = next(step for step in steps if step.get("uses", "").startswith("actions/checkout@"))
        self.assertEqual(checkout["with"]["token"], "${{ secrets.GITHUB_TOKEN }}")
        # A write that changed anything besides the page commits
        # nothing and fails: that file would be an unreviewed
        # generator output landing from a machine job.
        self.assertIn("exit 1", commit["run"])
        self.assertNotIn("git add .", commit["run"])
        self.assertNotIn("git add -A", commit["run"])
        self.assertEqual(check["run"], "python tools/index_doc.py")
        self.assertNotIn("--write", check["run"])


class IndexGuardCatchesDrift(unittest.TestCase):
    def test_a_shortened_page_fails_the_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "INDEX.md"
            page.write_text(index_doc.render().split("## MCP tools", 1)[0], encoding="utf-8")
            saved = index_doc.PAGE
            index_doc.PAGE = page
            try:
                self.assertEqual(index_doc.check(), 1)
            finally:
                index_doc.PAGE = saved


if __name__ == "__main__":
    unittest.main()
