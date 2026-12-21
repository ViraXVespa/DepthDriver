"""Ops: the registry, chains and presets, recipe `ops`, review `prepare`, and third-party loading (off by default)."""
import io
import json
import tempfile
import textwrap
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import yaml
from PIL import Image, ImageDraw

from depthdriver import ops
from depthdriver.cli.main import main
from depthdriver.config.load import load_game, set_style_pack
from depthdriver.config.schema import validate
from depthdriver.core import catalog
from depthdriver.mesh import glb
from depthdriver.ops import chains, core, plugins
from tests.helpers import cleanup, fresh_game
from tests.unit.test_mesh import join, strip


def figure() -> Image.Image:
    im = Image.new("RGBA", (80, 80), (0, 0, 0, 0))
    ImageDraw.Draw(im).rectangle((20, 10, 50, 70), fill=(240, 240, 240, 255))
    return im


def cli(*argv, expect=0):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(list(argv))
    assert code == expect, (argv, code, out.getvalue(), err.getvalue())
    return out.getvalue()


class GameCase(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        self.addCleanup(cleanup, self.root)

    def write(self, rel: str, text: str) -> Path:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(text), encoding="utf-8")
        return p

    def game(self):
        return load_game(self.root)


class Registry(unittest.TestCase):
    def test_every_built_in_op_is_described(self):
        reg = core.builtin_ops()
        self.assertGreaterEqual(len(reg), 49)
        for op in reg.values():
            self.assertTrue(op.about and op.group, op.id)
            self.assertIn(op.takes, ("picture", "pictures", "file", "none"), op.id)
            self.assertIn(op.makes, ("picture", "pictures", "data", "file"), op.id)
            for p in op.params:
                self.assertIn(p.kind, core.KINDS, (op.id, p.name))

    def test_ops_with_nothing_required_run_on_a_picture(self):
        ctx = core.Context(canvas_px=64, source_px=128)
        for op in core.builtin_ops().values():
            if op.takes != "picture" or op.needs or any(p.required for p in op.params):
                continue
            try:
                r = chains.run_op(op, [figure()], ctx)
            except core.OpError:
                continue                                  # it needs a choice of its own (scale: a size or a factor)
            self.assertTrue(r.items or r.data, op.id)

    def test_settings_are_coerced_and_errors_name_the_setting(self):
        ctx = core.Context(canvas_px=64, source_px=128)
        fit = core.builtin_ops()["fit"]
        self.assertEqual(core.settle(fit, {"size": "canvas", "margin": "3"}, ctx)["size"], (64, 64))
        self.assertEqual(core.settle(fit, {"size": "source"}, ctx)["size"], (128, 128))
        self.assertEqual(core.settle(fit, {"size": "32x48"}, ctx)["size"], (32, 48))
        for bad in ({"size": "big"}, {"size": 32, "nope": 1}, {"size": 32, "anchor": "left"}, {"size": 32, "margin": "x"}, {}):
            with self.assertRaises(core.OpError, msg=bad):
                core.settle(fit, bad, ctx)
        with self.assertRaises(core.OpError) as e:
            core.settle(fit, {"size": 32, "nope": 1}, ctx)
        self.assertIn("nope", str(e.exception))
        with self.assertRaises(core.OpError):
            core.settle(fit, {"size": "canvas"}, core.Context())     # no game: canvas is unknown

    def test_a_result_with_a_fail_key_is_a_failed_check(self):
        with tempfile.TemporaryDirectory() as d:
            two = glb.write_glb(Path(d, "two.glb"), *join(strip(0, 2), strip(0, 2, x=5.0)))
            one = glb.write_glb(Path(d, "one.glb"), *strip(0, 2))
            op = core.builtin_ops()["glb-check"]
            self.assertFalse(chains.run_op(op, [two], core.Context()).ok)
            self.assertTrue(chains.run_op(op, [one], core.Context()).ok)

    def test_a_point_cloud_fails_the_glb_check_op(self):
        with tempfile.TemporaryDirectory() as d:
            pts, _faces = strip(0, 2)
            cloud = glb.write_glb(Path(d, "cloud.glb"), pts)        # vertices, no triangles
            op = core.builtin_ops()["glb-check"]
            self.assertFalse(chains.run_op(op, [cloud], core.Context()).ok)

    def test_actions_only_name_ops_that_exist(self):
        reg = core.builtin_ops()
        listed = {a: spec["ops"] for a, spec in catalog.actions().items() if spec.get("ops")}
        self.assertTrue(listed)
        for action, names in listed.items():
            for name in names:
                self.assertIn(name, reg, f"action {action} lists unknown op {name}")
        self.assertTrue(any(s.get("prepare") for s in catalog.actions().values()))

    def test_op_cli_fields_name_real_dd_img_tools(self):
        import argparse

        from depthdriver.imaging import cli as icli
        # The tool names are read from the built dd img parser — the
        # parser is the surface a person meets, so a tool renamed in
        # the registry but not in the parser (or the other way) fails
        # here on behaviour, not on the module's source text.
        top = argparse.ArgumentParser()
        sub = top.add_subparsers()
        icli.add_parser(sub)
        img_parser = sub.choices["img"]
        tools = set()
        for action in img_parser._actions:
            if isinstance(action, argparse._SubParsersAction):
                tools = set(action.choices)
        self.assertTrue(tools)
        for oid, op in core.builtin_ops().items():
            c = (op.cli or "").strip()
            if c.startswith("dd img "):
                self.assertIn(c.split()[2], tools, f"op {oid} documents a dd img tool that does not exist: {c}")
        for oid in ("height-map", "roughness-map", "emissive-map"):
            self.assertEqual(core.builtin_ops()[oid].cli, "dd img material-maps")


