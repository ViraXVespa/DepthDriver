"""Issue #1672: the pin-compat read, the lists rewrite it ships with,
and the studio's startup refusal landing in the error stream.

The incident: #1417 pinned lists values to arrays of strings while a
live store carried a map-shaped `skills:` list, and the studio's
refusal printed to stdout — the stream the launcher does not read for
the cause — so the blocked deploy left no readable cause anywhere.
"""
import argparse
import contextlib
import io
import unittest
from pathlib import Path

from depthdriver.cli.main import cmd_check, cmd_studio
from depthdriver.config.load import load_game
from depthdriver.core.compat import rewrite_dict_lists, run_pin_compat
from tests.helpers import cleanup, fresh_game

DICT_LISTS = "schema: dd.lists/1\nclips: [idle, walk, jump]\nskills:\n  dash: Dash\n  swim: Swim\n"


def dict_list_game() -> Path:
    root = fresh_game()
    (root / "depthdriver" / "lists.yaml").write_text(DICT_LISTS, encoding="utf-8")
    return root


class PinCompat(unittest.TestCase):
    def test_clean_store_fits(self):
        root = fresh_game()
        try:
            result = run_pin_compat([root])
            self.assertTrue(result["ok"])
            self.assertEqual(result["stores"][0]["problems"], [])
        finally:
            cleanup(root)

    def test_map_shaped_list_is_named(self):
        root = dict_list_game()
        try:
            result = run_pin_compat([root])
            self.assertFalse(result["ok"])
            problems = result["stores"][0]["problems"]
            self.assertTrue(any("lists.yaml" in p and "skills" in p for p in problems), problems)
        finally:
            cleanup(root)

    def test_a_missing_folder_is_a_named_problem_not_a_crash(self):
        result = run_pin_compat([Path("/no-such-store-1672")])
        self.assertFalse(result["ok"])
        self.assertTrue(result["stores"][0]["problems"])

    def test_check_stores_mode_exit_codes(self):
        clean, broken = fresh_game(), dict_list_game()
        try:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(cmd_check(argparse.Namespace(game=None, stores=[str(clean)])), 0)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(cmd_check(argparse.Namespace(game=None, stores=[str(broken)])), 1)
            self.assertIn("skills", out.getvalue())
        finally:
            cleanup(clean)
            cleanup(broken)


class ListsRewrite(unittest.TestCase):
    def test_rewrite_converts_the_map_to_its_keys(self):
        root = dict_list_game()
        try:
            lines = rewrite_dict_lists(load_game(root))
            self.assertTrue(any("skills" in line for line in lines), lines)
            game = load_game(root)
            self.assertEqual(game.lists["skills"], ["dash", "swim"])
            self.assertFalse(any("lists.yaml" in p for p in game.problems), game.problems)
        finally:
            cleanup(root)

    def test_a_clean_file_is_not_rewritten(self):
        root = fresh_game()
        try:
            path = root / "depthdriver" / "lists.yaml"
            before = path.read_text(encoding="utf-8")
            self.assertEqual(rewrite_dict_lists(load_game(root)), [])
            self.assertEqual(path.read_text(encoding="utf-8"), before)
        finally:
            cleanup(root)


class StudioRefusal(unittest.TestCase):
    def test_the_refusal_is_named_on_stderr_not_stdout(self):
        root = dict_list_game()
        try:
            args = argparse.Namespace(game=str(root), status=False, simulate=False,
                                      host=None, port=None, pin=None)
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                self.assertEqual(cmd_studio(args), 1)
            self.assertEqual(out.getvalue(), "")
            self.assertIn("lists.yaml", err.getvalue())
            self.assertIn("skills", err.getvalue())
        finally:
            cleanup(root)


if __name__ == "__main__":
    unittest.main()
