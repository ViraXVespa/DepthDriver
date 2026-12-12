"""The stale-start probe is required on every watch (issue #936).

A launcher that forgot `remote_stamp` used to build a resident watch
that silently skipped the refusal. The argument has no default, and
every production construction passes the real probe.
"""
from __future__ import annotations

import ast
import inspect
import unittest
from pathlib import Path

from depthdriver.smoke import watch as watch_mod

ROOT = Path(__file__).resolve().parents[2]


def _watcher_calls(path: Path) -> list[ast.Call]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.id if isinstance(func, ast.Name) else (
            func.attr if isinstance(func, ast.Attribute) else None)
        if name == "Watcher":
            found.append(node)
    return found


class StaleStartWiring(unittest.TestCase):
    def test_omitting_the_probe_is_refused(self):
        with self.assertRaises(TypeError):
            watch_mod.Watcher(object())

    def test_every_production_watch_wires_the_real_probe(self):
        param = inspect.signature(watch_mod.Watcher.__init__).parameters["remote_stamp"]
        self.assertIs(param.default, inspect.Parameter.empty)
        problems = []
        callers = []
        for path in (ROOT / "depthdriver").rglob("*.py"):
            for call in _watcher_calls(path):
                callers.append(path)
                wired = next((kw.value for kw in call.keywords if kw.arg == "remote_stamp"), None)
                where = f"{path.relative_to(ROOT)}:{call.lineno}"
                if wired is None:
                    problems.append(f"{where} constructs a Watcher without remote_stamp")
                elif isinstance(wired, ast.Constant) and wired.value is None:
                    problems.append(f"{where} passes remote_stamp=None")
        self.assertEqual(problems, [])
        self.assertTrue(callers, "no production Watcher construction to check")
        cli = (ROOT / "depthdriver" / "smoke" / "cli.py").read_text(encoding="utf-8")
        self.assertIn("remote_stamp=watch_mod.checkout_remote_head", cli)


if __name__ == "__main__":
    unittest.main()
