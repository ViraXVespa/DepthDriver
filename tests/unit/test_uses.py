"""Issue #1779: the [uses] project use settings.

The resolver's lines (defaults are today's behaviour, the gates, the
media routing, the agent clamp, the absorbed declarations), the
schema and the reserved value's plain-words refusal, the mapping
guard, and the two scoped readers the acceptance names: `dd doctor`
(Blender a note, not a fix, for a project that uses no 3D; the
model-file and picks legs scoped to the kinds in use) and `dd setup`
(the download plan narrowed to the kinds the project uses).
"""
import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from depthdriver.cli.main import main
from depthdriver.config import uses as uses_mod
from depthdriver.config.load import load_game
from depthdriver import shipcatalog as catalog
from depthdriver import hwprofiles as profiles
from depthdriver.core.check import run_check
from depthdriver.setup import core as setup_core
from tests.helpers import cleanup, fresh_game


def _game(toml: str = ""):
    game = fresh_game()
    if toml:
        with open(game / "depthdriver.toml", "a", encoding="utf-8") as fh:
            fh.write(toml)
    return game


def _uses(toml: str = ""):
    game = _game(toml)
    try:
        return uses_mod.effective_uses(load_game(game))
    finally:
        cleanup(game)


class Resolver(unittest.TestCase):
    def test_no_uses_table_is_todays_behaviour(self):
        # The acceptance's back-compat line: a project with no [uses]
        # table keeps everything it has now, on every one of the
        # sixteen lines.
        uses = _uses()
        self.assertEqual(uses.media, "local")
        self.assertTrue(uses.review)
        self.assertEqual(uses.bodies, "both")
        self.assertEqual(uses.animation, uses_mod.ANIMATION_VALUES)
        for key in ("video", "sound", "voice", "world", "paperdoll", "scenes",
                    "gameplay", "source_material", "testing", "dataset"):
            self.assertTrue(getattr(uses, key), key)
        self.assertEqual(uses.sprite_look, "baked")
        self.assertEqual(uses.delivery, "godot")
        self.assertEqual(uses.clamps, ())
        for kind in profiles.KINDS:
            self.assertTrue(uses.kind_used(kind), kind)

    def test_bodies_2d_closes_the_mesh_and_refine_kinds(self):
        # The card's specimen family: 2D bodies means the mesh and
        # refine kinds are not used, and the reason names the setting.
        uses = _uses('\n[uses]\nbodies = "2d"\n')
        self.assertFalse(uses.kind_used("mesh"))
        self.assertFalse(uses.kind_used("refine"))
        self.assertTrue(uses.kind_used("still"))
        self.assertIn("no 3D bodies", uses.gate_why("mesh"))

    def test_animation_values_gate_the_frames_and_segment_kinds(self):
        uses = _uses('\n[uses]\nanimation = ["cutout"]\n')
        self.assertTrue(uses.gate_open("segment"))
        self.assertFalse(uses.gate_open("frames"))
        self.assertIn("frames animation", uses.gate_why("frames"))

    def test_blender_is_needed_only_by_3d_bodies_or_the_3d_rig(self):
        self.assertFalse(_uses('\n[uses]\nbodies = "2d"\nanimation = ["imported"]\n').uses_blender())
        self.assertTrue(_uses('\n[uses]\nbodies = "2d"\nanimation = ["rig3d"]\n').uses_blender())
        self.assertTrue(_uses('\n[uses]\nbodies = "3d"\nanimation = []\n').uses_blender())

    def test_a_profile_left_out_removes_a_kind_the_project_uses(self):
        # Ground rule 3: effective use is the project setting AND the
        # machine. The 12 GB profile leaves review and video out on
        # purpose, so neither is used there however the project reads.
        game = _game()
        try:
            prof = profiles.all_profiles()["12gb"]
            uses = uses_mod.effective_uses(load_game(game), prof)
            self.assertTrue(uses.gate_open("review"))
            self.assertFalse(uses.kind_used("review", prof, {}))
            self.assertFalse(uses.kind_used("video", prof, {}))
            self.assertTrue(uses.kind_used("review", profiles.all_profiles()["16gb"], {}))
        finally:
            cleanup(game)

    def test_media_absorbs_the_generation_declaration(self):
        # The standing [generation] declaration is the resolver's
        # fallback: an agent-route game with no [uses] media resolves
        # to the agent route, and an explicit [uses] media wins.
        uses = _uses('\n[generation]\nbackend = "agent"\n[generation.agent]\ntool = "t"\n')
        self.assertEqual(uses.media, "agent")
        self.assertFalse(uses.kind_routed_local("still"))
        uses = _uses('\n[uses]\nmedia = "local"\n\n[generation]\nbackend = "agent"\n')
        self.assertEqual(uses.media, "local")
        self.assertTrue(uses.kind_routed_local("still"))

    def test_mixed_routes_each_kind_by_the_asset_kinds_it_serves(self):
        uses = _uses('\n[uses]\nmedia = "mixed"\n[uses.media_for]\nsound = "agent"\n')
        self.assertFalse(uses.kind_routed_local("audio"))
        self.assertTrue(uses.kind_routed_local("still"))
        self.assertTrue(uses.kind_routed_local("mesh"))
        uses = _uses('\n[uses]\nmedia = "mixed"\n[uses.media_for]\n'
                     'characters = "agent"\nbackgrounds = "agent"\neffects = "agent"\nsound = "agent"\n')
        self.assertFalse(uses.kind_routed_local("still"))
        self.assertFalse(uses.kind_routed_local("tile"))

    def test_the_agent_clamp_turns_off_what_the_agent_cannot_do(self):
        # The face proposal's own example, generalised: an agent whose
        # declared capabilities hold no review, video or audio turns
        # those three toggles off in effect, each clamp spoken.
        uses = _uses('\n[generation]\nbackend = "agent"\n[generation.agent]\ntool = "t"\n'
                     'capabilities = ["text-to-image", "image-edit"]\n')
        self.assertFalse(uses.review)
        self.assertFalse(uses.video)
        self.assertFalse(uses.sound)
        self.assertEqual(len(uses.clamps), 3)
        self.assertTrue(any("'review'" in c for c in uses.clamps))
        # A declared capability leaves its toggle standing.
        uses = _uses('\n[uses]\nmedia = "agent"\n[uses.agent]\ncan = ["image-to-video"]\n')
        self.assertTrue(uses.video)
        self.assertFalse(uses.review)
        # No list standing anywhere: no clamp — undeclared
        # capabilities are the route verdict's business.
        uses = _uses('\n[generation]\nbackend = "agent"\n[generation.agent]\ntool = "t"\n')
        self.assertTrue(uses.review)
        self.assertEqual(uses.clamps, ())

    def test_delivery_reads_the_export_list_when_uses_is_silent(self):
        # The fixture already carries an [export] section, so the
        # targets line is written into it, not appended as a second
        # table (which TOML refuses).
        for targets, want in ((["plain-files"], "files"), (["godot"], "godot")):
            game = fresh_game()
            try:
                path = game / "depthdriver.toml"
                text = path.read_text(encoding="utf-8")
                line = "targets = [" + ", ".join(f'"{t}"' for t in targets) + "]\n"
                path.write_text(text.replace("[export]\n", "[export]\n" + line, 1),
                                encoding="utf-8")
                self.assertEqual(uses_mod.effective_uses(load_game(game)).delivery, want)
            finally:
                cleanup(game)
        self.assertEqual(_uses('\n[uses]\ndelivery = "files"\n').delivery, "files")


