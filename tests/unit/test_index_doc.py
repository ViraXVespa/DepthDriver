"""The what-it-does index (tools/index_doc.py, issue #562).

The index page is generated from the CLI parser, the feature tour, and
the MCP registry. Since the publish form (issue #2937) the committed
docs/INDEX.md is the page's pointer and the page renders at the
publish; these tests hold the committed file to the pointer, and hold
a non-pointer page to a failing check.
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
    def test_a_non_pointer_page_fails_the_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "INDEX.md"
            page.write_text(index_doc.render(), encoding="utf-8")
            saved = index_doc.PAGE
            index_doc.PAGE = page
            try:
                self.assertEqual(index_doc.check(), 1)
            finally:
                index_doc.PAGE = saved

    def test_the_pointer_passes_and_the_page_renders(self):
        self.assertEqual(index_doc.check(), 0)
        self.assertIn("## MCP tools", index_doc.render())


if __name__ == "__main__":
    unittest.main()
