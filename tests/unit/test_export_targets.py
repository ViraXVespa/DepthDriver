"""The delivery-target seam and the send (issue #2313).

The design (design/output-targets.md) in code: a target is data the
send dispatches on, the project's [export] targets list names the
targets one send writes, the Godot target's documents are the export
contract's own, the plain-files target delivers the files the store
already has for the chosen areas behind its own check, and the store
subject records what was sent where. These tests are the primary
proof of each of those behaviours; the export contract's own tests
pin the Godot documents unchanged.
"""
import hashlib
import json
import unittest
from pathlib import Path

from depthdriver.config.load import load_game
from depthdriver.core import pictures as picreg
from depthdriver.core.store import Layout, Store
from depthdriver.export import targets as delivery
from tests.helpers import cleanup, fresh_game


def game_with_targets(names: list[str] | None) -> Path:
    """A fresh fake game whose [export] carries the given delivery
    list (None: no targets key at all)."""
    root = fresh_game()
    toml = root / "depthdriver.toml"
    text = toml.read_text(encoding="utf-8")
    if names is not None:
        listing = ", ".join(f'"{n}"' for n in names)
        text = text.replace("[export]\n", f"[export]\ntargets = [{listing}]\n", 1)
    toml.write_text(text, encoding="utf-8")
    return root


def open_store(root: Path) -> Store:
    game = load_game(root)
    return Store(game, Layout.real(game))


def put_file(root: Path, rel: str, data: bytes) -> str:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return rel


def seed_coin(store: Store, root: Path) -> str:
    """One coin with pictures in every standing that matters: an
    approved art picture standing on its kept copy, an approved stats
    picture, a rejected art picture, an approved picture with no step
    (no area), and an approved art picture whose file is gone."""
    store.create("coin", "Gold", "gold")
    doc = store.load("gold")
    put_file(root, "depthdriver/wip/gen/gold-front.png", b"front-as-generated")
    put_file(root, "depthdriver/subjects/coin/gold/gold-front.png", b"front-as-kept")
    put_file(root, "depthdriver/wip/gen/gold-stats.png", b"stats-picture")
    put_file(root, "depthdriver/wip/gen/gold-bad.png", b"rejected-picture")
    put_file(root, "depthdriver/wip/gen/gold-loose.png", b"no-area-picture")
    picreg.add_picture(doc, {"file": "depthdriver/wip/gen/gold-front.png", "cmd": "generate",
                             "step": "art", "state": "approved",
                             "kept": "depthdriver/subjects/coin/gold/gold-front.png"})
    picreg.add_picture(doc, {"file": "depthdriver/wip/gen/gold-stats.png", "cmd": "generate",
                             "step": "stats", "state": "approved"})
    picreg.add_picture(doc, {"file": "depthdriver/wip/gen/gold-bad.png", "cmd": "generate",
                             "step": "art", "state": "rejected"})
    picreg.add_picture(doc, {"file": "depthdriver/wip/gen/gold-loose.png", "cmd": "generate",
                             "state": "approved"})
    picreg.add_picture(doc, {"file": "depthdriver/wip/gen/gold-gone.png", "cmd": "generate",
                             "step": "art", "state": "approved"})
    store.save(doc, propagate=False)
    return "gold"


def delivery_folder(root: Path) -> Path:
    return root / "depthdriver" / "deliveries" / "coin" / "gold"


class OneSendBothTargets(unittest.TestCase):
    def setUp(self):
        self.root = game_with_targets(["godot", "plain-files"])
        self.addCleanup(cleanup, self.root)
        self.store = open_store(self.root)
        seed_coin(self.store, self.root)

    def test_one_send_writes_both_targets(self):
        (report,) = self.store.send(["gold"])
        self.assertEqual(report["sent"], ["godot", "plain-files"])
        self.assertEqual(report["failed"], [])
        # The Godot target: the subject document and its index row.
        doc_path = self.root / "export" / "coin" / "gold.json"
        self.assertTrue(doc_path.is_file())
        self.assertEqual(report["path"], str(doc_path))
        index = json.loads((self.root / "export" / "index.json").read_text(encoding="utf-8"))
        self.assertEqual([r["id"] for r in index["subjects"]], ["gold"])
        # The plain-files target: the folder and its manifest.
        folder = delivery_folder(self.root)
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["schema"], "dd.plain-files/1")
        self.assertEqual(manifest["subject"], "coin/gold")
        by_path = {row["path"]: row for row in manifest["files"]}
        self.assertEqual(sorted(by_path), ["gold-front.png", "gold-stats.png"])
        front = (folder / "gold-front.png").read_bytes()
        self.assertEqual(front, b"front-as-kept")  # the kept copy is the source
        self.assertEqual(by_path["gold-front.png"]["sha256"], hashlib.sha256(front).hexdigest())
        self.assertEqual(by_path["gold-front.png"]["bytes"], len(front))
        # The picture whose file is gone is named as missing, not delivered.
        self.assertEqual(manifest["missing"], ["depthdriver/wip/gen/gold-gone.png"])
        # The sent record: one entry per target that wrote, one stamp.
        record = self.store.load("gold")
        self.assertEqual([e["target"] for e in record["sent"]], ["godot", "plain-files"])
        self.assertEqual(len({e["at"] for e in record["sent"]}), 1)
        self.assertEqual(record["exported_at"], record["sent"][0]["at"])

