"""The typesetting leg (issue #2895): a panel's lettering rows and
standing detail objects, declared as data, performed by the tooling
onto the panel's picture — deterministically.

The declarations (issues #2553, #2581) stood with exactly one
consumer, the film compile carrying them onto segments as data.
What stands proven here: the render performs the declarations (the
lettering stands on the picture where its placement says, a border
object draws its border, a format object fills a row's blanks, an
object of no performed kind is named in the account), the same
declarations over the same picture render byte for byte the same
picture, the leg refuses in plain words where a panel cannot
be typeset as it stands, and a lettering row whose declared
characters no standing face can render stands unperformed in
the account with its missing glyphs named (issue #3080) —
never drawn as placeholder boxes. A character the standing
face lacks renders in the CJK face where this machine has
taken its optional download (issue #3197), on the mono grid
beside the row's Latin; where it has not, the row refuses by
name and the account names the undownloaded face. The
with-face tests stand where the face stands downloaded on
the machine running them, through the product's own
DD_CJK_FACE_FILE override; the refusal tests stand in both
standings.
"""
from __future__ import annotations

import hashlib
import os
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from depthdriver.config.load import load_game
from depthdriver.core import pictures as picreg
from depthdriver.core.store import Layout, Store
from depthdriver.style import cjk_face
from depthdriver.style import typeset as typeset_mod
from depthdriver.style import typeset_render
from tests.helpers import RootCase, template_game

# The machine's own download standing, read clear of the test
# harness's DD_HOST_FILE (which points the host file into the
# repo, where no download ever stands).
_MACHINE_ENV = {k: v for k, v in os.environ.items()
                if k not in ("DD_HOST_FILE", "DD_CJK_FACE_FILE")}
_MACHINE_FACE = cjk_face.face_path(_MACHINE_ENV)
needs_cjk_face = unittest.skipUnless(
    _MACHINE_FACE.is_file(),
    "the CJK face stands downloaded on this machine "
    "(dd style fetch-face)")

PANELS = [
    {"id": "bins", "description": "A figure crouched by the refuse bins.",
     "cast": [], "player": "from-behind", "framing": "wide establishing shot"},
    {"id": "caught", "description": "The receptionist, arms folded.",
     "cast": [], "player": "over-shoulder", "framing": "close two-shot"},
]
LETTERING = [
    {"panel": "bins", "key": "date", "text": "2026/12/12",
     "face": "a mono register", "placement": "top-left"},
    {"panel": "bins", "key": "clock", "text": "07:32 AM",
     "face": "a mono register", "placement": "top-right"},
    {"panel": "bins", "key": "camera", "text": "CAMERA 01",
     "face": "a mono register", "placement": "low-right"},
    {"panel": "bins", "key": "word", "text": "DAWN",
     "weight": "black", "placement": "centred", "scale": 2,
     "hold": 1.5, "enter": "type-on", "exit": "fade"},
]
DETAILS = [
    {"name": "film border",
     "words": "A film-strip border on the long edges.",
     "panels": ["bins"]},
    {"name": "house emblem",
     "words": "The house emblem, standing over the scene.",
     "panels": ["bins"]},
]


def _png(path: Path, size=(640, 360)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, (30, 34, 48)).save(path)
    return path


class TypesetCase(RootCase):
    def setUp(self):
        self.root = template_game("Panel typeset")
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("story-scene", "Caught at the Bins",
                          "caught-at-the-bins")
        doc = self.store.load("caught-at-the-bins")
        doc["sections"]["panels"]["data"] = {
            "panels": PANELS, "lettering": LETTERING, "details": DETAILS}
        self.store.save(doc)
        self.doc = self.store.load("caught-at-the-bins")

    def approve_picture(self, panel: str) -> str:
        rel = f"wip/panels/{panel}.png"
        _png(self.root / rel)
        doc = self.store.load("caught-at-the-bins")
        picreg.add_picture(doc, {"file": rel, "state": "approved",
                                 "step": "panels", "panel": panel})
        self.store.save(doc)
        self.doc = self.store.load("caught-at-the-bins")
        return rel

    def typeset(self, panel: str = "bins", **kw) -> dict:
        return typeset_mod.typeset_panel(self.game, self.store, self.doc,
                                         "panels", panel, **kw)


