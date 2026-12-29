"""Studio forms derived from the catalog: the DD input declarations behind the
adjust panel, the setting keys derived from them, and the form plan a catalog
action's fields produce (driven in node, where the studio's JS runs).

The point of the derivation: a new action added to the catalog gets a working
form with no new studio code, and the adjust panel's fields are the catalog's
DD input declarations, not a list hand-kept in the studio.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import types
import unittest
from pathlib import Path
from unittest import mock

from depthdriver import shipcatalog as catalog
from depthdriver.drivers import run as runner
from depthdriver.studio import backend as backend_mod

REPO = Path(__file__).resolve().parents[2]
PLAN_TS = REPO / "depthdriver" / "studio" / "app" / "src" / "surfaces" / "form-plan.ts"


class DdInputDeclarations(unittest.TestCase):
    def test_every_workflow_input_is_declared(self):
        declared = catalog.dd_inputs()
        used = {i for w in catalog.workflows() for i in w.get("inputs") or []}
        missing = {u for u in used if u.removeprefix("DD:") not in declared}
        self.assertEqual(missing, set(), "workflow DD inputs with no declaration in workflows/catalog.yaml")
        for name, spec in declared.items():
            self.assertIn(spec["kind"], ("long", "text", "number", "picture", "mesh", "save"), name)
            self.assertTrue(spec["label"], name)

    def test_adjust_fields_are_the_declared_adjustable_inputs(self):
        fields = catalog.adjust_fields()
        self.assertEqual([f["name"] for f in fields],
                         ["prompt", "negative", "seed", "strength", "denoise", "steps", "width", "height"])
        for f in fields:
            self.assertTrue(f["label"], f["name"])
            if f["kind"] == "number":
                self.assertEqual(f["in"], "settings", f["name"])
                self.assertTrue(f["help"], f["name"])
            else:
                self.assertNotIn("in", f, f["name"])
        strength = next(f for f in fields if f["name"] == "strength")
        self.assertTrue(strength["float"])
        self.assertEqual((strength["min"], strength["max"]), (0, 1))
        denoise = next(f for f in fields if f["name"] == "denoise")
        self.assertTrue(denoise["float"])
        self.assertEqual((denoise["min"], denoise["max"]), (0, 1))

    def test_setting_keys_come_from_the_declarations(self):
        want = ("seed", "strength", "denoise", "steps", "width", "height")
        self.assertEqual(catalog.setting_keys(), want)
        self.assertEqual(runner.SETTING_KEYS, want)
        self.assertEqual(backend_mod.SETTING_KEYS, want)
        self.assertEqual(backend_mod.FLOAT_SETTING_KEYS, frozenset({"strength", "denoise"}))

    def test_info_serves_the_adjust_fields(self):
        from depthdriver.config.load import load_game
        from depthdriver.studio.sim import SimBackend
        from tests.helpers import cleanup, fresh_game

        root = fresh_game()
        try:
            info = SimBackend(load_game(root)).info()
            self.assertEqual(info["adjust_fields"], catalog.adjust_fields())
            self.assertEqual(info["setting_keys"], list(catalog.setting_keys()))
        finally:
            cleanup(root)


class CommandFields(unittest.TestCase):
    """The fields the studio form is built from: catalog hints ride through
    commands() untouched, and a synthetic action's varied fields all survive."""

    def test_synthetic_action_fields_ride_through(self):
        synthetic = {
            "label": "Synthetic", "makes": "still", "takes": "none", "gpu": False,
            "subject": "required", "recipe": False, "prompt": False,
            "workflow_kind": None, "family": None, "wired": True,
            "fields": [
                {"name": "pic", "kind": "still", "label": "Start picture", "required": True},
                {"name": "note", "kind": "text", "label": "Note", "widget": "textarea",
                 "placeholder": "Say it", "ask": "What note?"},
                {"name": "mode", "kind": "choice", "label": "Mode", "options": ["a", "b"], "default": "b"},
                {"name": "out", "kind": "path", "label": "Out", "advanced": True,
                 "default": "{wip}/gen/{subject}-x-{stamp}.png"},
                {"name": "wf", "kind": "path", "label": "Workflow", "fill": "recipe"},
                {"name": "flag", "kind": "bool", "label": "Flag"},
            ],
        }
        game = types.SimpleNamespace(lists={})
        with mock.patch.dict(catalog.actions(), {"synthetic": synthetic}):
            # actions() is cached; commands() reads it, so patch the cache's dict in place.
            row = backend_mod.commands(game)["synthetic"]
        by_name = {f["name"]: f for f in row["fields"]}
        self.assertEqual(by_name["note"]["widget"], "textarea")
        self.assertEqual(by_name["note"]["ask"], "What note?")
        self.assertEqual(by_name["out"]["default"], "{wip}/gen/{subject}-x-{stamp}.png")
        self.assertTrue(by_name["out"]["advanced"])
        self.assertEqual(by_name["wf"]["fill"], "recipe")
        self.assertEqual(by_name["mode"]["options"], ["a", "b"])


