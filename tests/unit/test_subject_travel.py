"""Single-subject travel (#1016): a subject exported from one game as a
bundle and imported into another — whole record, its pictures, the links
that can connect, and plain-words refusals for the ones that cannot.

The fixture is two copies of the minigame: the source holds a hero linked
to a slime and a coin; the target holds the slime only, so one link can
connect and the other cannot — the split the design decides at import.
"""
import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from depthdriver.cli.main import main
from depthdriver.config.load import load_game
from depthdriver.core.store import Layout, Store
from depthdriver.data import add_link, add_pair_record, add_ref
from depthdriver.data.travel import export_subject, import_subject
from tests.helpers import GameCase, cleanup, fresh_game

PIC = b"a picture, honestly"


def _store(root: Path) -> Store:
    game = load_game(root)
    return Store(game, Layout.real(game))


class TravelBase(GameCase):
    def setUp(self):
        super().setUp()
        self.a = _store(self.root)
        self.other_root = fresh_game()
        self.b = _store(self.other_root)
        self.a.create("hero", "Hero", "hero")
        self.a.create("slime", "Slime", "slime")
        self.a.create("coin", "Coin", "coin")
        doc = self.a.load("hero")
        doc["facets"]["lore"] = {"description": "A hero of the source realm."}
        doc["facets"]["tags"] = ["brave"]
        doc["project"] = "Source Realm"
        self.a.save(doc, propagate=False)
        add_link(self.a, "hero", "hero", "uses", "slime/slime")
        add_link(self.a, "hero", "hero", "uses", "coin/coin")
        add_pair_record(self.a, "hero", "hero", {"with": "slime/slime", "claim": "distinct"})
        add_pair_record(self.a, "hero", "hero", {"with": "coin/coin", "claim": "co-present"})
        pic = self.root.parent / "sheet.png"
        pic.write_bytes(PIC)
        add_ref(self.a, "hero", "hero", pic)
        self.b.create("slime", "Slime", "slime")
        self.bundle = self.root.parent / "hero.subject"

    def tearDown(self):
        cleanup(self.other_root)
        super().tearDown()

    def export(self):
        return export_subject(self.a, "hero", "hero", self.bundle)


class RoundTripTests(TravelBase):
    def test_the_subject_reads_back_whole(self):
        _out, report = self.export()
        self.assertEqual(report["files"], 1)
        landed = import_subject(self.b, self.bundle)
        doc = self.b.load("hero")
        self.assertEqual(doc["facets"]["lore"], {"description": "A hero of the source realm."})
        self.assertEqual(doc["facets"]["tags"], ["brave"])
        self.assertEqual(doc["project"], "Source Realm")
        self.assertEqual(landed["provenance"]["source_project"], "Source Realm")
        self.assertEqual(landed["provenance"]["source_subject_id"], "hero")
        pool = doc["refs"]["pool"]
        self.assertEqual(len(pool), 1)
        picture = self.b.lay.subjects.parent / pool[0]["path"]
        self.assertEqual(picture.read_bytes(), PIC)
        self.assertEqual(landed["files_landed"], [pool[0]["path"]])

    def test_links_split_at_the_border(self):
        self.export()
        landed = import_subject(self.b, self.bundle)
        doc = self.b.load("hero")
        self.assertEqual([(l["rel"], l["id"]) for l in doc["links"]], [("uses", "slime")])
        self.assertEqual([r["with"] for r in doc["pair_records"]], ["slime/slime"])
        self.assertEqual(landed["links_connected"], ["slime"])
        self.assertEqual(landed["links_not_connected"], [{"rel": "uses", "id": "coin"}])
        self.assertEqual(landed["pairs_connected"], ["slime/slime"])
        self.assertEqual(landed["pairs_not_connected"], ["coin/coin"])
        reasons = [f["reason"] for f in doc["dirty"]["soft"]]
        self.assertTrue(any("imported from Source Realm" in r for r in reasons))
        self.assertTrue(any("link to coin did not connect" in r for r in reasons))
        self.assertTrue(any("checked pair with coin/coin did not connect" in r for r in reasons))
        self.assertEqual(landed["flags_raised"], 3)

    def test_the_bundle_keeps_the_whole_record(self):
        self.export()
        envelope = json.loads((self.bundle / "bundle.json").read_text(encoding="utf-8"))
        self.assertEqual(envelope["schema"], "dd.subject-bundle/1")
        self.assertEqual(len(envelope["subject"]["links"]), 2)
        self.assertEqual(len(envelope["subject"]["pair_records"]), 2)
        self.assertEqual(envelope["files"][0]["bytes"], len(PIC))


