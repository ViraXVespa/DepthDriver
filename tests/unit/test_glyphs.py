"""Controller button glyph sets (issue #264, docs/GLYPHS.md).

A glyph set is a dd.glyphs/1 pack: every canonical prompt identity is
either drawn (a programmatic drawing spec on a 96-unit grid) or declared
missing with the reason. These tests pin the refusal rules (unknown or
duplicated identity, an entry both drawn and missing, an undeclared
canonical identity, geometry off the grid), the shipped sets' coverage
(both complete, the two honest gaps exactly where the hardware says they
are), the renderer (transparent corners, the mark's colour present,
deterministic), and adoption into a fresh template game on both storage
backends — subjects created, `dd check` clean, and the export contract
carrying the glyph identity data.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import yaml
from PIL import Image

from depthdriver import glyphs
from depthdriver.config.load import load_game
from depthdriver.core.check import run_check
from depthdriver.core.store import Layout, Store
from depthdriver.data import write_data_export
from tests.helpers import REPO, cleanup, fresh_game

TEMPLATE = REPO / "depthdriver" / "templates" / "game"


def minimal_pack(**overrides) -> dict:
    pack = {"schema": glyphs.SCHEMA, "id": "test-set", "version": "1.0.0",
            "label": "Test set", "short": "Test",
            "glyphs": [{"id": ident, "name": ident, "missing": "no such button"}
                       for ident in glyphs.CANONICAL_IDS]}
    pack.update(overrides)
    return pack


def drawn(ident: str) -> dict:
    return {"id": ident, "name": ident,
            "draw": [{"shape": "circle", "cx": 48, "cy": 48, "r": 40, "fill": "#334455"}]}


class NormalizeTests(unittest.TestCase):
    def test_a_complete_pack_of_missing_entries_passes(self):
        pack = glyphs.normalize_set(minimal_pack())
        self.assertEqual(len(pack["glyphs"]), len(glyphs.CANONICAL_IDS))

    def test_unknown_identity_is_refused(self):
        pack = minimal_pack()
        pack["glyphs"][0] = {"id": "nonsense", "name": "x", "missing": "y"}
        with self.assertRaisesRegex(ValueError, "not a canonical button identity"):
            glyphs.normalize_set(pack)

    def test_duplicate_identity_is_refused(self):
        pack = minimal_pack()
        pack["glyphs"][1] = dict(pack["glyphs"][0])
        with self.assertRaisesRegex(ValueError, "declared twice"):
            glyphs.normalize_set(pack)

    def test_undeclared_identity_is_refused(self):
        pack = minimal_pack()
        pack["glyphs"] = pack["glyphs"][:-1]
        with self.assertRaisesRegex(ValueError, "does not declare every canonical"):
            glyphs.normalize_set(pack)

    def test_drawn_and_missing_is_refused(self):
        pack = minimal_pack()
        entry = drawn("face-bottom")
        entry["missing"] = "also missing"
        pack["glyphs"][0] = entry
        with self.assertRaisesRegex(ValueError, "not both, not neither"):
            glyphs.normalize_set(pack)

    def test_neither_drawn_nor_missing_is_refused(self):
        pack = minimal_pack()
        pack["glyphs"][0] = {"id": "face-bottom", "name": "x"}
        with self.assertRaisesRegex(ValueError, "not both, not neither"):
            glyphs.normalize_set(pack)

    def test_bad_shape_is_refused(self):
        pack = minimal_pack()
        entry = drawn("face-bottom")
        entry["draw"] = [{"shape": "squiggle", "cx": 1}]
        pack["glyphs"][0] = entry
        with self.assertRaisesRegex(ValueError, "is not one of"):
            glyphs.normalize_set(pack)

    def test_off_grid_shape_is_refused(self):
        pack = minimal_pack()
        entry = drawn("face-bottom")
        entry["draw"] = [{"shape": "circle", "cx": 400, "cy": 48, "r": 10, "fill": "#334455"}]
        pack["glyphs"][0] = entry
        with self.assertRaisesRegex(ValueError, "outside the 96-unit grid"):
            glyphs.normalize_set(pack)

    def test_bad_colour_is_refused(self):
        pack = minimal_pack()
        entry = drawn("face-bottom")
        entry["draw"] = [{"shape": "circle", "cx": 48, "cy": 48, "r": 10, "fill": "green"}]
        pack["glyphs"][0] = entry
        with self.assertRaisesRegex(ValueError, "not a hex colour"):
            glyphs.normalize_set(pack)

    def test_a_missing_geometry_number_is_refused(self):
        pack = minimal_pack()
        ident = pack["glyphs"][0]["id"]
        entry = drawn(ident)
        del entry["draw"][0]["r"]
        pack["glyphs"][0] = entry
        with self.assertRaisesRegex(ValueError, "needs a number for r"):
            glyphs.normalize_set(pack)
        entry["draw"][0]["r"] = 10
        entry["draw"][0]["cx"] = None
        with self.assertRaisesRegex(ValueError, "needs a number for cx"):
            glyphs.normalize_set(pack)

    def test_a_non_number_is_still_refused_as_a_type(self):
        pack = minimal_pack()
        ident = pack["glyphs"][0]["id"]
        entry = drawn(ident)
        entry["draw"][0]["r"] = "wide"
        pack["glyphs"][0] = entry
        with self.assertRaisesRegex(ValueError, "r must be a number"):
            glyphs.normalize_set(pack)

    def test_a_missing_geometry_number_is_listed_not_fatal(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            folder = root / "test-set"
            folder.mkdir()
            pack = minimal_pack()
            ident = pack["glyphs"][0]["id"]
            entry = drawn(ident)
            del entry["draw"][0]["cx"]
            pack["glyphs"][0] = entry
            (folder / glyphs.FILE).write_text(yaml.safe_dump(pack), encoding="utf-8")
            packs: list = []
            broken: list = []
            glyphs._scan(root, "game", "glyphs", set(), packs, broken)
            self.assertEqual(packs, [])
            self.assertEqual(len(broken), 1)
            self.assertIn("needs a number for cx", broken[0]["problem"])

    def test_bad_schema_is_refused(self):
        pack = minimal_pack()
        pack["schema"] = "dd.glyphs/99"
        with self.assertRaises(ValueError):
            glyphs.normalize_set(pack)


class GlyphsVersionSchema(unittest.TestCase):
    """#1414: a glyph pack's version carries the same pattern as
    scenario's and style's version (parity pinned in
    test_schema_parity.py); the glyphs copy was a bare string, so
    version: "v2" validated against it."""

    def doc(self, version):
        return {"schema": "dd.glyphs/1", "id": "pad", "version": version,
                "glyphs": [{"id": "face-bottom", "name": "A",
                            "draw": [{"op": "dot"}]}]}

    def test_a_dotted_version_is_accepted(self):
        from depthdriver.config.schema import validate
        self.assertEqual(validate(self.doc("1.2"), "glyphs"), [])

    def test_a_prefixed_version_is_refused(self):
        from depthdriver.config.schema import validate
        self.assertTrue(validate(self.doc("v2"), "glyphs"))


class ShippedSetTests(unittest.TestCase):
    def test_both_sets_are_found_and_complete(self):
        found = glyphs.list_sets()
        self.assertEqual(found["broken"], [])
        by_id = {p["id"]: glyphs.set_summary(p) for p in found["sets"]}
        self.assertEqual(set(by_id), {"playstation", "xbox"})
        for sid, row in by_id.items():
            self.assertEqual(len(row["drawn"]) + len(row["missing"]),
                             len(glyphs.CANONICAL_IDS), sid)

    def test_the_gaps_are_exactly_the_honest_ones(self):
        xbox = glyphs.set_summary(glyphs.resolve_set(None, "xbox"))
        playstation = glyphs.set_summary(glyphs.resolve_set(None, "playstation"))
        self.assertEqual(sorted(xbox["missing"]), ["touchpad"])
        self.assertEqual(sorted(playstation["missing"]), ["share"])

    def test_coverage_names_both_platforms_buttons(self):
        packs = glyphs.list_sets()["sets"]
        rows = glyphs.coverage(packs)
        self.assertEqual(rows["face-bottom"]["xbox"], "A button")
        self.assertEqual(rows["face-bottom"]["playstation"], "Cross button")
        self.assertEqual(rows["centre-left"]["playstation"], "Create button")
        self.assertEqual(rows["touchpad"]["xbox"], "missing")
        self.assertEqual(rows["share"]["playstation"], "missing")

    def test_every_set_records_its_sources(self):
        for sid in ("xbox", "playstation"):
            pack = glyphs.resolve_set(None, sid)
            self.assertTrue(pack["sources"], sid)
            self.assertTrue(all(s.get("governs") for s in pack["sources"]), sid)


class RenderTests(unittest.TestCase):
    def test_render_is_transparent_deterministic_and_coloured(self):
        pack = glyphs.resolve_set(None, "xbox")
        glyph = next(g for g in pack["glyphs"] if g["id"] == "face-bottom")
        first = glyphs.render_glyph(glyph, 128)
        second = glyphs.render_glyph(glyph, 128)
        self.assertEqual(first.tobytes(), second.tobytes())
        self.assertEqual(first.getpixel((0, 0))[3], 0)  # transparent corner
        colours = first.convert("RGB").getcolors(128 * 128) or []
        greens = [c for c in colours if c[1][1] > 140 and c[1][0] < 160 and c[1][2] < 90]
        self.assertTrue(greens, "the A button's green letter should be in the picture")

    def test_render_set_writes_every_drawn_glyph_and_a_sheet(self):
        pack = glyphs.resolve_set(None, "playstation")
        with tempfile.TemporaryDirectory() as tmp:
            files = glyphs.render_set(pack, Path(tmp))
            self.assertEqual(len(files), 21)
            for path in files:
                with Image.open(path) as im:
                    self.assertEqual(im.size, (256, 256))
                    self.assertEqual(im.mode, "RGBA")
            sheet = glyphs.contact_sheet(pack)
            self.assertGreater(sheet.width, 0)
            self.assertGreater(sheet.height, 0)


def template_game(backend: str):
    root = fresh_game(TEMPLATE)
    cfg = root / "depthdriver.toml"
    text = cfg.read_text(encoding="utf-8").replace("{name}", "Glyphs")
    if backend != "sqlite":
        text = text.replace('backend = "sqlite"', f'backend = "{backend}"')
    cfg.write_text(text, encoding="utf-8")
    return root


class AdoptTests(unittest.TestCase):
    def setUp(self):
        self.roots: list[Path] = []

    def tearDown(self):
        for root in self.roots:
            cleanup(root)

    def game(self, backend: str):
        root = template_game(backend)
        self.roots.append(root)
        return root

    def test_adopt_both_sets_check_clean_and_export(self):
        for backend in ("sqlite", "files"):
            with self.subTest(backend=backend):
                root = self.game(backend)
                game = load_game(root)
                store = Store(game, Layout.real(game))
                made_x = glyphs.adopt(game, store, glyphs.resolve_set(root, "xbox"))
                made_p = glyphs.adopt(game, store, glyphs.resolve_set(root, "playstation"))
                self.assertEqual(len(made_x["created"]), 21)
                self.assertEqual(len(made_p["created"]), 21)
                self.assertEqual(sorted(made_x["missing"]), ["touchpad"])
                again = glyphs.adopt(game, store, glyphs.resolve_set(root, "xbox"))
                self.assertEqual(again["created"], [])
                self.assertEqual(len(again["skipped"]), 21)

                doc = store.load("glyph-xbox-face-bottom")
                self.assertEqual(doc["type"], "ui")
                art = doc["sections"]["art"]["data"]["glyph"]
                self.assertEqual(art, {"set": "xbox", "set_version": "1.0.0",
                                       "identity": "face-bottom", "button": "A button",
                                       "position": "bottom"})
                kept = root / doc["studio"]["stills"][0]["path"]
                self.assertTrue(kept.is_file())
                self.assertEqual(doc["studio"]["approvals"][kept.relative_to(root).as_posix()]
                                 ["state"], "approved")

                write_data_export(store)  # dd check wants a current data export
                result = run_check(game, "test")
                self.assertTrue(result["ok"], result["problems"])

                exported = store.export("glyph-playstation-centre-left")
                self.assertEqual(exported["sections"]["art"]["data"]["glyph"]["button"],
                                 "Create button")
                self.assertTrue((store.lay.export / "ui"
                                 / "glyph-playstation-centre-left.json").is_file())

    def test_game_local_set_wins_over_the_builtin(self):
        root = self.game("sqlite")
        folder = root / "depthdriver" / "glyphs" / "xbox"
        folder.mkdir(parents=True)
        pack = minimal_pack(id="xbox", label="Game's own Xbox set")
        (folder / "glyphs.yaml").write_text(yaml.safe_dump(pack), encoding="utf-8")
        found = glyphs.resolve_set(root, "xbox")
        self.assertEqual(found["label"], "Game's own Xbox set")
        self.assertEqual(found["_source"], "game")


if __name__ == "__main__":
    unittest.main()
