"""The showcase guard (tools/build_showcase.py).

The showroom page is generated from docs/FEATURES.md, the CLI parser, the
MCP registry, README.md and styles/; these tests hold the guard to that:
the committed page matches a fresh render, the floorplan places every
FEATURES row exactly once (and fails loudly when the sources drift from
it), every picture the page shows is a real file in the tree, and the
failure-honesty spotlight may only claim proved while its source rows
are proved.
"""
import importlib.util
import re
import unittest

from tests.helpers import REPO


def load_tool(name: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


showcase = load_tool("build_showcase")


class ShowcaseIsCurrent(unittest.TestCase):
    def test_committed_page_matches_its_sources(self):
        self.assertEqual(showcase.check(), 0)


class FloorplanCoverage(unittest.TestCase):
    def test_every_feature_is_placed_exactly_once(self):
        rows = showcase.features()
        placed = showcase.place_cards(rows)
        total = sum(len(cards) for cards in placed)
        self.assertEqual(total, len(rows))
        self.assertEqual(len(placed), 6)  # the six canonical creator situations

    def test_a_new_feature_row_fails_the_build(self):
        rows = showcase.features() + [
            {"emoji": "X", "text": "A feature nobody placed", "state": "works"}]
        with self.assertRaises(RuntimeError):
            showcase.place_cards(rows)

    def test_a_missing_feature_row_fails_the_build(self):
        rows = [r for r in showcase.features() if "Protect list" not in r["text"]]
        with self.assertRaises(RuntimeError):
            showcase.place_cards(rows)


class ExamplesAreReal(unittest.TestCase):
    def test_every_picture_on_the_page_is_a_real_file(self):
        page = showcase.render()
        srcs = re.findall(r'<img src="\.\./docs/media/([^"]+)"', page)
        self.assertTrue(srcs, "the page should show the maintained screenshots")
        for name in srcs:
            self.assertTrue((REPO / "docs" / "media" / name).is_file(), name)

    def test_awaiting_cards_claim_no_example(self):
        # The awaiting panel is the honest state for generation-phase
        # outputs (#523): it must be on the page, in plain words.
        page = showcase.render()
        self.assertIn("Example still to come", page)


class ClaimsDiscipline(unittest.TestCase):
    def test_shipping_packs_are_the_ones_in_styles(self):
        packs = showcase.style_packs()
        self.assertEqual([p["id"] for p in packs],
                         sorted(d.name for d in (REPO / "styles").iterdir() if d.is_dir()))
        page = showcase.render()
        for pack in packs:
            self.assertIn(pack["label"], page)
            self.assertIn(pack["id"], page)

    def test_spotlight_refuses_an_unproved_source(self):
        rows = showcase.features()
        for row in rows:
            if "Working / Broken marks" in row["text"]:
                row["state"] = "planned"
        with self.assertRaises(RuntimeError):
            showcase.spotlight_html(rows)

    def test_proof_words(self):
        self.assertEqual(showcase.proof("works")[:2], ("Proved", "proved"))
        chip, _css, detail = showcase.proof("works (16 GB measured; others untested)")
        self.assertEqual(chip, "Proved, with limits")
        self.assertIn("16 GB measured", detail)
        self.assertEqual(showcase.proof("planned")[0], "Planned")


if __name__ == "__main__":
    unittest.main()
