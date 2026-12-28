from tests.helpers import TempDirCase
"""Style packs: contributable presets the style lock builds on (dd.style/1)."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from depthdriver import yamlio
from depthdriver.core import pictures as picreg
from depthdriver.config.load import load_game, set_style_pack
from depthdriver import chain
from depthdriver.style import packs
from depthdriver.studio.backend import ApiError
from depthdriver.studio.sim import SimBackend

FIXTURE = Path("tests/fixtures/minigame")

PIXEL_ART = {"schema": "dd.style/1", "id": "pixel-art", "version": "1.0.0", "label": "Pixel art",
             "prompt": "Pixel art, readable at {canvas_px} pixels.", "negative": "blur",
             "chain": {"finish": [{"step": "pixelate", "to": "canvas_px"},
                                  {"step": "palette-snap", "palette": "from_style_or_game"}]},
             "sizes": {"canvas_px": 128, "source_px": 256}, "preview": "crisp",
             "suggests": {"still": ["qwen-int8"]}}


class TestPackRefs(unittest.TestCase):
    def test_parse_ref(self):
        self.assertEqual(packs.parse_ref("pixel-art"), ("pixel-art", None))
        self.assertEqual(packs.parse_ref("pixel-art@1"), ("pixel-art", "1"))
        self.assertEqual(packs.parse_ref("pixel-art@1.2"), ("pixel-art", "1.2"))

    def test_parse_ref_refused_in_plain_words(self):
        for bad in ("Pixel Art", "pixel-art@", "", "@1", 42, None):
            with self.assertRaisesRegex(ValueError, "not a pack id"):
                packs.parse_ref(bad)

    def test_version_matches_is_a_prefix(self):
        self.assertTrue(packs.version_matches("1.0.0", None))
        self.assertTrue(packs.version_matches("1.0.0", "1"))
        self.assertTrue(packs.version_matches("1.2.0", "1"))
        self.assertTrue(packs.version_matches("1.0.0", "1.0"))
        self.assertTrue(packs.version_matches("1.0.0", "1.0.0"))
        self.assertFalse(packs.version_matches("2.0.0", "1"))
        self.assertFalse(packs.version_matches("1.0.0", "1.0.1"))


class TestPackFiles(unittest.TestCase):
    def test_normalize_fills_defaults(self):
        pack = packs.normalize_pack({"schema": "dd.style/1", "id": "ink"})
        self.assertEqual(pack["version"], "1.0.0")
        self.assertEqual(pack["preview"], "smooth")
        self.assertEqual(pack["chain"], {})
        self.assertEqual(pack["loras"], [])

    def test_normalize_refuses_unknown_schema_and_bad_shape(self):
        with self.assertRaisesRegex(ValueError, "must be 'dd.style/1'"):
            packs.normalize_pack({"schema": "dd.type/1", "id": "x"})
        with self.assertRaisesRegex(ValueError, "must be a mapping"):
            packs.normalize_pack(["dd.style/1"])
        with self.assertRaisesRegex(ValueError, "preview"):
            packs.normalize_pack({"schema": "dd.style/1", "id": "x", "preview": "loud"})


    def test_resolve_version_rules(self):
        self.assertIsNotNone(packs.resolve_pack(FIXTURE, "pixel-art"))
        self.assertIsNotNone(packs.resolve_pack(FIXTURE, "pixel-art@1"))
        self.assertIsNone(packs.resolve_pack(FIXTURE, "pixel-art@2"))
        self.assertIsNone(packs.resolve_pack(FIXTURE, "no-such-pack"))

    def test_game_pack_shadows_builtin_and_broken_pack_is_listed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            game_dir = root / "depthdriver" / "styles" / "pixel-art"
            game_dir.mkdir(parents=True)
            (game_dir / "style.yaml").write_text(
                yamlio.dumps({**PIXEL_ART, "label": "The game's own pixel art"}), encoding="utf-8")
            broken_dir = root / "depthdriver" / "styles" / "broken"
            broken_dir.mkdir()
            (broken_dir / "style.yaml").write_text("schema: dd.type/1\nid: broken\n", encoding="utf-8")
            found = packs.list_packs(root)
            self.assertEqual(found["packs"][0]["source"], "game")
            self.assertEqual(found["packs"][0]["label"], "The game's own pixel art")
            self.assertEqual(len(found["broken"]), 1)
            self.assertIn("style.yaml", found["broken"][0]["path"])
            self.assertIn("must be 'dd.style/1'", found["broken"][0]["problem"])

    def test_a_broken_game_pack_does_not_fall_through_to_the_builtin(self):
        # The folder is the shipped pack's id, and the file will not load.
        # The builtin must not answer in its place: the list omits that id,
        # and resolve returns nothing for it.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            game_dir = root / "depthdriver" / "styles" / "pixel-art"
            game_dir.mkdir(parents=True)
            (game_dir / "style.yaml").write_text(
                "schema: dd.type/1\nid: pixel-art\n", encoding="utf-8")
            found = packs.list_packs(root)
            self.assertNotIn("pixel-art", [p["id"] for p in found["packs"]])
            self.assertIn("flat-finish", [p["id"] for p in found["packs"]])
            self.assertEqual(found["broken"][0]["path"], "depthdriver/styles/pixel-art/style.yaml")
            self.assertIsNone(packs.resolve_pack(root, "pixel-art"))
            self.assertIsNotNone(packs.resolve_pack(root, "flat-finish"))

    def test_validate_pack_catches_unknown_stage_kind_workflow_ref_and_size(self):
        pack = packs.normalize_pack({**PIXEL_ART, "chain": {"nowhere": [{"step": "pixelate"}]}})
        self.assertTrue(any("unknown stage" in p for p in packs.validate_pack(pack)))
        pack = packs.normalize_pack({**PIXEL_ART, "chain": {"finish": [{"step": "no-such-kind"}]}})
        self.assertTrue(any("not a step kind" in p for p in packs.validate_pack(pack)))
        pack = packs.normalize_pack({**PIXEL_ART, "suggests": {"still": ["no-such-workflow"]}})
        self.assertTrue(any("no workflow" in p for p in packs.validate_pack(pack)))
        # A size the schema would refuse is built by hand here: validate_pack checks it too.
        pack = {**PIXEL_ART, "sizes": {"canvas_px": 0}}
        self.assertTrue(any("whole pixels" in p for p in packs.validate_pack(pack)))
        pack = packs.normalize_pack({**PIXEL_ART, "refs": ["missing.png"]})
        pack["_dir"] = Path("/nonexistent")
        self.assertTrue(any("not in the pack's folder" in p for p in packs.validate_pack(pack)))


class TestPackGameIntegration(TempDirCase):
    def setUp(self):
        super().setUp()
        self.root = Path(self.td.name) / "game"
        shutil.copytree(FIXTURE, self.root)

    def test_pack_merges_into_style_and_export(self):
        set_style_pack(self.root, "pixel-art@1")
        game = load_game(self.root)
        self.assertEqual(game.problems, [])
        self.assertEqual(game.pack["id"], "pixel-art")
        # The game's own [export] wins over the pack's sizes; the pack's prompt template
        # is filled with the game's sizes and comes before the game's own prompt.
        self.assertEqual(game.export["canvas_px"], 64)
        self.assertIn("readable at 64 pixels", game.style_for("hero")["prompt"])
        self.assertIn("Tiny test sprite.", game.style_for("hero")["prompt"])
        # A type in replace mode keeps only its own prompt.
        self.assertEqual(game.style_for("coin")["prompt"], "One shiny coin.")
        self.assertEqual(game.style_for("hero")["pack"]["preview"], "crisp")

    def test_pack_refs_come_first_and_replace_drops_the_pack(self):
        pack_dir = self.root / "depthdriver" / "styles" / "pixel-art"
        pack_dir.mkdir(parents=True)
        (pack_dir / "ref.png").write_bytes(b"")
        (pack_dir / "style.yaml").write_text(
            yamlio.dumps({**PIXEL_ART, "refs": ["ref.png"]}), encoding="utf-8")
        (self.root / "game-ref.png").write_bytes(b"")
        toml = (self.root / "depthdriver.toml").read_text(encoding="utf-8")
        toml = toml.replace('[style]\n', '[style]\npack = "pixel-art@1"\nrefs = ["game-ref.png"]\n')
        (self.root / "depthdriver.toml").write_text(toml, encoding="utf-8")
        game = load_game(self.root)
        self.assertEqual(game.problems, [])
        refs = game.style_for("hero")["refs"]
        self.assertEqual([Path(r).name for r in refs], ["ref.png", "game-ref.png"])
        self.assertTrue(Path(refs[0]).is_absolute())  # the pack ref resolves against the pack folder
        # A type in replace mode with its own refs keeps only its own.
        (self.root / "depthdriver.toml").write_text(
            toml + '\n[style.types.hero]\nmode = "replace"\nrefs = ["hero-ref.png"]\n', encoding="utf-8")
        self.assertEqual(load_game(self.root).style_for("hero")["refs"], ["hero-ref.png"])

    def test_set_style_pack_writes_and_clears_the_toml(self):
        self.assertTrue(set_style_pack(self.root, "pixel-art@1"))
        text = (self.root / "depthdriver.toml").read_text(encoding="utf-8")
        self.assertIn('pack = "pixel-art@1"', text)
        self.assertTrue(set_style_pack(self.root, None))
        self.assertNotIn("pack =", (self.root / "depthdriver.toml").read_text(encoding="utf-8"))

    def test_unknown_pack_refused_in_plain_words(self):
        with self.assertRaisesRegex(ValueError, "no pack 'no-such-pack'"):
            set_style_pack(self.root, "no-such-pack")
        with self.assertRaisesRegex(ValueError, "not a pack id"):
            set_style_pack(self.root, "Pixel Art")

    def test_bad_pack_is_a_game_problem(self):
        (self.root / "depthdriver.toml").write_text(
            (self.root / "depthdriver.toml").read_text(encoding="utf-8")
            .replace('[style]\n', '[style]\npack = "no-such-pack"\n'), encoding="utf-8")
        game = load_game(self.root)
        self.assertTrue(any("no pack 'no-such-pack'" in p for p in game.problems))
        self.assertIsNone(game.pack)

    def test_a_broken_game_pack_is_a_problem_not_the_builtin(self):
        pack_dir = self.root / "depthdriver" / "styles" / "pixel-art"
        pack_dir.mkdir(parents=True)
        (pack_dir / "style.yaml").write_text(
            "schema: dd.type/1\nid: pixel-art\n", encoding="utf-8")
        (self.root / "depthdriver.toml").write_text(
            (self.root / "depthdriver.toml").read_text(encoding="utf-8")
            .replace('[style]\n', '[style]\npack = "pixel-art"\n'), encoding="utf-8")
        game = load_game(self.root)
        self.assertIsNone(game.pack)
        self.assertTrue(any("no pack 'pixel-art'" in p for p in game.problems))

    def _write_test_pack(self, palette_line: str):
        pack_dir = self.root / "depthdriver" / "styles" / "test-pack"
        pack_dir.mkdir(parents=True)
        (pack_dir / "style.yaml").write_text(
            "schema: dd.style/1\nid: test-pack\n" + palette_line +
            "chain:\n  finish:\n    - step: palette-snap\n      palette: from_style_or_game\n",
            encoding="utf-8")
        set_style_pack(self.root, "test-pack")
        return pack_dir

    def test_chain_steps_palette_follows_the_style_lock_rule(self):
        # Issue #1328: resolve_symbols restated the lock's palette rule
        # and inverted it (pack beat game; the type was never asked; a
        # pack palette file came back unresolved). It now asks style_for.
        self._write_test_pack("palette: packpal\n")
        game = load_game(self.root)
        self.assertEqual(game.problems, [])
        snap = packs.chain_steps(game.pack, game, "hero")[0]
        self.assertEqual(snap["params"]["palette"], "packpal")  # the pack's, when nothing outranks it
        toml = (self.root / "depthdriver.toml").read_text(encoding="utf-8")
        (self.root / "depthdriver.toml").write_text(
            toml.replace('[style]\n', '[style]\npalette = "gamepal"\n', 1), encoding="utf-8")
        game = load_game(self.root)
        snap = packs.chain_steps(game.pack, game, "hero")[0]
        self.assertEqual(snap["params"]["palette"], "gamepal")  # the game's beats the pack's
        with open(self.root / "depthdriver.toml", "a", encoding="utf-8") as fh:
            fh.write('\n[style.types.hero]\npalette = "typepal"\n')
        game = load_game(self.root)
        self.assertEqual(packs.chain_steps(game.pack, game, "hero")[0]["params"]["palette"], "typepal")
        self.assertEqual(packs.chain_steps(game.pack, game, "slime")[0]["params"]["palette"], "gamepal")

    def test_chain_steps_pack_palette_file_resolves_to_its_path(self):
        pack_dir = self._write_test_pack("palette: pal.txt\n")
        (pack_dir / "pal.txt").write_text("#000000\n", encoding="utf-8")
        game = load_game(self.root)
        snap = packs.chain_steps(game.pack, game, "hero")[0]
        self.assertEqual(snap["params"]["palette"], str(pack_dir / "pal.txt"))

    def test_chain_steps_resolve_params_and_both_pixel_steps_stand(self):
        # With a palette set, the snap step is in the chain (issue #1933 covers the skip).
        set_style_pack(self.root, "pixel-art@1")
        toml = (self.root / "depthdriver.toml").read_text(encoding="utf-8")
        (self.root / "depthdriver.toml").write_text(
            toml.replace('[style]\n', '[style]\npalette = "gamepal"\n', 1), encoding="utf-8")
        game = load_game(self.root)
        steps = packs.chain_steps(game.pack, game, "hero")
        self.assertEqual([(s["stage"], s["step"]) for s in steps],
                         [("finish", "pixelate"), ("finish", "palette-snap")])
        self.assertEqual(steps[0]["params"]["to"], 64)  # the game's canvas, not the pack's 128
        self.assertEqual(steps[1]["params"]["palette"], "gamepal")
        # Issue #1905, the Author's ruling: coin and hero already offer pixel, and
        # the pack's pixelate stands beside their own step — neither is dropped.
        for t in ("coin", "hero"):
            finish = [s for s in chain.chain_for(game, t)["stages"] if s["id"] == "finish"][0]
            self.assertEqual([s["id"] for s in finish["steps"]],
                             ["pack:finish:pixelate", "pack:finish:palette-snap", "export"])
            ids = [i["id"] for i in chain.base_instances(game, t)]
            self.assertIn("pack:finish:pixelate", ids)
        self.assertIn("animation", [i["id"] for i in chain.base_instances(game, "hero")])
        self.assertIn("art", [i["id"] for i in chain.base_instances(game, "coin")])
        # slime offers no pixel: both pack steps land in Finish, before export.
        finish = [s for s in chain.chain_for(game, "slime")["stages"] if s["id"] == "finish"][0]
        self.assertEqual([s["id"] for s in finish["steps"]],
                         ["pack:finish:pixelate", "pack:finish:palette-snap", "export"])
        self.assertEqual(chain.check_chains(game), [])
        # The overlap is flagged, per type, in the load warnings (issue #1905).
        flagged = packs.overlap_warnings(game.pack, game)
        self.assertEqual(len(flagged), 2)
        self.assertTrue(any(w.startswith("Hero ") and "pixelate" in w for w in flagged))
        self.assertTrue(any(w.startswith("Coin ") and "pixelate" in w for w in flagged))
        for w in flagged:
            self.assertIn(w, game.warnings)

    def test_no_palette_skips_the_snap_step_and_warns(self):
        # Issue #1933: the minigame has no palette anywhere, so the pixel-art
        # pack's palette-snap step cannot run — it is skipped, and the user is
        # warned in plain words where the pack is chosen and in `dd check`.
        from depthdriver.core.check import run_check

        set_style_pack(self.root, "pixel-art@1")
        game = load_game(self.root)
        self.assertEqual(game.problems, [])
        for t in ("hero", "slime", "coin"):
            steps = packs.chain_steps(game.pack, game, t)
            self.assertNotIn("palette-snap", [s["step"] for s in steps])
            finish = [s for s in chain.chain_for(game, t)["stages"] if s["id"] == "finish"][0]
            self.assertNotIn("pack:finish:palette-snap", [s["id"] for s in finish["steps"]])
        self.assertIn(packs.PALETTE_SNAP_WARNING, game.warnings)
        result = run_check(game)
        self.assertTrue(result["ok"])
        self.assertIn(packs.PALETTE_SNAP_WARNING, result["notes"])
        self.assertEqual(chain.check_chains(game), [])

    def test_a_palette_keeps_the_snap_step_and_no_warning(self):
        # Issue #1933: a game WITH a palette still gets the step, and no warning.
        from depthdriver.core.check import run_check

        set_style_pack(self.root, "pixel-art@1")
        toml = (self.root / "depthdriver.toml").read_text(encoding="utf-8")
        (self.root / "depthdriver.toml").write_text(
            toml.replace('[style]\n', '[style]\npalette = "gamepal"\n', 1), encoding="utf-8")
        game = load_game(self.root)
        self.assertEqual(game.problems, [])
        # No palette warning — the only warnings standing are the #1905
        # overlap flags for Hero and Coin, whose own pixel steps the pack's
        # pixelate now stands beside.
        self.assertEqual(game.warnings, packs.overlap_warnings(game.pack, game))
        self.assertNotIn(packs.PALETTE_SNAP_WARNING, game.warnings)
        snap = [s for s in packs.chain_steps(game.pack, game, "slime") if s["step"] == "palette-snap"]
        self.assertEqual(len(snap), 1)
        self.assertEqual(snap[0]["params"]["palette"], "gamepal")
        self.assertNotIn(packs.PALETTE_SNAP_WARNING, run_check(game)["notes"])


class TestPackSecondStep(TempDirCase):
    """Issue #1905: a pack's second step of the same kind stands in the chain.

    The filing's twopix pack names pixelate in Shape and in Finish; the Finish
    one used to vanish without a word. The Author's ruling (2026-12-13): neither
    an overlapping type step nor a pack step is silently dropped — the overlap
    is flagged, and each step can be switched off on its own."""

    def setUp(self):
        super().setUp()
        self.root = Path(self.td.name) / "game"
        shutil.copytree(FIXTURE, self.root)

    def _write_pack(self, pack_id: str, chain_yaml: str):
        pack_dir = self.root / "depthdriver" / "styles" / pack_id
        pack_dir.mkdir(parents=True)
        (pack_dir / "style.yaml").write_text(
            f"schema: dd.style/1\nid: {pack_id}\nversion: 2.0.0\nlabel: {pack_id}\nchain:\n{chain_yaml}",
            encoding="utf-8")
        set_style_pack(self.root, f"{pack_id}@2")

    def _game(self):
        toml = (self.root / "depthdriver.toml").read_text(encoding="utf-8")
        (self.root / "depthdriver.toml").write_text(
            toml.replace('[style]\n', '[style]\npalette = "gamepal"\n', 1), encoding="utf-8")
        return load_game(self.root)

    def test_the_filings_twopix_pack_keeps_both_pixelates(self):
        from depthdriver.core.check import run_check

        self._write_pack("twopix",
                         "  shape: [{step: pixelate, to: 32}]\n"
                         "  finish: [{step: pixelate, to: canvas_px},"
                         " {step: palette-snap, palette: from_style_or_game}]\n")
        game = self._game()
        self.assertEqual(game.problems, [])
        self.assertEqual(packs.validate_pack(game.pack), [])
        inst = chain.pack_instances(game, "lore")
        self.assertEqual([i["id"] for i in inst],
                         ["pack:shape:pixelate", "pack:finish:pixelate", "pack:finish:palette-snap"])
        self.assertEqual(inst[0]["params"]["to"], 32)
        self.assertEqual(inst[1]["params"]["to"], 64)  # canvas_px, resolved
        stages = {s["id"]: [i["id"] for i in s["steps"]] for s in chain.chain_for(game, "lore")["stages"]}
        self.assertIn("pack:shape:pixelate", stages["shape"])
        self.assertEqual(stages["finish"][-3:],
                         ["pack:finish:pixelate", "pack:finish:palette-snap", "export"])
        self.assertEqual(chain.check_chains(game), [])
        result = run_check(game)
        self.assertTrue(result["ok"])
        # Lore has no pixelate of its own, so twopix flags nothing for it;
        # Hero and Coin do, and each is flagged once in check's notes.
        flagged = packs.overlap_warnings(game.pack, game)
        self.assertEqual(len(flagged), 2)
        self.assertFalse(any(w.startswith("Lore ") for w in flagged))
        for w in flagged:
            self.assertIn(w, result["notes"])

    def test_two_of_a_kind_in_one_stage_are_numbered(self):
        self._write_pack("twostep",
                         "  finish: [{step: pixelate, to: 32}, {step: pixelate, to: 64}]\n")
        game = self._game()
        inst = chain.pack_instances(game, "slime")
        self.assertEqual([i["id"] for i in inst], ["pack:finish:pixelate", "pack:finish:pixelate-2"])
        self.assertEqual([i["params"]["to"] for i in inst], [32, 64])
        ids = [i["id"] for i in chain.base_instances(game, "slime")]
        self.assertIn("pack:finish:pixelate", ids)
        self.assertIn("pack:finish:pixelate-2", ids)
        # Each numbered step switches off on its own.
        steps, problems = chain.apply_edits(game, "slime", [
            {"op": "bypass", "step": "pack:finish:pixelate-2"}])
        self.assertEqual(problems, [])
        self.assertEqual([(s["id"], s["bypassed"]) for s in steps if s["source"] == "pack"],
                         [("pack:finish:pixelate", False), ("pack:finish:pixelate-2", True)])

    def test_the_overlapping_steps_switch_off_independently(self):
        set_style_pack(self.root, "pixel-art@1")
        game = self._game()
        steps, problems = chain.apply_edits(game, "hero", [
            {"op": "bypass", "step": "pack:finish:pixelate"}])
        self.assertEqual(problems, [])
        by_id = {s["id"]: s for s in steps}
        self.assertTrue(by_id["pack:finish:pixelate"]["bypassed"])
        self.assertFalse(by_id["animation"]["bypassed"])
        steps, problems = chain.apply_edits(game, "hero", [
            {"op": "bypass", "step": "animation"}])
        self.assertEqual(problems, [])
        by_id = {s["id"]: s for s in steps}
        self.assertTrue(by_id["animation"]["bypassed"])
        self.assertFalse(by_id["pack:finish:pixelate"]["bypassed"])


class TestPackStepsInThePlan(TempDirCase):
    """Pack steps are steps in flow.plan and the subject step list: they gate like
    any step, and a subject's own edits can name them."""

    def setUp(self):
        super().setUp()
        self.root = Path(self.td.name) / "game"
        shutil.copytree(FIXTURE, self.root)
        set_style_pack(self.root, "pixel-art@1")
        # A palette, so the pack's palette-snap step is in the chain (its
        # no-palette skip is issue #1933, covered in TestPackGameIntegration).
        toml = (self.root / "depthdriver.toml").read_text(encoding="utf-8")
        (self.root / "depthdriver.toml").write_text(
            toml.replace('[style]\n', '[style]\npalette = "gamepal"\n', 1), encoding="utf-8")
        self.game = load_game(self.root)

    def test_plan_rows_include_pack_steps(self):
        from depthdriver import flow

        rows = flow.plan(self.game, "slime")
        self.assertEqual([r["id"] for r in rows][-3:],
                         ["pack:finish:pixelate", "pack:finish:palette-snap", "export"])
        snap = rows[-2]
        self.assertEqual(snap["source"], "pack")
        self.assertEqual(snap["step_kind"], "palette-snap")
        self.assertEqual(snap["actions"], ["palette-snap"])
        self.assertEqual(snap["stage"], "finish")
        self.assertEqual(snap["fields"], [])
        self.assertEqual(snap["params"], {"palette": "gamepal"})
        # hero's own pixel step does not swallow the pack's pixelate (issue
        # #1905): both pack steps are rows in hero's plan too.
        hero = flow.plan(self.game, "hero")
        self.assertEqual([r["id"] for r in hero if r["source"] == "pack"],
                         ["pack:finish:pixelate", "pack:finish:palette-snap"])

    def test_pack_steps_gate_and_can_be_approved(self):
        from depthdriver import flow
        from depthdriver.core.store import Layout, Store

        store = Store(self.game, Layout.sim(self.game))
        doc = store.create("slime", "Packy")
        rows = {r["id"]: r for r in flow.states(self.game, doc, [], pictures=picreg)}
        self.assertEqual(rows["pack:finish:palette-snap"]["blocked_by"], "start")
        self.assertFalse(rows["pack:finish:palette-snap"]["available"])
        # With everything before them approved, the pack steps gate each other in
        # order — and nothing else holds them: no fields, no pictures needed.
        done = {sid: {"done_at": "2026-01-01 00:00"} for sid in ("start", "details", "look", "small", "big")}
        doc["studio"] = {"steps": done}
        rows = {r["id"]: r for r in flow.states(self.game, doc, [], pictures=picreg)}
        pixel = rows["pack:finish:pixelate"]
        self.assertTrue(pixel["available"])
        self.assertTrue(pixel["can_finish"])
        snap = rows["pack:finish:palette-snap"]
        self.assertEqual(snap["blocked_by"], "pack:finish:pixelate")
        self.assertEqual(snap["blocked_by_label"], "Turn into pixel art")
        done["pack:finish:pixelate"] = {"done_at": "2026-01-01 00:01"}
        rows = {r["id"]: r for r in flow.states(self.game, doc, [], pictures=picreg)}
        self.assertTrue(rows["pack:finish:palette-snap"]["can_finish"])
        self.assertTrue(rows["export"]["available"] is False)  # export waits for the snap

    def test_edits_can_name_pack_steps(self):
        steps, problems = chain.apply_edits(self.game, "slime", [
            {"op": "bypass", "step": "pack:finish:pixelate"},
            {"op": "move", "step": "pack:finish:pixelate", "to": "big"},
        ])
        self.assertEqual(problems, [])
        self.assertEqual([(s["id"], s["bypassed"]) for s in steps if s["source"] == "pack"],
                         [("pack:finish:pixelate", True), ("pack:finish:palette-snap", False)])
        ids = [s["id"] for s in steps]
        self.assertLess(ids.index("pack:finish:pixelate"), ids.index("big"))


