"""Referential integrity: the remove-subject operation and the sweep
that names stored references whose target is gone (issue #1954).

Nothing checked that a stored reference still pointed at something: a
record deleted by hand left links, pair records, templates and kept
files naming a subject or a file that was not there, `dd check` stayed
clean, and `dd data graph` printed the hole as `None/<id>`. These tests
pin the two halves of the fix on both store backends: `dd check` names
each rotted reference (and notes a file in a subject's folder no record
names), and removing a subject through the data layer takes the
references with it and flags the former neighbours — never refusing
because of inbound links.
"""
from __future__ import annotations

import io
import json
import sqlite3
import unittest
from contextlib import redirect_stdout

from depthdriver.cli.main import main
from depthdriver.config.load import load_game
from depthdriver.core import pictures
from depthdriver.core.backends import db_path_for
from depthdriver.core.check import run_check
from depthdriver.core.store import Layout, Store
from depthdriver.data import (add_link, add_pair_record, referential_problems,
                              remove_subject)
from tests.helpers import RootCase, template_game


def run_cli(*argv):
    out = io.StringIO()
    with redirect_stdout(out):
        code = main(list(argv))
    return code, out.getvalue()


def kill_record(store: Store, root, backend: str, subject_id: str) -> None:
    """Delete one record by hand, outside the data layer — the rot the
    sweep exists to find."""
    if backend == "files":
        (store.lay.subjects / "npc" / f"{subject_id}.json").unlink()
        idx_path = store.lay.subjects / "index.json"
        idx = json.loads(idx_path.read_text())
        idx["subjects"] = [r for r in idx["subjects"] if r["id"] != subject_id]
        idx_path.write_text(json.dumps(idx, indent=2))
    else:
        game = store.game
        store.close()
        con = sqlite3.connect(db_path_for(game, Layout.real(game)))
        con.execute("DELETE FROM subjects WHERE id = ?", (subject_id,))
        con.commit()
        con.close()