class Chains(unittest.TestCase):
    def setUp(self):
        self.ops = core.builtin_ops()
        self.presets = chains.shipped_presets()
        self.ctx = core.Context(canvas_px=32, source_px=64)

    def test_presets_unfold_and_set_overrides_every_op_that_has_it(self):
        flat = chains.expand([{"preset": "edges", "set": {"low": 10}}], self.presets, self.ops)
        self.assertEqual([op.id for op, _ in flat], ["canny"])
        self.assertEqual(flat[0][1]["low"], 10)
        with self.assertRaises(core.OpError):
            chains.expand([{"preset": "edges", "set": {"no_such_setting": 1}}], self.presets, self.ops)

    def test_nested_presets_and_cycles(self):
        presets = {"inner": {"ops": [{"op": "gray"}, {"op": "blur", "sigma": 1}]},
                   "outer": {"ops": [{"preset": "inner", "set": {"sigma": 3}}, {"op": "invert"}]},
                   "loop": {"ops": [{"preset": "loop"}]}}
        flat = chains.expand([{"preset": "outer"}], presets, self.ops)
        self.assertEqual([op.id for op, _ in flat], ["gray", "blur", "invert"])
        self.assertEqual(flat[1][1]["sigma"], 3)
        with self.assertRaises(core.OpError):
            chains.expand([{"preset": "loop"}], presets, self.ops)

    def test_validate_names_every_problem(self):
        bad = [{"op": "nope"}, {"preset": "nope"}, {"op": "fit"}, {"op": "fit", "size": "huge"}, {"op": "gray", "preset": "edges"}, "gray",
               {"op": "canny", "low": "abc"}]
        problems = chains.validate_chain(bad, self.presets, self.ops, self.ctx, "demo")
        self.assertEqual(len(problems), len(bad), problems)
        self.assertTrue(all(p.startswith("demo") for p in problems))
        self.assertEqual(chains.validate_chain([{"op": "trim"}, {"op": "fit", "size": "canvas"}], self.presets, self.ops, self.ctx), [])

    def test_a_chain_passes_pictures_along_and_collects_facts(self):
        res = chains.run_chain([{"op": "trim"}, {"op": "fit", "size": "canvas", "anchor": "bottom"}, {"op": "info"}], [figure()], self.ctx)
        self.assertTrue(res.ok)
        self.assertEqual(res.items[0].size, (32, 32))
        self.assertEqual(len(res.steps), 3)
        self.assertIn("size", res.steps[-1]["data"])

    def test_a_failed_check_stops_the_chain_as_not_ok(self):
        other = figure()
        ImageDraw.Draw(other).rectangle((0, 0, 40, 40), fill=(0, 0, 255, 255))
        with tempfile.TemporaryDirectory() as d:
            other.save(Path(d, "o.png"))
            res = chains.run_chain([{"op": "diff", "against": str(Path(d, "o.png")), "max_ratio": 0.01}], [figure()], self.ctx)
        self.assertFalse(res.ok)

    def test_shipped_presets_are_all_valid(self):
        for pid, preset in self.presets.items():
            self.assertEqual(chains.validate_chain(preset["ops"], self.presets, self.ops, self.ctx, pid), [], pid)
            out = chains.run_chain([{"preset": pid}], [figure()], self.ctx, self.presets, self.ops)
            self.assertEqual(out.items[0].size, (80, 80), pid)
        for needed in ("edges", "edges-fine", "edges-coarse", "sobel", "laplacian", "silhouette", "outline"):
            self.assertIn(needed, self.presets)
        self.assertEqual(validate({"schema": "dd.filters/1", "presets": self.presets}, "filters"), [])

    def test_shipped_edge_presets_find_a_low_contrast_edge(self):
        """Gentler preset thresholds still draw the edge of a faint rectangle (starting points; Vira will tune them)."""
        im = Image.new("RGB", (64, 64), (128, 128, 132))
        ImageDraw.Draw(im).rectangle((16, 16, 48, 48), fill=(148, 146, 150))
        import numpy as np
        for name in ("edges", "edges-fine", "edges-coarse"):
            out = np.asarray(chains.run_chain([{"preset": name}], [im], self.ctx, self.presets, self.ops).items[0].convert("L"))
            dark = out < 128
            self.assertGreater(int(dark.sum()), 80, name)
            self.assertFalse(dark[26:38, 26:38].any(), name)   # the flat inside stays clear
            self.assertFalse(dark[:5].any() or dark[-5:].any(), name)
        over = chains.run_chain([{"preset": "edges-over"}], [im], self.ctx, self.presets, self.ops).items[0]
        # the red overlay lands on the rectangle edge, not on the flat interior
        self.assertEqual(over.getpixel((32, 32))[:3], (148, 146, 150))
        self.assertTrue(any(over.getpixel((x, 16))[:3] == (255, 32, 32) or over.getpixel((x, 16))[0] > 200
                            and over.getpixel((x, 16))[1] < 80 for x in range(16, 48)), "edges-over")
        for name in ("sobel", "scharr", "laplacian", "detail"):
            out = np.asarray(chains.run_chain([{"preset": name}], [im], self.ctx, self.presets, self.ops).items[0].convert("L"))
            ring = np.concatenate([out[14:18, 16:48].ravel(), out[46:50, 16:48].ravel(),
                                   out[16:48, 14:18].ravel(), out[16:48, 46:50].ravel()])
            interior = out[26:38, 26:38]
            self.assertLess(float(ring.mean()), float(interior.mean()) - 8, name)