class TestPackStudio(TempDirCase):
    def setUp(self):
        super().setUp()
        self.root = Path(self.td.name) / "game"
        shutil.copytree(FIXTURE, self.root)
        self.backend = SimBackend(load_game(self.root))

    def test_registry_lists_packs_and_no_active_pack(self):
        reg = self.backend.registry()
        self.assertEqual([p["id"] for p in reg["packs"]["packs"]], ["flat-finish", "pixel-art"])
        self.assertEqual(reg["packs"]["broken"], [])
        self.assertIsNone(reg["pack"])

    def test_set_pack_warns_when_the_game_has_no_palette(self):
        # Issue #1933: the warning appears where the pack is chosen.
        result = self.backend.set_pack({"pack": "pixel-art@1"})
        self.assertIn(packs.PALETTE_SNAP_WARNING, result["warnings"])

    def test_set_pack_flags_the_pixel_overlap(self):
        # Issue #1905: the overlap flag appears where the pack is chosen —
        # Hero and Coin already have a pixel step of their own.
        result = self.backend.set_pack({"pack": "pixel-art@1"})
        flagged = [w for w in result["warnings"] if "already has its own pixelate step" in w]
        self.assertEqual(len(flagged), 2)
        self.assertTrue(any(w.startswith("Hero ") for w in flagged))
        self.assertTrue(any(w.startswith("Coin ") for w in flagged))
        self.backend.set_pack({"pack": None})
        result = self.backend.set_pack({"pack": "flat-finish@1"})
        self.assertIn(packs.PALETTE_SNAP_WARNING, result["warnings"])

    def test_set_pack_in_practice_mode_stays_in_practice(self):
        self.backend.set_pack({"pack": "pixel-art@1"})
        self.assertEqual(self.backend.active_pack()["id"], "pixel-art")
        self.assertEqual(self.backend.active_pack()["preview"], "crisp")
        overlay = json.loads((self.backend.layout.subjects.parent / "pack.json").read_text(encoding="utf-8"))
        self.assertEqual(overlay, {"pack": "pixel-art@1"})
        # The game's own toml is untouched: practice never writes it.
        self.assertNotIn("pack =", (self.root / "depthdriver.toml").read_text(encoding="utf-8"))
        self.backend.set_pack({"pack": None})
        self.assertIsNone(self.backend.active_pack())

    def test_set_pack_refuses_unknown_pack(self):
        with self.assertRaisesRegex(ApiError, "no pack 'no-such-pack'"):
            self.backend.set_pack({"pack": "no-such-pack"})

    def test_palette_snap_job_needs_a_palette(self):
        from depthdriver.jobs import Job

        # The minigame style lock names no palette, so the fake job refuses in plain words.
        doc = self.backend.store.create("hero", "Test hero")
        job = Job("palette-snap", doc["id"], {}, gpu=False, simulated=True)
        job.step = "art"
        with self.assertRaisesRegex(ApiError, "no palette to snap to"):
            self.backend.body_for("palette-snap", doc["id"], {})(job)


