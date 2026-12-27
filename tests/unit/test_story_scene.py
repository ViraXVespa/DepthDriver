"""The story-scene starter type (issue #227, docs/design/story-scenes.md).

A scene is a subject: details with its play facts, a cast step whose fixed
cast are `features` links (the player character is a role marker, never a
subject), a panel table, one ordered beat table for the script — dialogue
*keys* only, the words live with the dialogue — and variant panel sets as
data. These tests pin that record shape on the shipped template, on both
storage backends, and through the export contract (which carries sections
and links generically, so the proof is tests, not new export code).
"""
from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from depthdriver.config.load import load_game
from depthdriver.core.store import Layout, Store
from depthdriver.data import add_link, export_data, graph, load_relations, relation_for
from tests.helpers import REPO, RootCase, cleanup, template_game

PLAN_TS = REPO / "depthdriver" / "studio" / "app" / "src" / "surfaces" / "form-plan.ts"

DETAILS = {"summary": "Caught at the bins and talked into delving.",
           "plays_once": True, "skippable": True, "trigger": "after_creation"}
CAST = {"player_character": True}
PANELS = [
    {"id": "bins", "description": "A figure crouched by the refuse bins at dawn.",
     "cast": [], "player": "from-behind", "framing": "wide establishing shot"},
    {"id": "caught", "description": "The receptionist, arms folded, looking down.",
     "cast": ["guild-receptionist"], "player": "over-shoulder", "framing": "close two-shot"},
]
BEATS = [
    {"panel": "bins", "speaker": "", "player": False,
     "lines": ["scene.bins.1"], "variant": ""},
    {"panel": "caught", "speaker": "guild-receptionist", "player": False,
     "lines": ["scene.caught.1", "scene.caught.2"], "variant": ""},
    {"panel": "", "speaker": "", "player": True,
     "lines": ["scene.reply.1"], "variant": ""},
    {"panel": "caught", "speaker": "guild-receptionist", "player": False,
     "lines": ["scene.caught.3"], "variant": "with-bread"},
]
VARIANTS = [{"name": "with-bread", "when": "has_bread", "panels": ["bins", "caught"]}]
SECTIONS = {"details": DETAILS, "cast": CAST, "panels": {"panels": PANELS},
            "script": {"beats": BEATS}, "variants": {"variants": VARIANTS}}


def filled_store(root) -> Store:
    """A store holding one filled story scene and its two cast members."""
    game = load_game(root)
    store = Store(game, Layout.real(game))
    store.create("npc", "Guild Receptionist", "guild-receptionist")
    store.create("character", "Warden", "warden")
    store.create("item", "Loaf", "loaf")
    store.create("story-scene", "Caught at the Bins", "caught-at-the-bins")
    doc = store.load("caught-at-the-bins")
    for step, data in SECTIONS.items():
        doc["sections"][step]["data"] = data
    store.save(doc)
    add_link(store, "story-scene", "caught-at-the-bins", "features", "npc/guild-receptionist")
    add_link(store, "story-scene", "caught-at-the-bins", "features", "character/warden")
    return store


