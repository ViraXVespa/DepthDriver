from tests.helpers import TempDirCase
"""The flat finish (the Hibit recipe as a style pack): majority-vote downscale,
lone-pixel cleanup, derived outline, shade steps, and the shipped flat-finish pack.

Synthetic pictures are built in-test: flat-art-like inputs with known regions, so
every step's result is known exactly. The recipe is adapted from agent-sprite-forge
(MIT, Copyright (c) 2026 0x0funky); see depthdriver/imaging/flatfinish.py.
"""
import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from depthdriver.config.load import load_game, set_style_pack
from depthdriver.core import chain
from depthdriver.imaging import flatfinish, palette as pal, sequence as seq
from depthdriver.style import packs

FIXTURE = Path("tests/fixtures/minigame")

RED = (200, 50, 50, 255)
BLUE = (40, 60, 200, 255)
CLEAR = (0, 0, 0, 0)


def picture(rows) -> Image.Image:
    return Image.fromarray(np.array(rows, dtype=np.uint8), "RGBA")


def flat_art(blocks=4, block=8) -> Image.Image:
    """A flat-art-like picture: each block x block region is one flat colour, with
    a minority of stray pixels of another colour inside some blocks."""
    arr = np.zeros((blocks * block, blocks * block, 4), dtype=np.uint8)
    for by in range(blocks):
        for bx in range(blocks):
            arr[by * block:(by + 1) * block, bx * block:(bx + 1) * block] = RED if (bx + by) % 2 == 0 else BLUE
    arr[2:5, 2:5] = BLUE  # 9 stray blue pixels inside a red block: red still wins 55 to 9
    return Image.fromarray(arr, "RGBA")


class TestMajorityVote(unittest.TestCase):
    def test_majority_wins_and_output_colours_are_a_subset(self):
        src = flat_art()
        out = flatfinish.majority_downscale(src, block=8)
        self.assertEqual(out.size, (4, 4))
        self.assertEqual(out.getpixel((0, 0)), RED)  # the stray blue pixels lose the vote
        self.assertEqual(out.getpixel((1, 0)), BLUE)
        src_colours = {tuple(c) for c in np.unique(np.array(src).reshape(-1, 4), axis=0)}
        out_colours = {tuple(c) for c in np.unique(np.array(out).reshape(-1, 4), axis=0)}
        self.assertTrue(out_colours <= src_colours, "a blended colour appeared")

    def test_no_blended_colours_from_a_mixed_block(self):
        arr = np.zeros((8, 8, 4), dtype=np.uint8)
        arr[:, :5] = (10, 20, 30, 255)
        arr[:, 5:] = (200, 210, 220, 255)
        out = flatfinish.majority_downscale(picture(arr), block=8)
        self.assertEqual(out.getpixel((0, 0)), (10, 20, 30, 255))  # 40 votes beat 24; no average

    def test_cell_under_coverage_is_transparent(self):
        arr = np.zeros((8, 8, 4), dtype=np.uint8)
        arr[:3] = RED  # 24 of 64 pixels covered: under the 45% coverage rule
        out = flatfinish.majority_downscale(picture(arr), block=8)
        self.assertEqual(out.getpixel((0, 0)), CLEAR)

    def test_to_sets_the_output_width(self):
        out = flatfinish.majority_downscale(flat_art(), to=2)
        self.assertEqual(out.size, (2, 2))


