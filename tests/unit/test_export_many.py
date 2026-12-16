"""Store.export_many: the batch export (issue #1963).

`export` in a loop re-read, re-sorted and rewrote the whole
`export/index.json` for every subject — and, on the files backend,
the post-export save rewrote `subjects/index.json` per subject too —
so an export-everything run was quadratic in the store's size (42.8 MB
written for 800 subjects). These tests pin the batch form: the export
index written once, each subject's export file written once, the
records stamped in one batched save, and the result byte-identical
to the same subjects exported one by one.
"""
import re
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

import depthdriver.core.backends as backends
import depthdriver.core.store as store_module
from depthdriver.config.load import load_game
from depthdriver.core.store import Layout, Store
from tests.helpers import cleanup, fresh_game

STORAGE_BLOCK = re.compile(r"# The fake game is a file-store game.*?backend = \"files\"\n", re.S)
STAMP = "2026-12-15T00:00:00+00:00"


def game_with(backend: str) -> Path:
    """A fresh fake game whose [storage] picks `backend`."""
    root = fresh_game()
    toml = root / "depthdriver.toml"
    text = toml.read_text(encoding="utf-8")
    toml.write_text(text.replace('backend = "files"', f'backend = "{backend}"'), encoding="utf-8")
    return root


def open_store(root: Path) -> Store:
    game = load_game(root)
    return Store(game, Layout.real(game))


def populate(store: Store, count: int) -> list[str]:
    """`count` coin subjects with a stats payload, created in id order."""
    ids = []
    for i in range(count):
        sid = f"coin-{i:03d}"
        store.create("coin", f"Coin {i}", sid)
        doc = store.load(sid)
        doc["sections"]["stats"]["data"] = {"value": i}
        store.save(doc, propagate=False)
        ids.append(sid)
    return ids


def tree_bytes(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes()
            for p in sorted(root.rglob("*")) if p.is_file()}


class ExportManyWrites(unittest.TestCase):
    """The write counts, counted by wrapping the store's file writer."""

    def setUp(self):
        self.root = game_with("files")
        self.addCleanup(cleanup, self.root)
        self.store = open_store(self.root)
        self.ids = populate(self.store, 12)

    def test_the_index_is_written_once_and_each_file_once(self):
        counts: Counter = Counter()
        real_write = backends._write

        def counting(path, doc, **kw):
            counts[Path(path).as_posix()] += 1
            return real_write(path, doc, **kw)

        with mock.patch.object(backends, "_write", counting), \
                mock.patch.object(store_module, "_write", counting):
            self.store.export_many(self.ids)

        export_index = (self.store.lay.export / "index.json").as_posix()
        subjects_index = (self.store.lay.subjects / "index.json").as_posix()
        self.assertEqual(counts[export_index], 1, "the export index is written once per run")
        self.assertEqual(counts[subjects_index], 1, "the subjects index is written once per run")
        for sid in self.ids:
            self.assertEqual(counts[(self.store.lay.export / "coin" / f"{sid}.json").as_posix()], 1)
            self.assertEqual(counts[(self.store.lay.subjects / "coin" / f"{sid}.json").as_posix()], 1)
        self.assertEqual(self.store.exported_ids(), set(self.ids))

    def test_one_stamp_for_the_whole_run(self):
        out = self.store.export_many(self.ids)
        stamps = {doc["exported_at"] for doc in out}
        self.assertEqual(len(stamps), 1)
        for sid in self.ids:
            self.assertEqual(self.store.load(sid)["exported_at"], out[0]["exported_at"])


class ExportManyParity(unittest.TestCase):
    """The batch result is the loop result, byte for byte."""

    def _build(self, backend: str) -> tuple[Path, Store]:
        root = game_with(backend)
        self.addCleanup(cleanup, root)
        store = open_store(root)
        with mock.patch.object(store_module, "now", lambda: STAMP):
            ids = populate(store, 6)
        return root, store

    def test_byte_identical_to_single_exports_files(self):
        root_a, store_a = self._build("files")
        root_b, store_b = self._build("files")
        ids = [row["id"] for row in store_a.list_subjects()]
        with mock.patch.object(store_module, "now", lambda: STAMP):
            for sid in ids:
                store_a.export(sid)
            store_b.export_many(ids)
        self.assertEqual(tree_bytes(root_a / "export"), tree_bytes(root_b / "export"))
        self.assertEqual(tree_bytes(store_a.lay.subjects), tree_bytes(store_b.lay.subjects))

    def test_identical_on_sqlite_by_reads(self):
        root_a, store_a = self._build("sqlite")
        _root_b, store_b = self._build("sqlite")
        ids = [row["id"] for row in store_a.list_subjects()]
        with mock.patch.object(store_module, "now", lambda: STAMP):
            expected = [store_a.export(sid) for sid in ids]
            got = store_b.export_many(ids)
        self.assertEqual(got, expected)
        for sid in ids:
            self.assertEqual(store_b.load(sid), store_a.load(sid))
        self.assertEqual(store_b.exported_ids(), set(ids))
        # One change-record entry per stamped record: the batch save
        # keeps the history the loop's saves would have written.
        before = len(store_b.backend.changes())
        with mock.patch.object(store_module, "now", lambda: STAMP):
            store_b.export_many(ids)
        self.assertEqual(len(store_b.backend.changes()) - before, len(ids))


class ExportManyContract(unittest.TestCase):
    def setUp(self):
        self.root = game_with("files")
        self.addCleanup(cleanup, self.root)
        self.store = open_store(self.root)
        self.ids = populate(self.store, 4)

    def test_export_is_the_one_id_case(self):
        single = self.store.export(self.ids[0])
        self.assertEqual(single["id"], self.ids[0])
        self.assertEqual(self.store.exported_ids(), {self.ids[0]})

    def test_a_refusing_subject_writes_nothing(self):
        doc = self.store.load(self.ids[2])
        doc["dirty"]["hard"].append("art redo")
        self.store.save(doc, propagate=False)
        with self.assertRaisesRegex(ValueError, "needs a redo before export"):
            self.store.export_many(self.ids)
        self.assertFalse((self.root / "export").exists())
        for sid in self.ids:
            self.assertIsNone(self.store.load(sid)["exported_at"])
        out = self.store.export_many(self.ids, bypass_hard=True)
        self.assertEqual(out[2]["bypassed"], ["art redo"])
        self.assertNotIn("bypassed", out[0])
        self.assertEqual(self.store.exported_ids(), set(self.ids))

    def test_unknown_area_refuses_and_empty_is_a_no_op(self):
        with self.assertRaisesRegex(ValueError, "unknown area"):
            self.store.export_many(self.ids, areas=["nope"])
        self.assertEqual(self.store.export_many([]), [])
        self.assertFalse((self.root / "export" / "index.json").exists())

    def test_duplicate_ids_export_once(self):
        out = self.store.export_many([self.ids[0], self.ids[0], self.ids[1]])
        self.assertEqual([doc["id"] for doc in out], [self.ids[0], self.ids[1]])
        self.assertEqual(self.store.exported_ids(), {self.ids[0], self.ids[1]})

    def test_areas_narrow_every_export(self):
        out = self.store.export_many(self.ids[:2], areas=["stats"])
        for doc in out:
            self.assertEqual(doc["areas"], ["stats"])
            self.assertEqual(sorted(doc["sections"]), ["stats"])


if __name__ == "__main__":
    unittest.main()
