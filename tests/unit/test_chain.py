"""The signal chain: stages, step kinds, cables (Part 7 of the design)."""
import unittest
from pathlib import Path

from depthdriver.config.load import load_game
from depthdriver.core import chain
from depthdriver.core.check import run_check
from tests.helpers import MINIGAME, REPO, cleanup, fresh_game

TEMPLATE = REPO / "depthdriver" / "templates" / "game"


def _type_yaml(type_id, steps):
    """A type file: steps are (id, [actions]) or (id, [actions], stage)."""
    lines = ["schema: dd.type/1", f"id: {type_id}", "steps:"]
    for row in steps:
        sid, actions = row[0], row[1]
        stage = row[2] if len(row) > 2 else None
        lines.append(f"- id: {sid}")
        if stage:
            lines.append(f"  stage: {stage}")
        lines.append("  fields:")
        lines.append("  - {key: note, label: Note, kind: text}")
        if actions:
            lines.append(f"  actions: [{', '.join(actions)}]")
    return "\n".join(lines) + "\n"


class Stages(unittest.TestCase):
    def test_stages_are_the_five_fixed(self):
        self.assertEqual(chain.STAGE_IDS, ("idea", "shape", "extras", "make", "finish"))

    def test_template_stages(self):
        game = load_game(TEMPLATE)
        self.assertEqual(game.problems, [])
        self.assertEqual([chain.stage_for(game, "character", s) for s in game.steps("character")],
                         ["idea", "shape", "make", "make", "make", "make", "make"])
        self.assertEqual(chain.stage_for(game, "lore", "text"), "idea")
        self.assertEqual([chain.stage_for(game, "area", s) for s in game.steps("area")],
                         ["idea", "shape", "shape", "make", "make"])

    def test_chain_for_groups_steps_under_stages(self):
        game = load_game(TEMPLATE)
        got = {s["id"]: [i["id"] for i in s["steps"]] for s in chain.chain_for(game, "character")["stages"]}
        self.assertEqual(got, {"idea": ["start", "details"], "shape": ["body"], "extras": [],
                         "make": ["model", "portrait", "looks", "equipment", "animation"],
                         "finish": ["export"]})

    def test_plan_rows_carry_their_stage(self):
        from depthdriver.core import flow

        game = load_game(MINIGAME)
        rows = flow.plan(game, "hero")
        self.assertEqual([(r["id"], r["stage"], r["stage_label"]) for r in rows],
                         [("start", "idea", "Idea"), ("details", "idea", "Idea"),
                          ("body", "shape", "Shape"), ("animation", "make", "Make"),
                          ("export", "finish", "Finish")])

    def test_plan_applies_a_subjects_chain_edits(self):
        from depthdriver.core import flow

        game = load_game(MINIGAME)
        rows = flow.plan(game, "hero", [{"op": "bypass", "step": "details"}, {"op": "remove", "step": "animation"}])
        self.assertEqual([(r["id"], r["bypassed"]) for r in rows],
                         [("start", False), ("details", True), ("body", False), ("export", False)])
        self.assertEqual([r["id"] for r in flow.plan(game, "hero")],
                         ["start", "details", "body", "animation", "export"])

    def test_apply_edits_bypass_remove_move(self):
        game = load_game(MINIGAME)
        steps, problems = chain.apply_edits(game, "hero", [
            {"op": "bypass", "step": "details"},
            {"op": "move", "step": "animation", "to": "body"},
        ])
        self.assertEqual(problems, [])
        self.assertEqual([(s["id"], s["bypassed"]) for s in steps],
                         [("start", False), ("details", True), ("animation", False),
                          ("body", False), ("export", False)])
        steps, problems = chain.apply_edits(game, "slime", [{"op": "remove", "step": "small"}])
        self.assertEqual(problems, [])
        self.assertEqual([s["id"] for s in steps], ["start", "details", "look", "big", "export"])
        steps, problems = chain.apply_edits(game, "hero", [{"op": "move", "step": "body", "to": None}])
        self.assertEqual(problems, [])
        self.assertEqual([s["id"] for s in steps], ["start", "details", "animation", "body", "export"])

    def test_apply_edits_problems_in_plain_words(self):
        game = load_game(MINIGAME)
        cases = [
            ({"op": "insert", "step": "body"}, "not a change I know"),
            ({"op": "bypass", "step": "start"}, "always there"),
            ({"op": "bypass", "step": "nope"}, "no step 'nope'"),
            ({"op": "move", "step": "body", "to": "start"}, "steps sit after Start"),
            ({"op": "move", "step": "body", "to": "body"}, "cannot move before itself"),
            ({"op": "move", "step": "body", "to": "nope"}, "no step 'nope' to move"),
        ]
        for edit, want in cases:
            _, problems = chain.apply_edits(game, "hero", [edit])
            self.assertEqual(len(problems), 1, edit)
            self.assertIn(want, problems[0])
        _, problems = chain.apply_edits(game, "hero", [
            {"op": "bypass", "step": "details"}, {"op": "bypass", "step": "details"}])
        self.assertIn("already switched off", problems[0])
        _, problems = chain.apply_edits(game, "hero", [
            {"op": "remove", "step": "details"}, {"op": "bypass", "step": "details"}])
        self.assertIn("already taken out", problems[0])
        _, problems = chain.apply_edits(game, "hero", "bypass details")
        self.assertEqual(problems, ["chain edits must be a list of changes"])
        steps, problems = chain.apply_edits(game, "hero", None)
        self.assertEqual(problems, [])
        self.assertEqual([s["id"] for s in steps], ["start", "details", "body", "animation", "export"])

    def test_stage_override_wins_and_unknown_stage_is_a_problem(self):
        root = fresh_game()
        try:
            (root / "depthdriver" / "types" / "staged.yaml").write_text(_type_yaml("staged", [
                ("details", []), ("look", ["generate"]), ("polish", ["pixel"], "finish"),
                ("bogus", [], "nowhere")]), encoding="utf-8")
            game = load_game(root)
            self.assertEqual(chain.stage_for(game, "staged", "polish"), "finish")
            self.assertEqual(chain.stage_for(game, "staged", "bogus"), "finish")
            self.assertTrue(any("nowhere" in p for p in game.problems), game.problems)
        finally:
            cleanup(root)


