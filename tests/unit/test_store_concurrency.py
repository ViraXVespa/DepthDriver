"""The subject store's cross-process concurrency contract (issue #1947).

The Studio, the MCP server and the CLI are separate processes on one
store, and the store's contract for two writers at once — Vira's ruling
of 2026-12-13 — is: merge edits that touch different fields, refuse only
a true same-field conflict with a message telling the later writer to
reload, and never lose a change silently. These tests hold the contract
to the issue's evidence standard: two processes saving the same subject
from stale reads merge different-field edits and refuse a same-field
clash; two processes writing different subjects through the files
backend keep both index rows; temp files are unique per writer; SQLite
saves carry the revision check. The in-process tests run the same
contract through two Store instances on one game, on both backends.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import textwrap
import time
import unittest
from pathlib import Path

from depthdriver.config.load import load_game
from depthdriver.core.backends import FilesBackend, RevisionConflict, SqliteBackend
from depthdriver.core.store import Layout, Store
from tests.helpers import cleanup, fresh_game

REPO = Path(__file__).resolve().parents[2]

STORAGE_BLOCK = re.compile(r"# The fake game is a file-store game.*?backend = \"files\"\n", re.S)


def game_with(backend: str) -> Path:
    """A fresh fake game whose [storage] picks `backend`."""
    root = fresh_game()
    toml = root / "depthdriver.toml"
    text = toml.read_text(encoding="utf-8")
    text = text.replace('backend = "files"', f'backend = "{backend}"')
    toml.write_text(text, encoding="utf-8")
    return root


def store_on(root: Path) -> Store:
    game = load_game(root)
    return Store(game, Layout.real(game))


class ContractOnBothBackends(unittest.TestCase):
    """The merge/refuse contract, in-process, on each backend in turn."""

    def run_on(self, backend: str, body) -> None:
        root = game_with(backend)
        try:
            body(store_on(root), store_on(root), store_on(root))
        finally:
            cleanup(root)

    def test_revision_rises_with_each_save(self):
        def body(a: Store, b: Store, c: Store) -> None:
            doc = a.create("slime", "Green Slime")
            self.assertEqual(doc["rev"], 1)
            doc["name"] = "Greener Slime"
            a.save(doc)
            self.assertEqual(doc["rev"], 2)
            self.assertEqual(b.load("green-slime")["rev"], 2)
        for backend in ("files", "sqlite"):
            with self.subTest(backend=backend):
                self.run_on(backend, body)

    def test_a_record_written_before_revisions_saves_as_revision_1(self):
        def body(a: Store, b: Store, c: Store) -> None:
            doc = a.create("slime", "Old Slime")
            old = dict(a.backend.read("old-slime"))
            del old["rev"]
            a.backend.write(old)  # as a pre-revision writer left it
            fresh = b.load("old-slime")
            self.assertNotIn("rev", fresh)
            fresh["name"] = "Old Slime, Saved Again"
            b.save(fresh)
            self.assertEqual(fresh["rev"], 1)
            self.assertEqual(b.load("old-slime")["name"], "Old Slime, Saved Again")
        for backend in ("files", "sqlite"):
            with self.subTest(backend=backend):
                self.run_on(backend, body)

    def test_stale_save_merges_different_fields(self):
        def body(a: Store, b: Store, c: Store) -> None:
            a.create("slime", "Green Slime")
            mine = a.load("green-slime")
            theirs = b.load("green-slime")
            theirs["name"] = "Renamed By The Studio"
            b.save(theirs)
            mine["prompts"]["detail"] = "written by the agent"
            a.save(mine)
            # Both edits stand; neither overwrote the other.
            self.assertEqual(mine["name"], "Renamed By The Studio")
            self.assertEqual(mine["prompts"]["detail"], "written by the agent")
            self.assertEqual(mine["rev"], 3)
            stored = c.load("green-slime")
            self.assertEqual(stored["name"], "Renamed By The Studio")
            self.assertEqual(stored["prompts"]["detail"], "written by the agent")
        for backend in ("files", "sqlite"):
            with self.subTest(backend=backend):
                self.run_on(backend, body)

    def test_a_merge_carries_the_stored_creation_stamp(self):
        def body(a: Store, b: Store, c: Store) -> None:
            a.create("slime", "Green Slime", by="first-writer")
            mine = a.load("green-slime")
            theirs = b.load("green-slime")
            theirs["name"] = "Renamed By The Studio"
            b.save(theirs)
            # The stale writer's copy carries a false stamp; a merge is
            # not its route onto the record (issue #2547).
            mine["created"] = "1999-01-01T00:00:00+00:00"
            mine["created_by"] = "an-impostor"
            mine["prompts"]["detail"] = "written by the agent"
            a.save(mine)
            stored = c.load("green-slime")
            self.assertEqual(stored["created_by"], "first-writer")
            self.assertNotEqual(stored["created"], "1999-01-01T00:00:00+00:00")
            self.assertEqual(stored["prompts"]["detail"], "written by the agent")
        for backend in ("files", "sqlite"):
            with self.subTest(backend=backend):
                self.run_on(backend, body)

    def test_stale_save_same_field_is_refused_and_loses_nothing(self):
        def body(a: Store, b: Store, c: Store) -> None:
            a.create("slime", "Green Slime")
            mine = a.load("green-slime")
            theirs = b.load("green-slime")
            theirs["name"] = "The Studio's Name"
            b.save(theirs)
            mine["name"] = "The Agent's Name"
            with self.assertRaisesRegex(ValueError, "both writers changed name"):
                a.save(mine)
            with self.assertRaisesRegex(ValueError, "Reload"):
                a.save(mine)
            stored = c.load("green-slime")
            self.assertEqual(stored["name"], "The Studio's Name")
            self.assertEqual(stored["rev"], 2)
        for backend in ("files", "sqlite"):
            with self.subTest(backend=backend):
                self.run_on(backend, body)

    def test_stale_save_without_a_noted_base_is_refused(self):
        def body(a: Store, b: Store, c: Store) -> None:
            a.create("slime", "Green Slime")
            carried = a.load("green-slime")  # read by a; b never read it
            bump = c.load("green-slime")
            bump["name"] = "Moved Meanwhile"
            c.save(bump)
            carried["prompts"]["detail"] = "an edit from a stale copy"
            with self.assertRaisesRegex(ValueError, "changed since you read it"):
                b.save(carried)
            self.assertEqual(c.load("green-slime")["prompts"]["detail"], "")
        for backend in ("files", "sqlite"):
            with self.subTest(backend=backend):
                self.run_on(backend, body)

    def test_links_added_by_both_writers_merge(self):
        def body(a: Store, b: Store, c: Store) -> None:
            a.create("slime", "Green Slime")
            a.create("coin", "Penny")
            a.create("coin", "Nickel")
            mine = a.load("green-slime")
            theirs = b.load("green-slime")
            theirs["links"].append({"rel": "drops", "id": "penny"})
            b.save(theirs)
            mine["links"].append({"rel": "drops", "id": "nickel"})
            a.save(mine)
            links = {(link["rel"], link["id"]) for link in c.load("green-slime")["links"]}
            self.assertEqual(links, {("drops", "penny"), ("drops", "nickel")})
        for backend in ("files", "sqlite"):
            with self.subTest(backend=backend):
                self.run_on(backend, body)

    def test_save_many_refusal_leaves_the_batch_unwritten(self):
        def body(a: Store, b: Store, c: Store) -> None:
            a.create("slime", "First Slime", "first-slime")
            a.create("slime", "Second Slime", "second-slime")
            first = a.load("first-slime")
            second = a.load("second-slime")
            moved = b.load("second-slime")
            moved["name"] = "Second, Renamed"
            b.save(moved)
            first["prompts"]["detail"] = "a fresh edit that must not land alone"
            second["name"] = "Second, Clashing"
            with self.assertRaisesRegex(ValueError, "both writers changed name"):
                a.save_many([first, second])
            stored_first = c.load("first-slime")
            self.assertEqual(stored_first["prompts"]["detail"], "")
            self.assertEqual(stored_first["rev"], 1)
            self.assertEqual(c.load("second-slime")["name"], "Second, Renamed")
        for backend in ("files", "sqlite"):
            with self.subTest(backend=backend):
                self.run_on(backend, body)


class BackendRevisionCheck(unittest.TestCase):
    """The conditional write itself, at the backend's own face."""

    def test_files_backend_write_checks_the_revision(self):
        root = fresh_game()
        try:
            backend = FilesBackend(root / "subjects")
            doc = {"id": "gold", "type": "coin", "name": "Gold", "updated": "t0", "rev": 1}
            backend.write(doc, expect_rev=0)
            with self.assertRaises(RevisionConflict):
                backend.write(doc, expect_rev=0)
            doc = dict(doc, rev=2)
            backend.write(doc, expect_rev=1)
            self.assertEqual(backend.read("gold")["rev"], 2)
        finally:
            cleanup(root)

    def test_sqlite_backend_write_checks_the_revision(self):
        root = fresh_game()
        try:
            backend = SqliteBackend(root / "subjects.sqlite")
            doc = {"id": "gold", "type": "coin", "name": "Gold", "updated": "t0", "rev": 1}
            backend.write(doc, expect_rev=0)
            with self.assertRaises(RevisionConflict):
                backend.write(doc, expect_rev=0)
            doc = dict(doc, rev=2)
            backend.write(doc, expect_rev=1)
            self.assertEqual(backend.read("gold")["rev"], 2)
            backend.close()
        finally:
            cleanup(root)


