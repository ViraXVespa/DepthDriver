"""`dd check` reads each record once (issue #1960).

Two halves, on synthetic stores of 800 subjects per backend:

- Counting: the backends' read faces are wrapped while `run_check` runs.
  A record read is one `read` call, or one record out of the bulk
  `read_all`. The fourteen sweeps used to read the whole store each —
  14 x subjects; the single pass must stay at subjects or below.
- Identity: the same store is checked again with the snapshot stepped
  aside (`Store.snapshot` patched to a pass-through — the pre-#1960 read
  pattern, every sweep reading for itself) and the two results must
  agree entry for entry: the single pass changes how records are read,
  never what the check says.

The stores are seeded past clean: a mirrored link copy and a link naming
a subject that is not there, so the verdicts being compared are not the
empty ones.
"""
from __future__ import annotations

import contextlib
import copy
import unittest
from unittest import mock

from depthdriver.config.load import load_game
from depthdriver.core import backends
from depthdriver.core.check import run_check
from depthdriver.core.store import Layout, Store
from tests.helpers import fresh_game

SUBJECTS = 800


class ReadCounter:
    """Wrap both backends' read faces, counting records touched."""

    def __init__(self) -> None:
        self.reads = 0
        self._originals = {}

    def __enter__(self) -> "ReadCounter":
        for cls in (backends.FilesBackend, backends.SqliteBackend):
            orig_read, orig_all = cls.read, cls.read_all
            self._originals[cls] = (orig_read, orig_all)
            counter = self

            def read(backend, subject_id, _orig=orig_read):
                counter.reads += 1
                return _orig(backend, subject_id)

            def read_all(backend, _orig=orig_all):
                out = _orig(backend)
                counter.reads += len(out)
                return out

            cls.read = read  # type: ignore[method-assign]
            cls.read_all = read_all  # type: ignore[method-assign]
        return self

    def __exit__(self, *exc) -> None:
        for cls, (orig_read, orig_all) in self._originals.items():
            cls.read = orig_read  # type: ignore[method-assign]
            cls.read_all = orig_all  # type: ignore[method-assign]


def build_store(backend: str):
    """A fresh fake game holding SUBJECTS records, plus the seeded defects."""
    root = fresh_game()
    if backend != "files":
        toml = root / "depthdriver.toml"
        toml.write_text(toml.read_text(encoding="utf-8").replace(
            'backend = "files"', f'backend = "{backend}"'), encoding="utf-8")
    game = load_game(root)
    store = Store(game, Layout.real(game))
    skeleton = store.create("slime", "Template Slime")
    for i in range(SUBJECTS - 1):
        doc = copy.deepcopy(skeleton)
        doc["id"] = f"bulk-{i:04d}"
        doc["name"] = f"Bulk Slime {i}"
        store.backend.write(doc)
    # A link naming a subject that is not there (bulk-0000), and a mirrored
    # copy: hero holds `carries` to the coin; the coin's record is written
    # holding the same link back, which only a copy does (find_mirrored_links).
    doc = store.load_raw("bulk-0000")
    doc["links"] = [{"rel": "carries", "id": "no-such-subject"}]
    store.backend.write(doc)
    hero = store.create("hero", "Ash", "ash")
    coin = store.create("coin", "Gold", "gold")
    hero["links"] = [{"rel": "carries", "id": "gold"}]
    store.backend.write(hero)
    coin["links"] = [{"rel": "carries", "id": "ash"}]
    store.backend.write(coin)
    return game, store


class SinglePassCheck(unittest.TestCase):
    def check_backend(self, backend: str) -> None:
        game, store = build_store(backend)
        subjects = len(store.list_subjects())
        self.assertEqual(subjects, SUBJECTS + 2)
        with ReadCounter() as counter:
            result = run_check(game, "test")
        self.assertLessEqual(
            counter.reads, subjects,
            f"{backend}: run_check touched {counter.reads} records on a "
            f"{subjects}-subject store; the fourteen-pass pattern reads "
            f"{14 * subjects}")
        # The seeded defects are in the verdicts the identity half compares.
        self.assertTrue(any("no-such-subject" in p or "no subject" in p
                            for p in result["problems"]),
                        f"{backend}: the missing-subject link is not named: {result['problems']}")
        self.assertTrue(any("mirrored copy" in p for p in result["problems"]),
                        f"{backend}: the mirrored link is not named: {result['problems']}")
        with mock.patch.object(Store, "snapshot", lambda self: contextlib.nullcontext()):
            before = run_check(game, "test")
        self.assertEqual(result["entries"], before["entries"],
                         f"{backend}: the single pass changed the check's entries")
        self.assertEqual(result["problems"], before["problems"])
        self.assertEqual(result["notes"], before["notes"])
        self.assertEqual(result["ok"], before["ok"])

    def test_sqlite_store_reads_each_record_once(self) -> None:
        self.check_backend("sqlite")

    def test_files_store_reads_each_record_once(self) -> None:
        self.check_backend("files")


class SnapshotReads(unittest.TestCase):
    """The snapshot's own contract, at small scale."""

    def setUp(self) -> None:
        self.root = fresh_game()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("slime", "Green Slime", "green-slime")

    def test_hands_out_copies(self) -> None:
        with self.store.snapshot():
            doc = self.store.load("green-slime")
            doc["name"] = "Changed In The Pass"
            self.assertEqual(self.store.load("green-slime")["name"], "Green Slime")
            raw = self.store.load_raw("green-slime")
            raw["name"] = "Changed Raw"
            self.assertEqual(self.store.load_raw("green-slime")["name"], "Green Slime")
        self.assertEqual(self.store.load("green-slime")["name"], "Green Slime")

    def test_a_save_steps_the_snapshot_aside(self) -> None:
        with self.store.snapshot():
            self.store.load("green-slime")  # fills the snapshot
            doc = self.store.load("green-slime")
            doc["name"] = "Saved Mid Pass"
            self.store.save(doc)
            # The save is read back as written, not as the snapshot held it.
            self.assertEqual(self.store.load("green-slime")["name"], "Saved Mid Pass")

    def test_missing_subject_raises_as_without_a_snapshot(self) -> None:
        with self.store.snapshot():
            with self.assertRaisesRegex(ValueError, "no subject nope"):
                self.store.load("nope")
            with self.assertRaisesRegex(ValueError, "no subject nope"):
                self.store.load_raw("nope")

    def test_read_all_returns_every_record(self) -> None:
        self.store.create("coin", "Gold", "gold")
        docs = self.store.read_all()
        self.assertEqual(sorted(docs), ["gold", "green-slime"])
        self.assertEqual(docs["gold"]["name"], "Gold")


if __name__ == "__main__":
    unittest.main()
