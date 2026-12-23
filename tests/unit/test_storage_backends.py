"""The storage backends at parity: one shared set of operations, two stores.

Every operation the data layer and the MCP surface expose — records, facet
gets/sets (single and bulk), typed links, graph reads, tag pools, lore
uploads, the data export — runs against BOTH the files backend and the
SQLite backend here, and the two transcripts must come out identical. The
migration tests then copy a populated store each way and demand the records
survive byte-for-byte (as documents), and the selection tests pin the rule
Vira set: SQLite is the default for new stores, and an existing file store
is never silently orphaned by that default.

Timing: `DD_BENCH_BACKENDS=1 python -m unittest tests.unit.test_storage_backends`
adds a side-by-side timing report for the two backends. It is off by default,
reports only, and never asserts on a duration.
"""
from __future__ import annotations

import io
import json
import os
import re
import sys
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from depthdriver.cli.main import main
from depthdriver.config.load import load_game
from depthdriver.core.backends import FilesBackend, SqliteBackend, copy_store, db_path_for
from depthdriver.core.check import run_check
from depthdriver.core.status import Status
from depthdriver.core.store import Layout, Store
from depthdriver.data import (add_link, export_data, find, get, graph, resolve_subject,
                              set_field, set_many, tag_pool, upload_lore)
from tests.helpers import cleanup, fresh_game

STORAGE_BLOCK = re.compile(r"# The fake game is a file-store game.*?backend = \"files\"\n", re.S)


def game_with(backend: str | None) -> Path:
    """A fresh fake game whose [storage] picks `backend` (None: no [storage] at all)."""
    root = fresh_game()
    toml = root / "depthdriver.toml"
    text = toml.read_text(encoding="utf-8")
    if backend is None:
        text = STORAGE_BLOCK.sub("", text)
    else:
        text = text.replace('backend = "files"', f'backend = "{backend}"')
    toml.write_text(text, encoding="utf-8")
    return root


def scrub(node):
    """A document with its timestamps blanked, so two runs can be compared."""
    if isinstance(node, dict):
        return {k: ("<ts>" if k in ("updated", "at", "created") else scrub(v)) for k, v in node.items()}
    if isinstance(node, list):
        return [scrub(v) for v in node]
    if isinstance(node, tuple):
        return tuple(scrub(v) for v in node)
    return node


def exercise(store: Store) -> list:
    """The shared operations, as one transcript. Both backends must match it."""
    out: list = []
    store.create("hero", "Hero", "hero")
    store.create("slime", "Green Slime", "green-slime")
    store.create("coin", "Gold", "gold")
    out.append(("rows", store.list_subjects()))
    out.append(("get", scrub(get(store, "hero", "hero"))))
    set_field(store, "hero", "hero", "lore.description", "A brave keeper.")
    set_field(store, "hero", "hero", "tags", "brave, keeper")
    set_field(store, "slime", "green-slime", "lore.description", "It jiggles.")
    out.append(("set-many", set_many(store, path="tags", value="brave")))
    add_link(store, "slime", "green-slime", "drops", "coin/gold", props={"chance": 0.25})
    add_link(store, "hero", "hero", "carries", "coin/gold")
    out.append(("graph-slime", graph(store, "slime", "green-slime")))
    out.append(("graph-coin", graph(store, "coin", "gold")))
    out.append(("find-tag", find(store, tag="brave")))
    out.append(("find-name", find(store, name="slime")))
    out.append(("resolve", scrub(resolve_subject(store, "Green Slime"))))
    out.append(("find-type", find(store, type_id="coin")))
    out.append(("tag-pool", tag_pool(store, "hero", "hero")))
    lore = upload_lore(store, "world.md", "# The World\n\nOld and deep.\n")
    out.append(("lore", scrub(lore)))
    out.append(("lore-source", (store.lay.subjects / "lore" / f"{lore['id']}.md").read_text(encoding="utf-8")))
    store.mark_hard("gold", "look")
    out.append(("hard", scrub(store.load("gold"))["dirty"]))
    store.clear_flag("gold", kind="hard", reason="look")
    out.append(("export", export_data(store)))
    out.append(("linked", sorted(store.linked_ids("gold"))))
    out.append(("exists", [store.exists("hero"), store.exists("nobody")]))
    # The marks document rides the same seam: the same marks, read back
    # identically, whichever backend holds them.
    status = Status(store.game, store)
    status.mark("workflows", "qwen-int8", state="working", note="Holds up.", by="parity")
    status.mark("kinds", "pixelate", state="broken")
    status.mark("steps", "slime/look", note="Wetter shine.")
    out.append(("marks", status.load()))
    return scrub(out)