CHILD = textwrap.dedent("""
    import json
    import sys
    import time
    from pathlib import Path

    repo, mode, game_root, barrier, tag, result = sys.argv[1:7]
    sys.path.insert(0, repo)
    barrier = Path(barrier)

    def settle(name, payload):
        Path(result).write_text(json.dumps(payload), encoding="utf-8")

    try:
        if mode == "write":
            from depthdriver.core.backends import _write
            target = Path(game_root)
            for n in range(40):
                _write(target, {"writer": tag, "n": n, "pad": "x" * 200})
            settle(tag, {"ok": True})
        else:
            from depthdriver.config.load import load_game
            from depthdriver.core.store import Layout, Store
            game = load_game(Path(game_root))
            store = Store(game, Layout.real(game))
            doc = None
            if mode == "edit":
                subject, field, value = sys.argv[7:10]
                doc = store.load(subject)
                node = doc
                parts = field.split(".")
                for part in parts[:-1]:
                    node = node[part]
                node[parts[-1]] = value
            barrier.joinpath(tag + ".ready").write_text("ready", encoding="utf-8")
            deadline = time.time() + 60
            while not barrier.joinpath("go").exists():
                if time.time() > deadline:
                    raise TimeoutError("the go signal never came")
                time.sleep(0.02)
            if mode == "edit":
                store.save(doc)
            else:  # create
                name, subject = sys.argv[7:9]
                store.create("slime", name, subject)
            settle(tag, {"ok": True})
    except Exception as exc:  # the refusal text is the evidence
        settle(tag, {"ok": False, "error": str(exc)})
""")