class RecipeOps(GameCase):
    def test_recipe_ops_run_on_what_the_step_made(self):
        self.write("depthdriver/recipes/coin/art.yaml", """\
            schema: dd.recipe/1
            role: isolated
            prompt: One coin, centered.
            model: null
            ops:
            - {op: trim}
            - {op: fit, size: canvas, anchor: bottom}
            """)
        g = self.game()
        self.assertEqual(g.problems if hasattr(g, "problems") else [], [])
        res = chains.apply_recipe(g, "coin", "art", [figure()])
        self.assertEqual(res.items[0].size, (64, 64))              # [export] canvas_px = 64 in the fixture
        self.assertEqual(chains.check_game(g), [])
        self.assertEqual(chains.apply_recipe(g, "slime", "art", [figure()]).items[0].size, (80, 80))   # no recipe: unchanged

    def test_a_bad_recipe_chain_is_reported_by_check(self):
        self.write("depthdriver/recipes/coin/art.yaml", """\
            schema: dd.recipe/1
            role: isolated
            prompt: One coin.
            ops:
            - {op: fit}
            - {op: unknown-op}
            prepare: [no-such-preset]
            """)
        problems = chains.check_game(self.game())
        self.assertEqual(len(problems), 3, problems)
        cli("check", "--game", str(self.root), expect=1)

    def test_recipe_schema_takes_ops_and_prepare(self):
        doc = {"schema": "dd.recipe/1", "prompt": "x", "ops": [{"op": "trim"}], "prepare": ["edges", {"name": "v", "ops": []}], "prepare_original": False}
        self.assertEqual(validate(doc, "recipe"), [])
        self.assertTrue(validate({**doc, "ops": "trim"}, "recipe"))
        self.assertTrue(validate({**doc, "prepare_original": "no"}, "recipe"))

    def test_a_prepare_entry_is_a_name_or_one_of_two_objects(self):
        # Issue #1416: the object branch used to be any object, so a
        # typo'd preset or ops value validated. The two forms are the
        # ones view_chain accepts.
        ok = {"schema": "dd.recipe/1", "prompt": "x", "prepare": [
            "edges",
            {"preset": "edges", "set": {"low": 20}, "name": "loose"},
            {"name": "blurred", "ops": [{"op": "blur", "sigma": 2}]},
        ]}
        self.assertEqual(validate(ok, "recipe"), [])
        for bad in ([{"preset": 3}], [{"ops": "x"}], [{"zzz": 1}],
                    [{"preset": "edges", "low": 20}]):
            problems = validate({**ok, "prepare": bad}, "recipe")
            self.assertTrue(problems, bad)
        checks = {"schema": "dd.checks/1", "roles": {
            "isolated": {"checks": [{"id": "a", "fail_if": "x"}],
                         "prepare": [{"preset": 3}]},
        }}
        self.assertTrue(validate(checks, "checks"))

    def test_recipe_and_checks_prepare_items_are_the_same_shape(self):
        from depthdriver.config.schema import schema

        recipe_items = schema("recipe")["properties"]["prepare"]["items"]
        checks_items = (schema("checks")["properties"]["roles"]["additionalProperties"]
                        ["properties"]["prepare"]["items"])
        self.assertEqual(recipe_items, checks_items)