class TheRender(TypesetCase):
    def test_the_lettering_stands_where_its_placement_says(self):
        self.approve_picture("bins")
        account = self.typeset()
        rows = {r["key"]: r for r in account["lettering"]}
        self.assertEqual(rows["date"]["placement"], "top-left")
        self.assertEqual(rows["clock"]["placement"], "top-right")
        self.assertEqual(rows["camera"]["placement"], "low-right")
        self.assertEqual(rows["date"]["face"], "mono")
        self.assertLess(rows["date"]["at"][0], 100)
        self.assertLess(rows["date"]["at"][1], 60)
        out = Image.open(self.root / account["output"])
        self.assertEqual(out.size, (640, 360))
        # The corner rows drew white ink where the bare picture is dark.
        x0, y0 = rows["date"]["at"]
        white = sum(1 for x in range(x0, x0 + 220) for y in range(y0, y0 + 40)
                    if out.getpixel((x, y)) == (255, 255, 255))
        self.assertGreater(white, 10)
        changed = sum(1 for x in range(0, 640, 7) for y in range(0, 360, 7)
                      if out.getpixel((x, y)) != (30, 34, 48))
        self.assertGreater(changed, 20)

    def test_the_account_carries_the_timing_for_the_film_leg(self):
        self.approve_picture("bins")
        rows = {r["key"]: r for r in self.typeset()["lettering"]}
        self.assertEqual(rows["word"]["enter"], "type-on")
        self.assertEqual(rows["word"]["hold"], 1.5)
        self.assertNotIn("enter", rows["date"])

    def test_the_border_is_drawn_and_the_emblem_is_named(self):
        self.approve_picture("bins")
        account = self.typeset()
        details = {d["name"]: d for d in account["details"]}
        self.assertEqual(details["film border"]["performed"], "border")
        self.assertEqual(details["film border"]["edges"], ["left", "right"])
        self.assertTrue(details["film border"]["sprockets"])
        self.assertIsNone(details["house emblem"]["performed"])
        out = Image.open(self.root / account["output"])
        self.assertEqual(out.getpixel((2, 2)), (12, 12, 12))

    def test_the_same_declarations_render_byte_for_byte(self):
        self.approve_picture("bins")
        first = self.typeset(out="wip/one.typeset.png")
        second = self.typeset(out="wip/two.typeset.png")
        digest = lambda rel: hashlib.sha256(
            (self.root / rel).read_bytes()).hexdigest()
        self.assertEqual(digest(first["output"]), digest(second["output"]))

    def test_a_format_object_fills_a_rows_blanks(self):
        doc = self.store.load("caught-at-the-bins")
        doc["sections"]["panels"]["data"]["details"] = [
            {"name": "caption face",
             "words": "Captions in a condensed face, low in the frame, "
                      "burned white."}]
        doc["sections"]["panels"]["data"]["lettering"] = [
            {"panel": "bins", "key": "line", "text": "LOWER THIRD"}]
        self.store.save(doc)
        self.doc = self.store.load("caught-at-the-bins")
        self.approve_picture("bins")
        account = self.typeset()
        row = account["lettering"][0]
        self.assertEqual(row["face"], "condensed")
        self.assertEqual(row["placement"], "low-centre")
        self.assertEqual(row["ink"], "white")
        details = {d["name"]: d for d in account["details"]}
        self.assertEqual(details["caption face"]["performed"], "format")