class Referential(RootCase):
    backend = "sqlite"

    def setUp(self):
        self.root = template_game("Referential", backend=self.backend)
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("npc", "Mara", "mara")
        self.store.create("npc", "Ghost", "ghost")

    def reopen(self) -> Store:
        return Store(self.game, Layout.real(self.game))

    def sweep(self):
        return referential_problems(self.reopen())

    # ---- the sweep names the rot ------------------------------------------

    def test_dangling_link_target_is_named(self):
        add_link(self.store, "npc", "mara", "related", "npc/ghost")
        kill_record(self.store, self.root, self.backend, "ghost")
        problems, _ = self.sweep()
        self.assertIn("npc/mara: link 'related' points at ghost, a subject "
                      "that is not in the store — remove the link, or "
                      "restore the subject", problems)

    def test_dangling_template_is_named(self):
        self.store.create("npc", "Copy", "copy", template="ghost")
        kill_record(self.store, self.root, self.backend, "ghost")
        problems, _ = self.sweep()
        self.assertIn("npc/copy: was copied from ghost, a subject that is "
                      "not in the store — the copy stands, but its "
                      "template is gone", problems)

    def test_missing_kept_file_is_named(self):
        mara = self.store.load("mara")
        folder = self.store.lay.subjects / "npc" / "mara"
        # Registry paths are read against the game root (the dataset
        # builder's and the studio's convention), so the kept copy is
        # named that way here.
        kept_rel = (folder / "kept-pic.png").relative_to(self.root).as_posix()
        entry = pictures.add_picture(mara, {"file": "wip/mara-pic.png"})
        pictures.judge(mara, entry, "approved", kept=kept_rel)
        self.store.save(mara, propagate=False)
        folder.mkdir(parents=True, exist_ok=True)
        kept = folder / "kept-pic.png"
        kept.write_bytes(b"png")
        problems, _ = self.sweep()
        self.assertFalse(any("kept" in p for p in problems), problems)
        kept.unlink()
        problems, _ = self.sweep()
        self.assertIn(f"npc/mara: an approval kept {kept_rel}, a file that "
                      f"is not there", problems)

    def test_unnamed_art_file_is_a_note_and_named_files_are_not(self):
        mara = self.store.load("mara")
        folder = self.store.lay.subjects / "npc" / "mara"
        named_rel = (folder / "named.png").relative_to(self.root).as_posix()
        pictures.add_picture(mara, {"file": named_rel})
        self.store.save(mara, propagate=False)
        (folder / "pool").mkdir(parents=True, exist_ok=True)
        (folder / "named.png").write_bytes(b"png")
        (folder / "stray.png").write_bytes(b"png")
        (folder / "pool" / "pooled.png").write_bytes(b"png")
        _, notes = self.sweep()
        self.assertIn("npc/mara: stray.png sits in its folder but no record "
                      "names it — add it or take it out", notes)
        self.assertFalse(any("named.png" in n for n in notes), notes)
        # The pool subfolder is the pool notes' to sweep, not this one's.
        self.assertFalse(any("pooled.png" in n for n in notes), notes)

    def test_pair_record_about_a_missing_subject_is_named_once(self):
        add_pair_record(self.store, "npc", "mara",
                        {"with": "npc/ghost", "claim": "co-present"})
        kill_record(self.store, self.root, self.backend, "ghost")
        problems = run_check(self.game)["problems"]
        named = [p for p in problems if "pair record about npc/ghost" in p]
        self.assertEqual(len(named), 1, problems)

    def test_sound_store_is_clean(self):
        add_link(self.store, "npc", "mara", "related", "npc/ghost")
        add_pair_record(self.store, "npc", "mara",
                        {"with": "npc/ghost", "claim": "co-present"})
        self.assertEqual(self.sweep(), ([], []))

    def test_graph_never_prints_none_for_a_missing_neighbour(self):
        add_link(self.store, "npc", "mara", "related", "npc/ghost")
        kill_record(self.store, self.root, self.backend, "ghost")
        code, out = run_cli("data", "graph", "--game", str(self.root), "npc/mara")
        self.assertEqual(code, 0)
        self.assertIn("missing subject ghost", out)
        self.assertNotIn("None/", out)

    # ---- the removal operation ---------------------------------------------

    def build_neighbourhood(self):
        self.store.create("npc", "Wren", "wren")
        add_link(self.store, "npc", "mara", "related", "npc/ghost")
        add_link(self.store, "npc", "ghost", "haunts", "npc/wren")
        add_pair_record(self.store, "npc", "mara",
                        {"with": "npc/ghost", "claim": "co-present"})
        add_link(self.store, "npc", "wren", "reports", "npc/mara",
                 about="npc/ghost")

    def soft_reasons(self, store: Store, subject_id: str) -> list[str]:
        doc = store.load(subject_id)
        return [f["reason"] for f in doc["dirty"]["soft"]]

    def test_remove_subject_takes_the_references_and_flags_neighbours(self):
        self.build_neighbourhood()
        report = remove_subject(self.store, "npc", "ghost")
        store = self.reopen()
        self.assertFalse(store.exists("ghost"))
        self.assertEqual(report["subject"]["id"], "ghost")
        # The inbound link and the pair record came off mara's record.
        mara = store.load("mara")
        self.assertEqual([l for l in mara["links"] if l.get("id") == "ghost"], [])
        self.assertEqual(mara.get("pair_records") or [], [])
        self.assertEqual(report["links_removed"],
                         [{"from": "npc/mara", "rel": "related", "to": "npc/ghost"}])
        self.assertEqual(report["pair_records_removed"],
                         [{"from": "npc/mara", "with": "npc/ghost",
                           "claim": "co-present"}])
        # Wren's link to mara stands; only its about came off.
        wren = store.load("wren")
        self.assertEqual(len(wren["links"]), 1)
        self.assertNotIn("about", wren["links"][0])
        self.assertEqual(report["about_cleared"],
                         [{"from": "npc/wren", "rel": "reports", "to": "mara"}])
        # Both former neighbours are flagged; the removal never refused.
        self.assertEqual(sorted(report["flagged"]), ["mara", "wren"])
        for nid in ("mara", "wren"):
            self.assertIn("linked ghost was removed", self.soft_reasons(store, nid))
        # The store the removal leaves behind is referentially clean.
        self.assertEqual(referential_problems(store), ([], []))

    def test_remove_subject_leaves_the_folder_and_names_it(self):
        folder = self.store.lay.subjects / "npc" / "ghost"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "art.png").write_bytes(b"png")
        report = remove_subject(self.store, "npc", "ghost")
        self.assertTrue((folder / "art.png").is_file())
        self.assertEqual(report["folder"], "subjects/npc/ghost")
        self.assertEqual(report["folder_files"], 1)

    def test_remove_a_subject_that_is_not_there_is_refused(self):
        with self.assertRaises(ValueError):
            remove_subject(self.store, "npc", "nobody")


class ReferentialFiles(Referential):
    backend = "files"


class BackendDelete(RootCase):
    def test_sqlite_removal_lands_in_the_change_record(self):
        self.root = template_game("Referential")
        game = load_game(self.root)
        store = Store(game, Layout.real(game))
        store.create("npc", "Ghost", "ghost")
        store.remove("ghost", by="the test")
        self.assertFalse(store.exists("ghost"))
        changes = [c for c in store.changes() if c["subject"] == "ghost"]
        self.assertTrue(any(c["lines"] == ["removed"] for c in changes), changes)
        self.assertTrue(any(c.get("by") == "the test" for c in changes), changes)

    def test_files_removal_takes_the_record_and_its_index_row(self):
        self.root = template_game("Referential", backend="files")
        game = load_game(self.root)
        store = Store(game, Layout.real(game))
        store.create("npc", "Ghost", "ghost")
        store.remove("ghost")
        self.assertFalse((store.lay.subjects / "npc" / "ghost.json").is_file())
        idx = json.loads((store.lay.subjects / "index.json").read_text())
        self.assertNotIn("ghost", [r["id"] for r in idx["subjects"]])


if __name__ == "__main__":
    unittest.main()