@unittest.skipUnless(shutil.which("node"), "node not available to drive the form plan")
class FormPlan(unittest.TestCase):
    """The pure form plan (web/js/form_plan.js) driven in node: each declared
    input type maps to its control with defaults/ranges/choices, a synthetic
    action yields a complete form, and representative existing actions plan
    exactly the controls their hand-built forms rendered."""

    def plan(self, fields, ctx=None):
        script = (
            f"import {{ planForm, missingMessage }} from {json.dumps(str(PLAN_TS))};\n"
            f"const fields = {json.dumps(fields)};\n"
            f"const ctx = {json.dumps(ctx or {})};\n"
            "ctx.word = (s) => String(s).replace(/[-_]+/g, ' ').replace(/^\\w/, (c) => c.toUpperCase());\n"
            "const plan = planForm(fields, ctx);\n"
            "console.log(JSON.stringify(plan));\n"
        )
        out = subprocess.run(["node", "--experimental-strip-types", "--input-type=module", "-e", script],
                             capture_output=True, text=True, cwd=REPO)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def test_each_declared_type_maps_to_its_control(self):
        fields = [
            {"name": "pic", "kind": "still", "label": "Start picture", "required": True},
            {"name": "model", "kind": "glb", "label": "Model"},
            {"name": "role", "kind": "role", "label": "Role", "ask": "What to check it against", "required": True},
            {"name": "tries", "kind": "int", "label": "Tries", "default": 3},
            {"name": "note", "kind": "text", "label": "Note", "widget": "textarea", "placeholder": "Say it"},
            {"name": "plain", "kind": "text", "label": "Plain"},
            {"name": "mode", "kind": "choice", "label": "Mode", "options": ["a", "b"],
             "labels": {"a": "Aye"}, "default": "b"},
            {"name": "anim", "kind": "clip", "label": "Clip", "ask": "Which animation", "required": True},
            {"name": "out", "kind": "path", "label": "Out", "required": True, "advanced": True,
             "default": "{wip}/gen/{subject}-x-{stamp}.png"},
            {"name": "flag", "kind": "bool", "label": "Flag"},
            {"name": "wf", "kind": "path", "label": "Workflow", "fill": "recipe"},
        ]
        ctx = {"roles": ["check-front"], "clips": ["walk", "idle"], "firstMissingClip": "idle",
               "from": {"path": "p.png", "kind": "still"}, "fromView": "front",
               "wip": "WIP", "subject": "hero", "stamp": "zz"}
        by = {p["name"]: p for p in self.plan(fields, ctx)}
        self.assertEqual((by["pic"]["control"], by["pic"]["value"]), ("picture", "p.png"))
        self.assertEqual((by["model"]["control"], by["model"]["pool"], by["model"]["label"]),
                         ("picture", "mesh", "Model (optional)"))
        self.assertEqual((by["role"]["control"], by["role"]["value"], by["role"]["label"]),
                         ("role", "check-front", "What to check it against"))
        self.assertEqual((by["tries"]["control"], by["tries"]["value"]), ("number", 3))
        self.assertEqual((by["note"]["control"], by["note"]["placeholder"]), ("longtext", "Say it"))
        self.assertEqual(by["plain"]["control"], "text")
        self.assertEqual(by["mode"]["value"], "b")
        self.assertEqual(by["mode"]["options"], [{"value": "a", "label": "Aye"}, {"value": "b", "label": "B"}])
        self.assertEqual((by["anim"]["control"], by["anim"]["value"]), ("choice", "idle"))
        self.assertEqual((by["out"]["group"], by["out"]["value"]), ("advanced", "WIP/gen/hero-x-zz.png"))
        self.assertEqual((by["flag"]["control"], by["flag"]["value"]), ("toggle", False))
        self.assertEqual(by["wf"]["control"], "none", "a recipe-filled field is not asked")

    def test_number_ranges_ride_through(self):
        fields = catalog.adjust_fields()
        by = {p["name"]: p for p in self.plan(fields)}
        self.assertEqual(by["prompt"]["control"], "longtext")
        self.assertEqual(by["negative"]["control"], "longtext")
        self.assertEqual((by["strength"]["min"], by["strength"]["max"], by["strength"]["step"]), (0, 1, 0.05))
        self.assertEqual(by["seed"]["label"], "Variation number")
        self.assertEqual(by["width"]["help"], "Pixels.")

    def test_existing_actions_plan_like_their_hand_built_forms(self):
        game = types.SimpleNamespace(lists={})
        cmds = backend_mod.commands(game)
        # frame: the out path sits under Details with its generated default.
        plan = self.plan(cmds["frame"]["fields"], {"wip": "WIP", "subject": "hero", "stamp": "zz"})
        by = {p["name"]: p for p in plan}
        self.assertEqual(by["image"]["group"], "main")
        self.assertEqual((by["out"]["group"], by["out"]["value"]), ("advanced", "WIP/gen/hero-framed-zz.png"))
        # tune: the workflow is recipe-filled (not asked); turns asks the catalog's question.
        plan = self.plan(cmds["tune"]["fields"], {"roles": []})
        by = {p["name"]: p for p in plan}
        self.assertEqual(by["workflow"]["control"], "none")
        self.assertEqual(by["turns"]["label"], "How many tries")
        # correct: its workflow IS asked, under Details.
        plan = self.plan(cmds["correct"]["fields"], {"roles": []})
        by = {p["name"]: p for p in plan}
        self.assertEqual((by["workflow"]["control"], by["workflow"]["group"]), ("text", "advanced"))
        # wang: the step table's first row pre-fills by name.
        plan = self.plan(cmds["wang"]["fields"],
                         {"prefill": {"kind": "seamless", "from": "grass", "to": "stone", "size": "64"}})
        by = {p["name"]: p for p in plan}
        self.assertEqual(by["kind"]["value"], "seamless")
        self.assertEqual(by["from"]["value"], "grass")
        self.assertEqual(by["size"]["value"], "64")
        # edit: the change is asked over a few lines, with the catalog's words.
        plan = self.plan(cmds["edit"]["fields"], {})
        by = {p["name"]: p for p in plan}
        self.assertEqual((by["text"]["control"], by["text"]["label"], by["text"]["placeholder"]),
                         ("longtext", "What should change?", "Say what should change"))
        self.assertEqual(by["passes"]["group"], "advanced")
        # export: the declared bypass toggle renders; areas stays unrendered, as before.
        plan = self.plan(cmds["export"]["fields"], {})
        by = {p["name"]: p for p in plan}
        self.assertEqual(by["bypass"]["control"], "toggle")
        self.assertEqual(by["areas"]["control"], "none")
        # body: the four plates sit under Details; the layout choice keeps its default.
        plan = self.plan(cmds["body"]["fields"], {})
        by = {p["name"]: p for p in plan}
        self.assertTrue(all(by[p]["group"] == "advanced" for p in ("front", "left", "back", "right")))
        self.assertEqual(by["mesh"]["value"], "hunyuan")


