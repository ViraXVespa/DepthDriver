"""Unit tests for tools/carry_guard.py — the carry guard that
fails a machine carry which would leave the docs baseline stale
(issue #2133). The planted trees are scratch fixtures built in a
temp dir; no real baseline is touched. The last test class
proves the CI-skip directive's literal forms stand nowhere in
the guard's own files, assembled from fragments split at
different points than the sibling guard's, so the literal
stands nowhere in this file either."""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

from tests.helpers import REPO

spec = importlib.util.spec_from_file_location("carry_guard", REPO / "tools" / "carry_guard.py")
cg = importlib.util.module_from_spec(spec)
sys.modules["carry_guard"] = cg
spec.loader.exec_module(cg)

RULESET = """\
checks:
  docs-size:
    limit: 8000
    tiers:
      door:
        limit: 4000
        when: ["docs/INDEX.md"]
      spec:
        limit: 12000
        when: ["design/*.md"]
"""

RULESET_WITH_COMPONENT = """\
checks:
  docs-size:
    limit: 8000
    tiers:
      door:
        limit: 4000
        when: ["docs/INDEX.md"]
      spec:
        limit: 12000
        when: ["design/*.md"]
    components:
      manuals:
        when: ["docs/*.md"]
"""

FLAT_RULESET = """\
checks:
  docs-size:
    limit: 8000
"""

RULESET_NO_LIMIT = """\
checks:
  docs-size:
    tiers:
      door:
        limit: 4000
        when: ["README.md"]
"""


def sized(n: int) -> bytes:
    return b"x" * n


class Tree:
    """A scratch tree standing in for the repo: a ruleset, a
    baseline, and the docs the cases judge."""

    def __init__(self, root: Path):
        self.root = root
        (root / "design").mkdir(parents=True)
        (root / "docs").mkdir(parents=True)

    def ruleset(self, text: str = RULESET):
        (self.root / "design" / "prove_rules.yaml").write_text(text, encoding="utf-8")

    def baseline(self, records: list):
        (self.root / "design" / "docs-baseline.json").write_text(
            json.dumps(records), encoding="utf-8")

    def doc(self, rel: str, n: int):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(sized(n))

    def judge(self, rel: str):
        rules, problem = cg.load_ruleset(self.root)
        if problem or rules is None:
            raise AssertionError(f"fixture ruleset did not load: {problem!r}")
        baseline, problem = cg.load_baseline(self.root)
        if problem or baseline is None:
            raise AssertionError(f"fixture baseline did not load: {problem!r}")
        return cg.judge(self.root, rel, rules, baseline)

    def run(self, *files: str) -> int:
        return cg.main(["--root", str(self.root), *files])


class BaselinedDocs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tree = Tree(Path(self.tmp.name))
        self.tree.ruleset()
        self.tree.baseline([
            {"path": "docs/INDEX.md", "bytes": 5000, "raises": []},
            {"path": "design/mcp-server.md", "bytes": 13000, "raises": []},
        ])

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_carried_doc_at_its_recorded_size_passes(self):
        self.tree.doc("docs/INDEX.md", 5000)
        self.assertEqual(self.tree.judge("docs/INDEX.md"), [])
        self.assertEqual(self.tree.run("docs/INDEX.md"), 0)

    def test_growth_past_the_record_fails_closed_naming_the_raise(self):
        self.tree.doc("design/mcp-server.md", 13250)
        problems = self.tree.judge("design/mcp-server.md")
        self.assertEqual(len(problems), 1)
        self.assertIn("design/mcp-server.md", problems[0])
        self.assertIn("design/docs-baseline.json", problems[0])
        self.assertIn("13000", problems[0])
        self.assertIn("13250", problems[0])
        self.assertIn("commits nothing", problems[0])
        self.assertEqual(self.tree.run("design/mcp-server.md"), 1)

    def test_shrinkage_below_the_record_fails_as_stale(self):
        self.tree.doc("docs/INDEX.md", 4999)
        problems = self.tree.judge("docs/INDEX.md")
        self.assertEqual(len(problems), 1)
        self.assertIn("stale", problems[0])
        self.assertIn("commits nothing", problems[0])
        self.assertEqual(self.tree.run("docs/INDEX.md"), 1)


class UnbaselinedDocs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tree = Tree(Path(self.tmp.name))
        self.tree.ruleset()
        self.tree.baseline([])

    def tearDown(self):
        self.tmp.cleanup()

    def test_an_unbaselined_doc_under_its_budget_passes(self):
        # docs/CLI.md's standing shape: the default tier, 8000.
        self.tree.doc("docs/CLI.md", 4039)
        self.assertEqual(self.tree.judge("docs/CLI.md"), [])

    def test_an_unbaselined_doc_crossing_its_budget_fails_closed(self):
        self.tree.doc("docs/CLI.md", 8000)
        problems = self.tree.judge("docs/CLI.md")
        self.assertEqual(len(problems), 1)
        self.assertIn("default", problems[0])
        self.assertIn("8000", problems[0])
        self.assertIn("no entry", problems[0])
        self.assertEqual(self.tree.run("docs/CLI.md"), 1)

    def test_the_door_tier_claims_its_doc_at_its_own_budget(self):
        # INDEX.md unbaselined stands under the door tier's 4000,
        # not the default 8000.
        self.tree.doc("docs/INDEX.md", 4500)
        problems = self.tree.judge("docs/INDEX.md")
        self.assertEqual(len(problems), 1)
        self.assertIn("door", problems[0])
        self.assertIn("4000", problems[0])