class TestCleanLonePixels(unittest.TestCase):
    def _with_centre(self, centre):
        arr = np.zeros((5, 5, 4), dtype=np.uint8)
        arr[:] = RED
        arr[2, 2] = centre
        return picture(arr)

    def test_low_contrast_lone_pixel_is_cleaned(self):
        out, n = flatfinish.clean_lone_pixels(self._with_centre((210, 55, 52, 255)))
        self.assertEqual(n, 1)
        self.assertEqual(out.getpixel((2, 2)), RED)

    def test_high_contrast_lone_pixel_is_spared(self):
        out, n = flatfinish.clean_lone_pixels(self._with_centre((255, 255, 0, 255)))
        self.assertEqual(n, 0)
        self.assertEqual(out.getpixel((2, 2)), (255, 255, 0, 255))  # a glint stays

    def test_high_contrast_pixel_interrupting_a_flat_field_is_cleaned(self):
        # A white pixel in the middle of a wide flat field is a stray,
        # not a glint: the field holds flat for pixels in every
        # direction around it, so its contrast does not spare it
        # (issue #1233 — the white pixel in the red square).
        arr = np.zeros((15, 15, 4), dtype=np.uint8)
        arr[:] = RED
        arr[7, 7] = (255, 255, 255, 255)
        out, n = flatfinish.clean_lone_pixels(picture(arr))
        self.assertEqual(n, 1)
        self.assertEqual(out.getpixel((7, 7)), RED)

    def test_lone_strays_lists_what_the_cleanup_would_repaint(self):
        arr = np.zeros((15, 15, 4), dtype=np.uint8)
        arr[:] = RED
        arr[7, 7] = (255, 255, 255, 255)
        self.assertEqual(flatfinish.lone_strays(picture(arr)), [(7, 7)])
        out, _ = flatfinish.clean_lone_pixels(picture(arr))
        self.assertEqual(flatfinish.lone_strays(out), [])

    def test_lone_strays_does_not_list_spared_detail(self):
        # The 5x5 glint: high-contrast, and the field around it is too
        # small to verify flat — detail, not a stray.
        self.assertEqual(flatfinish.lone_strays(self._with_centre((255, 255, 0, 255))), [])

    def test_a_pixel_whose_neighbours_agree_on_nothing_is_not_lone(self):
        arr = np.zeros((5, 5, 4), dtype=np.uint8)
        arr[:] = RED
        arr[1, 2] = BLUE
        arr[3, 2] = (40, 180, 60, 255)
        arr[2, 1] = (240, 200, 40, 255)
        arr[2, 3] = (160, 60, 200, 255)
        arr[2, 2] = (210, 55, 52, 255)  # four neighbours, four colours: a junction, not a lone pixel
        out, n = flatfinish.clean_lone_pixels(picture(arr))
        self.assertEqual(out.getpixel((2, 2)), (210, 55, 52, 255))


# --- The pre-#955 per-pixel lone-pixel rule, kept as the pinned reference ---
# clean_lone_pixels used to walk every pixel in Python and ask _lone_repaint
# about it. The walk is gone (it cost ~12 s on a 1280x720 frame); the rule
# below is that walk verbatim, and the vectorised pass must agree with it
# pixel for pixel on every fixture — that agreement is the fix's licence.

_REF_WEIGHTS = np.sqrt(np.array([0.30, 0.59, 0.11], dtype=np.float64))


def _ref_weighted_dist(a, b):
    return float(np.sqrt((((a - b) * _REF_WEIGHTS) ** 2).sum()))


def _ref_flat_field(rgb, opaque, y, x, colour, radius):
    h, w = opaque.shape
    if y - radius < 0 or x - radius < 0 or y + radius >= h or x + radius >= w:
        return False
    block = rgb[y - radius:y + radius + 1, x - radius:x + radius + 1]
    solid = opaque[y - radius:y + radius + 1, x - radius:x + radius + 1]
    if not solid.all():
        return False
    same = (block == colour).all(axis=-1)
    same[radius, radius] = True
    return bool(same.all())


def _ref_lone_repaint(rgb, opaque, y, x, spare_contrast, flat_radius):
    if not opaque[y, x] or not (opaque[y - 1, x] and opaque[y + 1, x] and opaque[y, x - 1] and opaque[y, x + 1]):
        return None
    neigh = [rgb[y - 1, x], rgb[y + 1, x], rgb[y, x - 1], rgb[y, x + 1]]
    own = rgb[y, x]
    if any((n == own).all() for n in neigh):
        return None
    counts = {}
    for n in neigh:
        counts[tuple(n)] = counts.get(tuple(n), 0) + 1
    best, best_n = max(counts.items(), key=lambda kv: kv[1])
    if best_n < 2:
        return None
    best_arr = np.array(best)
    if _ref_flat_field(rgb, opaque, y, x, best_arr, flat_radius):
        return best_arr
    if _ref_weighted_dist(own, best_arr) < spare_contrast:
        return best_arr
    return None


def _ref_clean(im, spare_contrast=90.0, alpha_min=128, passes=2, flat_radius=3):
    arr = np.array(im.convert("RGBA"))
    arr[arr[..., 3] == 0] = 0
    cleaned = 0
    for _ in range(max(1, passes)):
        rgb = arr[..., :3].astype(np.float64)
        opaque = arr[..., 3] >= alpha_min
        out = arr.copy()
        changed = 0
        h, w = opaque.shape
        for y in range(1, h - 1):
            for x in range(1, w - 1):
                best = _ref_lone_repaint(rgb, opaque, y, x, spare_contrast, flat_radius)
                if best is not None:
                    out[y, x, :3] = best
                    changed += 1
        arr = out
        cleaned += changed
        if not changed:
            break
    return Image.fromarray(arr, "RGBA"), cleaned