class ContextPalette(GameCase):
    """Issue #1924: Context.for_game reads the style lock's palette rule whole
    (type, then game, then pack — style-packs.md §6.3) through Game.style_for,
    the way the Studio actions already do, so a pack palette or a type palette
    reaches snap chains, recipe chains and review prepare views. It used to
    read only the game's raw [style] palette, so a pack-only palette read as
    no palette at all and snap refused."""

    PAL = "#000000,#ffffff,#ff0000"

    def _pack(self, palette=PAL):
        pack = self.root / "depthdriver" / "styles" / "palpack"
        pack.mkdir(parents=True)
        (pack / "style.yaml").write_text(
            f'schema: dd.style/1\nid: palpack\nversion: "1"\npalette: "{palette}"\n', encoding="utf-8")
        set_style_pack(self.root, "palpack@1")

    def _game_palette(self, palette):
        toml = (self.root / "depthdriver.toml").read_text(encoding="utf-8")
        (self.root / "depthdriver.toml").write_text(
            toml.replace('[style]\n', f'[style]\npalette = "{palette}"\n', 1), encoding="utf-8")

    def _type_palette(self, type_id, palette):
        with open(self.root / "depthdriver.toml", "a", encoding="utf-8") as fh:
            fh.write(f'\n[style.types.{type_id}]\npalette = "{palette}"\n')

    @staticmethod
    def _colours(image):
        return {px[:3] for px in image.convert("RGBA").getdata() if px[3]}

    def test_the_pack_palette_reaches_a_snap_chain(self):
        self._pack()
        g = self.game()
        self.assertEqual(g.problems, [])
        ctx = core.Context.for_game(g)
        self.assertEqual(ctx.palette, self.PAL)  # the issue's repro: this read as '' before
        res = chains.run_chain([{"op": "snap"}], [figure()], ctx)
        self.assertTrue(res.ok)
        self.assertLessEqual(self._colours(res.items[0]), {(0, 0, 0), (255, 255, 255), (255, 0, 0)})

    def test_the_type_palette_reaches_the_recipe_chain(self):
        self._type_palette("hero", "#111111,#eeeeee")
        self.write("depthdriver/recipes/hero/art.yaml", """\
            schema: dd.recipe/1
            role: isolated
            prompt: One hero.
            ops:
            - {op: snap}
            """)
        g = self.game()
        self.assertEqual(core.Context.for_game(g, "hero").palette, "#111111,#eeeeee")
        self.assertEqual(core.Context.for_game(g, "slime").palette, "")  # no type palette, no game, no pack
        res = chains.apply_recipe(g, "hero", "art", [figure()])
        self.assertTrue(res.ok)
        self.assertLessEqual(self._colours(res.items[0]), {(17, 17, 17), (238, 238, 238)})

    def test_the_type_palette_reaches_review_prepare_views(self):
        self._type_palette("hero", "#111111,#eeeeee")
        self.write("depthdriver/recipes/hero/art.yaml", """\
            schema: dd.recipe/1
            role: isolated
            prompt: One hero.
            prepare:
            - {name: snapped, ops: [{op: snap}]}
            """)
        out = chains.prepare_for_review(self.game(), [figure()], type_id="hero", step="art")
        self.assertEqual([v.name for v in out["views"]], ["snapped"])
        self.assertLessEqual(self._colours(out["views"][0].image), {(17, 17, 17), (238, 238, 238)})

    def test_the_palette_rule_is_type_then_game_then_pack(self):
        self._pack()
        self.assertEqual(core.Context.for_game(self.game(), "hero").palette, self.PAL)  # the pack's, when nothing outranks it
        self._game_palette("#010203,#040506")
        self.assertEqual(core.Context.for_game(self.game(), "hero").palette, "#010203,#040506")  # the game's beats the pack's
        self._type_palette("hero", "#111111,#eeeeee")
        g = self.game()
        self.assertEqual(core.Context.for_game(g, "hero").palette, "#111111,#eeeeee")   # the type's beats both
        self.assertEqual(core.Context.for_game(g, "slime").palette, "#010203,#040506")  # another type still reads the game's
        self.assertEqual(core.Context.for_game(g).palette, "#010203,#040506")           # no type known: game, then pack

    def test_a_game_palette_only_reads_as_it_always_did(self):
        self._game_palette("#010203,#040506")
        g = self.game()
        for ctx in (core.Context.for_game(g), core.Context.for_game(g, "hero"), core.Context.for_game(g, "coin")):
            self.assertEqual(ctx.palette, "#010203,#040506")