class SchemaAndRefusal(unittest.TestCase):
    def test_a_full_uses_table_loads_without_problems(self):
        game = _game('\n[uses]\nmedia = "mixed"\nreview = false\nbodies = "2d"\n'
                     'animation = ["cutout", "imported"]\nvideo = false\nsound = true\n'
                     'voice = false\nworld = false\npaperdoll = false\nsprite_look = "baked"\n'
                     'scenes = false\ngameplay = false\nsource_material = false\ntesting = false\n'
                     'delivery = "files"\ndataset = false\n'
                     '[uses.media_for]\ncharacters = "local"\nsound = "agent"\n'
                     '[uses.agent]\ncan = ["text-to-image", "review"]\n')
        try:
            self.assertEqual(load_game(game).problems, [])
        finally:
            cleanup(game)

    def test_stacked_is_refused_in_plain_words(self):
        # sprite_look = "stacked" is a legal schema value (the schema
        # stays stable) and is refused at load, in plain words, until
        # sprite stacking is designed (issue #1944).
        game = _game('\n[uses]\nsprite_look = "stacked"\n')
        try:
            problems = load_game(game).problems
            self.assertTrue(any("stacked" in p and "reserved" in p and "1944" in p
                                for p in problems), problems)
        finally:
            cleanup(game)

    def test_a_value_outside_the_list_is_a_schema_problem(self):
        game = _game('\n[uses]\nbodies = "4d"\n')
        try:
            problems = load_game(game).problems
            self.assertTrue(any("[uses]" in p or "bodies" in p for p in problems), problems)
        finally:
            cleanup(game)


