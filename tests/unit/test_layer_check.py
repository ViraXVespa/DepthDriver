"""The import-direction guard (tools/layer_check.py, issue #1795).

The layering stands ruled on #1786 — the store is just a database,
the Studio is the product layer, consumers reach the store only
through the Studio — and #1795 makes it a check instead of a
convention. These tests pin the guard's verdicts on synthetic
trees: the five judged classes, the foundation row's fence (any
layer may import it; it imports no layered module), the
from-import resolution rule (an import edges to the submodules
it names, not the bare package it came from), the
named-assignment gap, and the baseline's shrink-only law — a
standing pair outside the baseline fails, a stale entry fails,
and an entry gained against the base fails, which is what keeps
the store->studio direction at zero.
"""
import importlib.util
import io
import json
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from tests.helpers import REPO

spec = importlib.util.spec_from_file_location(
    "layer_check", REPO / "tools" / "layer_check.py")
lc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lc)

MAP = """# Code map

| System | Files |
|---|---|
| Store sys | `depthdriver/st.py` |
| Studio sys | `depthdriver/studio.py` |
| Cli sys | `depthdriver/cli.py` |
| Mach sys | `depthdriver/mach.py` |

## Layers

- System: Store sys — Layer: store
- System: Studio sys — Layer: studio
- System: Cli sys — Layer: consumer
- System: Mach sys — Layer: machinery
- Handler: depthdriver.cli
"""

BASE_FILES = {"depthdriver/st.py": "", "depthdriver/studio.py": "",
              "depthdriver/cli.py": "", "depthdriver/mach.py": ""}


def tree(files, baseline=(), map_text=MAP):
    td = tempfile.TemporaryDirectory()
    root = Path(td.name)
    (root / "design").mkdir(parents=True)
    (root / "design" / "code-map.md").write_text(map_text, "utf-8")
    entries = [{"from": a, "to": b, "class": c} for a, b, c in baseline]
    (root / "design" / "layer-baseline.json").write_text(
        json.dumps({"entries": entries}), "utf-8")
    for rel, src in {**BASE_FILES, **files}.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(src, "utf-8")
    return td, root


def run(root, *extra):
    out = io.StringIO()
    with redirect_stdout(out):
        code = lc.main(["--root", str(root), "--base", "no-such-ref",
                        *extra])
    return code, out.getvalue()


class LayerVerdicts(unittest.TestCase):
    def test_consumer_to_store_outside_the_baseline_fails(self):
        td, root = tree({"depthdriver/cli.py": "from depthdriver import st\n"})
        code, out = run(root)
        self.assertEqual(code, 1)
        self.assertIn("consumer->store: depthdriver.cli -> depthdriver.st",
                      out)

    def test_a_baselined_pair_passes(self):
        pair = ("depthdriver.cli", "depthdriver.st", "consumer->store")
        td, root = tree({"depthdriver/cli.py": "from depthdriver import st\n"},
                        baseline=[pair])
        code, _ = run(root)
        self.assertEqual(code, 0)

    def test_a_stale_baseline_entry_fails(self):
        pair = ("depthdriver.cli", "depthdriver.st", "consumer->store")
        td, root = tree({}, baseline=[pair])
        code, out = run(root)
        self.assertEqual(code, 1)
        self.assertIn("no standing import", out)

    def test_the_handler_class(self):
        td, root = tree({"depthdriver/mach.py": "import depthdriver.cli\n"})
        edges, problems = lc.scan(root)
        self.assertEqual(problems, [])
        self.assertIn(("depthdriver.mach", "depthdriver.cli",
                       "machinery->handler"), edges)


FOUND_MAP = MAP.replace(
    "| Mach sys | `depthdriver/mach.py` |",
    "| Mach sys | `depthdriver/mach.py` |\n"
    "| Found sys | `depthdriver/grammar.py` |").replace(
    "- System: Mach sys — Layer: machinery",
    "- System: Mach sys — Layer: machinery\n"
    "- System: Found sys — Layer: foundation")