class BackendParity(unittest.TestCase):
    def test_both_backends_answer_identically(self):
        transcripts = {}
        for name in ("files", "sqlite"):
            root = game_with(name)
            try:
                game = load_game(root)
                store = Store(game, Layout.real(game))
                self.assertEqual(store.backend.kind, name)
                transcripts[name] = exercise(store)
            finally:
                cleanup(root)
        self.assertEqual(transcripts["files"], transcripts["sqlite"])

    def test_sqlite_store_writes_no_record_files(self):
        root = game_with("sqlite")
        try:
            game = load_game(root)
            store = Store(game, Layout.real(game))
            store.create("hero", "Hero", "hero")
            self.assertTrue(db_path_for(game, Layout.real(game)).is_file())
            self.assertEqual(list((root / "depthdriver" / "subjects").rglob("*.json")), [])
        finally:
            cleanup(root)

    def test_close_lets_the_database_file_go(self):
        """Store.close() releases the SQLite connection: the database file
        can be deleted afterwards (on Windows an open file cannot), close
        is idempotent, and the store reconnects on its next read. This is
        what lets the smoke runner rebuild a scratch game whose studio
        held the store open."""
        root = game_with("sqlite")
        try:
            game = load_game(root)
            store = Store(game, Layout.real(game))
            store.create("hero", "Hero", "hero")
            db = db_path_for(game, Layout.real(game))
            store.close()
            store.close()  # idempotent
            db.unlink()
            self.assertFalse(db.exists())
            self.assertEqual(store.list_subjects(), [])  # reconnected, empty
            store.close()
        finally:
            cleanup(root)

    def test_files_store_writes_no_database(self):
        root = game_with("files")
        try:
            game = load_game(root)
            store = Store(game, Layout.real(game))
            store.create("hero", "Hero", "hero")
            self.assertTrue((root / "depthdriver" / "subjects" / "hero" / "hero.json").is_file())
            self.assertFalse(db_path_for(game, Layout.real(game)).is_file())
        finally:
            cleanup(root)