class Prepare(GameCase):
    def setUp(self):
        super().setUp()
        text = (self.root / "depthdriver/style/checks.yaml").read_text(encoding="utf-8")
        text = text.replace("roles:\n  isolated:\n", "roles:\n  isolated:\n    prepare: [edges, silhouette]\n", 1)
        (self.root / "depthdriver/style/checks.yaml").write_text(text, encoding="utf-8")

    def test_the_role_asks_for_views_and_the_original(self):
        got = chains.prepare_for_review(self.game(), [figure(), figure()], role="isolated")
        self.assertEqual(len(got["original"]), 2)
        self.assertEqual([(v.name, v.source) for v in got["views"]], [("edges", 0), ("edges", 1), ("silhouette", 0), ("silhouette", 1)])
        self.assertEqual(got["views"][0].image.size, (80, 80))
        # M4 sends originals and views as separate images, not one sheet
        self.assertEqual([x["kind"] for x in got["send"]], ["original", "original", "view", "view", "view", "view"])
        self.assertEqual([x["name"] for x in got["send"][:2]], ["original-0", "original-1"])
        self.assertEqual(got["send"][0]["image"].size, (80, 80))
        self.assertIs(got["send"][0]["image"], got["original"][0])
        self.assertTrue(all(x["image"].size == (80, 80) for x in got["send"]))

    def test_the_recipe_wins_over_the_role(self):
        self.write("depthdriver/recipes/coin/art.yaml", """\
            schema: dd.recipe/1
            role: isolated
            prompt: One coin.
            prepare:
            - {preset: edges, set: {low: 5, high: 10}, name: edges-loose}
            - {name: blurred, ops: [{op: blur, sigma: 2}]}
            prepare_original: false
            """)
        g = self.game()
        self.assertEqual(chains.check_game(g), [])
        got = chains.prepare_for_review(g, [figure()], type_id="coin", step="art")
        self.assertEqual(got["original"], [])
        self.assertEqual([v.name for v in got["views"]], ["edges-loose", "blurred"])
        self.assertEqual([x["kind"] for x in got["send"]], ["view", "view"])
        self.assertEqual([x["name"] for x in got["send"]], ["edges-loose", "blurred"])

    def test_no_prepare_means_the_original_only(self):
        got = chains.prepare_for_review(self.game(), [figure()], role="fill")
        self.assertEqual((len(got["original"]), got["views"]), (1, []))
        self.assertEqual([(x["name"], x["kind"]) for x in got["send"]], [("original", "original")])

    def test_game_filter_presets_add_and_replace(self):
        self.write("depthdriver/style/filters.yaml", """\
            schema: dd.filters/1
            presets:
              body-lines:
                label: Body lines
                ops: [{op: outline, width: 3}]
              edges:
                label: My edges
                ops: [{op: sobel}]
            """)
        g = self.game()
        presets = chains.presets_for(g)
        self.assertIn("body-lines", presets)
        self.assertEqual(presets["edges"]["ops"], [{"op": "sobel"}])
        self.assertEqual(sorted(chains.game_preset_ids(g)), ["body-lines", "edges"])
        self.assertEqual(chains.check_game(g), [])
        self.write("depthdriver/style/filters.yaml", "schema: dd.filters/2\npresets: {x: {}}\n")
        self.assertTrue(chains.check_game(self.game()))

    def test_malformed_filter_preset_is_reported_not_crashed_on(self):
        self.write("depthdriver/style/filters.yaml", """\
            schema: dd.filters/1
            presets:
              bad: just a string
              good:
                ops: [{op: sobel}]
            """)
        g = self.game()
        problems = chains.check_game(g)
        self.assertTrue(any("bad" in p and "mapping" in p for p in problems), problems)
        # a chain stepping into the malformed preset names it instead of raising AttributeError
        ops = chains.available_ops(g)
        probs = chains.validate_chain([{"preset": "bad"}], chains.presets_for(g), ops, chains.Context.for_game(g), "chain")
        self.assertTrue(any("bad" in p and "mapping" in p for p in probs), probs)
        with self.assertRaises(chains.OpError):
            chains.expand([{"preset": "bad"}], chains.presets_for(g), ops)

    def test_an_unparseable_game_yaml_is_a_reported_problem(self):
        # Issue #1856: a file that does not parse at all used to crash
        # dd check (and dd ops presets) with a raw parser traceback.
        from depthdriver.core.check import run_check
        from depthdriver.data import load_relations, load_streams
        from depthdriver.data.progression import load_progression

        files = (
            ("depthdriver/style/filters.yaml", "style/filters.yaml", None),
            ("depthdriver/relations.yaml", "relations.yaml", load_relations),
            ("depthdriver/streams.yaml", "streams.yaml", load_streams),
            ("depthdriver/progression.yaml", "progression.yaml", load_progression),
        )
        saved = {}
        for rel, _name, _load in files:
            path = self.root / rel
            saved[rel] = path.read_text(encoding="utf-8") if path.is_file() else None
        try:
            for rel, name, loader in files:
                self.write(rel, "x: [\n")
                if loader is not None:
                    with self.assertRaises(ValueError) as caught:
                        loader(self.game())
                    self.assertIn(name, str(caught.exception))
                    self.assertIn("could not be read", str(caught.exception))
                else:
                    presets = chains.presets_for(self.game())
                    self.assertIn("edges", presets)
                    self.assertEqual(chains.game_preset_ids(self.game()), [])
                result = run_check(self.game(), "test")
                self.assertTrue(
                    any(name in p and "could not be read" in p for p in result["problems"]),
                    result["problems"])
                path = self.root / rel
                if saved[rel] is None:
                    path.unlink()
                else:
                    path.write_text(saved[rel], encoding="utf-8")
            for rel, _name, _load in files:
                self.write(rel, "x: [\n")
            self.write("depthdriver/recipes/coin/art.yaml", """\
                schema: dd.recipe/1
                role: isolated
                prompt: One coin.
                ops:
                - {op: unknown-op}
                """)
            result = run_check(self.game(), "test")
            for _rel, name, _load in files:
                self.assertTrue(
                    any(name in p and "could not be read" in p for p in result["problems"]),
                    result["problems"])
            self.assertTrue(any("unknown-op" in p for p in result["problems"]), result["problems"])
            out = cli("ops", "presets", "--game", str(self.root), expect=1)
            self.assertIn("style/filters.yaml", out)
            self.assertIn("could not be read", out)
            self.assertIn("edges", out)
            self.assertNotIn("Traceback", out)
            checked = cli("check", "--game", str(self.root), expect=1)
            self.assertNotIn("Traceback", checked)
            for _rel, name, _load in files:
                self.assertIn(name, checked)
        finally:
            for rel, text in saved.items():
                path = self.root / rel
                if text is None:
                    if path.is_file():
                        path.unlink()
                else:
                    path.write_text(text, encoding="utf-8")

    def test_used_by_counts_filter_presets(self):
        self.write("depthdriver/style/filters.yaml", """\
            schema: dd.filters/1
            presets:
              mine:
                ops: [{op: sobel}]
              wrapped:
                ops: [{preset: edges}]
            """)
        from depthdriver.ops import cli as ops_cli
        g = self.game()
        self.assertIn("filter preset mine", ops_cli._used_by("sobel", g))
        self.assertIn("filter preset edges", ops_cli._used_by("canny", g))
        self.assertIn("filter preset wrapped", ops_cli._used_by("canny", g))

    def test_the_checks_schema_takes_prepare(self):
        doc = yaml.safe_load((self.root / "depthdriver/style/checks.yaml").read_text(encoding="utf-8"))
        self.assertEqual(validate(doc, "checks"), [])