class Kinds(unittest.TestCase):
    def test_every_action_has_a_kind_and_cables(self):
        kinds = chain.kinds()
        for action in ("generate", "mesh", "pixel", "sheet"):
            kind = chain.kind_of(action)
            self.assertIn(kind, kinds)
            for word in kinds[kind]["takes"]:
                self.assertIn(word, chain.CABLES, kind)
            self.assertIn(kinds[kind]["gives"], list(chain.CABLES) + [None], kind)
        self.assertEqual(chain.kind_of("pixel"), "pixelate")
        self.assertEqual(kinds["pixelate"]["actions"], ["pixel"])

    def test_takes_and_gives(self):
        self.assertEqual(chain.takes_of("generate"), [])
        self.assertEqual(chain.takes_of("proportion"), ["picture", "mesh"])
        self.assertEqual(chain.gives_of("generate"), "picture")
        self.assertEqual(chain.gives_of("body"), "mesh")
        self.assertEqual(chain.gives_of("review"), None)


class Cables(unittest.TestCase):
    def test_shipped_chains_are_clean(self):
        for root in (TEMPLATE, MINIGAME):
            game = load_game(root)
            self.assertEqual(game.problems, [], root)
            self.assertEqual(chain.check_chains(game), [], root)

    def test_mismatch_is_named_in_plain_words(self):
        root = fresh_game()
        try:
            (root / "depthdriver" / "types" / "broken.yaml").write_text(_type_yaml("broken", [
                ("details", []), ("check", ["mesh"]), ("anim", ["keyframes"])]), encoding="utf-8")
            game = load_game(root)
            problems = chain.validate_chain(game, "broken")
            self.assertEqual(len(problems), 2, problems)
            self.assertIn("Check the 3D model needs a 3D model, but nothing before it makes one", problems[0])
            self.assertIn("Make reference frames needs a clip, but nothing before it makes one", problems[1])
            self.assertTrue(any("Check the 3D model" in p for p in run_check(game, "test")["problems"]))
        finally:
            cleanup(root)

    def test_a_step_can_use_what_its_own_actions_make(self):
        root = fresh_game()
        try:
            (root / "depthdriver" / "types" / "ok.yaml").write_text(_type_yaml("ok", [
                ("details", []), ("look", ["generate", "body"]), ("anim", ["animate", "sheet"])]),
                encoding="utf-8")
            game = load_game(root)
            self.assertEqual(chain.validate_chain(game, "ok"), [])
        finally:
            cleanup(root)

    def test_action_block(self):
        game = load_game(MINIGAME)
        self.assertIsNone(chain.action_block(game, "hero", "animation", "sheet"))
        root = fresh_game()
        try:
            (root / "depthdriver" / "types" / "broken.yaml").write_text(_type_yaml("broken", [
                ("details", []), ("check", ["mesh"])]), encoding="utf-8")
            broken = load_game(root)
            self.assertIn("needs a 3D model",
                          chain.action_block(broken, "broken", "check", "mesh") or "")
        finally:
            cleanup(root)

    def test_extras_is_a_side_chain(self):
        root = fresh_game()
        try:
            (root / "depthdriver" / "types" / "side.yaml").write_text(_type_yaml("side", [
                ("details", []), ("look", ["generate"]), ("extra", ["body"], "extras"),
                ("final", ["mesh"])]), encoding="utf-8")
            game = load_game(root)
            self.assertEqual(chain.validate_chain(game, "side"), [])
            (root / "depthdriver" / "types" / "side.yaml").write_text(_type_yaml("side", [
                ("details", []), ("look", ["generate"]), ("extra", ["mesh"], "extras"),
                ("final", ["mesh"])]), encoding="utf-8")
            game = load_game(root)
            problems = chain.validate_chain(game, "side")
            self.assertEqual(len(problems), 2, problems)
            self.assertIn("Check the 3D model needs a 3D model", problems[0])
        finally:
            cleanup(root)