class BackendSelection(unittest.TestCase):
    def test_new_store_defaults_to_sqlite(self):
        root = game_with(None)
        try:
            game = load_game(root)
            store = Store(game, Layout.real(game))
            self.assertEqual(store.backend.kind, "sqlite")
            store.create("hero", "Hero", "hero")
            self.assertTrue(db_path_for(game, Layout.real(game)).is_file())
        finally:
            cleanup(root)

    def test_existing_file_store_keeps_its_files(self):
        root = game_with("files")
        try:
            game = load_game(root)
            Store(game, Layout.real(game)).create("hero", "Hero", "hero")
            # The game never picked a backend; the default must not orphan its records.
            toml = root / "depthdriver.toml"
            toml.write_text(STORAGE_BLOCK.sub("", toml.read_text(encoding="utf-8")), encoding="utf-8")
            game = load_game(root)
            store = Store(game, Layout.real(game))
            self.assertEqual(store.backend.kind, "files")
            self.assertEqual(store.load("hero")["name"], "Hero")
            self.assertFalse(db_path_for(game, Layout.real(game)).is_file())
        finally:
            cleanup(root)

    def test_existing_sqlite_store_stays_sqlite(self):
        root = game_with(None)
        try:
            game = load_game(root)
            Store(game, Layout.real(game)).create("hero", "Hero", "hero")
            game = load_game(root)
            store = Store(game, Layout.real(game))
            self.assertEqual(store.backend.kind, "sqlite")
            self.assertEqual(store.load("hero")["name"], "Hero")
        finally:
            cleanup(root)

    def test_records_are_readable_without_an_index(self):
        """Record files with no subjects/index.json are still the file
        store (issue #926). A missing index used to answer 'no subject'
        for a record that was sitting on disk."""
        root = game_with("files")
        try:
            game = load_game(root)
            Store(game, Layout.real(game)).create("hero", "Hero", "hero")
            index = Layout.real(game).subjects / "index.json"
            self.assertTrue(index.is_file())
            index.unlink()
            store = Store(game, Layout.real(game))
            self.assertEqual(store.backend.kind, "files")
            self.assertEqual(store.load("hero")["name"], "Hero")
            self.assertEqual([row["id"] for row in store.list_subjects()], ["hero"])
        finally:
            cleanup(root)

    def test_a_mismatched_record_is_refused_and_not_written_into_the_index(self):
        """A record whose id does not match its path is named, and the next
        save does not cement an index that omits it (issue #1264)."""
        root = game_with("files")
        try:
            game = load_game(root)
            Store(game, Layout.real(game)).create("hero", "Hero", "hero")
            subjects = Layout.real(game).subjects
            index = subjects / "index.json"
            index.unlink()
            path = subjects / "hero" / "hero.json"
            doc = json.loads(path.read_text(encoding="utf-8"))
            doc["id"] = "not-hero"
            path.write_text(json.dumps(doc), encoding="utf-8")
            store = Store(game, Layout.real(game))
            with self.assertRaisesRegex(ValueError, "hero/hero.json"):
                store.list_subjects()
            self.assertFalse(index.is_file())
            # save writes the new record, then derives the index. The
            # derivation must refuse before that index is written.
            with self.assertRaisesRegex(ValueError, "hero/hero.json"):
                store.save(store.blank("coin", "gold", "Gold"), propagate=False)
            self.assertFalse(index.is_file())
            self.assertTrue((subjects / "coin" / "gold.json").is_file())
            with self.assertRaisesRegex(ValueError, "no index was written"):
                store.list_subjects()
            doc["id"] = "hero"
            path.write_text(json.dumps(doc), encoding="utf-8")
            store.save(store.blank("slime", "green-slime", "Green Slime"), propagate=False)
            self.assertTrue(index.is_file())
            self.assertEqual(
                [row["id"] for row in store.list_subjects()],
                ["gold", "green-slime", "hero"])
        finally:
            cleanup(root)

    def test_a_nameless_record_and_a_non_object_are_refused(self):
        """The other two skips — no name, and a file that is not a record —
        are named the same way, and only while the index is being derived."""
        root = game_with("files")
        try:
            game = load_game(root)
            Store(game, Layout.real(game)).create("hero", "Hero", "hero")
            subjects = Layout.real(game).subjects
            (subjects / "index.json").unlink()
            path = subjects / "hero" / "hero.json"
            doc = json.loads(path.read_text(encoding="utf-8"))
            doc["name"] = ""
            path.write_text(json.dumps(doc), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "hero/hero.json has no name"):
                Store(game, Layout.real(game)).list_subjects()
            path.write_text("[]\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "hero/hero.json is not a subject record"):
                Store(game, Layout.real(game)).list_subjects()
        finally:
            cleanup(root)

    def test_an_existing_index_does_not_consult_a_mismatched_file(self):
        """Once index.json exists it stays the list (issue #926). A bad
        file beside it is not read, and it is not a reason to refuse."""
        root = game_with("files")
        try:
            game = load_game(root)
            Store(game, Layout.real(game)).create("hero", "Hero", "hero")
            subjects = Layout.real(game).subjects
            bad = subjects / "coin"
            bad.mkdir()
            (bad / "gold.json").write_text('{"id": "nope", "type": "coin", "name": "Gold"}\n',
                                           encoding="utf-8")
            store = Store(game, Layout.real(game))
            self.assertEqual([row["id"] for row in store.list_subjects()], ["hero"])
            self.assertEqual(store.load("hero")["name"], "Hero")
        finally:
            cleanup(root)

    def test_a_written_index_stays_the_list(self):
        """Once index.json exists it is the list, even when a record
        file it does not name is still on disk (issue #926)."""
        root = game_with("files")
        try:
            game = load_game(root)
            Store(game, Layout.real(game)).create("hero", "Hero", "hero")
            index = Layout.real(game).subjects / "index.json"
            doc = json.loads(index.read_text(encoding="utf-8"))
            doc["subjects"] = []
            index.write_text(json.dumps(doc), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "no subject hero"):
                Store(game, Layout.real(game)).load("hero")
        finally:
            cleanup(root)

    def test_unknown_backend_is_refused_in_plain_words(self):
        root = game_with("files")
        try:
            game = load_game(root)
            game.config["storage"] = {"backend": "couchdb"}
            with self.assertRaisesRegex(ValueError, "not a storage backend"):
                Store(game, Layout.real(game))
        finally:
            cleanup(root)


class TagIndex(unittest.TestCase):
    """The derived tag index behind the data layer's lookups (issue
    #1962): each backend answers `ids_with_tag` from its index — the
    SQLite tag table, the files index rows — and the answer tracks
    writes, in the record's own tag order."""

    def _store(self, backend: str) -> tuple[Path, Store]:
        root = game_with(backend)
        game = load_game(root)
        store = Store(game, Layout.real(game))
        store.create("hero", "Hero", "hero")
        store.create("slime", "Green Slime", "green-slime")
        doc = store.load("hero")
        doc["facets"]["tags"] = ["keeper", "brave"]
        store.save(doc, propagate=False)
        return root, store

    def test_ids_with_tag_and_row_tags_on_both_backends(self):
        for backend in ("files", "sqlite"):
            with self.subTest(backend=backend):
                root, store = self._store(backend)
                try:
                    self.assertEqual(store.ids_with_tag("brave"), {"hero"})
                    self.assertEqual(store.ids_with_tag("keeper"), {"hero"})
                    self.assertEqual(store.ids_with_tag("nobody"), set())
                    rows = {r["id"]: r for r in store.list_subjects()}
                    self.assertEqual(rows["hero"]["tags"], ["keeper", "brave"])
                    self.assertEqual(rows["green-slime"]["tags"], [])
                    # A retag on save moves the answer with the record.
                    doc = store.load("hero")
                    doc["facets"]["tags"] = ["royal"]
                    store.save(doc, propagate=False)
                    self.assertEqual(store.ids_with_tag("brave"), set())
                    self.assertEqual(store.ids_with_tag("royal"), {"hero"})
                finally:
                    cleanup(root)

    def test_sqlite_tag_table_derives_for_a_database_written_before_it(self):
        root, store = self._store("sqlite")
        try:
            db = db_path_for(store.game, Layout.real(store.game))
            store.close()
            # The pre-#1962 database shape: no tag table, no marker.
            import sqlite3
            con = sqlite3.connect(db)
            con.execute("DROP TABLE subject_tags")
            con.execute("DELETE FROM meta WHERE key = 'subject_tags'")
            con.commit()
            con.close()
            reopened = Store(store.game, Layout.real(store.game))
            self.assertEqual(reopened.ids_with_tag("brave"), {"hero"})
            rows = {r["id"]: r for r in reopened.list_subjects()}
            self.assertEqual(rows["hero"]["tags"], ["keeper", "brave"])
            reopened.close()
        finally:
            cleanup(root)

    def test_files_rows_written_before_tags_still_answer(self):
        root, store = self._store("files")
        try:
            # An index written before rows carried tags: strip the key
            # and the backend reads the records themselves to answer.
            index = Layout.real(store.game).subjects / "index.json"
            doc = json.loads(index.read_text(encoding="utf-8"))
            for row in doc["subjects"]:
                row.pop("tags", None)
            index.write_text(json.dumps(doc), encoding="utf-8")
            self.assertEqual(store.ids_with_tag("brave"), {"hero"})
            self.assertEqual([r["id"] for r in find(store, tag="brave")], ["hero"])
        finally:
            cleanup(root)


class Migration(unittest.TestCase):
    def _populated(self, backend: str) -> tuple[Path, Store]:
        root = game_with(backend)
        game = load_game(root)
        store = Store(game, Layout.real(game))
        exercise(store)
        return root, store

    def _docs(self, store: Store) -> dict:
        return {row["id"]: store.load_raw(row["id"]) for row in store.list_subjects()}

    def test_files_to_sqlite_and_back_is_lossless(self):
        root, source = self._populated("files")
        other = game_with("sqlite")
        try:
            before = self._docs(source)
            game = load_game(other)
            lay = Layout.real(game)
            target = Store(game, lay)
            count = copy_store(source.backend, target.backend)
            self.assertEqual(count, len(before))
            self.assertEqual(self._docs(target), before)

            back_root = game_with("files")
            try:
                back_game = load_game(back_root)
                back_store = Store(back_game, Layout.real(back_game))
                count = copy_store(target.backend, back_store.backend)
                self.assertEqual(count, len(before))
                self.assertEqual(self._docs(back_store), before)
            finally:
                cleanup(back_root)
        finally:
            cleanup(root)
            cleanup(other)

    def test_copy_refuses_a_non_empty_target(self):
        root, source = self._populated("files")
        try:
            lay = Layout.real(source.game)
            target = SqliteBackend(db_path_for(source.game, lay))
            copy_store(FilesBackend(lay.subjects), target)
            with self.assertRaisesRegex(ValueError, "already has subjects"):
                copy_store(FilesBackend(lay.subjects), target)
        finally:
            cleanup(root)

    def test_migrate_store_cli(self):
        root, _store = self._populated("files")
        try:
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(["data", "migrate-store", "--to", "sqlite", "--game", str(root)])
            self.assertEqual(code, 0)
            self.assertIn("copied 4 subject(s)", out.getvalue())
            game = load_game(root)
            lay = Layout.real(game)
            self.assertEqual(len(SqliteBackend(db_path_for(game, lay)).rows()), 4)
            # A second run refuses: the target is no longer empty.
            with redirect_stdout(io.StringIO()):
                code = main(["data", "migrate-store", "--to", "sqlite", "--game", str(root)])
            self.assertEqual(code, 1)
        finally:
            cleanup(root)

    def test_migrate_store_cli_carries_the_marks(self):
        root, store = self._populated("files")
        try:
            marks = Status(store.game, store).load()
            self.assertTrue(marks["workflows"], "the populated game holds marks")
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(["data", "migrate-store", "--to", "sqlite", "--game", str(root)])
            self.assertEqual(code, 0, out.getvalue())
            self.assertIn("mark row(s)", out.getvalue())
            game = load_game(root)
            lay = Layout.real(game)
            self.assertEqual(SqliteBackend(db_path_for(game, lay)).read_marks(), marks)
        finally:
            cleanup(root)

    def test_migrate_store_cli_writes_marks_back_to_files(self):
        root = game_with("sqlite")
        try:
            game = load_game(root)
            lay = Layout.real(game)
            store = Store(game, lay)
            store.create("hero", "Hero", "hero")
            status = Status(game, store)
            status.mark("workflows", "qwen-int8", state="broken", note="Melted hands.", by="Vira")
            marks = status.load()
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(["data", "migrate-store", "--to", "files", "--game", str(root)])
            self.assertEqual(code, 0, out.getvalue())
            written = json.loads((root / "depthdriver" / "status.json").read_text(encoding="utf-8"))
            self.assertEqual(written, marks)
        finally:
            cleanup(root)

    def test_migrate_store_refuses_when_both_stores_hold_marks(self):
        root, store = self._populated("files")
        try:
            game = load_game(root)
            lay = Layout.real(game)
            SqliteBackend(db_path_for(game, lay)).write_marks(
                {"schema": "dd.status/1", "kinds": {"pixelate": {"state": "working"}}})
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(["data", "migrate-store", "--to", "sqlite", "--game", str(root)])
            self.assertEqual(code, 1)
            self.assertIn("both stores hold marks", out.getvalue())
            self.assertEqual(SqliteBackend(db_path_for(game, lay)).rows(), [],
                             "nothing was copied before the refusal")
        finally:
            cleanup(root)


class FilesIndexDrift(unittest.TestCase):
    """Issue #1957: the files store's `index.json` is a copy of each
    record's id, type, name and updated stamp, and the copy can drift —
    a hand edit or a git merge leaves it stale, and a type change used
    to leave a second copy of the record at the old path. `dd check`
    names every disagreement; a save moves the record instead."""

    def _files_store(self) -> tuple[Path, object, Store]:
        root = game_with("files")
        game = load_game(root)
        return root, game, Store(game, Layout.real(game))

    def _edit_record(self, store: Store, sid: str, **changes) -> Path:
        """Hand-edit a record file, the way a person or a merge would."""
        path = next(store.lay.subjects.glob(f"*/{sid}.json"))
        doc = json.loads(path.read_text(encoding="utf-8"))
        doc.update(changes)
        path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
        return path

    def _check_problems(self, game, needle: str) -> list[str]:
        return [p for p in run_check(game, "test")["problems"] if needle in p]

    def test_check_names_a_stale_name(self):
        root, game, store = self._files_store()
        try:
            store.create("slime", "N5", "n5")
            self._edit_record(store, "n5", name="Renamed By Hand")
            self.assertEqual(store.list_subjects()[0]["name"], "N5",
                             "the listing still trusts the stale index — that is the drift")
            named = self._check_problems(game, "n5")
            self.assertTrue(any("index says n5's name is 'N5'" in p and "Renamed By Hand" in p
                                for p in named), named)
        finally:
            cleanup(root)

    def test_check_names_a_stale_updated_stamp(self):
        root, game, store = self._files_store()
        try:
            store.create("slime", "N5", "n5")
            self._edit_record(store, "n5", updated="2000-01-01T00:00:00+00:00")
            named = self._check_problems(game, "n5")
            self.assertTrue(any("n5's updated" in p for p in named), named)
        finally:
            cleanup(root)

    def test_check_names_a_record_file_with_no_index_row(self):
        root, game, store = self._files_store()
        try:
            store.create("slime", "N5", "n5")
            doc = store.load_raw("n5")
            doc.update({"id": "n7", "name": "N7"})
            (store.lay.subjects / "slime" / "n7.json").write_text(
                json.dumps(doc, indent=2) + "\n", encoding="utf-8")
            named = self._check_problems(game, "n7")
            self.assertTrue(any("has no row in the subjects index" in p for p in named), named)
        finally:
            cleanup(root)

    def test_check_names_an_index_row_with_no_record_file(self):
        root, game, store = self._files_store()
        try:
            store.create("slime", "N5", "n5")
            (store.lay.subjects / "slime" / "n5.json").unlink()
            named = self._check_problems(game, "n5")
            self.assertTrue(any("no record file stands at subjects/slime/n5.json" in p
                                for p in named), named)
        finally:
            cleanup(root)

    def test_check_names_two_files_for_one_id(self):
        root, game, store = self._files_store()
        try:
            store.create("slime", "N6", "n6")
            doc = store.load_raw("n6")
            doc["type"] = "coin"
            (store.lay.subjects / "coin").mkdir(exist_ok=True)
            (store.lay.subjects / "coin" / "n6.json").write_text(
                json.dumps(doc, indent=2) + "\n", encoding="utf-8")
            named = self._check_problems(game, "n6")
            self.assertTrue(any("two record files claim subject n6" in p for p in named), named)
        finally:
            cleanup(root)

    def test_a_type_change_moves_the_record(self):
        root, _game, store = self._files_store()
        try:
            store.create("slime", "N6", "n6")
            doc = store.load("n6")
            doc["type"] = "coin"
            store.save(doc)
            subjects = store.lay.subjects
            self.assertEqual([str(p.relative_to(subjects)) for p in subjects.glob("*/n6.json")],
                             ["coin/n6.json"], "exactly one copy, at the new type's path")
            self.assertEqual(store.load("n6")["type"], "coin")
            self.assertEqual([r["type"] for r in store.list_subjects()], ["coin"])
            self.assertEqual(store.index_problems(), [])
        finally:
            cleanup(root)

    def test_a_type_change_moves_in_a_batch_save(self):
        root, _game, store = self._files_store()
        try:
            store.create("slime", "N6", "n6")
            store.create("slime", "N7", "n7")
            moved = store.load("n6")
            moved["type"] = "coin"
            stayed = store.load("n7")
            store.save_many([moved, stayed])
            subjects = store.lay.subjects
            self.assertEqual([str(p.relative_to(subjects)) for p in subjects.glob("*/n6.json")],
                             ["coin/n6.json"])
            self.assertEqual([str(p.relative_to(subjects)) for p in subjects.glob("*/n7.json")],
                             ["slime/n7.json"])
            self.assertEqual(store.index_problems(), [])
        finally:
            cleanup(root)

    def test_a_save_leaves_a_file_that_does_not_claim_the_id(self):
        """The move removes only a file whose own document claims the id:
        a misplaced file is the sweep's to name, never a save's to delete."""
        root, _game, store = self._files_store()
        try:
            store.create("hero", "Hero", "hero")
            stray = store.lay.subjects / "coin" / "hero.json"
            stray.parent.mkdir(exist_ok=True)
            stray.write_text('{"id": "nope", "type": "coin", "name": "Not Hero"}\n',
                             encoding="utf-8")
            doc = store.load("hero")
            doc["name"] = "Hero Renamed"
            store.save(doc)
            self.assertTrue(stray.is_file())
            self.assertTrue(any("coin/hero.json says id 'nope'" in p
                                for p in store.index_problems()))
        finally:
            cleanup(root)

    def test_migrate_store_refuses_a_drifted_files_store(self):
        root, game, store = self._files_store()
        try:
            store.create("slime", "N5", "n5")
            self._edit_record(store, "n5", name="Renamed By Hand")
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(["data", "migrate-store", "--to", "sqlite", "--game", str(root)])
            self.assertEqual(code, 1)
            self.assertIn("index disagrees with its record files", out.getvalue())
            self.assertIn("Renamed By Hand", out.getvalue())
            lay = Layout.real(game)
            self.assertEqual(SqliteBackend(db_path_for(game, lay)).rows(), [],
                             "nothing was copied before the refusal")
        finally:
            cleanup(root)

    def test_a_sound_store_reports_no_index_problems(self):
        root, game, store = self._files_store()
        try:
            exercise(store)
            self.assertEqual(store.index_problems(), [])
            self.assertEqual(self._check_problems(game, "subjects index"), [])
        finally:
            cleanup(root)
        root = game_with("sqlite")
        try:
            game = load_game(root)
            store = Store(game, Layout.real(game))
            store.create("hero", "Hero", "hero")
            self.assertEqual(store.index_problems(), [],
                             "the SQLite store's rows are its records' own table — nothing to sweep")
        finally:
            cleanup(root)


@unittest.skipUnless(os.environ.get("DD_BENCH_BACKENDS"), "timing report is opt-in (DD_BENCH_BACKENDS=1)")
class BackendTiming(unittest.TestCase):
    """Side-by-side timings, reported and never asserted (see module docstring)."""

    def test_timing_report(self):
        lines = ["", f"{'operation':<16}{'files':>12}{'sqlite':>12}"]
        totals = {"files": 0.0, "sqlite": 0.0}
        per_backend: dict[str, dict[str, float]] = {}
        for name in ("files", "sqlite"):
            root = game_with(name)
            try:
                game = load_game(root)
                store = Store(game, Layout.real(game))
                times: dict[str, float] = {}

                def timed(key, fn):
                    start = time.perf_counter()
                    fn()
                    times[key] = time.perf_counter() - start

                timed("create x25", lambda: [store.create("slime", f"Slime {i}", f"slime-{i}") for i in range(25)])
                timed("load x25", lambda: [store.load(f"slime-{i}") for i in range(25)])
                timed("find (all)", lambda: find(store))
                timed("set_field x25", lambda: [set_field(store, "slime", f"slime-{i}", "lore.description", "Jiggly.")
                                                for i in range(25)])
                timed("graph x25", lambda: [graph(store, "slime", f"slime-{i}") for i in range(25)])
                timed("list", lambda: store.list_subjects())
                per_backend[name] = times
                totals[name] = sum(times.values())
            finally:
                cleanup(root)
        for key in per_backend["files"]:
            lines.append(f"{key:<16}{per_backend['files'][key] * 1000:>10.1f}ms{per_backend['sqlite'][key] * 1000:>10.1f}ms")
        lines.append(f"{'total':<16}{totals['files'] * 1000:>10.1f}ms{totals['sqlite'] * 1000:>10.1f}ms")
        sys.stderr.write("\n".join(lines) + "\n")
        self.assertEqual(set(per_backend["files"]), set(per_backend["sqlite"]))


if __name__ == "__main__":
    unittest.main()
