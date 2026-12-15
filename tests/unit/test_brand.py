"""Brand assets coverage (#2084): the declaration, the derivation, the prove check.

The fixture brand is a fixture — its content proves the mechanism, the
way the issue's acceptance asks: a project declares a brand, the tool
derives its lockups from the declaration alone, a surface built from the
derived files passes the check, and the same surface with a substituted
font, an off-token colour or a hand-made lockup fails it, named, with
the remedy. No test invents a product's real brand.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from depthdriver import brand  # noqa: E402

_FONT_DIRS = [Path("/usr/share/fonts/truetype/dejavu"),
              Path("/usr/share/fonts/truetype"),
              Path(sys.prefix) / "lib" / "python3.12" / "site-packages" / "matplotlib" / "mpl-data" / "fonts" / "ttf"]


def _find_font(name: str) -> Path | None:
    for folder in _FONT_DIRS:
        candidate = folder / name
        if candidate.is_file():
            return candidate
    return None


BOLD = _find_font("DejaVuSans-Bold.ttf")
REGULAR = _find_font("DejaVuSans.ttf")
SUBSTITUTE = _find_font("DejaVuSansMono.ttf")
FONTS_OK = all(p is not None for p in (BOLD, REGULAR, SUBSTITUTE))


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


DECLARATION = """\
schema: dd.brand/1
name: Fixture Product
wordmark:
  text: FIXTURE
  face: display
  weight: 700
  color: ink
  tracking: 0.04
mark:
  text: F
type:
  display: {file: fonts/Fixture-Bold.ttf, family: DejaVu Sans, weights: [700]}
  text: {file: fonts/Fixture-Regular.ttf, family: DejaVu Sans, weights: [400]}
lockups:
  forms: [horizontal, stacked, wordmark, mark]
  clear_space: 0.5
  min_height: 24
  heights: [48, 96]
tokens:
  colors: {ink: "#E8E6DF", accent: "#E8764A", ground: "#0A0A10"}
  spacing: {unit: 8}
  motion: {reveal: 0.45}