class TemplateShape(RootCase):
    def setUp(self):
        self.root = template_game("Scenes")
        self.game = load_game(self.root)

    def test_steps_and_columns(self):
        spec = self.game.types["story-scene"]
        self.assertEqual([s["id"] for s in spec["steps"]],
                         ["details", "cast", "panels", "script", "variants"])
        for step in spec["steps"]:
            if step["id"] == "panels":
                continue  # the panels step makes the pictures (scene-panel-art, #228)
            self.assertEqual(step["actions"], [], f"step {step['id']} must not generate")
        panels_step = next(s for s in spec["steps"] if s["id"] == "panels")
        self.assertEqual(panels_step["actions"],
                         ["generate", "composite", "variant", "tune", "review", "film", "sound"])
        self.assertEqual(panels_step["needs"], ["panels"])

        def field(step_id, key):
            step = next(s for s in spec["steps"] if s["id"] == step_id)
            return next(f for f in step["fields"] if f.get("key") == key)

        details = {f["key"]: f for f in spec["steps"][0]["fields"]}
        self.assertEqual(details["summary"]["kind"], "long")
        self.assertEqual(details["plays_once"]["kind"], "bool")
        self.assertEqual(details["skippable"]["kind"], "bool")
        self.assertEqual(details["trigger"]["kind"], "text")

        cast = field("cast", "player_character")
        self.assertEqual(cast["kind"], "bool")

        panels = field("panels", "panels")
        self.assertEqual(panels["kind"], "table")
        self.assertTrue(panels["required"])
        self.assertEqual([c["key"] for c in panels["columns"]],
                         ["id", "description", "same_as", "changes", "cast",
                          "environment", "player",
                          "framing", "shot_size", "angle", "camera_move",
                          "camera_speed", "action", "seconds", "transition",
                          "transition_seconds", "clip", "slot",
                          "slot_x", "slot_y", "slot_scale"])
        slot_cols = {c["key"]: c for c in panels["columns"]}
        # The panel-to-panel reference (issue #2566): a row names the
        # panel it stands as, and states in its own words what
        # changes; neither carries a default.
        self.assertEqual(slot_cols["same_as"]["kind"], "text")
        self.assertNotIn("default", slot_cols["same_as"])
        self.assertEqual(slot_cols["changes"]["kind"], "long")
        self.assertNotIn("default", slot_cols["changes"])
        # The scene's prop states (issue #2565): a table of their
        # own on the panels step — a panel, a prop, and the state a
        # row sets on it.
        props = field("panels", "props")
        self.assertEqual(props["kind"], "table")
        self.assertEqual([c["key"] for c in props["columns"]],
                         ["panel", "prop", "count", "position",
                          "arrangement"])
        prop_cols = {c["key"]: c for c in props["columns"]}
        self.assertEqual(prop_cols["count"]["kind"], "number")
        self.assertNotIn("default", prop_cols["count"])
        # The panel's sub-compositions (issues #2562, #2563): a
        # parts table of its own — a panel, a name, a kind (an inset
        # inside the frame, or a cut inside the shot), and the
        # part's own content, framing and register.
        parts = field("panels", "parts")
        self.assertEqual(parts["kind"], "table")
        self.assertEqual([c["key"] for c in parts["columns"]],
                         ["panel", "name", "kind", "description",
                          "framing", "register"])
        part_cols = {c["key"]: c for c in parts["columns"]}
        self.assertEqual(part_cols["kind"]["kind"], "choice")
        self.assertEqual(part_cols["kind"]["options"], ["inset", "cut"])
        self.assertEqual(sorted(part_cols["kind"]["labels"]),
                         ["cut", "inset"])
        self.assertNotIn("default", part_cols["kind"])
        self.assertEqual(part_cols["description"]["kind"], "long")
        # Authored animation (issues #2579, #2567): an animations
        # table of its own — a panel, an element, the layer it
        # stands on, its timing shape, the change's two ends, its
        # own words, and when in the shot the change falls.
        animations = field("panels", "animations")
        self.assertEqual(animations["kind"], "table")
        self.assertEqual([c["key"] for c in animations["columns"]],
                         ["panel", "element", "layer", "shape",
                          "from", "to", "words", "at"])
        anim_cols = {c["key"]: c for c in animations["columns"]}
        self.assertEqual(anim_cols["layer"]["kind"], "choice")
        self.assertEqual(anim_cols["layer"]["options"],
                         ["frame", "environment", "subject", "detail"])
        self.assertEqual(sorted(anim_cols["layer"]["labels"]),
                         sorted(anim_cols["layer"]["options"]))
        self.assertNotIn("default", anim_cols["layer"])
        self.assertEqual(anim_cols["shape"]["kind"], "choice")
        self.assertEqual(anim_cols["shape"]["options"],
                         ["hold", "ramp", "steps", "loop"])
        self.assertEqual(sorted(anim_cols["shape"]["labels"]),
                         sorted(anim_cols["shape"]["options"]))
        self.assertNotIn("default", anim_cols["shape"])
        self.assertEqual(anim_cols["words"]["kind"], "long")
        # Standing detail objects (issue #2581): a details table
        # of its own — a name, the treatment's words, and the
        # panels it stands over (blank is the whole scene).
        details = field("panels", "details")
        self.assertEqual(details["kind"], "table")
        self.assertEqual([c["key"] for c in details["columns"]],
                         ["name", "words", "panels"])
        detail_cols = {c["key"]: c for c in details["columns"]}
        self.assertEqual(detail_cols["words"]["kind"], "long")
        self.assertEqual(detail_cols["panels"]["kind"], "list")
        # The cast's edges (issues #2568, #2569): a forms table
        # naming the form of a cast subject on a panel, and an
        # entities table declaring the scene's panel-local
        # entities once, with the panels they stand in.
        forms = field("panels", "forms")
        self.assertEqual(forms["kind"], "table")
        self.assertEqual([c["key"] for c in forms["columns"]],
                         ["panel", "subject", "form"])
        entities = field("panels", "entities")
        self.assertEqual(entities["kind"], "table")
        self.assertEqual([c["key"] for c in entities["columns"]],
                         ["name", "description", "panels"])
        entity_cols = {c["key"]: c for c in entities["columns"]}
        self.assertEqual(entity_cols["description"]["kind"], "long")
        self.assertEqual(entity_cols["panels"]["kind"], "list")
        # The authored transition into the panel (issue #2544): a
        # choice over the transition vocabulary, and its length in
        # seconds beside it; neither carries a default — a blank
        # transition is a plain cut, the way the film has always
        # joined.
        transition = slot_cols["transition"]
        self.assertEqual(transition["kind"], "choice")
        self.assertEqual(transition["options"],
                         ["cut", "dissolve", "fade", "match"])
        self.assertEqual(sorted(transition["labels"]),
                         sorted(transition["options"]))
        self.assertNotIn("default", transition)
        self.assertEqual(slot_cols["transition_seconds"]["kind"], "number")
        self.assertNotIn("default", slot_cols["transition_seconds"])
        # The action direction's home and the authored timing (issues
        # #2541, #2540): the action is prose the notation structures,
        # the length a number of seconds; neither carries a default —
        # a blank field says nothing.
        self.assertEqual(slot_cols["action"]["kind"], "long")
        self.assertNotIn("default", slot_cols["action"])
        self.assertEqual(slot_cols["seconds"]["kind"], "number")
        self.assertNotIn("default", slot_cols["seconds"])
        self.assertEqual(slot_cols["clip"]["kind"], "bool")
        self.assertEqual(slot_cols["clip"]["default"], False)
        self.assertEqual(slot_cols["slot"]["kind"], "text")
        for key in ("slot_x", "slot_y", "slot_scale"):
            self.assertEqual(slot_cols[key]["kind"], "number", key)
        # The structured camera vocabulary (issue #2539): four choice
        # columns beside framing, their options the composer's word-map
        # keys, and no defaults — a blank camera field says nothing.
        camera_options = {
            "shot_size": ["wide", "full", "medium", "medium-close",
                          "close", "detail"],
            "angle": ["eye-level", "low", "high", "overhead", "front",
                      "three-quarter", "profile", "from-behind"],
            "camera_move": ["locked", "push-in", "pull-back", "pan",
                            "tilt", "track"],
            "camera_speed": ["slow", "steady", "fast"],
        }
        for key, options in camera_options.items():
            column = slot_cols[key]
            self.assertEqual(column["kind"], "choice", key)
            self.assertEqual(column["options"], options, key)
            self.assertNotIn("default", column, key)
            self.assertEqual(sorted(column["labels"]), sorted(options), key)
        framing = next(c for c in panels["columns"] if c["key"] == "player")
        self.assertEqual(framing["kind"], "choice")
        self.assertEqual(framing["options"],
                         ["absent", "from-behind", "silhouette", "hands",
                          "over-shoulder", "hooded", "slot"])
        self.assertEqual(framing["default"], "absent")
        self.assertEqual(framing["labels"]["slot"], "Character slot (layered panel)")

        beats = field("script", "beats")
        self.assertEqual(beats["kind"], "table")
        self.assertTrue(beats["required"])
        self.assertEqual([c["key"] for c in beats["columns"]],
                         ["panel", "speaker", "player", "lines", "cues", "sync",
                          "decision", "when", "variant"])
        # A beat's sound cues (issue #2543): the names of the sounds
        # the film carries as data beside the beat's lines, declared
        # on the panels step's sounds brick.
        self.assertEqual(next(c for c in beats["columns"]
                              if c["key"] == "cues")["kind"], "list")
        # A beat's sync point (issue #2540): the author's words
        # naming what its lines land against.
        self.assertEqual(next(c for c in beats["columns"]
                              if c["key"] == "sync")["kind"], "text")
        speaker = next(c for c in beats["columns"] if c["key"] == "speaker")
        self.assertEqual(speaker["kind"], "subject")
        self.assertEqual(speaker["of"], ["character", "npc"])
        self.assertEqual(next(c for c in beats["columns"] if c["key"] == "lines")["kind"], "list")

        variants = field("variants", "variants")
        self.assertEqual([c["key"] for c in variants["columns"]], ["name", "when", "panels"])

    def test_features_relation_is_declared(self):
        rel = relation_for(load_relations(self.game), "features")
        self.assertIsNotNone(rel)
        self.assertEqual(rel["from"], ["story-scene"])
        self.assertEqual(rel["to"], ["character", "npc", "boss", "sub-boss", "enemy",
                                     "equipment", "item", "decoration", "area",
                                     "building", "projectile", "vfx"])
        self.assertEqual(rel["inverse"], "appears_in")

    def test_panels_recipe_declares_the_cinematic_size(self):
        recipe = self.game.recipe("story-scene", "panels")
        self.assertIsNotNone(recipe, "the panels step needs a recipe before its actions are wired")
        self.assertEqual(recipe["size"], "1280x720")
        self.assertEqual(recipe["role"], "place")

    def test_recipe_size_parsing(self):
        from depthdriver.drivers.run import RunError, recipe_size

        self.assertEqual(recipe_size({"size": "1280x720"}), (1280, 720))
        self.assertEqual(recipe_size({"size": [640, 480]}), (640, 480))
        self.assertIsNone(recipe_size({}))
        self.assertIsNone(recipe_size(None))
        with self.assertRaises(RunError):
            recipe_size({"size": "wide"})

    def test_scene_style_lock_replaces_the_project_lock(self):
        # The design's distinct treatment: the scene type's lock is replace-mode,
        # so a panel prompt starts from the scene look alone — the project lock's
        # words never reach it — while an ordinary type extends the project lock.
        scene = self.game.style_for("story-scene")
        self.assertEqual(scene["mode"], "replace")
        self.assertIn("cinematic story panel", scene["prompt"])
        self.assertNotIn("Project art", scene["prompt"])
        npc = self.game.style_for("npc")
        self.assertEqual(npc["mode"], "extend")
        self.assertIn("Project art", npc["prompt"])


