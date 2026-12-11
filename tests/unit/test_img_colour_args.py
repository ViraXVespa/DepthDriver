"""The imaging CLI's two colour parsers (issue #1127).

`depthdriver/imaging/cli.py` carried two different functions under one
name, `_colour_arg`: the anchors colour-spec parser (a class name, a
list of names, or a JSON HSV window) and the pose-variant RGB parser
(`#rrggbb` or `r,g,b`). The later definition shadowed the earlier, so
`dd img anchors` died in the RGB parser on every invocation — even
with no colour flags at all (`invalid literal for int() ... 'None'`,
the unset flag's None stringified). The parsers are now
`_colour_spec_arg` and `_rgb_arg`; these tests exercise BOTH tools'
colour flags through the real CLI parser so the shadowing class
cannot return silently, and pin each parser's contract apart from the
other's.
"""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from PIL import Image, ImageDraw

from tests.helpers import REPO  # noqa: F401  (sets DD_HOST_FILE)

from depthdriver.cli.main import main
from depthdriver.imaging import cli

SKIN = (200, 160, 120)      # the "tan" colour class
STEEL = (150, 160, 170)     # the "silver" colour class


def _figure(path):
    """A standing figure holding a steel prop, drawn like the anchors
    fixtures: skin head and hand, the hand outside the torso's span."""
    im = Image.new("RGB", (400, 400), (24, 18, 32))
    d = ImageDraw.Draw(im)
    d.rectangle([175, 60, 225, 120], fill=SKIN)          # head
    d.rectangle([150, 120, 250, 300], fill=(90, 40, 110))  # torso
    d.rectangle([150, 300, 195, 360], fill=(50, 50, 60))   # legs
    d.rectangle([205, 300, 250, 360], fill=(50, 50, 60))
    d.rectangle([260, 180, 290, 215], fill=SKIN)         # hand
    d.rectangle([240, 190, 345, 205], fill=STEEL)        # the held bar
    d.rectangle([320, 175, 360, 225], fill=STEEL)        # its head
    im.save(path)
    return str(path)


def run(*argv):
    out = io.StringIO()
    with redirect_stdout(out):
        code = main(list(argv))
    return code, out.getvalue()


class ParserContracts(unittest.TestCase):
    def test_the_two_parsers_are_distinct_functions(self):
        self.assertIsNot(cli._colour_spec_arg, cli._rgb_arg)

    def test_spec_parser_contract(self):
        self.assertIsNone(cli._colour_spec_arg(None))
        self.assertEqual(cli._colour_spec_arg("tan"), "tan")
        self.assertEqual(cli._colour_spec_arg("tan,silver"), ["tan", "silver"])
        self.assertEqual(cli._colour_spec_arg('["tan", "silver"]'),
                         ["tan", "silver"])
        window = {"hue": [[16, 52]], "sat": [0.22, 0.78], "val": [0.32, 0.88]}
        self.assertEqual(cli._colour_spec_arg(json.dumps(window)), window)

    def test_rgb_parser_contract(self):
        self.assertEqual(cli._rgb_arg("#96a0aa"), STEEL)
        self.assertEqual(cli._rgb_arg("150,160,170"), STEEL)
        with self.assertRaises(ValueError):
            cli._rgb_arg("tan")
        with self.assertRaises(ValueError):
            cli._rgb_arg("1,2")


class AnchorsColourFlagsThroughTheCli(unittest.TestCase):
    """Every form died before the fix: no flags (the None), a class
    name, a JSON window. Each must now reach the anchors read."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.fig = _figure(Path(tmp.name) / "fig.png")

    def test_no_colour_flags(self):
        code, out = run("img", "anchors", self.fig, "--json")
        self.assertEqual(code, 0, out)
        self.assertTrue(json.loads(out)["ok"])

    def test_class_names(self):
        code, out = run("img", "anchors", self.fig,
                        "--skin", "tan", "--prop", "silver", "--json")
        self.assertEqual(code, 0, out)
        anchors = json.loads(out)["keys"][0]["anchors"]
        self.assertNotIn("absent", anchors["grip"])
        self.assertNotIn("absent", anchors["contact"])

    def test_json_hsv_window(self):
        window = json.dumps({"hue": [[16, 52]], "sat": [0.22, 0.78],
                             "val": [0.32, 0.88]})
        code, out = run("img", "anchors", self.fig,
                        "--skin", window, "--prop", "silver", "--json")
        self.assertEqual(code, 0, out)
        anchors = json.loads(out)["keys"][0]["anchors"]
        self.assertNotIn("absent", anchors["grip"])


class PoseVariantColourFlagsThroughTheCli(unittest.TestCase):
    """The pose-variant side held the surviving definition and worked;
    its flags must keep parsing as RGB tuples after the rename —
    through the CLI and through the chain op that imports the parser."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.fig = _figure(Path(tmp.name) / "fig.png")

    def test_hex_and_comma_forms(self):
        for head in ("#96a0aa", "150,160,170"):
            code, out = run("img", "pose-variant", self.fig, self.fig,
                            "--prop-head", head)
            self.assertEqual(code, 0, f"{head}: {out}")

    def test_chain_op_import_resolves_to_the_rgb_parser(self):
        import inspect

        from depthdriver.ops import builtin

        src = inspect.getsource(builtin._pose_variant)
        self.assertIn("_rgb_arg", src)
        self.assertNotIn("_colour_arg", src)


if __name__ == "__main__":
    unittest.main()