class TestPackSetup(unittest.TestCase):
    """The declared local setup (issue #1820): a pack's `setup` names,
    per workflow kind, the workflow, the LoRA stack and the presets the
    local route runs with — where `suggests` only ever suggested."""

    SETUP = {"still": {"workflow": "qwen-int8",
                       "loras": [{"name": "ink.safetensors", "strength": 0.6}, {"name": "line.safetensors"}],
                       "settings": {"steps": 12}}}

    def test_normalize_fills_the_setup_defaults(self):
        pack = packs.normalize_pack({**PIXEL_ART, "setup": self.SETUP})
        entry = pack["setup"]["still"]
        self.assertEqual(entry["workflow"], "qwen-int8")
        self.assertEqual(entry["loras"], [{"name": "ink.safetensors", "strength": 0.6},
                                          {"name": "line.safetensors", "strength": 1.0}])
        self.assertEqual(entry["settings"], {"steps": 12})
        bare = packs.normalize_pack({**PIXEL_ART, "setup": {"edit": {}}})
        self.assertEqual(bare["setup"]["edit"], {"workflow": None, "loras": [], "settings": {}})
        self.assertEqual(packs.normalize_pack(PIXEL_ART)["setup"], {})

    def test_setup_for_reads_the_declared_word(self):
        pack = packs.normalize_pack({**PIXEL_ART, "setup": self.SETUP})
        self.assertEqual(packs.setup_for(pack, "still")["workflow"], "qwen-int8")
        self.assertIsNone(packs.setup_for(pack, "edit"))
        self.assertIsNone(packs.setup_for(None, "still"))
        self.assertIsNone(packs.setup_for(packs.normalize_pack(PIXEL_ART), "still"))

    def test_validate_pack_judges_the_setup(self):
        def problems(setup):
            return packs.validate_pack(packs.normalize_pack({**PIXEL_ART, "setup": setup}))

        self.assertFalse([p for p in problems(self.SETUP) if "setup" in p])
        self.assertTrue(any("not a workflow kind" in p for p in problems({"bogus": {}})))
        self.assertTrue(any("no workflow" in p for p in problems({"still": {"workflow": "nope"}})))
        # qwen-int8-edit is an edit workflow standing under the still kind.
        self.assertTrue(any("not a still one" in p
                            for p in problems({"still": {"workflow": "qwen-int8-edit"}})))
        self.assertTrue(any("not a fill value name" in p
                            for p in problems({"still": {"settings": {"Not A Name": 1}}})))

    def test_the_summary_carries_the_setup(self):
        pack = packs.normalize_pack({**PIXEL_ART, "setup": self.SETUP})
        summary = packs.pack_summary(pack, "builtin", "styles/pixel-art/style.yaml")
        self.assertEqual(summary["setup"]["still"]["workflow"], "qwen-int8")
        self.assertEqual(summary["setup"]["still"]["settings"], {"steps": 12})