class ActionGating(unittest.TestCase):
    """Issue #1780: the mapping's action half — which [uses] line
    gates each Studio action, read through Uses.action_open."""

    def test_no_uses_table_leaves_every_action_open(self):
        uses = _uses()
        for name in catalog.actions():
            self.assertTrue(uses.action_open(name), name)
            self.assertIsNone(uses.action_why(name), name)

    def test_video_off_closes_the_video_actions(self):
        uses = _uses('\n[uses]\nvideo = false\n')
        for name in ("i2v", "film"):
            self.assertFalse(uses.action_open(name), name)
            self.assertIn("[uses]", uses.action_why(name))
        self.assertTrue(uses.action_open("generate"))

    def test_bodies_2d_closes_the_body_actions(self):
        uses = _uses('\n[uses]\nbodies = "2d"\n')
        for name in ("body", "edit", "rig", "mesh", "smooth"):
            self.assertFalse(uses.action_open(name), name)
        # A picture check and the still actions are not the body's.
        for name in ("generate", "proportion", "frame"):
            self.assertTrue(uses.action_open(name), name)

    def test_animation_values_gate_the_animation_actions(self):
        uses = _uses('\n[uses]\nanimation = ["cutout"]\n')
        self.assertTrue(uses.action_open("cutout"))
        for name in ("animate", "flatanim", "guide-redraw"):
            self.assertFalse(uses.action_open(name), name)
        # keyframes and sheet serve animation as such: an animation
        # list with anything in it leaves them open.
        for name in ("keyframes", "sheet"):
            self.assertTrue(uses.action_open(name), name)

    def test_no_animation_closes_the_animation_serving_actions(self):
        uses = _uses('\n[uses]\nanimation = []\n')
        for name in ("keyframes", "sheet", "animate", "cutout", "flatanim"):
            self.assertFalse(uses.action_open(name), name)
            self.assertIn("animation", uses.action_why(name))

    def test_the_single_purpose_toggles_gate_their_actions(self):
        uses = _uses("\n[uses]\npaperdoll = false\nsource_material = false\n"
                     "gameplay = false\nreview = false\nsound = false\nworld = false\n")
        for name in ("overlay", "ingest", "preview-run",
                     "reference", "tune", "review", "correct",
                     "sound", "tile", "wang"):
            self.assertFalse(uses.action_open(name), name)
        self.assertTrue(uses.action_open("preview"))
        self.assertTrue(uses.action_open("generate"))


class MappingGuard(unittest.TestCase):
    def test_the_shipped_mapping_covers_every_catalog_kind(self):
        self.assertEqual(uses_mod.mapping_problems(), [])

    def test_the_shipped_mapping_covers_every_catalog_action(self):
        self.assertEqual(uses_mod.mapping_problems(), [])

    def test_the_guard_names_an_unmapped_action(self):
        doc = catalog.uses_map()
        broken = {"kinds": doc["kinds"],
                  "actions": {k: v for k, v in doc["actions"].items() if k != "i2v"}}
        with mock.patch.object(catalog, "uses_map", return_value=broken):
            problems = uses_mod.mapping_problems()
        self.assertTrue(any("i2v" in p and "ungated" in p for p in problems), problems)

    def test_the_guard_names_a_gate_that_is_not_a_uses_line(self):
        doc = catalog.uses_map()
        broken = {"kinds": doc["kinds"],
                  "actions": {**doc["actions"], "i2v": {"gate": "nonsense"}}}
        with mock.patch.object(catalog, "uses_map", return_value=broken):
            problems = uses_mod.mapping_problems()
        self.assertTrue(any("i2v" in p and "not a [uses] line" in p for p in problems), problems)

    def test_the_guard_names_an_unmapped_kind(self):
        doc = catalog.uses_map()
        broken = {"kinds": {k: v for k, v in doc["kinds"].items() if k != "mesh"}}
        with mock.patch.object(catalog, "uses_map", return_value=broken):
            problems = uses_mod.mapping_problems()
        self.assertTrue(any("mesh" in p and "ungated" in p for p in problems), problems)

    def test_dd_check_carries_the_mapping_guard(self):
        game = _game()
        try:
            result = run_check(load_game(game), "test")
            texts = [e["text"] for e in result["entries"]]
            self.assertFalse(any("uses mapping" in t for t in texts), texts)
        finally:
            cleanup(game)