"""


@unittest.skipUnless(FONTS_OK, "needs the DejaVu faces on this machine")
class FixtureProject(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="dd-brand-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        (self.tmp / "fonts").mkdir()
        shutil.copy(BOLD, self.tmp / "fonts" / "Fixture-Bold.ttf")
        shutil.copy(REGULAR, self.tmp / "fonts" / "Fixture-Regular.ttf")
        (self.tmp / brand.FILE).write_text(DECLARATION, encoding="utf-8")

    def surface_from_manifest(self, manifest: dict) -> dict:
        return {"schema": brand.SURFACE_SCHEMA,
                "lockups": [{"file": row["file"], "sha256": row["sha256"]}
                            for row in manifest["lockups"][:2]],
                "fonts": [{"file": face["file"], "sha256": face["sha256"]}
                          for face in manifest["faces"].values()],
                "colors": ["#E8E6DF", "#E8764A"]}


class DeclarationTests(FixtureProject):
    def test_loads_and_resolves_faces(self) -> None:
        decl = brand.load_declaration(self.tmp)
        self.assertEqual(decl["name"], "Fixture Product")
        self.assertEqual(decl["wordmark_text"], "FIXTURE")
        self.assertEqual(decl["faces"]["display"]["family"], "DejaVu Sans")
        self.assertEqual(decl["faces"]["display"]["sha256"],
                         _sha(self.tmp / "fonts" / "Fixture-Bold.ttf"))
        self.assertEqual(decl["heights"], [48, 96])

    def test_face_outside_the_project_is_refused(self) -> None:
        text = DECLARATION.replace("fonts/Fixture-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
        (self.tmp / brand.FILE).write_text(text, encoding="utf-8")
        with self.assertRaises(brand.BrandError) as caught:
            brand.load_declaration(self.tmp)
        self.assertIn("outside the project", str(caught.exception))

    def test_face_the_project_does_not_carry_is_refused(self) -> None:
        text = DECLARATION.replace("fonts/Fixture-Bold.ttf", "fonts/Never-Chosen.ttf")
        (self.tmp / brand.FILE).write_text(text, encoding="utf-8")
        with self.assertRaises(brand.BrandError) as caught:
            brand.load_declaration(self.tmp)
        self.assertIn("not in the project", str(caught.exception))

    def test_declared_family_must_match_the_file(self) -> None:
        text = DECLARATION.replace("family: DejaVu Sans, weights: [700]",
                                    "family: Some Other Face, weights: [700]")
        (self.tmp / brand.FILE).write_text(text, encoding="utf-8")
        with self.assertRaises(brand.BrandError) as caught:
            brand.load_declaration(self.tmp)
        self.assertIn("must describe the file it carries", str(caught.exception))

    def test_mark_form_without_a_mark_is_refused(self) -> None:
        text = DECLARATION.replace("mark:\n  text: F\n", "")
        (self.tmp / brand.FILE).write_text(text, encoding="utf-8")
        with self.assertRaises(brand.BrandError) as caught:
            brand.load_declaration(self.tmp)
        self.assertIn("carries no mark", str(caught.exception))

    def test_missing_declaration_is_named_with_its_remedy(self) -> None:
        empty = Path(tempfile.mkdtemp(prefix="dd-brand-empty-"))
        self.addCleanup(shutil.rmtree, empty, True)
        with self.assertRaises(brand.BrandError) as caught:
            brand.load_declaration(empty)
        self.assertIn("no brand declaration", str(caught.exception))


class DerivationTests(FixtureProject):
    def test_derive_writes_every_form_at_every_height(self) -> None:
        manifest = brand.derive(self.tmp)
        self.assertEqual(len(manifest["lockups"]), 8)
        out = self.tmp / brand.OUT_DIR
        self.assertTrue((out / brand.MANIFEST_FILE).is_file())
        from PIL import Image

        for row in manifest["lockups"]:
            path = out / row["file"]
            self.assertTrue(path.is_file(), row["file"])
            self.assertEqual(row["sha256"], _sha(path))
            with Image.open(path) as img:
                img.load()
                self.assertGreater(img.width, 0)
        wordmark = next(r for r in manifest["lockups"]
                        if r["form"] == "wordmark" and r["height"] == 48)
        with Image.open(out / wordmark["file"]) as img:
            # the declared height plus clear space (0.5 of height) on both sides
            self.assertEqual(img.height, 48 + 2 * 24)

    def test_manifest_records_the_declaration_and_faces(self) -> None:
        manifest = brand.derive(self.tmp)
        decl = brand.load_declaration(self.tmp)
        self.assertEqual(manifest["declaration_sha256"], decl["declaration_sha256"])
        self.assertEqual(manifest["faces"]["text"]["sha256"],
                         _sha(self.tmp / "fonts" / "Fixture-Regular.ttf"))

    def test_stale_manifest_is_rederived(self) -> None:
        brand.derive(self.tmp)
        text = (self.tmp / brand.FILE).read_text(encoding="utf-8").replace("#E8764A", "#E8764B")
        (self.tmp / brand.FILE).write_text(text, encoding="utf-8")
        manifest = brand.load_manifest(self.tmp)
        self.assertEqual(manifest["declaration_sha256"],
                         brand.load_declaration(self.tmp)["declaration_sha256"])


class CheckTests(FixtureProject):
    def test_surface_built_from_derived_files_passes(self) -> None:
        manifest = brand.derive(self.tmp)
        self.assertEqual(brand.check_surface(self.tmp, self.surface_from_manifest(manifest)), [])

    def test_substituted_system_font_fails_as_claim_with_remedy(self) -> None:
        manifest = brand.derive(self.tmp)
        surface = self.surface_from_manifest(manifest)
        surface["fonts"] = [{"file": "DejaVuSansMono.ttf", "sha256": _sha(SUBSTITUTE)}]
        failures = brand.check_surface(self.tmp, surface)
        self.assertEqual(len(failures), 1)
        klass, message = failures[0]
        self.assertEqual(klass, "claim")
        self.assertIn("not a face the brand declares", message)
        self.assertIn("Remedy: render with a declared face file", message)

    def test_off_token_colour_fails_as_claim_naming_the_nearest_token(self) -> None:
        manifest = brand.derive(self.tmp)
        surface = self.surface_from_manifest(manifest)
        surface["colors"] = ["#E8E6DF", "#123456"]
        failures = brand.check_surface(self.tmp, surface)
        self.assertEqual(len(failures), 1)
        klass, message = failures[0]
        self.assertEqual(klass, "claim")
        self.assertIn("#123456 is not a brand token", message)
        self.assertIn("nearest is ground #0A0A10", message)

    def test_hand_made_lockup_fails_as_drift_with_remedy(self) -> None:
        from PIL import Image, ImageDraw, ImageFont

        manifest = brand.derive(self.tmp)
        handmade = self.tmp / "handmade.png"
        img = Image.new("RGBA", (300, 60), (0, 0, 0, 0))
        pen = ImageDraw.Draw(img)
        pen.text((4, 10), "FIXTURE", font=ImageFont.truetype(str(BOLD), 40),
                 fill=(232, 230, 223, 255))
        img.save(handmade)
        surface = self.surface_from_manifest(manifest)
        surface["lockups"] = [{"file": "handmade.png", "sha256": _sha(handmade)}]
        failures = brand.check_surface(self.tmp, surface)
        self.assertEqual(len(failures), 1)
        klass, message = failures[0]
        self.assertEqual(klass, "drift")
        self.assertIn("not a derived lockup", message)
        self.assertIn("dd brand derive", message)

    def test_unrecorded_surface_fails(self) -> None:
        failures = brand.check_surface(self.tmp, {"lockups": []})
        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0][0], "claim")


class GlyphCoverageTests(FixtureProject):
    """#2148: a surface passes only if the faces that render its text
    can draw every character in it — DejaVu covers the bracket pair
    the incident was about and lacks the CJK character used here as
    the uncovered instance."""

    def test_covered_text_passes(self) -> None:
        manifest = brand.derive(self.tmp)
        surface = self.surface_from_manifest(manifest)
        surface["texts"] = ["FIXTURE ⟨slot⟩ → ok",
                            {"text": "FIXTURE", "face": "display"}]
        self.assertEqual(brand.check_surface(self.tmp, surface), [])

    def test_uncovered_character_fails_as_claim_with_remedy(self) -> None:
        manifest = brand.derive(self.tmp)
        surface = self.surface_from_manifest(manifest)
        surface["texts"] = ["FIXTURE 中"]
        failures = brand.check_surface(self.tmp, surface)
        self.assertEqual(len(failures), 1)
        klass, message = failures[0]
        self.assertEqual(klass, "claim")
        self.assertIn("U+4E2D", message)
        self.assertIn("cannot draw", message)
        self.assertIn("Remedy: change the notation", message)

    def test_attributed_entry_is_judged_against_its_own_face(self) -> None:
        manifest = brand.derive(self.tmp)
        surface = self.surface_from_manifest(manifest)
        surface["texts"] = [{"text": "中", "face": "text"}]
        failures = brand.check_surface(self.tmp, surface)
        self.assertEqual(len(failures), 1)
        self.assertIn("face 'text'", failures[0][1])

    def test_entry_naming_an_undeclared_face_fails(self) -> None:
        manifest = brand.derive(self.tmp)
        surface = self.surface_from_manifest(manifest)
        surface["texts"] = [{"text": "FIXTURE", "face": "comic"}]
        failures = brand.check_surface(self.tmp, surface)
        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0][0], "claim")
        self.assertIn("does not declare", failures[0][1])

    def test_extra_texts_argument_is_judged(self) -> None:
        manifest = brand.derive(self.tmp)
        surface = self.surface_from_manifest(manifest)
        failures = brand.check_surface(self.tmp, surface, extra_texts=["中"])
        self.assertEqual(len(failures), 1)
        self.assertIn("U+4E2D", failures[0][1])

    def test_coverage_reads_the_font_file_itself(self) -> None:
        covered = brand._font_coverage(self.tmp / "fonts" / "Fixture-Regular.ttf")
        self.assertIn(ord("A"), covered)
        self.assertIn(0x27E8, covered)
        self.assertNotIn(0x4E2D, covered)


class CliTests(FixtureProject):
    def test_show_derive_check_round_trip(self) -> None:
        from depthdriver.cli.main import main

        self.assertEqual(main(["brand", "--game", str(self.tmp), "show"]), 0)
        self.assertEqual(main(["brand", "--game", str(self.tmp), "derive"]), 0)
        manifest = json.loads((self.tmp / brand.OUT_DIR / brand.MANIFEST_FILE)
                              .read_text(encoding="utf-8"))
        surface_path = self.tmp / "surface.json"
        surface_path.write_text(json.dumps(self.surface_from_manifest(manifest)),
                                encoding="utf-8")
        self.assertEqual(main(["brand", "--game", str(self.tmp), "check",
                               str(surface_path)]), 0)
        bad = self.surface_from_manifest(manifest)
        bad["colors"] = ["#000000"]
        surface_path.write_text(json.dumps(bad), encoding="utf-8")
        self.assertEqual(main(["brand", "--game", str(self.tmp), "check",
                               str(surface_path)]), 1)
        good = self.surface_from_manifest(manifest)
        surface_path.write_text(json.dumps(good), encoding="utf-8")
        self.assertEqual(main(["brand", "--game", str(self.tmp), "check",
                               str(surface_path), "--text", "FIXTURE ⟨slot⟩"]), 0)
        self.assertEqual(main(["brand", "--game", str(self.tmp), "check",
                               str(surface_path), "--text", "FIXTURE 中"]), 1)


if __name__ == "__main__":
    unittest.main()
