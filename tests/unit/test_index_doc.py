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
