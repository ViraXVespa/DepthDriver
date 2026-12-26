"""The reverse-link index (issue #1956): `linked_ids` answers from an
index, and a save reads O(links) records, not O(store).

Three things are pinned here, on both backends:

- Identity: `Store.linked_ids` equals a brute-force oracle that reads
  every record — the implementation it replaces, kept here as the
  definition — across a web with a self-link, a dangling link, a removed
  link, and a store reopened on a fresh backend.
- The files backend's derived file is checked: a `links.json` whose
  stamp does not match the standing rows, or that is malformed, or that
  is absent, is rebuilt from the records, never trusted.
- The measured save (the issue's evidence standard): on scratch stores
  of 200 and 2,000 subjects, one propagating save of a linked subject
  performs the same small number of record reads at both sizes — the
  hub's own record plus one read per linked subject, where the old scan
  read the whole store. The stores are populated by hand (record files
  and an index; SQL rows) so the count is not the population's cost;
  each measured store first pays its one-time derivation (the files
  rebuild, the SQLite backfill) on an unmeasured read, exactly as a
  pre-existing store does when the new code first opens it.
"""
from __future__ import annotations

import json
import re
import sqlite3
import unittest
from pathlib import Path

from depthdriver.config.load import load_game
from depthdriver.core.backends import INDEX_SCHEMA, SqliteBackend, db_path_for
from depthdriver.core.store import Layout, Store
from depthdriver.data import add_link
from tests.helpers import cleanup, fresh_game

STORAGE_BLOCK = re.compile(r"# The fake game is a file-store game.*?backend = \"files\"\n", re.S)


def game_with(backend: str) -> Path:
    """A fresh fake game whose [storage] picks `backend`."""
    root = fresh_game()
    toml = root / "depthdriver.toml"
    text = toml.read_text(encoding="utf-8")
    toml.write_text(text.replace('backend = "files"', f'backend = "{backend}"'), encoding="utf-8")
    return root


def oracle_linked_ids(store: Store, subject_id: str) -> set[str]:
    """The pre-#1956 implementation, verbatim in spirit: the outbound
    links from the record itself, plus every indexed record whose own
    links name this subject, found by reading them all."""
    out: set[str] = set()
    doc = store.backend.read(subject_id)
    if doc is not None:
        out.update(link["id"] for link in doc["links"])
    for row in store.backend.rows():
        if row["id"] == subject_id:
            continue
        other = store.backend.read(row["id"])
        if other is None:
            continue
        if any(link.get("id") == subject_id for link in other["links"]):
            out.add(row["id"])
    return out


def set_links(store: Store, subject_id: str, links: list[dict]) -> None:
    doc = store.load(subject_id)
    doc["links"] = links
    store.save(doc, propagate=False)


class LinkedIdsIdentity(unittest.TestCase):
    def build_web(self, store: Store) -> None:
        store.create("hero", "Hero", "hero")
        store.create("slime", "Green Slime", "green-slime")
        store.create("coin", "Gold", "gold")
        add_link(store, "hero", "hero", "uses", "coin/gold")
        add_link(store, "slime", "green-slime", "drops", "coin/gold")
        # A self-link, a dangling link (to a subject that does not
        # exist), and a link that is later removed — written straight
        # onto the records, the way the data layer's own tests write.
        set_links(store, "hero", [{"rel": "uses", "id": "gold"},
                                  {"rel": "mirrors", "id": "hero"},
                                  {"rel": "haunts", "id": "ghost"}])
        set_links(store, "green-slime", [{"rel": "drops", "id": "gold"},
                                         {"rel": "fears", "id": "hero"}])
        set_links(store, "green-slime", [{"rel": "drops", "id": "gold"}])  # fears removed

    def test_linked_ids_matches_the_scan_on_both_backends(self):
        for name in ("files", "sqlite"):
            root = game_with(name)
            try:
                game = load_game(root)
                store = Store(game, Layout.real(game))
                self.build_web(store)
                for sid in ("hero", "green-slime", "gold", "ghost", "nobody"):
                    self.assertEqual(store.linked_ids(sid), oracle_linked_ids(store, sid),
                                     f"{name}: linked_ids({sid})")
                # A fresh backend over the same store answers the same:
                # the index is the store's, not the instance's memory.
                store.close()
                reopened = Store(game, Layout.real(game))
                for sid in ("hero", "green-slime", "gold"):
                    self.assertEqual(reopened.linked_ids(sid), oracle_linked_ids(reopened, sid),
                                     f"{name} reopened: linked_ids({sid})")
            finally:
                cleanup(root)


class FilesLinksFileIsChecked(unittest.TestCase):
    def test_a_stale_or_broken_links_file_is_rebuilt_never_trusted(self):
        root = game_with("files")
        try:
            game = load_game(root)
            lay = Layout.real(game)
            store = Store(game, lay)
            store.create("hero", "Hero", "hero")
            store.create("coin", "Gold", "gold")
            add_link(store, "hero", "hero", "uses", "coin/gold")
            links_file = lay.subjects / "links.json"
            self.assertTrue(links_file.is_file())
            want = oracle_linked_ids(store, "gold")

            # A stamp that does not match the standing rows: the edges
            # it carries (here, emptied) are not trusted.
            doc = json.loads(links_file.read_text(encoding="utf-8"))
            doc["stamp"] = "0" * 64
            doc["edges"] = []
            links_file.write_text(json.dumps(doc), encoding="utf-8")
            fresh = Store(game, lay)
            self.assertEqual(fresh.linked_ids("gold"), want)

            # A malformed file is a missing one.
            links_file.write_text("{not json", encoding="utf-8")
            fresh = Store(game, lay)
            self.assertEqual(fresh.linked_ids("gold"), want)

            # And no file at all derives from the records.
            links_file.unlink()
            fresh = Store(game, lay)
            self.assertEqual(fresh.linked_ids("gold"), want)
        finally:
            cleanup(root)