class CandidateDeclarations(unittest.TestCase):
    """The catalog's candidates section (issue #2930): model files standing
    in the store for an undecided evaluation, declared where a store census
    reads declarations — never as workflow rows, since no workflow loads
    them."""

    def test_candidates_carry_the_declaration_fields(self):
        entries = catalog.candidates()
        self.assertTrue(entries, "the standing candidates stand declared")
        for entry in entries:
            for key in ("file", "folder", "size", "license", "source", "card", "state"):
                self.assertTrue(entry.get(key), f"{entry.get('file')}: missing {key}")
            self.assertIn(entry["state"], ("standing", "chosen", "refused"), entry["file"])
            self.assertGreater(entry["size"], 0, entry["file"])

    def test_no_candidate_is_a_workflow_load(self):
        loaded = {f for w in catalog.workflows() for f in (w.get("models") or {}).get("files") or []}
        for entry in catalog.candidates():
            self.assertNotIn(entry["file"], loaded, entry["file"])

    def test_the_workflows_document_validates_with_the_section(self):
        from depthdriver.config.schema import validate
        self.assertEqual(validate(catalog.read_catalog("workflows"), "workflows"), [])


class KindWords(unittest.TestCase):
    """Every workflow kind in the catalog has its plain word in
    KIND_WORDS. A kind without one falls back to its raw id wherever
    the table is read — the Verify page showed a group literally
    named 'segment' (#525)."""

    def test_every_workflow_kind_has_a_word(self):
        kinds = {w["kind"] for w in catalog.workflows()}
        missing = sorted(k for k in kinds if k not in catalog.KIND_WORDS)
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