PLUGIN = """\
    from depthdriver.ops import Op, Param

    def _run(ctx, im, **kw):
        return im.convert("L").convert("RGBA")

    OPS = [Op(id="my-grey", label="My grey", about="A plug-in op.", group="Mine", run=_run, params=())]
    """


class ThirdParty(GameCase):
    def host_on(self) -> dict:
        return {"ops": {"folder": True}}

    def enable_game_key(self):
        p = self.root / "depthdriver.toml"
        p.write_text(p.read_text(encoding="utf-8") + "\n[ops]\nfolder = true\n", encoding="utf-8")

    def test_the_game_folder_is_ignored_unless_the_host_turns_it_on(self):
        self.write("depthdriver/ops/mine.py", PLUGIN)
        notes: list = []
        self.assertNotIn("my-grey", ops.available_ops(self.game(), {}, notes))
        self.enable_game_key()
        notes = []
        self.assertNotIn("my-grey", ops.available_ops(self.game(), {}, notes))
        self.assertTrue(any("ignored" in n and "host file" in n for n in notes), notes)
        notes = []
        found = ops.available_ops(self.game(), self.host_on(), notes)
        self.assertIn("my-grey", found)
        self.assertTrue(found["my-grey"].source.startswith("game folder"))
        out = chains.run_chain([{"op": "my-grey"}], [figure()], core.Context(), ops=found)
        self.assertEqual(out.items[0].getpixel((30, 30))[:3], (240, 240, 240))

    def test_a_plugin_that_breaks_or_collides_is_reported_and_skipped(self):
        self.write("depthdriver/ops/broken.py", "raise RuntimeError('boom')\n")
        self.write("depthdriver/ops/clash.py", PLUGIN.replace("my-grey", "trim"))
        self.write("depthdriver/ops/_private.py", "raise SystemExit('never loaded')\n")
        self.write("depthdriver/ops/notops.py", "OPS = [42]\n")
        notes: list = []
        found = ops.available_ops(self.game(), self.host_on(), notes)
        self.assertEqual(found["trim"].source, "built-in")
        text = "\n".join(notes)
        self.assertIn("boom", text)
        self.assertIn("already used", text)
        self.assertIn("not an Op", text)
        self.assertNotIn("never loaded", text)

    def test_a_plugin_op_that_breaks_the_registry_invariants_is_reported_and_skipped(self):
        self.write("depthdriver/ops/sideways.py", PLUGIN.replace('id="my-grey"', 'id="my-sideways"').replace('params=()', 'params=(), takes="sideways"'))
        self.write("depthdriver/ops/badkind.py", PLUGIN.replace('id="my-grey"', 'id="my-bad-kind"').replace('params=()', 'params=(Param("speed", "sideways"),)'))
        notes: list = []
        found = ops.available_ops(self.game(), self.host_on(), notes)
        self.assertNotIn("my-sideways", found)
        self.assertNotIn("my-bad-kind", found)
        text = "\n".join(notes)
        self.assertIn("my-sideways", text)
        self.assertIn("takes is one of", text)
        self.assertIn("my-bad-kind", text)
        self.assertIn("unknown kind sideways", text)

    def test_package_ops_need_an_allow_list_entry(self):
        op = core.Op(id="pkg-op", label="Pkg", about="From a package.", group="Mine", run=lambda ctx, im, **kw: im)
        ep = mock.Mock()
        ep.name, ep.value = "pkg-op", "some_pkg:OPS"
        ep.dist.name = "some-pkg"
        ep.load.return_value = [op]
        with mock.patch.object(plugins.metadata, "entry_points", return_value=[ep]):
            notes: list = []
            self.assertNotIn("pkg-op", ops.available_ops(None, {}, notes))
            ep.load.assert_not_called()                              # an empty allow list consults nothing
            self.assertNotIn("pkg-op", ops.available_ops(None, {"ops": {"allow": ["pkg-op"]}}, notes))
            ep.load.assert_not_called()                              # a bare op id names no package, so nothing is imported
            self.assertIn("names no package", "\n".join(notes))
            self.assertNotIn("pkg-op", ops.available_ops(None, {"ops": {"allow": ["other-pkg:pkg-op"]}}, notes))
            ep.load.assert_not_called()                              # a package the allow list does not name is never imported
            self.assertNotIn("pkg-op", ops.available_ops(None, {"ops": {"allow": ["some-pkg:other"]}}, notes))
            self.assertIn("not in [ops] allow", "\n".join(notes))
            self.assertIn("pkg-op", ops.available_ops(None, {"ops": {"allow": ["some-pkg:pkg-op"]}}, notes))
            self.assertIn("pkg-op", ops.available_ops(None, {"ops": {"allow": ["Some_Pkg:pkg-op"]}}, notes))  # names compare the PEP 503 way
            self.assertEqual(ops.available_ops(None, {"ops": {"allow": ["some-pkg:pkg-op"]}}, [])["pkg-op"].source, "package (some_pkg:OPS)")

    def test_package_allow_list_matches_the_package_and_op_not_the_entry_point_name(self):
        mine = core.Op(id="pkg-op", label="Pkg", about="From a package.", group="Mine", run=lambda ctx, im, **kw: im)
        extra = core.Op(id="pkg-extra", label="Extra", about="Ships alongside.", group="Mine", run=lambda ctx, im, **kw: im)
        ep = mock.Mock()
        ep.name, ep.value = "entry-name", "some_pkg:OPS"             # the entry point's name is neither the package nor an op id
        ep.dist.name = "some-package"
        ep.load.return_value = [mine, extra]
        with mock.patch.object(plugins.metadata, "entry_points", return_value=[ep]):
            notes: list = []
            self.assertNotIn("pkg-op", ops.available_ops(None, {"ops": {"allow": ["entry-name:pkg-op"]}}, notes))
            ep.load.assert_not_called()                              # the entry point's name does not name the package
            found = ops.available_ops(None, {"ops": {"allow": ["some-package:pkg-op"]}}, notes)
            self.assertIn("pkg-op", found)                           # listed for its package, admitted despite the entry point's name
            self.assertNotIn("pkg-extra", found)                     # its unlisted sibling is not admitted with it
            self.assertIn("pkg-extra", "\n".join(notes))

    def test_a_package_the_allow_list_does_not_name_is_never_imported(self):
        trusted = core.Op(id="trusted-op", label="Trusted", about="From the named package.", group="Mine", run=lambda ctx, im, **kw: im)
        evil = core.Op(id="evil-op", label="Evil", about="Never admitted.", group="Mine", run=lambda ctx, im, **kw: im)
        named = mock.Mock()
        named.name, named.value = "trusted", "trusted_pkg:OPS"
        named.dist.name = "trusted-pkg"
        named.load.return_value = [trusted]
        other = mock.Mock()
        other.name, other.value = "other", "evilmod:OPS"             # the filing's repro shape: OPS on an unlisted package
        other.dist.name = "evilpkg"
        other.load.return_value = [evil]
        with mock.patch.object(plugins.metadata, "entry_points", return_value=[named, other]):
            notes: list = []
            found = ops.available_ops(None, {"ops": {"allow": ["trusted-pkg:trusted-op"]}}, notes)
            self.assertIn("trusted-op", found)                       # the named package loads and its listed op runs as before
            other.load.assert_not_called()                           # the unnamed package is not imported, not merely not run
            self.assertNotIn("evil-op", found)

    def test_a_loaded_package_that_contributes_nothing_allowed_is_noted(self):
        ep = mock.Mock()
        ep.name, ep.value = "quiet", "quiet_pkg:OPS"
        ep.dist.name = "quiet-pkg"
        ep.load.return_value = []                                    # OPS empty: nothing to filter, and nothing was said before
        with mock.patch.object(plugins.metadata, "entry_points", return_value=[ep]):
            notes: list = []
            found = ops.available_ops(None, {"ops": {"allow": ["quiet-pkg:anything"]}}, notes)
            self.assertNotIn("anything", found)
            self.assertIn("contributed no allowed op", "\n".join(notes))

    def test_a_package_op_that_breaks_on_load_is_reported_and_skipped(self):
        ep = mock.Mock()
        ep.name, ep.value = "pkg-op", "some_pkg:OPS"
        ep.dist.name = "some-pkg"
        ep.load.side_effect = RuntimeError("boom")
        with mock.patch.object(plugins.metadata, "entry_points", return_value=[ep]):
            notes: list = []
            found = ops.available_ops(None, {"ops": {"allow": ["some-pkg:pkg-op"]}}, notes)
            self.assertNotIn("pkg-op", found)
            text = "\n".join(notes)
            self.assertIn("did not load", text)
            self.assertIn("boom", text)

    def test_a_folder_op_whose_ops_is_not_a_list_is_reported_and_skipped(self):
        self.write("depthdriver/ops/notlist.py", "OPS = 42\n")
        notes: list = []
        found = ops.available_ops(self.game(), self.host_on(), notes)
        self.assertIn("should be a list of Op", "\n".join(notes))
        self.assertTrue(all(op.source == "built-in" for op in found.values()))

    def test_the_config_and_host_schemas_know_the_switches(self):
        cfg = load_game(self.root).config
        # the game key is still accepted so an old toml does not fail the schema; it is ignored at run time
        self.assertEqual(validate({**{k: v for k, v in cfg.items() if not k.startswith("_")}, "ops": {"folder": True}}, "config"), [])
        self.assertTrue(validate({"ops": {"folder": "yes"}}, "config", "cfg"))
        self.assertEqual(validate({"ops": {"allow": ["a"], "folder": True}}, "host"), [])
        self.assertTrue(validate({"ops": {"allow": "a"}}, "host"))
        self.assertTrue(validate({"ops": {"folder": "yes"}}, "host"))