class MeasuredSaveReads(unittest.TestCase):
    """One propagating save reads the hub plus its linked subjects,
    at 200 subjects and at 2,000 alike."""

    HUB_LINKS = 4  # two outbound (s-0, s-1), two inbound (s-2, s-3)

    def populate_files(self, store: Store, count: int) -> None:
        lay = store.lay
        proto = store.blank("slime", "proto", "Proto")
        docs = []
        for i in range(count):
            doc = json.loads(json.dumps(proto))
            doc.update({"id": f"s-{i}", "name": f"Slime {i}"})
            docs.append(doc)
        hub = json.loads(json.dumps(proto))
        hub.update({"id": "hub", "name": "Hub",
                    "links": [{"rel": "uses", "id": "s-0"}, {"rel": "uses", "id": "s-1"}]})
        docs.append(hub)
        for i in (2, 3):
            docs[i]["links"] = [{"rel": "guards", "id": "hub"}]
        for doc in docs:
            path = lay.subjects / doc["type"] / f"{doc['id']}.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
        rows = [{"id": d["id"], "type": d["type"], "name": d["name"], "updated": d["updated"]}
                for d in sorted(docs, key=lambda d: d["id"])]
        (lay.subjects / "index.json").write_text(
            json.dumps({"schema": INDEX_SCHEMA, "subjects": rows}, indent=2) + "\n",
            encoding="utf-8")

    def populate_sqlite(self, store: Store, count: int) -> None:
        lay = store.lay
        backend = store.backend
        assert isinstance(backend, SqliteBackend)
        proto = store.blank("slime", "proto", "Proto")
        backend.write(proto)  # first write: the database and schema stand
        backend.close()
        docs = []
        for i in range(count):
            doc = json.loads(json.dumps(proto))
            doc.update({"id": f"s-{i}", "name": f"Slime {i}"})
            docs.append(doc)
        hub = json.loads(json.dumps(proto))
        hub.update({"id": "hub", "name": "Hub",
                    "links": [{"rel": "uses", "id": "s-0"}, {"rel": "uses", "id": "s-1"}]})
        docs.append(hub)
        for i in (2, 3):
            docs[i]["links"] = [{"rel": "guards", "id": "hub"}]
        db = db_path_for(store.game, lay)
        con = sqlite3.connect(db)
        with con:
            # The standing rows go in as a pre-#1956 database held them:
            # records, no links rows, no build marker — the first read
            # under the new code derives the index (the backfill).
            con.execute("DELETE FROM subjects")
            con.execute("DELETE FROM links")
            con.execute("DELETE FROM meta WHERE key = 'links_built'")
            con.executemany(
                "INSERT INTO subjects (id, type, name, updated, doc) VALUES (?, ?, ?, ?, ?)",
                [(d["id"], d["type"], d["name"], d["updated"], json.dumps(d, indent=2) + "\n")
                 for d in docs])
        con.close()

    def test_one_save_reads_o_links_records_not_o_store(self):
        for name in ("files", "sqlite"):
            counts = {}
            for count in (200, 2000):
                root = game_with(name)
                try:
                    game = load_game(root)
                    store = Store(game, Layout.real(game))
                    (self.populate_files if name == "files" else self.populate_sqlite)(store, count)
                    store.close()
                    store = Store(game, Layout.real(game))
                    # The one-time derivation, unmeasured: the index is
                    # built or backfilled, and answers whole.
                    self.assertEqual(store.linked_ids("hub"),
                                     {"s-0", "s-1", "s-2", "s-3"})
                    # A warm-up save, so the measured one runs against
                    # indexes the write path itself maintains.
                    doc = store.load("hub")
                    doc["name"] = "Hub Prime"
                    store.save(doc)

                    doc = store.load("hub")
                    doc["name"] = "Hub Again"
                    backend = store.backend
                    reads: list[str] = []
                    original = backend.read

                    def counting(subject_id, _orig=original):
                        reads.append(subject_id)
                        return _orig(subject_id)

                    backend.read = counting
                    try:
                        store.save(doc)
                    finally:
                        backend.read = original
                    counts[count] = len(reads)
                    # The hub's own record (for its outbound links) plus
                    # one read per linked subject (to flag it): nothing
                    # else, however large the store.
                    self.assertEqual(len(reads), 1 + self.HUB_LINKS,
                                     f"{name} x{count}: reads {reads}")
                    self.assertEqual(set(reads), {"hub", "s-0", "s-1", "s-2", "s-3"})
                    flagged = store.load("s-2")["dirty"]["soft"]
                    self.assertTrue(any(f.get("source") == "hub" for f in flagged), flagged)
                finally:
                    cleanup(root)
            self.assertEqual(counts[200], counts[2000],
                             f"{name}: a save's reads grew with the store: {counts}")


if __name__ == "__main__":
    unittest.main()
