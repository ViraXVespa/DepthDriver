"""Machine-author names stay the one string review.py owns (issue #929).

The studio compares a note's author against these names to tell a
machine's flag from a person's. The pages keep their own copies.
A copy that drifts would count a machine note as a person's, or
hide one.
"""
from __future__ import annotations

import importlib.util
import re
import unittest
from pathlib import Path

import depthdriver.smoke.review as review
import depthdriver.studio

from tests.helpers import REPO

_STUDIO = Path(depthdriver.studio.__file__).parent
_TREES = (_STUDIO / "app" / "src", _STUDIO / "web" / "js")
_ASSIGN = re.compile(
    r"""(?:export\s+)?const\s+(VL_FLAG_AUTHOR|CORROBORATION_AUTHOR)\s*=\s*"([^"]*)\""""
)
_COMPARE = re.compile(
    r"""(?:n|note)\.by\s*(?:===|!==)\s*"([^"]*)\""""
)
_CANON = {
    "VL_FLAG_AUTHOR": "AUTHOR",
    "CORROBORATION_AUTHOR": "CORROBORATION_AUTHOR",
}


def _sources() -> list[tuple[str, str]]:
    out = []
    for root in _TREES:
        for path in sorted(root.rglob("*")):
            if path.suffix not in {".ts", ".tsx", ".js"}:
                continue
            rel = path.relative_to(_STUDIO).as_posix()
            out.append((rel, path.read_text(encoding="utf-8")))
    return out


class AuthorNames(unittest.TestCase):
    def test_the_pages_use_the_review_names(self):
        canon = {
            "VL_FLAG_AUTHOR": review.AUTHOR,
            "CORROBORATION_AUTHOR": review.CORROBORATION_AUTHOR,
        }
        self.assertTrue(canon["VL_FLAG_AUTHOR"])
        self.assertTrue(canon["CORROBORATION_AUTHOR"])
        self.assertNotEqual(canon["VL_FLAG_AUTHOR"], canon["CORROBORATION_AUTHOR"])
        seen = {"app": set(), "web": set()}
        for rel, text in _sources():
            tree = "app" if rel.startswith("app/") else "web"
            for name, value in _ASSIGN.findall(text):
                self.assertEqual(value, canon[name], f"{rel} {name}")
                seen[tree].add(name)
            for value in _COMPARE.findall(text):
                self.assertIn(
                    value, set(canon.values()),
                    f"{rel} compares a note author to {value!r}")
        for tree, names in seen.items():
            self.assertEqual(names, set(_CANON), tree)

    def test_a_name_change_selects_this_check(self):
        spec = importlib.util.spec_from_file_location(
            "affected_tests", REPO / "tools" / "affected_tests.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        for name in (
            "depthdriver/smoke/review.py",
            "depthdriver/studio/app/src/smoke/categories.ts",
            "depthdriver/studio/web/js/smoke_categories.js",
        ):
            got = module.select_tests([name])
            self.assertIn("tests.unit.test_author_names", got, name)


if __name__ == "__main__":
    unittest.main()
