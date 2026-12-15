"""The showcase page's machine carry (issue #2104).

showcase/index.html is generated from docs/FEATURES.md, README.md,
and the style-pack sources by the showcase builder's --write mode.
These tests hold the carry workflow (.github/workflows/showcase-page.yml)
to the shape the sibling carries established (issues #2102, #2103,
#2106): main rebuilds the page when one of its sources changes,
commits only the page under its own token, and cannot retrigger
itself, so a source-changing pull request no longer rides a
hand-carried page. The builder is invoked as a black box — the
workflow runs its --write and its bare check, and no step edits it.
"""
import importlib.util
import unittest

from tests.helpers import REPO

PAGE = "showcase/index.html"
REGENERATE = "python tools/build_showcase.py --write"


class ShowcaseCarry(unittest.TestCase):
    def test_main_carries_the_page_and_does_not_retrigger(self):
        # The carry is the index shape: main rebuilds the page when
        # one of its sources changes, commits only the page, and
        # keeps the page out of its own trigger paths so the commit
        # cannot start the workflow again. The guard's input list is
        # the source of those paths (issue #2104); its one entry not
        # carried into the paths is the showcase/ directory itself,
        # which holds only the page — where a sibling's output lives
        # inside a wider input tree (the fixture build list), a
        # negative pattern does this work instead.
        import yaml

        text = (REPO / ".github" / "workflows" / "showcase-page.yml").read_text(encoding="utf-8")
        doc = yaml.safe_load(text)
        trigger = doc["on"] if "on" in doc else doc[True]
        paths = trigger["push"]["paths"]
        self.assertEqual(trigger["push"]["branches"], ["main"])
        self.assertNotIn(PAGE, paths)
        self.assertNotIn("showcase/**", paths)
        self.assertIn("workflow_dispatch", trigger)

        spec = importlib.util.spec_from_file_location(
            "affected_tests", REPO / "tools" / "affected_tests.py")
        affected = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(affected)
        expected = []
        for item in affected.GUARD_INPUTS["showcase"]:
            if item == "showcase/":
                continue
            expected.append(item + "**" if item.endswith("/") else item)
        expected.append(".github/workflows/showcase-page.yml")
        self.assertEqual(paths, expected)

        self.assertEqual(doc["permissions"], {"contents": "write"})
        self.assertFalse(doc["concurrency"]["cancel-in-progress"])
        steps = doc["jobs"]["carry"]["steps"]
        write = next(step for step in steps if step.get("name") == "Rebuild the showcase page")
        commit = next(step for step in steps if step.get("name") == "Commit the page if it changed")
        check = next(step for step in steps if step.get("name") == "The page still matches its sources")
        self.assertEqual(write["run"], REGENERATE)
        self.assertIn(f"git add -- {PAGE}", commit["run"])
        self.assertIn('git commit -m "Showcase page rebuild"', commit["run"])
        checkout = next(step for step in steps if step.get("uses", "").startswith("actions/checkout@"))
        self.assertEqual(checkout["with"]["token"], "${{ secrets.GITHUB_TOKEN }}")
        # A write that changed anything besides the page commits
        # nothing and fails: that file would be an unreviewed
        # generator output landing from a machine job.
        self.assertIn("exit 1", commit["run"])
        self.assertNotIn("git add .", commit["run"])
        self.assertNotIn("git add -A", commit["run"])
        self.assertEqual(check["run"], "python tools/build_showcase.py")


if __name__ == "__main__":
    unittest.main()