class DoctorScoping(unittest.TestCase):
    def _doctor(self, game, host_models: bool = True):
        with tempfile.TemporaryDirectory() as tmp:
            if host_models:
                (Path(tmp) / "comfy" / "models").mkdir(parents=True)
            host = Path(tmp) / "host.toml"
            host.write_text(f'[comfy]\nroot = "{Path(tmp) / "comfy"}"\n')
            env = {"DD_HOST_FILE": str(host), "DD_COMFY_URL": "http://127.0.0.1:9"}
            out = io.StringIO()
            with mock.patch.dict("os.environ", env), \
                    mock.patch("depthdriver.setup.doctor._blender", return_value=None), \
                    redirect_stdout(out):
                code = main(["doctor", "--game", str(game)])
            return code, out.getvalue()

    def test_a_2d_project_meets_no_blender_fix_and_no_mesh_files(self):
        # The card's specimen: a project that declares 2D bodies and
        # no 3D rig animation hears Blender's absence as a note, and
        # the model-file leg never judges the mesh, refine or video
        # kinds' files — while still judging the kinds it uses.
        game = _game('\n[uses]\nbodies = "2d"\nanimation = ["imported"]\nvideo = false\n')
        try:
            _code, out = self._doctor(game)
        finally:
            cleanup(game)
        self.assertNotIn("FIX Blender", out)
        self.assertIn("Blender: not found — this project uses no 3D bodies", out)
        self.assertIn("mesh: the project uses no 3D bodies", out)
        judged = [l for l in out.splitlines() if "model file" in l]
        self.assertTrue(any("FIX model file" in l for l in judged), judged[:3])
        for kind in ("mesh", "refine", "video"):
            files = {f for w in catalog.workflows() if w["kind"] == kind
                     for f in (w.get("models") or {}).get("files") or []}
            for name in files:
                self.assertFalse(any(name in l for l in judged), (kind, name))

    def test_an_unscoped_project_keeps_the_blender_fix(self):
        # What does not change: no [uses] table, and a missing Blender
        # is the fix it has always been.
        game = _game()
        try:
            _code, out = self._doctor(game)
        finally:
            cleanup(game)
        self.assertIn("FIX Blender: not found", out)


class SetupScoping(unittest.TestCase):
    def test_the_plan_narrows_to_the_kinds_the_project_uses(self):
        prof = profiles.all_profiles()["16gb"]
        game = _game('\n[uses]\nbodies = "2d"\nvideo = false\n')
        try:
            uses = uses_mod.effective_uses(load_game(game), prof)
        finally:
            cleanup(game)
        whole = setup_core.profile_workflows(prof)
        narrowed = setup_core.profile_workflows(prof, uses)
        self.assertIn(prof["models"]["still"], narrowed)
        self.assertIn(prof["models"]["review"], narrowed)
        self.assertNotIn(prof["models"]["mesh"], narrowed)
        self.assertNotIn(prof["models"]["refine"], narrowed)
        self.assertNotIn(prof["models"]["video"], narrowed)
        self.assertLess(len(narrowed), len(whole))

    def test_an_agent_media_project_downloads_nothing(self):
        prof = profiles.all_profiles()["16gb"]
        uses = _uses('\n[uses]\nmedia = "agent"\n')
        self.assertEqual(setup_core.profile_workflows(prof, uses), [])

    def test_no_uses_read_is_the_profiles_picks_whole(self):
        prof = profiles.all_profiles()["16gb"]
        self.assertEqual(setup_core.profile_workflows(prof),
                         [prof["models"][k] for k in profiles.KINDS if k in prof["models"]])


if __name__ == "__main__":
    unittest.main()
