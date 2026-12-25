"""Region patches (issue #2091): the declared region binds, the
precondition fails as stale, a refusal writes nothing, and the line
form's grammar is its shell safety — proven against a real shell and
against content chosen to break naive quoting."""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch as mock_patch

from PIL import Image

from depthdriver.cli.main import main
from depthdriver.imaging import imgio, regionpatch
from depthdriver.imaging.regionpatch import PatchRefused
from tests.helpers import REPO

ENV = {**os.environ, "PYTHONPATH": str(REPO)}

RED = (200, 40, 40, 255)
BLUE = (40, 80, 200, 255)
GREEN = (40, 160, 60, 255)


def picture():
    """64x64: the left half red, the right half blue."""
    im = Image.new("RGBA", (64, 64), BLUE)
    im.paste(Image.new("RGBA", (32, 64), RED), (0, 0))
    return im


LEFT = {"box": [0, 0, 32, 64]}


def run_cli(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(["img", *argv])
    return code, out.getvalue(), err.getvalue()


class Contract(unittest.TestCase):
    def test_fill_lands_inside_only_and_the_record_is_the_edit(self):
        out, record = regionpatch.apply_patch(picture(), {"id": "cloak-fill", "region": LEFT,
                                                          "ops": [{"op": "fill", "color": "28b446"}]})
        self.assertEqual(record["changed_inside"], 32 * 64)
        self.assertEqual(record["changed_outside"], 0)
        self.assertEqual(record["id"], "cloak-fill")
        self.assertEqual(out.getpixel((0, 0)), (40, 180, 70, 255))
        self.assertEqual(out.getpixel((63, 63)), BLUE)

    def test_the_input_picture_is_never_modified(self):
        im = picture()
        regionpatch.apply_patch(im, {"region": LEFT, "ops": [{"op": "fill", "color": "000000"}]})
        self.assertEqual(im.getpixel((0, 0)), RED)

    def test_record_replays_byte_exact(self):
        base = picture()
        _out, record = regionpatch.apply_patch(base, {"region": {"cell": [1, 0, 2, 1]},
                                                      "ops": [{"op": "fill", "color": "101010"}]})
        replay = {k: record[k] for k in ("id", "region", "expect", "ops")}
        out2, record2 = regionpatch.apply_patch(base, regionpatch.parse_record(json.dumps(replay)))
        self.assertEqual(out2.tobytes(), _out.tobytes())
        self.assertEqual(record2["changed_inside"], record["changed_inside"])

    def test_swap_uses_the_standing_recolour_inside_the_region(self):
        out, record = regionpatch.apply_patch(picture(), {"region": LEFT, "ops": [{"op": "swap", "from": "red", "to": "green"}]})
        self.assertEqual(record["changed_outside"], 0)
        self.assertGreater(record["changed_inside"], 0)
        self.assertEqual(out.getpixel((63, 0)), BLUE)

    def test_swap_of_a_colour_the_region_lacks_refuses(self):
        with self.assertRaises(PatchRefused) as cm:
            regionpatch.apply_patch(picture(), {"region": {"box": [32, 0, 32, 64]},
                                                "ops": [{"op": "swap", "from": "red", "to": "green"}]})
        self.assertEqual(cm.exception.code, "no-source-colour")

    def test_cell_and_part_addressing(self):
        im = picture()
        box = regionpatch.region_box({"cell": [1, 0, 2, 1]}, im.size)
        self.assertEqual(box, (32, 0, 64, 64))
        parts = {"cloak": [0, 0, 32, 64]}
        self.assertEqual(regionpatch.region_box({"part": "cloak"}, im.size, parts), (0, 0, 32, 64))
        with self.assertRaises(PatchRefused) as cm:
            regionpatch.region_box({"part": "hat"}, im.size, parts)
        self.assertEqual(cm.exception.code, "unknown-part")

    def test_a_region_outside_the_canvas_refuses_naming_the_canvas(self):
        with self.assertRaises(PatchRefused) as cm:
            regionpatch.apply_patch(picture(), {"region": {"box": [40, 0, 40, 64]},
                                                "ops": [{"op": "fill", "color": "000000"}]})
        self.assertEqual(cm.exception.code, "bad-region")
        self.assertIn("64x64", str(cm.exception))

    def test_copy_and_its_size_refusal(self):
        out, record = regionpatch.apply_patch(picture(), {"region": {"box": [32, 0, 32, 64]},
                                                          "ops": [{"op": "copy", "from": {"box": [0, 0, 32, 64]}}]})
        self.assertEqual(out.getpixel((40, 0)), RED)
        self.assertEqual(record["changed_outside"], 0)
        with self.assertRaises(PatchRefused) as cm:
            regionpatch.apply_patch(picture(), {"region": LEFT, "ops": [{"op": "copy", "from": {"box": [0, 0, 16, 64]}}]})
        self.assertEqual(cm.exception.code, "size-mismatch")


class Precondition(unittest.TestCase):
    def test_expect_round_trip_and_stale_refusal_with_corrected_form(self):
        im = picture()
        box = regionpatch.region_box(LEFT, im.size)
        good = regionpatch.region_hash(im, box)
        line = f"region:box=0x0x32x64;expect:{good};fill:color=000000"
        out, _record = regionpatch.apply_patch(im, regionpatch.parse_line(line))
        self.assertEqual(out.getpixel((0, 0)), (0, 0, 0, 255))
        stale = f"region:box=0x0x32x64;expect:{'0' * 12};fill:color=000000"
        with self.assertRaises(PatchRefused) as cm:
            regionpatch.apply_patch(im, regionpatch.parse_line(stale))
        self.assertEqual(cm.exception.code, "stale-base")
        self.assertIn(good, str(cm.exception))
        self.assertEqual(cm.exception.fix, f"region:box=0x0x32x64;expect:{good};fill:color=000000")

    def test_a_malformed_expect_refuses(self):
        with self.assertRaises(PatchRefused) as cm:
            regionpatch.apply_patch(picture(), {"region": LEFT, "expect": "soon",
                                                "ops": [{"op": "fill", "color": "000000"}]})
        self.assertEqual(cm.exception.code, "bad-expect")


class RefusalsByName(unittest.TestCase):
    def test_global_effects_refused_by_name_in_both_transports(self):
        for patch in ({"region": LEFT, "ops": [{"op": "fill", "color": "000000", "palette": "main"}]},
                      {"region": LEFT, "ops": [{"op": "palette", "set": "x"}]}):
            with self.assertRaises(PatchRefused) as cm:
                regionpatch.apply_patch(picture(), patch)
            self.assertEqual(cm.exception.code, "global-effect")
            self.assertIn("palette", str(cm.exception))
        with self.assertRaises(PatchRefused) as cm:
            regionpatch.parse_line("region:box=0x0x32x64;fill:color=000000,palette=main")
        self.assertEqual(cm.exception.code, "global-effect")

    def test_an_op_naming_its_own_region_is_an_escape(self):
        with self.assertRaises(PatchRefused) as cm:
            regionpatch.apply_patch(picture(), {"region": LEFT, "ops": [
                {"op": "fill", "color": "000000", "region": {"box": [32, 0, 32, 64]}}]})
        self.assertEqual(cm.exception.code, "region-escape")

    def test_unknown_op_and_region_first(self):
        with self.assertRaises(PatchRefused) as cm:
            regionpatch.parse_line("region:box=0x0x32x64;blur:amt=2")
        self.assertEqual(cm.exception.code, "unknown-op")
        with self.assertRaises(PatchRefused) as cm:
            regionpatch.parse_line("fill:color=000000;region:box=0x0x32x64")
        self.assertEqual(cm.exception.code, "bad-line")

    def test_stamp_in_the_line_form_points_at_stdin(self):
        with self.assertRaises(PatchRefused) as cm:
            regionpatch.parse_line("region:box=0x0x32x64;stamp:source=x.png")
        self.assertEqual(cm.exception.code, "line-form")
        self.assertIn("--patch-stdin", str(cm.exception))


class LineGrammar(unittest.TestCase):
    def test_the_alphabet_refuses_every_shell_active_character(self):
        for ch in ('"', "'", "$", "`", "\\", " ", "(", ")", "|", "&", "<", ">", "\t", "*", "?"):
            line = f"region:box=0x0x32x64;fill:color=00{ch}0000"
            with self.assertRaises(PatchRefused, msg=repr(ch)) as cm:
                regionpatch.parse_line(line)
            self.assertEqual(cm.exception.code, "shell-mangled", repr(ch))
            self.assertIn("--patch-stdin", str(cm.exception))

    def test_a_full_line_parses(self):
        patch = regionpatch.parse_line("region:cell=1x0x2x1;id:hat-swap;swap:from=red,to=blue")
        self.assertEqual(patch["region"], {"cell": [1, 0, 2, 1]})
        self.assertEqual(patch["id"], "hat-swap")
        self.assertEqual(patch["ops"], [{"op": "swap", "from": "red", "to": "blue"}])


class Cli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.img = self.dir / "pic.png"
        imgio.save(picture(), self.img)

    def test_hash_reading_then_apply_with_that_expect(self):
        code, out, _err = run_cli("patch", str(self.img), "--region", "box=0,0,32,64")
        self.assertEqual(code, 0)
        expect = [ln.split(": ", 1)[1] for ln in out.splitlines() if ln.startswith("expect:")][0]
        target = self.dir / "out.png"
        code, out, _err = run_cli("patch", str(self.img), "--patch",
                                  f"region:box=0x0x32x64;expect:{expect};fill:color=28b446",
                                  "--out", str(target))
        self.assertEqual(code, 0)
        self.assertIn("changed_outside: 0", out)
        self.assertEqual(imgio.load(target).getpixel((0, 0)), (40, 180, 70, 255))

    def test_a_refused_patch_writes_nothing_and_leaves_a_standing_output(self):
        target = self.dir / "out.png"
        target.write_bytes(b"standing bytes")
        code, _out, err = run_cli("patch", str(self.img), "--patch",
                                  "region:box=32x0x32x64;swap:from=red,to=green", "--out", str(target))
        self.assertEqual(code, 2)
        self.assertIn("no-source-colour", err)
        self.assertEqual(target.read_bytes(), b"standing bytes")

    def test_verify_counts_and_fails_on_an_outside_change(self):
        after = picture()
        after.paste(Image.new("RGBA", (4, 4), GREEN), (60, 60))
        after_path = self.dir / "after.png"
        imgio.save(after, after_path)
        code, out, _err = run_cli("patch", str(after_path), "--verify", str(self.img),
                                  "--region", "box=0,0,32,64")
        self.assertEqual(code, 1)
        self.assertIn("changed_outside: 16", out)
        self.assertIn("changed_inside: 0", out)

    def test_parts_file_addressing(self):
        parts = self.dir / "parts.json"
        parts.write_text(json.dumps({"cloak": "0,0,32,64"}), encoding="utf-8")
        target = self.dir / "out.png"
        code, _out, _err = run_cli("patch", str(self.img), "--parts", str(parts),
                                   "--patch", "region:part=cloak;fill:color=000000", "--out", str(target))
        self.assertEqual(code, 0)
        self.assertEqual(imgio.load(target).getpixel((0, 0)), (0, 0, 0, 255))


class ShellRoutes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.img = self.dir / "pic.png"
        imgio.save(picture(), self.img)
        self.runner = self.dir / "run_dd.py"
        self.runner.write_text("import sys\nfrom depthdriver.cli.main import main\nsys.exit(main(sys.argv[1:]))\n",
                               encoding="utf-8")

    def test_the_line_form_round_trips_through_a_real_shell_byte_exact(self):
        line = "region:box=0x0x32x64;fill:color=28b446"
        via_shell = self.dir / "shell.png"
        cmd = (f'PYTHONPATH={REPO} {sys.executable} {self.runner} img patch {self.img} '
               f'--patch "{line}" --out {via_shell}')
        done = subprocess.run(["sh", "-c", cmd], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        direct = self.dir / "direct.png"
        code, _out, _err = run_cli("patch", str(self.img), "--patch", line, "--out", str(direct))
        self.assertEqual(code, 0)
        self.assertEqual(via_shell.read_bytes(), direct.read_bytes())

    def test_menagerie_content_rides_stdin_as_data_and_nothing_executes(self):
        sentinel = self.dir / "pwned"
        nasty = self.dir / f"stamp $(touch {sentinel}) 'q' `x` ;&.png"
        imgio.save(Image.new("RGBA", (32, 64), GREEN), nasty)
        patch = {"id": "bed-stamp", "region": LEFT, "ops": [{"op": "stamp", "source": str(nasty)}]}
        target = self.dir / "out.png"
        done = subprocess.run([sys.executable, str(self.runner), "img", "patch", str(self.img),
                               "--patch-stdin", "--out", str(target)],
                              input=json.dumps(patch), capture_output=True, text=True, env=ENV)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertFalse(sentinel.exists())
        self.assertEqual(imgio.load(target).getpixel((0, 0)), GREEN)

    def test_a_mangled_line_refused_by_name_through_the_cli(self):
        target = self.dir / "out.png"
        done = subprocess.run([sys.executable, str(self.runner), "img", "patch", str(self.img),
                               "--patch", 'region:box=0x0x32x64;fill:color="red"', "--out", str(target)],
                              capture_output=True, text=True, env=ENV)
        self.assertEqual(done.returncode, 2)
        self.assertIn("shell-mangled", done.stderr)
        self.assertFalse(target.exists())

    def test_the_structured_form_from_a_file_and_stdin_agree(self):
        patch = {"region": LEFT, "ops": [{"op": "fill", "color": "28b446"}]}
        f = self.dir / "patch.json"
        f.write_text(json.dumps(patch), encoding="utf-8")
        a, b = self.dir / "a.png", self.dir / "b.png"
        code, _o, _e = run_cli("patch", str(self.img), "--patch-file", str(f), "--out", str(a))
        self.assertEqual(code, 0)
        with mock_patch.object(sys, "stdin", io.StringIO(json.dumps(patch))):
            code, _o, _e = run_cli("patch", str(self.img), "--patch-stdin", "--out", str(b))
        self.assertEqual(code, 0)
        self.assertEqual(a.read_bytes(), b.read_bytes())


class MoreOps(unittest.TestCase):
    """Issue #2308, piece 1: erase, mirror and shift stand admitted
    under the same contract — region-confined, validated whole
    before apply, counted in the audit."""

    def test_erase_clears_the_region_to_transparent_and_nothing_outside(self):
        out, record = regionpatch.apply_patch(picture(), {"region": LEFT, "ops": [{"op": "erase"}]})
        self.assertEqual(out.getpixel((0, 0)), (0, 0, 0, 0))
        self.assertEqual(out.getpixel((31, 63)), (0, 0, 0, 0))
        self.assertEqual(out.getpixel((63, 63)), BLUE)
        self.assertEqual(record["changed_inside"], 32 * 64)
        self.assertEqual(record["changed_outside"], 0)
        self.assertEqual(record["ops"], [{"op": "erase"}])

    def test_mirror_flips_the_region_left_right(self):
        im = Image.new("RGBA", (8, 2), (0, 0, 0, 0))
        im.putpixel((0, 0), RED)
        im.putpixel((7, 0), BLUE)
        out, record = regionpatch.apply_patch(im, {"region": {"box": [0, 0, 8, 2]}, "ops": [{"op": "mirror"}]})
        self.assertEqual(out.getpixel((7, 0)), RED)
        self.assertEqual(out.getpixel((0, 0)), BLUE)
        self.assertEqual(record["changed_outside"], 0)

    def test_shift_moves_pixels_inside_the_region_and_clears_what_is_vacated(self):
        im = Image.new("RGBA", (8, 2), (0, 0, 0, 0))
        im.putpixel((1, 0), RED)
        out, record = regionpatch.apply_patch(im, {"region": {"box": [0, 0, 8, 2]},
                                                   "ops": [{"op": "shift", "dx": 2, "dy": 1}]})
        self.assertEqual(out.getpixel((3, 1)), RED)
        self.assertEqual(out.getpixel((1, 0)), (0, 0, 0, 0))
        self.assertEqual(record["changed_outside"], 0)

    def test_shift_cuts_what_would_leave_the_region(self):
        im = Image.new("RGBA", (8, 2), (0, 0, 0, 0))
        im.putpixel((7, 0), RED)
        out, _record = regionpatch.apply_patch(im, {"region": {"box": [0, 0, 8, 2]},
                                                    "ops": [{"op": "shift", "dx": 2, "dy": 0}]})
        self.assertEqual(out.getpixel((7, 0)), (0, 0, 0, 0))

    def test_the_new_ops_validate_whole(self):
        for patch in (
            {"region": LEFT, "ops": [{"op": "erase", "color": "000000"}]},
            {"region": LEFT, "ops": [{"op": "mirror", "dx": 1}]},
            {"region": LEFT, "ops": [{"op": "shift", "dx": 1}]},
            {"region": LEFT, "ops": [{"op": "shift", "dx": 1.5, "dy": 0}]},
        ):
            with self.assertRaises(PatchRefused) as cm:
                regionpatch.apply_patch(picture(), patch)
            self.assertEqual(cm.exception.code, "bad-op", patch)

    def test_the_line_forms_parse(self):
        self.assertEqual(regionpatch.parse_line("region:box=0x0x32x64;erase:")["ops"], [{"op": "erase"}])
        self.assertEqual(regionpatch.parse_line("region:box=0x0x32x64;mirror:")["ops"], [{"op": "mirror"}])
        self.assertEqual(regionpatch.parse_line("region:box=0x0x32x64;shift:dx=2,dy=-1")["ops"],
                         [{"op": "shift", "dx": 2, "dy": -1}])
        with self.assertRaises(PatchRefused) as cm:
            regionpatch.parse_line("region:box=0x0x32x64;shift:dx=half,dy=0")
        self.assertEqual(cm.exception.code, "bad-op")


class StoreParts(unittest.TestCase):
    """Issue #2308, piece 2: part= resolves from the store's own
    records — a subject record's parts section, a parts facet, a
    top-level parts list, a cutout record's parts — beside the
    caller-supplied map, which keeps its form."""

    def test_a_subject_records_parts_section(self):
        doc = {"sections": {"parts": {"data": {"parts": [{"name": "cloak", "box": [0, 0, 32, 64]},
                                                         {"name": "hat", "box": "32,0,32,64"}]}}}}
        parts = regionpatch.parts_from_record(doc)
        self.assertEqual(parts, {"cloak": [0, 0, 32, 64], "hat": [32, 0, 32, 64]})
        self.assertEqual(regionpatch.region_box({"part": "hat"}, (64, 64), parts), (32, 0, 64, 64))

    def test_a_cutout_records_parts(self):
        doc = {"schema": "dd.cutout/1", "parts": [{"name": "arm", "file": "arm.png", "box": [4, 4, 10, 10]}]}
        self.assertEqual(regionpatch.parts_from_record(doc), {"arm": [4, 4, 10, 10]})

    def test_no_parts_declared_reads_none_and_a_misshapen_entry_refuses(self):
        self.assertIsNone(regionpatch.parts_from_record({"sections": {}}))
        self.assertIsNone(regionpatch.parts_from_record({"cloak": [0, 0, 32, 64]}))
        with self.assertRaises(PatchRefused) as cm:
            regionpatch.parts_from_record({"parts": [{"name": "cloak"}]})
        self.assertEqual(cm.exception.code, "bad-parts")


class StorePartsCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.img = self.dir / "pic.png"
        imgio.save(picture(), self.img)

    def test_the_cli_reads_parts_from_a_subject_record(self):
        record = self.dir / "subject.json"
        record.write_text(json.dumps({"sections": {"parts": {"data": {"parts": [{"name": "cloak", "box": [0, 0, 32, 64]}]}}}}),
                          encoding="utf-8")
        target = self.dir / "out.png"
        code, _out, _err = run_cli("patch", str(self.img), "--parts", str(record),
                                   "--patch", "region:part=cloak;erase:", "--out", str(target))
        self.assertEqual(code, 0)
        self.assertEqual(imgio.load(target).getpixel((0, 0)), (0, 0, 0, 0))
        self.assertEqual(imgio.load(target).getpixel((63, 63)), BLUE)


class StackSet(unittest.TestCase):
    """Issue #2308, piece 3: the state-set form — stacked patches as
    named state, each patch disableable or revertible by its id,
    rendered in order under the standing contract."""

    def stack(self):
        s = regionpatch.new_stack()
        s = regionpatch.stack_add(s, {"id": "darken", "region": LEFT, "ops": [{"op": "fill", "color": "000000"}]})
        s = regionpatch.stack_add(s, {"id": "clear", "region": {"box": [32, 0, 32, 64]}, "ops": [{"op": "erase"}]})
        return s

    def test_render_applies_the_enabled_patches_in_order(self):
        out, records = regionpatch.apply_stack(picture(), self.stack())
        self.assertEqual([r["id"] for r in records], ["darken", "clear"])
        self.assertEqual(out.getpixel((0, 0)), (0, 0, 0, 255))
        self.assertEqual(out.getpixel((63, 63)), (0, 0, 0, 0))
        self.assertTrue(all(r["changed_outside"] == 0 for r in records))

    def test_a_patch_reads_the_picture_the_patches_before_it_left(self):
        base = picture()
        first, _r = regionpatch.apply_patch(base, {"region": LEFT, "ops": [{"op": "fill", "color": "000000"}]})
        expect = regionpatch.region_hash(first, (0, 0, 32, 64))
        s = regionpatch.new_stack()
        s = regionpatch.stack_add(s, {"id": "one", "region": LEFT, "ops": [{"op": "fill", "color": "000000"}]})
        s = regionpatch.stack_add(s, {"id": "two", "region": LEFT, "expect": expect,
                                      "ops": [{"op": "fill", "color": "ffffff"}]})
        out, _records = regionpatch.apply_stack(base, s)
        self.assertEqual(out.getpixel((0, 0)), (255, 255, 255, 255))
        stale = regionpatch.stack_add(regionpatch.new_stack(),
                                      {"id": "two", "region": LEFT, "expect": expect,
                                       "ops": [{"op": "fill", "color": "ffffff"}]})
        with self.assertRaises(PatchRefused) as cm:
            regionpatch.apply_stack(base, stale)
        self.assertEqual(cm.exception.code, "stale-base")

    def test_disable_keeps_the_patch_and_skips_it_revert_removes_it(self):
        s = regionpatch.stack_set_enabled(self.stack(), "clear", False)
        out, records = regionpatch.apply_stack(picture(), s)
        self.assertEqual([r["id"] for r in records], ["darken"])
        self.assertEqual(out.getpixel((63, 63)), BLUE)
        self.assertEqual(len(s["patches"]), 2)
        s = regionpatch.stack_remove(s, "clear")
        self.assertEqual([e["patch"]["id"] for e in s["patches"]], ["darken"])
        with self.assertRaises(PatchRefused) as cm:
            regionpatch.stack_set_enabled(s, "clear", True)
        self.assertEqual(cm.exception.code, "unknown-patch")

    def test_a_patch_enters_only_under_an_id_and_names_stand_once(self):
        with self.assertRaises(PatchRefused) as cm:
            regionpatch.stack_add(regionpatch.new_stack(), {"region": LEFT, "ops": [{"op": "erase"}]})
        self.assertEqual(cm.exception.code, "bad-stack")
        with self.assertRaises(PatchRefused) as cm:
            regionpatch.stack_add(self.stack(), {"id": "darken", "region": LEFT, "ops": [{"op": "erase"}]})
        self.assertEqual(cm.exception.code, "bad-stack")

    def test_the_record_round_trips_and_a_foreign_record_refuses(self):
        s = regionpatch.load_stack(json.dumps(self.stack()))
        self.assertEqual([e["patch"]["id"] for e in s["patches"]], ["darken", "clear"])
        with self.assertRaises(PatchRefused) as cm:
            regionpatch.load_stack(json.dumps({"schema": "other/9", "patches": []}))
        self.assertEqual(cm.exception.code, "bad-stack")


class StackCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.img = self.dir / "pic.png"
        imgio.save(picture(), self.img)
        self.stack = self.dir / "stack.json"

    def test_add_render_disable_render(self):
        code, _o, _e = run_cli("patch", str(self.img), "--stack", str(self.stack), "--add",
                               "--patch", "region:box=0x0x32x64;id:darken;fill:color=000000")
        self.assertEqual(code, 0)
        self.assertTrue(self.stack.exists())
        target = self.dir / "out.png"
        code, _o, _e = run_cli("patch", str(self.img), "--stack", str(self.stack), "--out", str(target))
        self.assertEqual(code, 0)
        self.assertEqual(imgio.load(target).getpixel((0, 0)), (0, 0, 0, 255))
        code, _o, _e = run_cli("patch", str(self.img), "--stack", str(self.stack), "--disable", "darken")
        self.assertEqual(code, 0)
        code, _o, _e = run_cli("patch", str(self.img), "--stack", str(self.stack), "--out", str(target))
        self.assertEqual(code, 0)
        self.assertEqual(imgio.load(target).getpixel((0, 0)), RED)


if __name__ == "__main__":
    unittest.main()