class OpsCommand(GameCase):
    def test_the_commands_in_json(self):
        doc = json.loads(cli("ops", "list", "--json"))
        self.assertTrue(doc["ok"])
        self.assertGreaterEqual(doc["count"], 49)
        doc = json.loads(cli("ops", "show", "canny", "--json"))
        self.assertIn("low", [s["name"] for s in doc["settings"]])
        for pid in ("edges", "edges-fine", "edges-coarse", "edges-over"):
            self.assertIn(f"filter preset {pid}", doc["used_by"])
        cli("ops", "show", "nope", expect=2)
        self.assertIn("edges", [p["id"] for p in json.loads(cli("ops", "presets", "--json"))["presets"]])
        doc = json.loads(cli("ops", "check", "--game", str(self.root), "--json"))
        self.assertEqual(doc["problems"], [])

    def test_run_chain_and_prepare_write_pictures(self):
        src = self.root / "fig.png"
        figure().save(src)
        out = self.root / "out"
        doc = json.loads(cli("ops", "run", "canny", str(src), "--set", "low=20", "--out-dir", str(out), "--json"))
        self.assertTrue(Path(doc["outputs"][0]).is_file())
        doc = json.loads(cli("ops", "run", "info", str(src), "--json"))
        self.assertIn("size", doc["data"])
        cli("ops", "run", "canny", str(src), "--set", "low=abc", expect=2)
        cli("ops", "run", "fit", str(src), expect=2)                           # size is required
        doc = json.loads(cli("ops", "chain", str(src), "--ops", "[{op: trim}, {preset: edges}]", "--out-dir", str(out), "--json"))
        self.assertTrue(doc["outputs"])
        doc = json.loads(cli("ops", "chain", str(src), "--preset", "edges", "--set", "low=10", "--out-dir", str(out), "--json"))
        self.assertTrue(Path(doc["outputs"][0]).is_file())
        doc = json.loads(cli("ops", "prepare", str(src), "--preset", "edges", "--preset", "silhouette", "--out-dir", str(out), "--json"))
        self.assertEqual(len(doc["views"]), 2)
        self.assertTrue(all(Path(v["file"]).is_file() for v in doc["views"]))
        self.assertEqual([x["kind"] for x in doc["send"]], ["original", "view", "view"])
        self.assertEqual(doc["send"][0]["file"], str(src))
        self.assertEqual([x["name"] for x in doc["send"][1:]], ["edges", "silhouette"])

    def test_a_broken_chain_is_bad_input(self):
        src = self.root / "fig.png"
        figure().save(src)
        empty = self.write("empty.yaml", "")
        cli("ops", "chain", str(src), "--file", str(empty), expect=2)
        no_ops = self.write("no-ops.yaml", "name: demo\n")
        cli("ops", "chain", str(src), "--file", str(no_ops), expect=2)
        broken = self.write("broken.yaml", "ops: [\n")
        cli("ops", "chain", str(src), "--file", str(broken), expect=2)
        cli("ops", "chain", str(src), "--ops", "ops: [", expect=2)
        cli("ops", "chain", str(src), "--ops", "name: demo", expect=2)
        cli("ops", "chain", str(src), "--ops", "just text", expect=2)
        # A real list still runs.
        out = self.root / "out"
        doc = json.loads(cli("ops", "chain", str(src), "--ops", "[{op: trim}]",
                             "--out-dir", str(out), "--json"))
        self.assertTrue(doc["ok"])


if __name__ == "__main__":
    unittest.main()
