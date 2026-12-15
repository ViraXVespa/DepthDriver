"""The CLI command-table carry (issue #2101).

The table in docs/CLI.md is generated from the parser. Main regenerates
it when a parser input changes and commits only the table. The command
list in cli/main.py's docstring is code, so a write that changes it
fails the job instead of landing from a machine job.
"""
import importlib.util
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


class CliTableCarry(unittest.TestCase):
    def test_main_carries_the_table_and_does_not_commit_the_docstring(self):
        import yaml

        text = (REPO / ".github" / "workflows" / "cli-table.yml").read_text(encoding="utf-8")
        doc = yaml.safe_load(text)
        trigger = doc["on"] if "on" in doc else doc[True]
        paths = trigger["push"]["paths"]
        self.assertEqual(trigger["push"]["branches"], ["main"])
        self.assertNotIn("docs/CLI.md", paths)
        self.assertIn("workflow_dispatch", trigger)

        spec = importlib.util.spec_from_file_location(
            "affected_tests", REPO / "tools" / "affected_tests.py")
        affected = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(affected)
        expected = []
        for item in affected.GUARD_INPUTS["cli_doc"]:
            if item == "docs/CLI.md":
                continue
            expected.append(item + "**" if item.endswith("/") else item)
        expected.append(".github/workflows/cli-table.yml")
        self.assertEqual(paths, expected)

        self.assertEqual(doc["permissions"], {"contents": "write"})
        self.assertFalse(doc["concurrency"]["cancel-in-progress"])
        steps = doc["jobs"]["carry"]["steps"]
        write = next(step for step in steps if step.get("name") == "Regenerate the command table")
        commit = next(step for step in steps if step.get("name") == "Commit the table if it changed")
        check = next(step for step in steps if step.get("name") == "The table and the prose still agree")
        self.assertEqual(write["run"], "python tools/cli_doc.py --write")
        self.assertIn("git add -- docs/CLI.md", commit["run"])
        self.assertIn("depthdriver/cli/main.py", commit["run"])
        self.assertIn("exit 1", commit["run"])
        self.assertNotIn("git add -- depthdriver/cli/main.py", commit["run"])
        self.assertNotIn("git add .", commit["run"])
        self.assertNotIn("git add -A", commit["run"])
        self.assertIn('git commit -m "CLI command table rebuild"', commit["run"])
        checkout = next(step for step in steps if step.get("uses", "").startswith("actions/checkout@"))
        self.assertEqual(checkout["with"]["token"], "${{ secrets.GITHUB_TOKEN }}")
        self.assertEqual(check["run"], "python tools/cli_doc.py")
        self.assertNotIn("--write", check["run"])


if __name__ == "__main__":
    unittest.main()
