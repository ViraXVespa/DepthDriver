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


if __name__ == "__main__":
    unittest.main()