class RoundTrip(unittest.TestCase):
    def check_backend(self, backend):
        root = template_game("Scenes", backend)
        try:
            store = filled_store(root)
            again = Store(store.game, Layout.real(store.game))
            doc = again.load("caught-at-the-bins")
            for step, data in SECTIONS.items():
                self.assertEqual(doc["sections"][step]["data"], data,
                                 f"{backend}: section {step} did not round-trip")
            self.assertEqual([(l["rel"], l["id"]) for l in doc["links"]],
                             [("features", "guild-receptionist"), ("features", "warden")])
        finally:
            cleanup(root)

    def test_sqlite_backend(self):
        self.check_backend("sqlite")

    def test_files_backend(self):
        self.check_backend("files")


SLOT_PANELS = PANELS + [
    {"id": "arrival", "description": "The newcomer steps into the hall doorway, in full view.",
     "cast": ["guild-receptionist"], "player": "slot", "framing": "medium shot",
     "slot": "newcomer", "slot_x": 640, "slot_y": 690, "slot_scale": 0.9},
    {"id": "threshold", "description": "The newcomer on the threshold, from the hall side.",
     "cast": [], "player": "slot", "framing": "wide shot", "slot": ""},
    {"id": "later", "description": "A panel nobody has made yet.",
     "cast": [], "player": "absent", "framing": "detail"},
]
# (panel, layer, kept file name, approval state): bins is an ordinary panel's
# approved picture; arrival's behind and mask are approved while its front is
# still waiting; threshold's behind is approved.
SLOT_STILLS = [
    ("bins", None, "caught-at-the-bins-bins.png", "approved"),
    ("arrival", "behind", "arrival-behind.png", "approved"),
    ("arrival", "mask", "arrival-mask.png", "approved"),
    ("arrival", "front", "arrival-front.png", "pending"),
    ("threshold", "behind", "threshold-behind.png", "approved"),
]