class TestPackLook(unittest.TestCase):
    """Issue #1816: a pack declares the project's look — a track and a
    camera profile — and a project can create a pack of its own."""

    def test_normalize_and_summary_carry_the_look(self):
        pack = packs.normalize_pack({**PIXEL_ART, "track": "metroidvania", "camera": "side"})
        self.assertEqual(pack["track"], "metroidvania")
        self.assertEqual(pack["camera"], "side")
        bare = packs.normalize_pack(PIXEL_ART)
        self.assertEqual((bare["track"], bare["camera"]), ("", ""))
        summary = packs.pack_summary(pack, "builtin", "styles/pixel-art/style.yaml")
        self.assertEqual(summary["track"], "metroidvania")
        self.assertEqual(summary["camera"], "side")

    def test_create_pack_writes_an_empty_pack_in_the_projects_styles(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            pack = packs.create_pack(root, "my-look", label="My look",
                                     track="roguelike", camera="top-down")
            self.assertTrue((root / "depthdriver" / "styles" / "my-look" / "style.yaml").is_file())
            self.assertEqual(pack["id"], "my-look")
            self.assertEqual(pack["track"], "roguelike")
            self.assertEqual(pack["camera"], "top-down")
            listed = packs.list_packs(root)
            self.assertIn("my-look", [p["id"] for p in listed["packs"]])
            with self.assertRaisesRegex(ValueError, "already stands"):
                packs.create_pack(root, "my-look")
            with self.assertRaisesRegex(ValueError, "already stands"):
                packs.create_pack(root, "pixel-art")


if __name__ == "__main__":
    unittest.main()
