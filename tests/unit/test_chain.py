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
    def test_template_stages(self):
        game = load_game(TEMPLATE)
        self.assertEqual(game.problems, [])
        self.assertEqual([chain.stage_for(game, "character", s) for s in game.steps("character")],
                         ["idea", "shape", "make", "make", "make", "make", "make", "make"])
        self.assertEqual(chain.stage_for(game, "lore", "text"), "idea")
        self.assertEqual([chain.stage_for(game, "area", s) for s in game.steps("area")],
                         ["idea", "shape", "shape", "make", "make"])

    def test_chain_for_groups_steps_under_stages(self):
        game = load_game(TEMPLATE)
        got = {s["id"]: [i["id"] for i in s["steps"]] for s in chain.chain_for(game, "character")["stages"]}
        self.assertEqual(got, {"idea": ["start", "details"], "shape": ["body"], "extras": [],
                         "make": ["model", "portrait", "traits", "equipment", "dialog", "animation"],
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
            ({"op": "shuffle", "step": "body"}, "not a change I know"),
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


class InsertAndSettings(unittest.TestCase):
    def test_insert_adds_a_step_of_one_kind(self):
        game = load_game(MINIGAME)
        steps, problems = chain.apply_edits(game, "hero", [
            {"op": "insert", "step": "pixel-early", "kind": "pixelate", "to": "animation"}])
        self.assertEqual(problems, [])
        self.assertEqual([s["id"] for s in steps],
                         ["start", "details", "body", "pixel-early", "animation", "export"])
        added = steps[3]
        self.assertEqual(added["source"], "added")
        self.assertEqual(added["kind"], "pixelate")
        self.assertEqual(added["actions"], ["pixel"])
        self.assertEqual(added["stage"], "make")  # it sits before Animation, a Make step
        self.assertEqual(added["takes"], ["picture"])
        self.assertEqual(added["gives"], ["picture"])

    def test_insert_at_the_end_lands_in_finish_with_its_settings(self):
        game = load_game(MINIGAME)
        steps, problems = chain.apply_edits(game, "hero", [
            {"op": "insert", "step": "final-snap", "kind": "palette-snap", "to": None,
             "params": {"palette": "game"}}])
        self.assertEqual(problems, [])
        self.assertEqual(steps[-2]["id"], "final-snap")
        self.assertEqual(steps[-2]["stage"], "finish")
        self.assertEqual(steps[-2]["params"], {"palette": "game"})

    def test_inserted_steps_can_be_edited_afterwards(self):
        game = load_game(MINIGAME)
        steps, problems = chain.apply_edits(game, "hero", [
            {"op": "insert", "step": "pixel-early", "kind": "pixelate", "to": "animation"},
            {"op": "bypass", "step": "pixel-early"},
            {"op": "move", "step": "pixel-early", "to": "body"},
        ])
        self.assertEqual(problems, [])
        self.assertEqual([(s["id"], s["bypassed"]) for s in steps],
                         [("start", False), ("details", False), ("pixel-early", True),
                          ("body", False), ("animation", False), ("export", False)])

    def test_insert_problems_in_plain_words(self):
        game = load_game(MINIGAME)
        cases = [
            ({"op": "insert", "step": "body", "kind": "pixelate"}, "already a step 'body'"),
            ({"op": "insert", "step": "New Step", "kind": "pixelate"}, "not a step name I can use"),
            ({"op": "insert", "step": "x1", "kind": "nope"}, "not a step kind I know"),
            ({"op": "insert", "step": "x1", "kind": "pixelate", "to": "nope"}, "no step 'nope' to put"),
            ({"op": "insert", "step": "x1", "kind": "pixelate", "to": "start"}, "steps sit after Start"),
            ({"op": "insert", "step": "x1", "kind": "pixelate", "stage": "loud"}, "not a stage"),
            ({"op": "insert", "step": "x1", "kind": "pixelate", "params": {"deep": {"x": 1}}}, "plain values"),
        ]
        for edit, want in cases:
            _, problems = chain.apply_edits(game, "hero", [edit])
            self.assertEqual(len(problems), 1, edit)
            self.assertIn(want, problems[0])

    def test_params_and_link_sync_settings(self):
        game = load_game(MINIGAME)
        steps, problems = chain.apply_edits(game, "hero", [
            {"op": "insert", "step": "pixel-a", "kind": "pixelate", "to": "animation", "params": {"size": 64}},
            {"op": "insert", "step": "pixel-b", "kind": "pixelate", "to": "animation"},
            {"op": "link", "step": "pixel-b", "with": "pixel-a"},
        ])
        self.assertEqual(problems, [])
        by_id = {s["id"]: s for s in steps}
        self.assertEqual(by_id["pixel-b"]["params"], {"size": 64})  # follows pixel-a
        self.assertEqual(by_id["pixel-b"]["own_params"], {})
        self.assertEqual(by_id["pixel-b"]["link"], "pixel-a")
        # Changing the step it follows changes both; changing the follower is refused.
        steps, problems = chain.apply_edits(game, "hero", [
            {"op": "insert", "step": "pixel-a", "kind": "pixelate", "to": "animation", "params": {"size": 64}},
            {"op": "insert", "step": "pixel-b", "kind": "pixelate", "to": "animation"},
            {"op": "link", "step": "pixel-b", "with": "pixel-a"},
            {"op": "params", "step": "pixel-a", "params": {"size": 32}},
        ])
        self.assertEqual(problems, [])
        self.assertEqual({s["id"]: s for s in steps}["pixel-b"]["params"], {"size": 32})
        _, problems = chain.apply_edits(game, "hero", [
            {"op": "insert", "step": "pixel-a", "kind": "pixelate", "to": "animation"},
            {"op": "insert", "step": "pixel-b", "kind": "pixelate", "to": "animation"},
            {"op": "link", "step": "pixel-b", "with": "pixel-a"},
            {"op": "params", "step": "pixel-b", "params": {"size": 32}},
        ])
        self.assertIn("takes its settings from pixel-a", problems[0])

    def test_unlink_keeps_the_settings_it_had(self):
        game = load_game(MINIGAME)
        steps, problems = chain.apply_edits(game, "hero", [
            {"op": "insert", "step": "pixel-a", "kind": "pixelate", "to": "animation", "params": {"size": 64}},
            {"op": "insert", "step": "pixel-b", "kind": "pixelate", "to": "animation"},
            {"op": "link", "step": "pixel-b", "with": "pixel-a"},
            {"op": "unlink", "step": "pixel-b"},
            {"op": "params", "step": "pixel-b", "params": {"size": 16}},
        ])
        self.assertEqual(problems, [])
        by_id = {s["id"]: s for s in steps}
        self.assertEqual(by_id["pixel-b"]["params"], {"size": 16})
        self.assertIsNone(by_id["pixel-b"]["link"])

    def test_link_problems_in_plain_words(self):
        game = load_game(MINIGAME)
        base = [{"op": "insert", "step": "pixel-a", "kind": "pixelate", "to": "animation"},
                {"op": "insert", "step": "pixel-b", "kind": "pixelate", "to": "animation"}]
        cases = [
            ({"op": "link", "step": "pixel-a", "with": "pixel-a"}, "from itself"),
            ({"op": "link", "step": "pixel-a", "with": "nope"}, "no step 'nope'"),
            ({"op": "unlink", "step": "pixel-a"}, "does not take its settings"),
        ]
        for edit, want in cases:
            _, problems = chain.apply_edits(game, "hero", base + [edit])
            self.assertEqual(len(problems), 1, edit)
            self.assertIn(want, problems[0])
        _, problems = chain.apply_edits(game, "hero", base + [
            {"op": "link", "step": "pixel-b", "with": "pixel-a"},
            {"op": "link", "step": "pixel-b", "with": "body"},
        ])
        self.assertIn("already takes its settings from pixel-a", problems[0])
        _, problems = chain.apply_edits(game, "hero", base + [
            {"op": "link", "step": "pixel-b", "with": "pixel-a"},
            {"op": "link", "step": "body", "with": "pixel-b"},
        ])
        self.assertIn("link body to pixel-a instead", problems[0])

    def test_removing_a_link_source_is_refused(self):
        # A later remove of the step a link points at used to crash the
        # final pass (issue #1890). The remove is refused, and the chain
        # still resolves.
        game = load_game(MINIGAME)
        base = [
            {"op": "insert", "step": "pixel-a", "kind": "pixelate", "to": "animation", "params": {"size": 64}},
            {"op": "insert", "step": "pixel-b", "kind": "pixelate", "to": "animation"},
            {"op": "link", "step": "pixel-b", "with": "pixel-a"},
        ]
        steps, problems = chain.apply_edits(game, "hero", base + [{"op": "remove", "step": "pixel-a"}])
        self.assertTrue(any("pixel-b takes its settings from pixel-a" in p for p in problems), problems)
        by_id = {s["id"]: s for s in steps}
        self.assertEqual(by_id["pixel-b"]["link"], "pixel-a")
        self.assertEqual(by_id["pixel-b"]["params"], {"size": 64})
        self.assertIn("pixel-a", by_id)
        # link, then remove, then unlink: the remove is refused, so the
        # unlink still has its source and keeps the settings it had.
        steps, problems = chain.apply_edits(game, "hero", base + [
            {"op": "remove", "step": "pixel-a"},
            {"op": "unlink", "step": "pixel-b"},
        ])
        self.assertTrue(any("unlink it first" in p for p in problems), problems)
        by_id = {s["id"]: s for s in steps}
        self.assertIsNone(by_id["pixel-b"]["link"])
        self.assertEqual(by_id["pixel-b"]["params"], {"size": 64})

    def test_a_step_that_is_not_a_word_is_refused(self):
        game = load_game(MINIGAME)
        _, problems = chain.apply_edits(game, "hero", [{"op": "bypass", "step": ["x"]}])
        self.assertEqual(len(problems), 1)
        self.assertIn("not a step name", problems[0])

    def test_a_link_cannot_chain_through_another_link(self):
        # Linking the source of an existing link used to save a chain
        # where the first step kept the source's own stale settings
        # (issue #1893). The flat rule holds in either order.
        game = load_game(MINIGAME)
        steps, problems = chain.apply_edits(game, "hero", [
            {"op": "insert", "step": "pixel-a", "kind": "pixelate", "to": "animation", "params": {"size": 64}},
            {"op": "insert", "step": "pixel-b", "kind": "pixelate", "to": "animation"},
            {"op": "insert", "step": "pixel-c", "kind": "pixelate", "to": "animation"},
            {"op": "link", "step": "pixel-c", "with": "pixel-b"},
            {"op": "link", "step": "pixel-b", "with": "pixel-a"},
        ])
        self.assertTrue(any("pixel-b is the source for pixel-c" in p for p in problems), problems)
        by_id = {s["id"]: s for s in steps}
        self.assertEqual(by_id["pixel-c"]["link"], "pixel-b")
        self.assertIsNone(by_id["pixel-b"]["link"])
        self.assertEqual(by_id["pixel-c"]["params"], {})
        self.assertEqual(by_id["pixel-a"]["params"], {"size": 64})

    def test_subject_chain_cables_cover_inserted_steps(self):
        game = load_game(MINIGAME)
        self.assertEqual(chain.validate_subject_chain(game, "hero", [
            {"op": "insert", "step": "pixel-early", "kind": "pixelate", "to": "animation"}]), [])
        problems = chain.validate_subject_chain(game, "coin", [
            {"op": "insert", "step": "early-frames", "kind": "keyframes", "to": "art"}])
        self.assertTrue(any("needs a clip" in p for p in problems), problems)
        problems = chain.validate_subject_chain(game, "hero", [{"op": "bypass", "step": "nope"}])
        self.assertIn("no step 'nope'", problems[0])


class BypassedCables(unittest.TestCase):
    """A switched-off step makes nothing, and its own actions are not
    reported as if it were going to run (issue #1263)."""

    def _game(self, steps):
        root = fresh_game()
        (root / "depthdriver" / "types" / "puppet.yaml").write_text(
            _type_yaml("puppet", steps), encoding="utf-8")
        return root, load_game(root)

    def test_bypassing_the_only_mesh_maker_breaks_the_later_step(self):
        root, game = self._game([("sculpt", ["body"]), ("perform", ["animate"])])
        try:
            self.assertEqual(game.problems, [], game.problems)
            self.assertEqual(chain.validate_subject_chain(game, "puppet", None), [])
            problems = chain.validate_subject_chain(
                game, "puppet", [{"op": "bypass", "step": "sculpt"}])
            self.assertTrue(any("Perform" in p and "3D model" in p for p in problems), problems)
            self.assertFalse(any("Sculpt" in p for p in problems), problems)
        finally:
            cleanup(root)

    def test_a_bypassed_step_does_not_report_its_own_missing_cable(self):
        root, game = self._game([("perform", ["animate"]), ("sculpt", ["body"])])
        try:
            self.assertEqual(game.problems, [], game.problems)
            loud = chain.validate_subject_chain(game, "puppet", None)
            self.assertTrue(any("Perform" in p and "3D model" in p for p in loud), loud)
            quiet = chain.validate_subject_chain(
                game, "puppet", [{"op": "bypass", "step": "perform"}])
            self.assertFalse(any("Perform" in p for p in quiet), quiet)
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