def slot_store(root) -> Store:
    """The filled scene with slot panels declared and their layers recorded
    the way the studio records them (stills tagged panel + layer, approvals
    carrying the kept copies)."""
    store = filled_store(root)
    doc = store.load("caught-at-the-bins")
    doc["sections"]["panels"]["data"] = {"panels": SLOT_PANELS}
    stills, approvals = [], {}
    for panel, layer, fname, state in SLOT_STILLS:
        rel = f"depthdriver/wip/gen/{fname}"
        row = {"path": rel, "cmd": "generate", "job": "j1", "step": "panels",
               "panel": panel, "args": {}, "simulated": False}
        if layer:
            row["layer"] = layer
        stills.append(row)
        approvals[rel] = {"state": state, "step": "panels",
                          "kept": f"depthdriver/subjects/story-scene/caught-at-the-bins/{fname}"}
        # The studio's keep writes the copy it records (stills._keep);
        # the fixture writes it too, so every named file stands.
        kept_path = root / approvals[rel]["kept"]
        kept_path.parent.mkdir(parents=True, exist_ok=True)
        kept_path.write_bytes(b"kept:" + fname.encode())
    doc["studio"] = {"stills": stills, "approvals": approvals, "steps": {}, "history": []}
    store.save(doc)
    return store


