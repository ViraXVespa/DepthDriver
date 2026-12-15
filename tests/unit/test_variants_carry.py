"""The workflow API variants' machine carry (issue #2105).

workflows/api/ is generated from the saved UI-format workflows and
the comfy code by `python -m depthdriver.comfy.variants`. These
tests hold the carry workflow (.github/workflows/workflow-variants.yml)
to the shape the sibling carries established (issues #2102, #2103,
#2106): main regenerates the variants when one of their sources
changes, commits only the variants under its own token, and cannot
retrigger itself, so a source-changing pull request no longer rides
hand-carried variants.
"""
import importlib.util
import unittest

from tests.helpers import REPO

VARIANTS = "workflows/api"
REGENERATE = "python -m depthdriver.comfy.variants"


class VariantsCarry(unittest.TestCase):
    def test_main_carries_the_variants_and_does_not_retrigger(self):
        # The carry is the build-list shape: main regenerates the
        # variants when one of their sources changes, commits only
        # the variants, and keeps the variants tree out of its own
        # trigger paths so the commit cannot start the workflow
        # again. The variants live inside the workflows/ source tree,
        # so a negative pattern takes them out where the sibling
        # carries simply leave their file unlisted. The generator's
        # registry entry (tools/resolve_generated.py) is the source
        # of those paths (issue #2105).
        import yaml

        text = (REPO / ".github" / "workflows" / "workflow-variants.yml").read_text(encoding="utf-8")
        doc = yaml.safe_load(text)
        trigger = doc["on"] if "on" in doc else doc[True]
        paths = trigger["push"]["paths"]
        self.assertEqual(trigger["push"]["branches"], ["main"])
        self.assertNotIn("workflows/api/**", paths)
        self.assertIn("workflow_dispatch", trigger)

        spec = importlib.util.spec_from_file_location(
            "resolve_generated", REPO / "tools" / "resolve_generated.py")
        registry = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(registry)
        entry = registry.entry_for("workflows/api/tile-seamless.json")
        self.assertIsNotNone(entry)
        expected = []
        for item in entry["sources"]:
            expected.append(item + "**" if item.endswith("/") else item)
            if item == "workflows/":
                expected.append("!" + VARIANTS + "/**")
        expected.append(".github/workflows/workflow-variants.yml")
        self.assertEqual(paths, expected)

        self.assertEqual(doc["permissions"], {"contents": "write"})
        self.assertFalse(doc["concurrency"]["cancel-in-progress"])
        steps = doc["jobs"]["carry"]["steps"]
        write = next(step for step in steps if step.get("name") == "Regenerate the workflow API variants")
        commit = next(step for step in steps if step.get("name") == "Commit the variants if they changed")
        check = next(step for step in steps if step.get("name") == "The variants still match their sources")
        self.assertEqual(write["run"], REGENERATE)
        self.assertNotIn("--check", write["run"])
        self.assertIn(f"git add -- {VARIANTS}", commit["run"])
        self.assertIn('git commit -m "Workflow API variants rebuild"', commit["run"])
        checkout = next(step for step in steps if step.get("uses", "").startswith("actions/checkout@"))
        self.assertEqual(checkout["with"]["token"], "${{ secrets.GITHUB_TOKEN }}")
        # A regeneration that changed anything besides the variants
        # commits nothing and fails: that file would be an unreviewed
        # generator output landing from a machine job.
        self.assertIn("exit 1", commit["run"])
        self.assertNotIn("git add .", commit["run"])
        self.assertNotIn("git add -A", commit["run"])
        self.assertEqual(check["run"], REGENERATE + " --check")


if __name__ == "__main__":
    unittest.main()
