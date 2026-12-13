"""The Python-floor guard (tools/floor_check.py, issue #1687).

The floor is 3.11 (pyproject.toml's requires-python); PR CI's unit
shards run the newest Python only, so a stdlib call newer than the
floor passed every PR gate until the nightly's floor matrix caught
it — Path.read_text(newline=) in tools/index_doc.py is the instance
(#1684). These tests pin the guard's verdicts on sources: the gated
calls and kwargs it must name (with the version that added them and
the floor they break), the newer syntax its grammar parse must
reject, and the look-alikes it must leave alone — a local variable
called batched, ast.walk, and Path.write_text(newline=), whose
newline parameter is 3.10's, not 3.13's (only read_text's is).
"""
import importlib.util
import unittest

from tests.helpers import REPO

spec = importlib.util.spec_from_file_location(
    "floor_check", REPO / "tools" / "floor_check.py")
fc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fc)

FLOOR = (3, 11)


def problems(source: str) -> list[str]:
    return fc.check_source(source, "sample.py", FLOOR)


class FloorGuardNames(unittest.TestCase):
    def test_the_instance_read_text_newline_is_named(self):
        found = problems("from pathlib import Path\n"
                         "PAGE.read_text(encoding='utf-8', newline='')\n")
        self.assertEqual(len(found), 1)
        self.assertIn("pathlib.Path.read_text(newline=...)", found[0])
        self.assertIn("needs Python 3.13", found[0])
        self.assertIn("the floor is 3.11", found[0])

    def test_a_second_gated_call_batched(self):
        found = problems("import itertools\n"
                         "list(itertools.batched([1, 2, 3], 2))\n")
        self.assertEqual(len(found), 1)
        self.assertIn("itertools.batched", found[0])
        self.assertIn("needs Python 3.12", found[0])

    def test_from_import_of_a_gated_name_is_named_once(self):
        found = problems("from itertools import batched\n"
                         "list(batched([1, 2, 3], 2))\n")
        self.assertEqual(len(found), 1)
        self.assertIn("itertools.batched", found[0])

    def test_module_and_attribute_forms(self):
        self.assertIn("sys.monitoring", problems("import sys\n"
                                                 "sys.monitoring\n")[0])
        self.assertIn("dbm.sqlite3", problems("import dbm.sqlite3\n")[0])
        self.assertIn("warnings.deprecated",
                      problems("from warnings import deprecated\n")[0])
        self.assertIn("typing.override",
                      problems("from typing import override\n")[0])

    def test_gated_kwargs_are_named_with_their_owner(self):
        cases = [
            ("p.glob('*.py', case_sensitive=True)\n",
             "pathlib.Path.glob(case_sensitive=...)", "3.12"),
            ("p.rglob('*.py', recurse_symlinks=True)\n",
             "pathlib.Path.rglob(recurse_symlinks=...)", "3.13"),
            ("p.relative_to(q, walk_up=True)\n",
             "pathlib.PurePath.relative_to(walk_up=...)", "3.12"),
            ("NamedTemporaryFile(delete_on_close=False)\n",
             "tempfile.NamedTemporaryFile(delete_on_close=...)", "3.12"),
            ("shutil.rmtree(d, onexc=f)\n",
             "shutil.rmtree(onexc=...)", "3.12"),
            ("parser.add_argument('--x', deprecated=True)\n",
             "argparse.add_argument(deprecated=...)", "3.13"),
        ]
        for source, call, version in cases:
            with self.subTest(source=source):
                found = problems(source)
                self.assertEqual(len(found), 1)
                self.assertIn(call, found[0])
                self.assertIn(f"needs Python {version}", found[0])


class FloorGuardSyntax(unittest.TestCase):
    def test_type_statement_is_rejected_by_the_floor_grammar(self):
        found = problems("type Point = tuple[float, float]\n")
        self.assertEqual(len(found), 1)
        self.assertIn("syntax the 3.11 grammar rejects", found[0])

    def test_type_parameters_are_rejected(self):
        found = problems("def first[T](xs: list[T]) -> T:\n"
                         "    return xs[0]\n")
        self.assertEqual(len(found), 1)
        self.assertIn("syntax the 3.11 grammar rejects", found[0])


class FloorGuardLookalikes(unittest.TestCase):
    def test_floor_legal_code_is_left_alone(self):
        clean = (
            "import ast, tomllib\n"                    # tomllib is 3.11's
            "from datetime import UTC\n"               # UTC is 3.11's
            "from pathlib import Path\n"
            "batched = {}\n"                           # a local variable
            "batched.setdefault('k', []).append(1)\n"
            "for node in ast.walk(ast.parse('')):\n"   # ast.walk, not Path's
            "    pass\n"
            "Path('x').read_text(encoding='utf-8')\n"  # no newline kwarg
            "Path('x').write_text('y', newline='')\n"  # write_text's is 3.10's
            "Path('x').open(newline='')\n"             # open's is 3.10's
            "try:\n    pass\n"
            "except* ValueError:\n    pass\n"          # except* is 3.11's
        )
        self.assertEqual(problems(clean), [])

    def test_gated_names_in_strings_and_comments_are_not_calls(self):
        self.assertEqual(problems("# itertools.batched is 3.12's\n"
                                  "s = 'sys.monitoring'\n"), [])


class FloorGuardFloor(unittest.TestCase):
    def test_the_floor_comes_from_pyproject(self):
        self.assertEqual(fc.floor_version(), (3, 11))

    def test_the_tree_passes_its_own_guard(self):
        self.assertEqual(fc.main(), 0)


if __name__ == "__main__":
    unittest.main()