class SlotExport(unittest.TestCase):
    """The character slot in the export (issue #230): the panels lift carries
    each declared panel's approved picture, and a slot panel's placement and
    layers, so the game composites the player's character from the export
    alone. Declared-but-unmade panels and layers are absent keys, never
    guesses; a pending layer is not carried."""

    def check_backend(self, backend):
        root = template_game("Scenes", backend)
        try:
            out = slot_store(root).export("caught-at-the-bins")
            by_id = {p["id"]: p for p in out["panels"]}
            self.assertEqual([p["id"] for p in out["panels"]],
                             ["bins", "caught", "arrival", "threshold", "later"])
            self.assertEqual(by_id["bins"], {"id": "bins", "picture": "caught-at-the-bins-bins.png"})
            self.assertEqual(by_id["caught"], {"id": "caught"})   # declared, not yet made
            self.assertEqual(by_id["later"], {"id": "later"})
            self.assertEqual(by_id["arrival"], {
                "id": "arrival",
                "slot": {"name": "newcomer", "x": 640, "y": 690, "scale": 0.9,
                         "behind": "arrival-behind.png", "mask": "arrival-mask.png"}})
            self.assertEqual(by_id["threshold"], {
                "id": "threshold",
                "slot": {"name": "player", "behind": "threshold-behind.png"}})
        finally:
            cleanup(root)

    def test_sqlite_backend(self):
        self.check_backend("sqlite")

    def test_files_backend(self):
        self.check_backend("files")

    def test_no_panels_key_without_a_panel_set(self):
        root = template_game("Scenes")
        try:
            store = filled_store(root)
            out = store.export("guild-receptionist")
            self.assertNotIn("panels", out)
        finally:
            cleanup(root)


@unittest.skipUnless(shutil.which("node"), "node not available to drive the form plan")
class LayerFormPlan(unittest.TestCase):
    """The generate form's Layer picker: offered where the step holds panels
    (the slot convention's three layers, empty pick so the backend defaults),
    absent anywhere else."""

    def plan(self, fields, ctx=None):
        script = (
            f"import {{ planForm }} from {json.dumps(str(PLAN_TS))};\n"
            f"const fields = {json.dumps(fields)};\n"
            f"const ctx = {json.dumps(ctx or {})};\n"
            "ctx.word = (s) => String(s).replace(/[-_]+/g, ' ').replace(/^\\w/, (c) => c.toUpperCase());\n"
            "console.log(JSON.stringify(planForm(fields, ctx)));\n"
        )
        out = subprocess.run(["node", "--experimental-strip-types", "--input-type=module", "-e", script],
                             capture_output=True, text=True, cwd=REPO)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    FIELDS = [{"name": "count", "kind": "int", "label": "How many", "default": 2},
              {"name": "layer", "kind": "layer", "label": "Layer", "ask": "Which layer (slot panels)"}]

    def test_picker_offered_on_a_panels_step(self):
        ctx = {"panels": [{"value": "arrival", "label": "arrival — the doorway"}]}
        by = {p["name"]: p for p in self.plan(self.FIELDS, ctx)}
        layer = by["layer"]
        self.assertEqual(layer["control"], "choice")
        self.assertEqual(layer["value"], "")
        self.assertEqual([o["value"] for o in layer["options"]], ["behind", "front", "mask"])
        self.assertEqual(layer["options"][0]["label"], "Behind the character")

    def test_picker_absent_without_panels(self):
        by = {p["name"]: p for p in self.plan(self.FIELDS, {"panels": []})}
        self.assertEqual(by["layer"]["control"], "none")
        self.assertEqual(by["count"]["control"], "number")