def _ref_strays(im, spare_contrast=90.0, alpha_min=128, flat_radius=3):
    arr = np.array(im.convert("RGBA"))
    arr[arr[..., 3] == 0] = 0
    rgb = arr[..., :3].astype(np.float64)
    opaque = arr[..., 3] >= alpha_min
    h, w = opaque.shape
    return [(x, y) for y in range(1, h - 1) for x in range(1, w - 1)
            if _ref_lone_repaint(rgb, opaque, y, x, spare_contrast, flat_radius) is not None]


def _messy_art(rng, h, w):
    """Flat fields, a worked texture patch, alpha holes and strays: every
    branch of the lone-pixel rule fires somewhere in this picture."""
    arr = np.zeros((h, w, 4), dtype=np.uint8)
    arr[:] = (180, 40, 40, 255)
    arr[:, : w // 2] = (40, 40, 180, 255)
    arr[h // 3: 2 * h // 3, w // 3: 2 * w // 3] = (40, 180, 60, 255)
    for _ in range(h * w // 60):  # strays, some spared, some cleaned
        y, x = rng.integers(0, h), rng.integers(0, w)
        arr[y, x] = tuple(rng.integers(0, 256, 3)) + (255,)
    for _ in range(h * w // 200):  # worked texture
        y, x = rng.integers(h // 3, 2 * h // 3), rng.integers(w // 3, 2 * w // 3)
        arr[y, x] = tuple(rng.integers(0, 256, 3)) + (255,)
    for _ in range(h * w // 300):  # alpha holes, some at the alpha_min edge
        y, x = rng.integers(0, h), rng.integers(0, w)
        arr[y, x, 3] = int(rng.choice([0, 1, 127, 128, 200]))
    return Image.fromarray(arr, "RGBA")


class TestCleanLonePixelsVectorised(unittest.TestCase):
    """Issue #955: the cleanup's per-pixel walk is vectorised; the outputs
    must stay byte-identical to the walk, which survives above as the
    reference these tests judge against."""

    def assert_clean_matches(self, im, **kw):
        got, got_n = flatfinish.clean_lone_pixels(im, **kw)
        want, want_n = _ref_clean(im, **kw)
        self.assertEqual(got_n, want_n)
        self.assertEqual(np.array(got).tobytes(), np.array(want).tobytes())
        self.assertEqual(flatfinish.lone_strays(im, **{k: v for k, v in kw.items() if k != "passes"}),
                         _ref_strays(im, **{k: v for k, v in kw.items() if k != "passes"}))

    def test_messy_art_at_several_sizes_and_parameters(self):
        rng = np.random.default_rng(955)
        for h, w in ((48, 64), (61, 47), (90, 120)):
            im = _messy_art(rng, h, w)
            self.assert_clean_matches(im)
            self.assert_clean_matches(im, spare_contrast=0.0)
            self.assert_clean_matches(im, spare_contrast=25.0, passes=1)
            self.assert_clean_matches(im, passes=3, flat_radius=1)
            self.assert_clean_matches(im, flat_radius=2)
            self.assert_clean_matches(im, alpha_min=200)

    def test_flat_radius_wider_than_the_picture(self):
        rng = np.random.default_rng(12)
        im = _messy_art(rng, 9, 11)
        self.assert_clean_matches(im, flat_radius=8)

    def test_tiny_and_clear_pictures(self):
        for size in ((1, 1), (2, 2), (3, 3), (1, 9), (9, 1)):
            im = Image.new("RGBA", size, (10, 20, 30, 255))
            self.assert_clean_matches(im)
        clear = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
        self.assert_clean_matches(clear)

    def test_two_two_neighbour_ties_take_the_first_colour_in_rule_order(self):
        # Up/down wear one colour, left/right another: the counts tie at
        # two, and the per-pixel rule's dict order (up first) decides.
        arr = np.zeros((7, 7, 4), dtype=np.uint8)
        arr[:] = (90, 90, 90, 255)
        arr[2, 3] = arr[4, 3] = (200, 0, 0, 255)
        arr[3, 2] = arr[3, 4] = (0, 0, 200, 255)
        arr[3, 3] = (205, 5, 5, 255)  # near the up/down colour, far from the other
        self.assert_clean_matches(picture(arr))

    def test_gameplay_scale_frame_cleans_fast(self):
        # The per-pixel walk measured ~12 s on this fixture's shape
        # (1280x720, issue #955); the vectorised pass must stay far
        # under the walk's time even on slow hardware.
        import time
        rng = np.random.default_rng(4)
        im = _messy_art(rng, 720, 1280)
        start = time.perf_counter()
        flatfinish.clean_lone_pixels(im)
        self.assertLess(time.perf_counter() - start, 10.0)


class TestOutline(unittest.TestCase):
    def test_outline_colour_is_dark_and_in_the_pictures_hue_family(self):
        arr = np.zeros((7, 7, 4), dtype=np.uint8)
        arr[2:5, 2:5] = RED
        colour = flatfinish.derive_outline_colour(picture(arr))
        self.assertLess(sum(colour), 200)  # very dark
        self.assertGreater(colour[0], colour[2])  # the red family's hue, not a fixed black

    def test_outline_ring_paints_clear_pixels_next_to_the_body(self):
        arr = np.zeros((7, 7, 4), dtype=np.uint8)
        arr[2:5, 2:5] = RED
        out, info = flatfinish.apply_outline(picture(arr))
        self.assertEqual(info["pixels"], 12)  # the ring around a 3x3 body
        self.assertEqual(out.getpixel((1, 2))[:3], flatfinish.derive_outline_colour(picture(arr)))
        self.assertEqual(out.getpixel((3, 3)), RED)  # the body itself is untouched
        self.assertEqual(out.getpixel((0, 0)), CLEAR)  # far clear pixels stay clear


class TestShadeSteps(unittest.TestCase):
    def test_steps_are_in_picture_colours_darker_and_lighter(self):
        arr = np.zeros((3, 3, 4), dtype=np.uint8)
        arr[:] = (150, 150, 150, 255)
        arr[0, 0] = (100, 100, 100, 255)
        arr[0, 1] = (200, 200, 200, 255)
        steps = flatfinish.shade_steps(picture(arr))
        self.assertEqual(steps["#969696"], {"darker": "#646464", "lighter": "#C8C8C8"})
        self.assertEqual(steps["#646464"]["darker"], "#646464")  # nothing darker: steps to itself
        self.assertEqual(steps["#C8C8C8"]["lighter"], "#C8C8C8")

    def test_shade_picture_repaints_colour_for_colour(self):
        arr = np.zeros((2, 2, 4), dtype=np.uint8)
        arr[:] = (150, 150, 150, 255)
        arr[0, 0] = (200, 200, 200, 255)
        out = flatfinish.shade_picture(picture(arr), which="lighter")
        self.assertEqual(out.getpixel((1, 1)), (200, 200, 200, 255))  # 150 takes its lighter step
        self.assertEqual(out.getpixel((0, 0)), (200, 200, 200, 255))  # 200 has no lighter step


class TestPalettePerSubject(unittest.TestCase):
    def test_one_palette_reused_across_a_subjects_pictures(self):
        """The subject's palette is learned once from its pictures together (the
        shared-palette builder), and both pictures snap to exactly that palette —
        the same source colour lands on the same palette colour in both."""
        a = np.zeros((4, 4, 4), dtype=np.uint8)
        a[:] = (198, 52, 48, 255)
        a[0, 0] = (40, 60, 200, 255)
        b = np.zeros((4, 4, 4), dtype=np.uint8)
        b[:] = (202, 48, 52, 255)  # the same red, a breath off, as a second picture would be
        b[0, 0] = (38, 62, 198, 255)
        frames = [picture(a), picture(b)]
        shared = seq.build_shared_palette(frames, 2)
        snapped = [pal.snap(f, shared) for f in frames]
        for out in snapped:
            used = {tuple(c) for c in np.unique(np.array(out).reshape(-1, 4), axis=0)}
            self.assertTrue(all(c[:3] in shared for c in used))
        self.assertEqual(snapped[0].getpixel((3, 3)), snapped[1].getpixel((3, 3)))  # the red agrees
        self.assertEqual(snapped[0].getpixel((0, 0)), snapped[1].getpixel((0, 0)))  # the blue agrees

    def test_snap_seq_holds_the_shared_palette_over_time(self):
        """Where a subject's pictures are a sequence, snap-seq with the shared
        palette holds a boundary pixel's colour instead of flickering."""
        base = np.zeros((3, 3, 4), dtype=np.uint8)
        base[:] = (200, 50, 50, 255)
        frames = []
        for drift in (0, 6, -6):
            arr = base.copy()
            arr[1, 1] = (140 + drift, 120, 120, 255)  # a pixel near a palette boundary
            frames.append(picture(arr))
        palette = [(200, 50, 50), (150, 110, 110), (120, 130, 130)]
        out, _stats = seq.snap_sequence(frames, palette, margin=0.05, mode="once")
        centres = [f.getpixel((1, 1)) for f in out]
        self.assertEqual(len(set(centres)), 1, f"the boundary pixel flickered: {centres}")


class TestFlatFinishPack(unittest.TestCase):
    def test_shipped_pack_loads_and_validates(self):
        found = packs.list_packs(FIXTURE)
        self.assertEqual(found["broken"], [])
        self.assertEqual([p["id"] for p in found["packs"]], ["flat-finish", "pixel-art"])
        pack = packs.resolve_pack(FIXTURE, "flat-finish@1")
        self.assertEqual(pack["label"], "Flat finish")
        self.assertEqual(pack["preview"], "crisp")
        self.assertEqual(packs.validate_pack(pack), [])
        # The guidance asks for flat art, never for pixel art.
        self.assertIn("flat", pack["prompt"].lower())
        self.assertIn("three tones per material", pack["prompt"])
        self.assertNotIn("pixel art", pack["prompt"].lower())

    def test_chain_assembles_in_order_via_chain_for(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "game"
            shutil.copytree(FIXTURE, root)
            set_style_pack(root, "flat-finish@1")
            # A palette, so the pack's palette-snap step is in the chain (its
            # no-palette skip is issue #1933, covered in test_packs.py).
            toml = (root / "depthdriver.toml").read_text(encoding="utf-8")
            (root / "depthdriver.toml").write_text(
                toml.replace('[style]\n', '[style]\npalette = "gamepal"\n', 1), encoding="utf-8")
            game = load_game(root)
            self.assertEqual(game.problems, [])
            steps = packs.chain_steps(game.pack, game, "slime")
            self.assertEqual([(s["stage"], s["step"]) for s in steps],
                             [("finish", "palette-snap"), ("finish", "majority-vote"),
                              ("finish", "lone-cleanup"), ("finish", "outline"), ("finish", "shade-steps")])
            self.assertEqual(steps[1]["params"]["to"], 64)  # the game's canvas, like pixel-art's
            finish = [s for s in chain.chain_for(game, "slime")["stages"] if s["id"] == "finish"][0]
            self.assertEqual([s["id"] for s in finish["steps"]],
                             ["pack:finish:palette-snap", "pack:finish:majority-vote",
                              "pack:finish:lone-cleanup", "pack:finish:outline",
                              "pack:finish:shade-steps", "export"])
            self.assertEqual(chain.check_chains(game), [])


class TestFinishActionsInTheStudio(TempDirCase):
    """The four finish steps are real actions: the real backend runs them
    deterministically, and practice mode fakes each one."""

    def setUp(self):
        super().setUp()
        self.root = Path(self.td.name) / "game"
        shutil.copytree(FIXTURE, self.root)
        self.game = load_game(self.root)

    def test_real_runners_and_practice_fakes(self):
        from depthdriver.core.jobs import Job
        from depthdriver.studio.backend import Backend
        from depthdriver.studio.sim import SimBackend

        arr = np.zeros((16, 16, 4), dtype=np.uint8)
        arr[:] = RED
        arr[:8, :8] = BLUE
        for backend, simulated in ((Backend(self.game), False), (SimBackend(self.game), True)):
            doc = backend.store.create("hero", "Finish test")
            src = backend.wip() / "gen" / "src.png"
            src.parent.mkdir(parents=True, exist_ok=True)
            picture(arr).save(src)
            rel = backend.rel(src)
            for cmd, args in (("majority-vote", {"image": rel, "to": 2}),
                              ("lone-cleanup", {"image": rel}),
                              ("outline", {"image": rel}),
                              ("shade-steps", {"image": rel})):
                job = Job(cmd, doc["id"], {}, gpu=False, simulated=simulated)
                job.step = "art"
                res = backend.body_for(cmd, doc["id"], args)(job)
                self.assertTrue(res["ok"], cmd)
                self.assertTrue(res["added"], cmd)
            if not simulated:
                job = Job("majority-vote", doc["id"], {}, gpu=False, simulated=False)
                job.step = "art"
                res = backend.body_for("majority-vote", doc["id"], {"image": rel, "to": 2})(job)
                self.assertEqual(res["size"], [2, 2])


if __name__ == "__main__":
    unittest.main()