class UnknownTargetRefused(unittest.TestCase):
    def test_an_unknown_name_refuses_before_anything_writes(self):
        root = game_with_targets(["godot", "carrier-pigeon"])
        self.addCleanup(cleanup, root)
        store = open_store(root)
        seed_coin(store, root)
        with self.assertRaises(ValueError) as caught:
            store.send(["gold"])
        self.assertIn("carrier-pigeon", str(caught.exception))
        self.assertFalse((root / "export" / "coin" / "gold.json").exists())
        self.assertFalse((root / "export" / "index.json").exists())
        self.assertFalse(delivery_folder(root).exists())


class FailingTargetIsNamed(unittest.TestCase):
    """A target is data: a target registered by the test alone joins
    the send, and its failure is named in plain words, left out of
    the sent record, and removes nothing the other target wrote."""

    def setUp(self):
        self.root = game_with_targets(["flaky", "godot"])
        self.addCleanup(cleanup, self.root)
        self.store = open_store(self.root)
        seed_coin(self.store, self.root)

        def boom(store, doc, areas, _prepared, stamp):
            raise ValueError("the flaky target burst, in plain words")

        delivery.TARGETS["flaky"] = delivery.Target(name="flaky", write=boom)
        self.addCleanup(delivery.TARGETS.pop, "flaky", None)

    def test_the_failure_is_named_and_the_send_still_writes(self):
        (report,) = self.store.send(["gold"])
        self.assertEqual(report["sent"], ["godot"])
        self.assertEqual(report["failed"],
                         [{"target": "flaky", "reason": "the flaky target burst, in plain words"}])
        self.assertTrue((self.root / "export" / "coin" / "gold.json").is_file())
        self.assertEqual([e["target"] for e in self.store.load("gold")["sent"]], ["godot"])


class PlainFilesCheckAndAtomicity(unittest.TestCase):
    def setUp(self):
        self.root = game_with_targets(["plain-files"])
        self.addCleanup(cleanup, self.root)
        self.store = open_store(self.root)
        seed_coin(self.store, self.root)

    def test_the_check_refuses_a_tampered_folder(self):
        target = delivery.TARGETS["plain-files"]
        doc = self.store.load("gold")
        outcome = target.write(self.store, doc, ["art", "stats"], None, "stamp")
        target.check(self.store, doc, ["art", "stats"], outcome)  # as written, it stands
        (outcome["folder"] / "gold-front.png").write_bytes(b"tampered")
        with self.assertRaises(ValueError):
            target.check(self.store, doc, ["art", "stats"], outcome)
        (outcome["folder"] / "gold-front.png").write_bytes(b"front-as-kept")
        (outcome["folder"] / "extra.png").write_bytes(b"uninvited")
        with self.assertRaises(ValueError):
            target.check(self.store, doc, ["art", "stats"], outcome)

    def test_a_failed_send_leaves_the_previous_delivery_standing(self):
        (report,) = self.store.send(["gold"])
        self.assertEqual(report["sent"], ["plain-files"])
        folder = delivery_folder(self.root)
        before = {p.relative_to(folder).as_posix(): p.read_bytes()
                  for p in folder.rglob("*") if p.is_file()}
        # A second send whose writer must fail: two approved art
        # pictures outside the subject folder sharing one file name,
        # with different bytes. The files are put down after the save:
        # approval keeps at save (issue #2531) would copy standing
        # files into the subject folder under distinct names, so the
        # collision is built from files that appear once the record
        # already stands — the delivery still refuses them.
        doc = self.store.load("gold")
        for rel in ("depthdriver/wip/a/dup.png", "depthdriver/wip/b/dup.png"):
            picreg.add_picture(doc, {"file": rel, "cmd": "generate",
                                     "step": "art", "state": "approved"})
        self.store.save(doc, propagate=False)
        put_file(self.root, "depthdriver/wip/a/dup.png", b"one")
        put_file(self.root, "depthdriver/wip/b/dup.png", b"two")
        (report,) = self.store.send(["gold"])
        self.assertEqual(report["sent"], [])
        self.assertEqual([f["target"] for f in report["failed"]], ["plain-files"])
        after = {p.relative_to(folder).as_posix(): p.read_bytes()
                 for p in folder.rglob("*") if p.is_file()}
        self.assertEqual(after, before)  # the first delivery stands whole


