"""A game's content folder is named depthdriver/ and must not hide the package.

`python -m` puts the current folder first on sys.path. From a game's
root that folder (no __init__.py) is a namespace package, and an
editable install — found by a meta path finder, not a sys.path entry —
never gets asked for the top-level name. Issue #1867.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

# Runs with the current folder as a game root and the package visible
# only the way a modern editable install is: a meta path finder at the
# end of sys.meta_path, not a directory on sys.path. The installed
# finder (the main checkout) is removed so this worktree's code is the
# one that runs.
_HARNESS = textwrap.dedent(
    r"""
    import importlib.machinery
    import sys
    from pathlib import Path

    worktree = Path(sys.argv[1]).resolve()
    mode = sys.argv[2]
    pkg = worktree / "depthdriver"

    def _finder_module(finder):
        # The editable install appends the finder class itself, not an instance.
        if isinstance(finder, type):
            return finder.__module__
        return type(finder).__module__

    sys.meta_path[:] = [
        finder for finder in sys.meta_path
        if not _finder_module(finder).startswith("__editable__")
    ]

    def _is_worktree(entry):
        if not isinstance(entry, str) or entry in ("", "."):
            return False
        try:
            return Path(entry).resolve() == worktree
        except OSError:
            return False

    sys.path[:] = [entry for entry in sys.path if not _is_worktree(entry)]

    class _Finder:
        @classmethod
        def find_spec(cls, fullname, path=None, target=None):
            if fullname == "depthdriver":
                from importlib.util import spec_from_file_location
                return spec_from_file_location(
                    fullname, pkg / "__init__.py",
                    submodule_search_locations=[str(pkg)])
            parent, _, _child = fullname.rpartition(".")
            if parent == "depthdriver":
                return importlib.machinery.PathFinder.find_spec(
                    fullname, path=[str(pkg)])
            return None

    sys.meta_path.append(_Finder)

    if mode == "version":
        import runpy
        sys.argv = ["depthdriver", "version"]
        try:
            runpy.run_module("depthdriver", run_name="__main__", alter_sys=True)
        except SystemExit as exc:
            code = exc.code
            if code not in (None, 0):
                raise SystemExit(code if isinstance(code, int) else 1)
    elif mode == "variants":
        import depthdriver.comfy.variants  # noqa: F401
    else:
        raise SystemExit("unknown mode")

    mod = sys.modules["depthdriver"]
    print("FILE", mod.__file__)
    print("HAS", hasattr(mod, "CONFIG_NAME"))
    """
)


def _game(root: Path) -> Path:
    """An invented game: a config and a content folder, no package init."""
    game = root / "sample"
    content = game / "depthdriver"
    content.mkdir(parents=True)
    (game / "depthdriver.toml").write_text('name = "Sample"\n', encoding="utf-8")
    (content / "kept.txt").write_text("content\n", encoding="utf-8")
    return game


def _run(game: Path, mode: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = ""
    return subprocess.run(
        [sys.executable, "-c", _HARNESS, str(REPO), mode],
        cwd=game,
        env=env,
        capture_output=True,
        text=True,
    )


class ModuleShadow(unittest.TestCase):
    def test_module_entry_from_a_game_root_reaches_the_package(self):
        with tempfile.TemporaryDirectory() as tmp:
            game = _game(Path(tmp))
            proc = _run(game, "version")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("DepthDriver", proc.stdout)
        self.assertNotIn("ImportError", proc.stderr)
        self.assertIn("HAS True", proc.stdout)
        loaded = _file_line(proc.stdout)
        self.assertTrue(loaded.endswith("__init__.py"), loaded)
        self.assertEqual(Path(loaded).resolve().parent.parent, REPO.resolve())
        self.assertFalse(str(game) in loaded)

    def test_submodule_entry_from_a_game_root_reaches_the_package(self):
        # python -m depthdriver.comfy.variants imports the parent package
        # before the module body. The comfy package releases the shadow.
        with tempfile.TemporaryDirectory() as tmp:
            game = _game(Path(tmp))
            proc = _run(game, "variants")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("ImportError", proc.stderr)
        self.assertIn("HAS True", proc.stdout)
        loaded = _file_line(proc.stdout)
        self.assertEqual(Path(loaded).resolve(), (REPO / "depthdriver" / "__init__.py").resolve())

    def test_dd_py_from_a_game_root_reaches_the_package(self):
        with tempfile.TemporaryDirectory() as tmp:
            game = _game(Path(tmp))
            env = os.environ.copy()
            env["PYTHONPATH"] = ""
            proc = subprocess.run(
                [sys.executable, str(REPO / "dd.py"), "version"],
                cwd=game,
                env=env,
                capture_output=True,
                text=True,
            )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("DepthDriver", proc.stdout)
        self.assertNotIn("ImportError", proc.stderr)


def _file_line(stdout: str) -> str:
    for line in stdout.splitlines():
        if line.startswith("FILE "):
            return line[len("FILE "):]
    raise AssertionError(f"no FILE line in {stdout!r}")


if __name__ == "__main__":
    unittest.main()