class TwoProcesses(unittest.TestCase):
    """The evidence standard's own shape: real processes, stale reads."""

    def run_children(self, root: Path, specs: list[list[str]]) -> list[dict]:
        """Run one child per spec, all released by one go signal after
        every child has read (or is ready to write). Each spec is the
        child's argument tail after the barrier dir and its tag."""
        work = Path(root).parent / "children"
        work.mkdir(exist_ok=True)
        script = work / "child.py"
        script.write_text(CHILD, encoding="utf-8")
        barrier = work / "barrier"
        barrier.mkdir(exist_ok=True)
        env = dict(os.environ, PYTHONPATH=str(REPO))
        procs = []
        for i, tail in enumerate(specs):
            tag = f"child{i}"
            result = work / f"{tag}.json"
            args = [sys.executable, str(script), str(REPO), tail[0], str(root),
                    str(barrier), tag, str(result)] + tail[1:]
            procs.append((tag, result, subprocess.Popen(args, env=env,
                                                         stdout=subprocess.PIPE,
                                                         stderr=subprocess.PIPE, text=True)))
        deadline = time.time() + 120
        while not all((barrier / f"child{i}.ready").exists() for i in range(len(specs))):
            if time.time() > deadline:
                raise TimeoutError("the children never became ready")
            if any(result.exists() for _, result, _ in procs):
                break  # a child already finished (the write mode has no barrier)
            time.sleep(0.05)
        (barrier / "go").write_text("go", encoding="utf-8")
        out = []
        for tag, result, proc in procs:
            proc.communicate(timeout=180)
            out.append(json.loads(result.read_text(encoding="utf-8")))
        return out

    def test_two_processes_merge_different_fields(self):
        for backend in ("files", "sqlite"):
            with self.subTest(backend=backend):
                root = game_with(backend)
                try:
                    store_on(root).create("slime", "Green Slime")
                    results = self.run_children(root, [
                        ["edit", "green-slime", "prompts.detail", "written by one process"],
                        ["edit", "green-slime", "name", "Renamed By The Other"],
                    ])
                    self.assertEqual([r["ok"] for r in results], [True, True], results)
                    stored = store_on(root).load("green-slime")
                    self.assertEqual(stored["prompts"]["detail"], "written by one process")
                    self.assertEqual(stored["name"], "Renamed By The Other")
                    self.assertEqual(stored["rev"], 3)
                finally:
                    cleanup(root)

    def test_two_processes_refuse_a_same_field_clash(self):
        for backend in ("files", "sqlite"):
            with self.subTest(backend=backend):
                root = game_with(backend)
                try:
                    store_on(root).create("slime", "Green Slime")
                    results = self.run_children(root, [
                        ["edit", "green-slime", "prompts.detail", "one writer's words"],
                        ["edit", "green-slime", "prompts.detail", "the other writer's words"],
                    ])
                    oks = sorted(r["ok"] for r in results)
                    self.assertEqual(oks, [False, True], results)
                    refusal = next(r for r in results if not r["ok"])
                    self.assertIn("both writers changed prompts.detail", refusal["error"])
                    self.assertIn("Reload", refusal["error"])
                    stored = store_on(root).load("green-slime")
                    self.assertIn(stored["prompts"]["detail"],
                                  ("one writer's words", "the other writer's words"))
                    self.assertEqual(stored["rev"], 2)
                finally:
                    cleanup(root)

    def test_two_processes_keep_both_index_rows_on_files(self):
        root = game_with("files")
        try:
            results = self.run_children(root, [
                ["create", "Alpha Slime", "alpha-slime"],
                ["create", "Beta Slime", "beta-slime"],
            ])
            self.assertEqual([r["ok"] for r in results], [True, True], results)
            store = store_on(root)
            ids = {row["id"] for row in store.list_subjects()}
            self.assertTrue({"alpha-slime", "beta-slime"} <= ids)
            subjects = Layout.real(load_game(root)).subjects
            self.assertTrue((subjects / "slime" / "alpha-slime.json").is_file())
            self.assertTrue((subjects / "slime" / "beta-slime.json").is_file())
        finally:
            cleanup(root)

    def test_two_processes_never_blend_a_shared_file(self):
        root = fresh_game()
        try:
            target = Path(root).parent / "shared.json"
            # The child's third argument is its target file in write mode.
            results = self.run_children(target, [
                ["write"], ["write"],
            ])
            self.assertEqual([r["ok"] for r in results], [True, True], results)
            doc = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(doc["n"], 39)  # one writer's whole last document
            self.assertEqual(doc["pad"], "x" * 200)
            leftovers = [p.name for p in target.parent.glob("*.tmp")]
            self.assertEqual(leftovers, [])
        finally:
            cleanup(root)


if __name__ == "__main__":
    unittest.main()