class PlainFilesCarriesAnchors(unittest.TestCase):
    """Issue #2323: the plain-files delivery is the export route that
    ships production pictures, so its manifest — the export record —
    carries each picture's anchors in the sidecar form (the registry
    entry's anchors object, verbatim), and names every delivered
    picture whose entry holds no anchors. The proof reads the
    delivered folder itself, never the registry."""

    ANCHORS = {"crown": {"x": 55.0, "y": 4, "basis": "the key-registration landmark read of this silhouette"},
               "sole": {"x": 55.0, "y": 199, "basis": "the key-registration landmark read of this silhouette"},
               "grip": {"absent": "no hand colour was named — a grip point is read "
                                  "from the figure's hand colour, and none was given"}}

    def setUp(self):
        self.root = game_with_targets(["plain-files"])
        self.addCleanup(cleanup, self.root)
        self.store = open_store(self.root)
        self.store.create("coin", "Gold", "gold")
        doc = self.store.load("gold")
        put_file(self.root, "depthdriver/subjects/coin/gold/gold-front.png", b"front-picture")
        put_file(self.root, "depthdriver/subjects/coin/gold/gold-back.png", b"back-picture")
        picreg.add_picture(doc, {"file": "depthdriver/subjects/coin/gold/gold-front.png",
                                 "cmd": "generate", "step": "art", "state": "approved",
                                 "anchors": self.ANCHORS})
        picreg.add_picture(doc, {"file": "depthdriver/subjects/coin/gold/gold-back.png",
                                 "cmd": "generate", "step": "art", "state": "approved"})
        self.store.save(doc, propagate=False)

    def test_the_manifest_carries_anchors_and_names_the_absent(self):
        (report,) = self.store.send(["gold"])
        self.assertEqual(report["sent"], ["plain-files"])
        folder = delivery_folder(self.root)
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        by_path = {row["path"]: row for row in manifest["files"]}
        self.assertEqual(sorted(by_path), ["gold-back.png", "gold-front.png"])
        # The anchors ride read back from the exported artefact itself:
        # the delivered manifest carries the registry's object verbatim,
        # its own per-anchor absence (the grip) named inside it.
        self.assertEqual(by_path["gold-front.png"]["anchors"], self.ANCHORS)
        # The picture whose entry holds no anchors is named as absent
        # in the export record, and carries no silently-empty row key.
        self.assertNotIn("anchors", by_path["gold-back.png"])
        self.assertEqual(manifest["anchors_absent"], ["gold-back.png"])
        # The sidecar form leaves the delivered pictures' bytes alone:
        # what shipped is the store's own file, hash-named as before.
        front = (folder / "gold-front.png").read_bytes()
        self.assertEqual(front, b"front-picture")
        self.assertEqual(by_path["gold-front.png"]["sha256"], hashlib.sha256(front).hexdigest())


class ExportWithoutGodot(unittest.TestCase):
    def test_export_refuses_when_the_list_names_no_godot_target(self):
        root = game_with_targets(["plain-files"])
        self.addCleanup(cleanup, root)
        store = open_store(root)
        seed_coin(store, root)
        with self.assertRaises(ValueError) as caught:
            store.export("gold")
        self.assertIn("does not name the godot target", str(caught.exception))
        self.assertEqual(store.export_many(["gold"]), [])
        # The send itself wrote the plain-files delivery.
        self.assertTrue(delivery_folder(root).is_dir())


if __name__ == "__main__":
    unittest.main()