class Links(RootCase):
    def setUp(self):
        self.root = template_game("Scenes")
        self.store = filled_store(self.root)

    def test_features_refuses_a_subject_that_cannot_appear(self):
        # Items can appear in a scene since the starter vocabulary widened
        # (relation-model slice 1); lore still cannot — it documents scenes,
        # it is not in them.
        self.store.create("lore", "Company Bible", "company-bible")
        with self.assertRaisesRegex(ValueError, "does not point at lore"):
            add_link(self.store, "story-scene", "caught-at-the-bins", "features", "lore/company-bible")

    def test_graph_reads_the_inverse_from_the_cast_side(self):
        g = graph(self.store, "npc", "guild-receptionist")
        in_links = [(n["rel"], n["id"]) for n in g["neighbours"] if n["direction"] == "in"]
        self.assertEqual(in_links, [("appears_in", "caught-at-the-bins")])


class Export(RootCase):
    def setUp(self):
        self.root = template_game("Scenes")
        self.store = filled_store(self.root)

    def test_subject_export_carries_the_sections_verbatim(self):
        # store.export validates the document against the export schema
        # itself and raises when it does not fit the contract.
        out = self.store.export("caught-at-the-bins")
        self.assertEqual(out["type"], "story-scene")
        for step, data in SECTIONS.items():
            self.assertEqual(out["sections"][step]["data"], data, f"section {step}")

    def test_data_export_carries_the_cast_links(self):
        doc = export_data(self.store)
        scene = next(s for s in doc["subjects"] if s["id"] == "caught-at-the-bins")
        self.assertEqual([(l["rel"], l["id"]) for l in scene["links"]],
                         [("features", "guild-receptionist"), ("features", "warden")])


class PanelArtRest(RootCase):
    """Issue #2531: an approved panel picture comes to rest in the
    subject's own art folder — approval keeps at save, on any write
    path, not only through the Studio judge — and an export that
    would name a picture standing elsewhere or nowhere refuses in
    plain words instead of naming a file where it does not stand."""

    def setUp(self):
        self.root = template_game("PanelRest")
        self.store = filled_store(self.root)
        self.wip_rel = "depthdriver/wip/gen/caught-at-the-bins-panels/bins.webp"
        self.folder = (self.root / "depthdriver" / "subjects" / "story-scene"
                       / "caught-at-the-bins")

    def _approve_panel_picture(self, *, standing: bool) -> None:
        from depthdriver.core import pictures as picreg

        if standing:
            path = self.root / self.wip_rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"panel-bins")
        doc = self.store.load("caught-at-the-bins")
        entry = picreg.add_picture(doc, {"file": self.wip_rel, "step": "panels",
                                         "route": "agent", "panel": "bins"})
        picreg.judge(doc, entry, "approved", by="test")
        self.store.save(doc)

    def test_approval_keeps_the_panel_picture_beside_the_record(self):
        from depthdriver.core import pictures as picreg

        self._approve_panel_picture(standing=True)
        doc = self.store.load("caught-at-the-bins")
        (entry,) = picreg.approved(doc)
        kept = self.root / entry["kept"]
        self.assertEqual(kept.parent, self.folder)
        self.assertEqual(kept.read_bytes(), b"panel-bins")
        exported = self.store.export("caught-at-the-bins")
        row = next(p for p in exported["panels"] if p["id"] == "bins")
        self.assertEqual(row["picture"], "bins.webp")
        self.assertTrue((self.folder / row["picture"]).is_file())

    def test_export_refuses_a_panel_picture_standing_only_in_scratch(self):
        self._approve_panel_picture(standing=False)
        path = self.root / self.wip_rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"panel-bins")
        with self.assertRaises(ValueError) as caught:
            self.store.export("caught-at-the-bins")
        self.assertIn("bins", str(caught.exception))
        self.assertIn(self.wip_rel, str(caught.exception))

    def test_export_refuses_a_panel_picture_that_is_gone(self):
        self._approve_panel_picture(standing=False)
        with self.assertRaises(ValueError) as caught:
            self.store.export("caught-at-the-bins")
        self.assertIn("bins", str(caught.exception))
        self.assertIn("gone", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