class TheGlyphRefusal(TypesetCase):
    """Issue #3080: a declared character the faces cannot render
    is refused by name in the account, never drawn as a
    placeholder box. Issue #3197: a character the standing face
    lacks renders in the downloaded CJK face where it stands,
    and refuses by name — the account naming the undownloaded
    face — where it does not."""

    def _with_channel_row(self):
        doc = self.store.load("caught-at-the-bins")
        doc["sections"]["panels"]["data"]["lettering"].append(
            {"panel": "bins", "key": "channel", "text": "通道01",
             "face": "a mono register", "placement": "low-left"})
        self.store.save(doc)
        self.doc = self.store.load("caught-at-the-bins")

    def _with_faceless_row(self):
        doc = self.store.load("caught-at-the-bins")
        doc["sections"]["panels"]["data"]["lettering"].append(
            {"panel": "bins", "key": "faceless", "text": "CAMERA \ue000",
             "face": "a mono register", "placement": "low-left"})
        self.store.save(doc)
        self.doc = self.store.load("caught-at-the-bins")

    @needs_cjk_face
    def test_the_cjk_row_renders_whole(self):
        self._with_channel_row()
        self.approve_picture("bins")
        with mock.patch.dict(
                os.environ,
                {"DD_CJK_FACE_FILE": str(_MACHINE_FACE)}):
            account = self.typeset()
        rows = {r["key"]: r for r in account["lettering"]}
        channel = rows["channel"]
        self.assertIn("at", channel)
        self.assertEqual(channel["cjk_face"],
                         "Noto Sans Mono CJK SC")
        self.assertEqual(channel["cjk_glyphs"],
                         ["通 (U+901A)", "道 (U+9053)"])
        self.assertNotIn("missing_glyphs", channel)
        # The glyphs stand on the picture: the channel row's
        # corner, bare dark before, now carries white ink.
        out = Image.open(self.root / account["output"])
        x0, y0 = channel["at"]
        white = sum(1 for x in range(x0, min(out.width, x0 + 200))
                    for y in range(y0, min(out.height, y0 + 40))
                    if out.getpixel((x, y)) == (255, 255, 255))
        self.assertGreater(white, 10)

    def test_the_cjk_row_refuses_where_the_face_is_not_downloaded(self):
        self._with_channel_row()
        self.approve_picture("bins")
        missing = self.root / "no-face-downloaded.otf"
        with mock.patch.dict(
                os.environ, {"DD_CJK_FACE_FILE": str(missing)}):
            account = self.typeset()
        rows = {r["key"]: r for r in account["lettering"]}
        channel = rows["channel"]
        self.assertIsNone(channel["performed"])
        self.assertEqual(channel["missing_glyphs"],
                         ["通 (U+901A)", "道 (U+9053)"])
        self.assertIn("not downloaded", channel["note"])
        self.assertIn("dd style fetch-face", channel["note"])
        self.assertIn("never drawn as a placeholder box",
                      channel["note"])
        self.assertNotIn("at", channel)
        # The rows the standing face can render still stand
        # performed.
        self.assertIn("at", rows["date"])
        self.assertIn("at", rows["camera"])

    def test_the_row_stands_unperformed_and_names_its_glyphs(self):
        self._with_faceless_row()
        self.approve_picture("bins")
        account = self.typeset()
        rows = {r["key"]: r for r in account["lettering"]}
        faceless = rows["faceless"]
        self.assertIsNone(faceless["performed"])
        self.assertEqual(faceless["missing_glyphs"],
                         ["\ue000 (U+E000)"])
        self.assertIn("never drawn as a placeholder box",
                      faceless["note"])
        self.assertNotIn("at", faceless)
        # The rows the faces can render still stand performed.
        self.assertIn("at", rows["date"])
        self.assertIn("at", rows["camera"])

    def test_the_refused_row_draws_nothing(self):
        self.approve_picture("bins")
        plain = self.typeset(out="wip/plain.typeset.png")
        self._with_faceless_row()
        refused = self.typeset(out="wip/refused.typeset.png")
        digest = lambda rel: hashlib.sha256(
            (self.root / rel).read_bytes()).hexdigest()
        self.assertEqual(digest(plain["output"]),
                         digest(refused["output"]))


class TheRefusals(TypesetCase):
    def test_a_panel_that_does_not_stand_refuses(self):
        with self.assertRaises(typeset_mod.TypesetError) as caught:
            self.typeset("doorway")
        self.assertIn("no panel called doorway", str(caught.exception))

    def test_a_panel_with_no_approved_picture_refuses(self):
        with self.assertRaises(typeset_mod.TypesetError) as caught:
            self.typeset("bins")
        self.assertIn("no approved picture", str(caught.exception))

    def test_a_panel_declaring_nothing_refuses(self):
        self.approve_picture("caught")
        with self.assertRaises(typeset_mod.TypesetError) as caught:
            self.typeset("caught")
        self.assertIn("nothing to typeset", str(caught.exception))