class FoundationRow(unittest.TestCase):
    """The foundation row (issue #1794): any layer may import it;
    it imports no layered module."""

    def test_any_layer_may_import_the_foundation(self):
        td, root = tree(
            {"depthdriver/grammar.py": "",
             "depthdriver/st.py": "from depthdriver import grammar\n",
             "depthdriver/mach.py": "from depthdriver import grammar\n"},
            map_text=FOUND_MAP)
        edges, problems = lc.scan(root)
        self.assertEqual(problems, [])
        self.assertEqual(edges, set())
        code, _ = run(root)
        self.assertEqual(code, 0)

    def test_the_foundation_importing_the_store_fails(self):
        td, root = tree(
            {"depthdriver/grammar.py": "from depthdriver import st\n"},
            map_text=FOUND_MAP)
        code, out = run(root)
        self.assertEqual(code, 1)
        self.assertIn("foundation->store: depthdriver.grammar -> "
                      "depthdriver.st", out)

    def test_the_foundation_importing_the_machinery_fails(self):
        td, root = tree(
            {"depthdriver/grammar.py": "import depthdriver.mach\n"},
            map_text=FOUND_MAP)
        edges, problems = lc.scan(root)
        self.assertEqual(problems, [])
        self.assertIn(("depthdriver.grammar", "depthdriver.mach",
                       "foundation->machinery"), edges)


class ResolutionRule(unittest.TestCase):
    def test_a_from_import_edges_to_the_named_submodule(self):
        files = {"depthdriver/stpkg/__init__.py": "",
                 "depthdriver/stpkg/api.py": "",
                 "depthdriver/mach.py":
                     "from depthdriver.stpkg import api\n"}
        map_text = MAP.replace(
            "`depthdriver/st.py`",
            "`depthdriver/st.py`, `depthdriver/stpkg/__init__.py` "
            "+ `api.py`")
        td, root = tree(files, map_text=map_text)
        edges, problems = lc.scan(root)
        self.assertEqual(problems, [])
        self.assertIn(("depthdriver.mach", "depthdriver.stpkg.api",
                       "machinery->store"), edges)
        self.assertNotIn(("depthdriver.mach", "depthdriver.stpkg",
                          "machinery->store"), edges)

    def test_a_function_import_edges_to_the_module_itself(self):
        td, root = tree({"depthdriver/st.py": "thing = 1\n",
                         "depthdriver/mach.py":
                             "from depthdriver.st import thing\n"})
        edges, _ = lc.scan(root)
        self.assertIn(("depthdriver.mach", "depthdriver.st",
                       "machinery->store"), edges)

    def test_a_relative_import_counts(self):
        files = {"depthdriver/sub/__init__.py": "",
                 "depthdriver/sub/worker.py": "from .. import st\n"}
        map_text = MAP.replace(
            "`depthdriver/mach.py`",
            "`depthdriver/mach.py`, `depthdriver/sub/__init__.py` "
            "+ `worker.py`")
        td, root = tree(files, map_text=map_text)
        edges, problems = lc.scan(root)
        self.assertEqual(problems, [])
        self.assertIn(("depthdriver.sub.worker", "depthdriver.st",
                       "machinery->store"), edges)


class TheTableLaws(unittest.TestCase):
    def test_a_named_assignment_gap_is_a_problem(self):
        map_text = MAP.replace(
            "- System: Store sys — Layer: store",
            "- System: Store sys — Layer: store (by named assignment)"
            ).replace(
            "`depthdriver/st.py`", "`depthdriver/st.py` + `st2.py`")
        map_text += "\n- Module: depthdriver.st — Layer: store\n"
        td, root = tree({"depthdriver/st2.py": ""}, map_text=map_text)
        _, problems = lc.scan(root)
        self.assertTrue(any("does not name" in p for p in problems),
                        problems)

    def test_a_gained_entry_fails_against_the_base(self):
        pair = ("depthdriver.st", "depthdriver.studio", "store->studio")
        td, root = tree({}, baseline=[])
        for cmd in (["git", "init", "-q"], ["git", "add", "-A"],
                    ["git", "-c", "user.email=t@t", "-c", "user.name=t",
                     "commit", "-qm", "base"]):
            subprocess.run(cmd, cwd=root, check=True)
        (root / "depthdriver" / "st.py").write_text(
            "from depthdriver import studio\n", "utf-8")
        (root / "design" / "layer-baseline.json").write_text(
            json.dumps({"entries": [{"from": pair[0], "to": pair[1],
                                     "class": pair[2]}]}), "utf-8")
        out = io.StringIO()
        with redirect_stdout(out):
            code = lc.main(["--root", str(root), "--base", "HEAD"])
        self.assertEqual(code, 1)
        self.assertIn("store->studio", out.getvalue())
        self.assertIn("the baseline only shrinks", out.getvalue())


if __name__ == "__main__":
    unittest.main()