class RefusalTests(TravelBase):
    def test_an_id_that_stands_refuses(self):
        self.export()
        import_subject(self.b, self.bundle)
        with self.assertRaises(ValueError) as caught:
            import_subject(self.b, self.bundle)
        self.assertIn("already stands", str(caught.exception))
        self.assertIn("hero", str(caught.exception))

    def test_a_file_with_different_bytes_refuses_and_writes_nothing(self):
        self.export()
        pool_path = self.a.load("hero")["refs"]["pool"][0]["path"]
        standing = self.b.lay.subjects.parent / pool_path
        standing.parent.mkdir(parents=True, exist_ok=True)
        standing.write_bytes(b"someone else's picture")
        with self.assertRaises(ValueError) as caught:
            import_subject(self.b, self.bundle)
        self.assertIn("different", str(caught.exception))
        self.assertFalse(self.b.exists("hero"))
        self.assertEqual(standing.read_bytes(), b"someone else's picture")

    def test_the_same_bytes_already_there_are_left_alone(self):
        self.export()
        pool_path = self.a.load("hero")["refs"]["pool"][0]["path"]
        standing = self.b.lay.subjects.parent / pool_path
        standing.parent.mkdir(parents=True, exist_ok=True)
        standing.write_bytes(PIC)
        landed = import_subject(self.b, self.bundle)
        self.assertEqual(landed["files_already_there"], [pool_path])
        self.assertEqual(landed["files_landed"], [])

    def test_a_tampered_bundle_file_refuses(self):
        self.export()
        travelled = next((self.bundle / "files").rglob("*.png"))
        travelled.write_bytes(b"tampered")
        with self.assertRaises(ValueError) as caught:
            import_subject(self.b, self.bundle)
        self.assertIn("does not match its manifest", str(caught.exception))
        self.assertFalse(self.b.exists("hero"))

    def test_a_bundle_file_outside_the_subjects_folder_refuses(self):
        self.export()
        envelope = json.loads((self.bundle / "bundle.json").read_text(encoding="utf-8"))
        envelope["files"][0]["path"] = "subjects/hero/other/evil.png"
        (self.bundle / "bundle.json").write_text(json.dumps(envelope), encoding="utf-8")
        with self.assertRaises(ValueError):
            import_subject(self.b, self.bundle)


class ExportReportTests(TravelBase):
    def test_a_pool_file_gone_from_disk_is_named_not_skipped(self):
        pool_path = self.a.load("hero")["refs"]["pool"][0]["path"]
        (self.a.lay.subjects.parent / pool_path).unlink()
        _out, report = self.export()
        self.assertEqual(report["missing"], [pool_path])
        self.assertEqual(report["files"], 0)


class CliTests(TravelBase):
    def test_the_cli_pair_carries_a_subject_between_games(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["data", "export-subject", "hero/hero", "--out", str(self.bundle),
                         "--game", str(self.root), "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue())["subject"], "hero/hero")
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["data", "import-subject", str(self.bundle),
                         "--game", str(self.other_root), "--json"])
        self.assertEqual(code, 0)
        landed = json.loads(out.getvalue())
        self.assertEqual(landed["links_connected"], ["slime"])
        self.assertEqual(self.b.load("hero")["name"], "Hero")


class ProvenanceFixedId(GameCase):
    """#1959: a bundle's provenance names the exporting project by its
    fixed id — a rename between two exports moves `source_game` (the
    display name) and leaves `source_project` standing."""

    def _store_with_id(self) -> Store:
        cfg = self.root / "depthdriver.toml"
        cfg.write_text(cfg.read_text(encoding="utf-8").replace(
            'name = "Minigame"', 'name = "Minigame"\nid = "minigame-fixed"'),
            encoding="utf-8")
        return _store(self.root)

    def _provenance(self, store: Store, out: Path) -> dict:
        export_subject(store, "hero", "hero", out)
        return json.loads((out / "bundle.json").read_text(encoding="utf-8"))["provenance"]

    def test_source_project_survives_a_rename(self):
        store = self._store_with_id()
        store.create("hero", "Hero", "hero")
        prov = self._provenance(store, self.root.parent / "hero.subject")
        self.assertEqual(prov["source_project"], "minigame-fixed")
        self.assertEqual(prov["source_game"], "Minigame")
        cfg = self.root / "depthdriver.toml"
        cfg.write_text(cfg.read_text(encoding="utf-8").replace(
            'name = "Minigame"', 'name = "Renamed"'), encoding="utf-8")
        prov = self._provenance(_store(self.root), self.root.parent / "hero2.subject")
        self.assertEqual(prov["source_project"], "minigame-fixed")
        self.assertEqual(prov["source_game"], "Renamed")


class BundleNamesPanelPictures(GameCase):
    """Issue #2531: the travel bundle names an approved panel picture
    it does not carry — gone under missing, standing in scratch under
    outside — instead of standing silent over named-but-absent art."""

    def setUp(self):
        super().setUp()
        self.store = _store(self.root)
        self.store.create("hero", "Hero", "hero")
        self.rel = "depthdriver/wip/gen/hero-panels/p1.webp"
        self.out = self.root.parent / "hero-pictures.subject"

    def _record_panel_picture(self, *, standing: bool) -> None:
        from depthdriver.core import pictures as picreg

        if standing:
            path = self.root / self.rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"panel-one")
        doc = self.store.load("hero")
        entry = picreg.add_picture(doc, {"file": self.rel, "step": "art",
                                         "route": "agent", "panel": "p1"})
        picreg.judge(doc, entry, "approved", by="test")
        self.store.save(doc, propagate=False)

    def test_a_panel_picture_standing_in_scratch_is_named_outside(self):
        self._record_panel_picture(standing=False)
        path = self.root / self.rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"panel-one")
        _out, report = export_subject(self.store, "hero", "hero", self.out)
        self.assertIn(self.rel, report["outside"])
        self.assertNotIn(self.rel, report["missing"])
        self.assertEqual(report["files"], 0)

    def test_a_panel_picture_that_is_gone_is_named_missing(self):
        self._record_panel_picture(standing=False)
        _out, report = export_subject(self.store, "hero", "hero", self.out)
        self.assertIn(self.rel, report["missing"])
        self.assertEqual(report["files"], 0)

    def test_a_kept_panel_picture_travels_unnamed(self):
        self._record_panel_picture(standing=True)
        out, report = export_subject(self.store, "hero", "hero", self.out)
        self.assertNotIn(self.rel, report["missing"])
        self.assertNotIn(self.rel, report["outside"])
        envelope = json.loads((out / "bundle.json").read_text(encoding="utf-8"))
        self.assertIn("subjects/hero/hero/p1.webp",
                      [row["path"] for row in envelope["files"]])


if __name__ == "__main__":
    unittest.main()