class TheReading(unittest.TestCase):
    """The render hand's word tables, read directly."""

    def test_the_faces(self):
        self.assertEqual(typeset_render._face("a mono register"), "mono")
        self.assertEqual(typeset_render._face("a teletype face"), "mono")
        self.assertEqual(typeset_render._face("a condensed grotesque"),
                         "condensed")
        self.assertEqual(typeset_render._face("a hand-lettered scrawl"),
                         "standing")

    def test_the_weights_and_inks(self):
        self.assertEqual(typeset_render._weight("black"), "black")
        self.assertEqual(typeset_render._weight("bold condensed"), "bold")
        self.assertEqual(typeset_render._weight(""), "standing")
        self.assertEqual(typeset_render._ink("burned white"), "white")
        self.assertEqual(typeset_render._ink("black ink"), "black")

    def test_the_placements(self):
        self.assertEqual(typeset_render._placement("top-left"),
                         ("top", "left", False))
        self.assertEqual(typeset_render._placement("low in the frame"),
                         ("low", "centre", False))
        self.assertEqual(typeset_render._placement("centred"),
                         ("centre", "centre", False))
        self.assertEqual(typeset_render._placement("full-frame"),
                         ("centre", "centre", True))
        self.assertEqual(typeset_render._placement(""),
                         ("centre", "centre", False))

    def test_the_missing_glyph_read(self):
        font = typeset_render._font(40)
        self.assertEqual(
            typeset_render._missing_glyphs("CAMERA 01", font), [])
        self.assertEqual(
            typeset_render._missing_glyphs("通道01", font),
            ["通", "道"])
        # A space renders blank — it draws nothing, not a box.
        self.assertEqual(
            typeset_render._missing_glyphs("A B", font), [])
        # The text's own order, each glyph named once.
        self.assertEqual(
            typeset_render._missing_glyphs("道通 道", font),
            ["道", "通"])

    def test_a_mono_line_is_fixed_advance(self):
        strip = typeset_render._line_strip("WW", 40, "mono", "standing",
                                           "white")
        one = typeset_render._line_strip("W", 40, "mono", "standing",
                                         "white")
        self.assertEqual(strip.width, 2 * one.width - 2)

    def test_the_unrenderable_read(self):
        # A character no standing face holds refuses by name in
        # either download standing, and the standing face's own
        # repertoire renders in both.
        self.assertEqual(
            typeset_render._unrenderable("CAMERA \ue000", 40),
            ["\ue000"])
        self.assertEqual(typeset_render._unrenderable("CAMERA 01", 40),
                         [])

    @needs_cjk_face
    def test_the_unrenderable_read_with_the_download(self):
        # The downloaded CJK face holds what the standing face
        # lacks.
        with mock.patch.dict(
                os.environ,
                {"DD_CJK_FACE_FILE": str(_MACHINE_FACE)}):
            self.assertEqual(
                typeset_render._unrenderable("通道01", 40), [])
            self.assertEqual(
                typeset_render._cjk_glyphs("通道01", 40),
                ["通", "道"])

    def test_the_unrenderable_read_without_the_download(self):
        # Without the download, the CJK glyphs are the refusal's
        # missing glyphs and no glyph is read as CJK-drawn.
        with mock.patch.dict(
                os.environ,
                {"DD_CJK_FACE_FILE": "/nonexistent/no-face.otf"}):
            self.assertEqual(
                typeset_render._unrenderable("通道01", 40),
                ["通", "道"])
            self.assertEqual(
                typeset_render._cjk_glyphs("通道01", 40), [])

    @needs_cjk_face
    def test_a_mono_cjk_line_keeps_its_grid(self):
        with mock.patch.dict(
                os.environ,
                {"DD_CJK_FACE_FILE": str(_MACHINE_FACE)}):
            self._the_grid_reads()

    def _the_grid_reads(self):
        one = typeset_render._line_strip("通", 100, "mono", "standing",
                                         "white")
        two = typeset_render._line_strip("通道", 100, "mono", "standing",
                                         "white")
        # Each CJK character takes the same full cell.
        self.assertEqual(two.width - one.width, one.width - 2)
        mixed = typeset_render._line_strip("A通", 100, "mono",
                                           "standing", "white")
        latin = typeset_render._line_strip("A", 100, "mono", "standing",
                                           "white")
        # The mixed row is the Latin cell and the CJK cell, summed.
        self.assertEqual(mixed.width,
                         (latin.width - 2) + (one.width - 2) + 2)
        # The glyphs stand as glyphs, not the missing-glyph box:
        # the clock row's strip differs from the same row drawn
        # with the box character in their place.
        clock = typeset_render._line_strip("14:06 PM 通道01", 100,
                                           "mono", "standing", "white")
        boxed = typeset_render._line_strip("14:06 PM \uffff\uffff01",
                                           100, "mono", "standing",
                                           "white")
        self.assertNotEqual(clock.tobytes(), boxed.tobytes())


if __name__ == "__main__":
    unittest.main()