class OutsideTheDocSet(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tree = Tree(Path(self.tmp.name))
        self.tree.ruleset()
        self.tree.baseline([])

    def tearDown(self):
        self.tmp.cleanup()

    def test_the_fixture_build_list_moves_no_surface(self):
        rel = "tests/fixtures/minigame/depthdriver/BUILD.md"
        self.tree.doc(rel, 99999)
        self.assertEqual(self.tree.judge(rel), [])
        self.assertEqual(self.tree.run(rel), 0)

    def test_a_demo_page_moves_no_surface(self):
        self.tree.doc("demo/index.md", 99999)
        self.assertEqual(self.tree.judge("demo/index.md"), [])

    def test_a_swept_aside_folder_moves_no_surface(self):
        self.tree.doc("design/changelog/notes.md", 99999)
        self.assertEqual(self.tree.judge("design/changelog/notes.md"), [])


class Components(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tree = Tree(Path(self.tmp.name))
        self.tree.ruleset(RULESET_WITH_COMPONENT)
        self.tree.doc("docs/CLI.md", 3000)
        self.tree.doc("docs/OTHER.md", 2000)

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_component_total_at_its_bank_passes(self):
        self.tree.baseline([{"component": "manuals", "bytes": 5000}])
        self.assertEqual(self.tree.judge("docs/CLI.md"), [])

    def test_a_carried_file_moving_a_component_total_fails_closed(self):
        self.tree.baseline([{"component": "manuals", "bytes": 4999}])
        problems = self.tree.judge("docs/CLI.md")
        self.assertEqual(len(problems), 1)
        self.assertIn("manuals", problems[0])
        self.assertIn("5000", problems[0])
        self.assertIn("commits nothing", problems[0])

    def test_a_component_with_no_bank_fails_closed(self):
        self.tree.baseline([])
        problems = self.tree.judge("docs/CLI.md")
        self.assertEqual(len(problems), 1)
        self.assertIn("manuals", problems[0])
        self.assertIn("no total", problems[0])


class UnreadableJudges(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tree = Tree(Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_missing_baseline_fails_closed(self):
        self.tree.ruleset()
        self.assertEqual(self.tree.run("docs/INDEX.md"), 1)

    def test_an_unreadable_baseline_fails_closed(self):
        self.tree.ruleset()
        (self.tree.root / "design" / "docs-baseline.json").write_text(
            "not json", encoding="utf-8")
        self.assertEqual(self.tree.run("docs/INDEX.md"), 1)

    def test_a_missing_carried_file_fails_closed(self):
        self.tree.ruleset()
        self.tree.baseline([])
        problems = self.tree.judge("docs/INDEX.md")
        self.assertEqual(len(problems), 1)
        self.assertIn("does not stand", problems[0])

    def test_a_tiered_ruleset_without_a_limit_fails_closed(self):
        # The guard reads the docs-size limit from the ruleset; it
        # does not restate the prove's carried default (issue
        # #2474). Tiers without a declared limit are refused in
        # plain words, not judged against a number of the guard's
        # own.
        self.tree.ruleset(RULESET_NO_LIMIT)
        self.tree.baseline([])
        rules, problem = cg.load_ruleset(self.tree.root)
        self.assertIsNone(rules)
        self.assertIn("no limit", problem)
        self.assertIn("declare `limit:`", problem)
        self.assertEqual(self.tree.run("docs/INDEX.md"), 1)


class NoRatchetStands(unittest.TestCase):
    def test_a_ruleset_without_tiers_passes_everything(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree = Tree(Path(tmp))
            tree.ruleset(FLAT_RULESET)
            tree.doc("docs/INDEX.md", 99999)
            self.assertEqual(tree.run("docs/INDEX.md"), 0)


class TheLiteralStandsNowhere(unittest.TestCase):
    """The guard's own tree carries none of the CI-skip
    directive's armed forms: not the tool, not its tests, not
    the workflow steps that run it. The forms are assembled
    here from fragments split this file's way, so the literal
    stands nowhere in this file either."""

    def test_no_armed_form_in_the_guard_files(self):
        v = "sk" + "ip"
        c = "ci"
        a = "acti" + "ons"
        n = "no"
        bracketed = [f"[{v} {c}]", f"[{c} {v}]", f"[{v} {a}]", f"[{a} {v}]", f"[{n} {c}]"]
        trailer = f"{v}-che" + "cks: tr" + "ue"
        armed = [form.lower() for form in bracketed] + [trailer.lower()]
        for rel in ("tools/carry_guard.py", "tests/unit/test_carry_guard.py",
                    ".github/workflows/index-doc.yml",
                    ".github/workflows/mcp-inventory.yml",
                    ".github/workflows/cli-table.yml"):
            text = (REPO / rel).read_text(encoding="utf-8").lower()
            for form in armed:
                self.assertNotIn(form, text, f"{rel} carries an armed form")


if __name__ == "__main__":
    unittest.main()
