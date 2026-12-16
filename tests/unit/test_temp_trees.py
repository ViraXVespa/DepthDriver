"""The temp-tree reaper (issue #2205): a killed or timed-out test run
never reaches the atexit cleanup, so its dd-test-* roots stand forever
unless the next run reaps them. These tests fabricate roots in a private
temp base and judge reap_stale_roots against an injected clock."""
from __future__ import annotations

import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path

from tests import helpers


def _age_tree(root: Path, when: float) -> None:
    """Stamp every entry in the tree, then the root itself, to `when`."""
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            os.utime(os.path.join(dirpath, name), (when, when))
        os.utime(dirpath, (when, when))
    os.utime(root, (when, when))


def _make_root(base: Path, files: int = 3) -> Path:
    root = Path(tempfile.mkdtemp(prefix="dd-test-", dir=base))
    game = root / "minigame"
    game.mkdir()
    for i in range(files):
        (game / f"file-{i}.txt").write_text("scratch", encoding="utf-8")
    return root


class ReapStaleRootsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="dd-reap-test-"))
        self.now = time.time()

    def tearDown(self) -> None:
        shutil.rmtree(self.base, ignore_errors=True)

    def test_stale_root_is_reaped(self) -> None:
        root = _make_root(self.base)
        _age_tree(root, self.now - helpers.REAP_AGE_SECONDS - 60)
        removed = helpers.reap_stale_roots(now=self.now, base=self.base)
        self.assertEqual(removed, [root])
        self.assertFalse(root.exists())

    def test_young_root_survives(self) -> None:
        root = _make_root(self.base)
        removed = helpers.reap_stale_roots(now=self.now, base=self.base)
        self.assertEqual(removed, [])
        self.assertTrue(root.exists())

    def test_one_young_file_keeps_an_old_root(self) -> None:
        # The age is the newest content's, never the root's own stamp: a
        # long-lived tree a live run is still writing into is not a corpse.
        root = _make_root(self.base)
        _age_tree(root, self.now - helpers.REAP_AGE_SECONDS - 60)
        fresh = root / "minigame" / "file-0.txt"
        os.utime(fresh, (self.now, self.now))
        removed = helpers.reap_stale_roots(now=self.now, base=self.base)
        self.assertEqual(removed, [])
        self.assertTrue(root.exists())

    def test_live_registered_root_survives(self) -> None:
        root = _make_root(self.base)
        _age_tree(root, self.now - helpers.REAP_AGE_SECONDS - 60)
        helpers._LIVE_ROOTS.add(root)
        try:
            removed = helpers.reap_stale_roots(now=self.now, base=self.base)
        finally:
            helpers._LIVE_ROOTS.discard(root)
        self.assertEqual(removed, [])
        self.assertTrue(root.exists())

    def test_unrelated_names_are_left_alone(self) -> None:
        other = self.base / "dd-e2e-not-ours"
        other.mkdir()
        (other / "file.txt").write_text("scratch", encoding="utf-8")
        _age_tree(other, self.now - helpers.REAP_AGE_SECONDS - 60)
        removed = helpers.reap_stale_roots(now=self.now, base=self.base)
        self.assertEqual(removed, [])
        self.assertTrue(other.exists())


class FreshGameReapHookTests(unittest.TestCase):
    """fresh_game reaps once per process, before creating its own root."""

    def setUp(self) -> None:
        self.base = Path(tempfile.gettempdir())
        self.corpse = _make_root(self.base)
        _age_tree(self.corpse, time.time() - helpers.REAP_AGE_SECONDS - 60)
        self.was_reaped = helpers._REAPED

    def tearDown(self) -> None:
        helpers._REAPED = self.was_reaped
        shutil.rmtree(self.corpse, ignore_errors=True)

    def test_fresh_game_reaps_the_corpse_before_creating(self) -> None:
        helpers._REAPED = False
        root = helpers.fresh_game()
        try:
            self.assertFalse(self.corpse.exists())
            self.assertTrue(root.exists())
        finally:
            helpers.cleanup(root)


if __name__ == "__main__":
    unittest.main()
