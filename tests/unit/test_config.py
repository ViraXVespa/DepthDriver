import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from depthdriver.config.find import GameNotFound, find_game
from depthdriver.config.load import load_game
from depthdriver.core import catalog
from depthdriver.config.schema import validate
from tests.helpers import MINIGAME, REPO, cleanup, fresh_game

TEMPLATE = REPO / "depthdriver" / "templates" / "game"


class Discovery(unittest.TestCase):
    def setUp(self):
        self.game = fresh_game()

    def tearDown(self):
        cleanup(self.game)

    def test_explicit_wins(self):
        root, how = find_game(str(self.game), cwd=Path("/"), env={"DD_GAME": "/nowhere"})
        self.assertEqual((root, how), (self.game.resolve(), "--game"))

    def test_env_next(self):
        root, how = find_game(None, cwd=Path("/"), env={"DD_GAME": str(self.game)})
        self.assertEqual(how, "DD_GAME")

    def test_walk_up(self):
        deep = self.game / "depthdriver" / "types"
        root, how = find_game(None, cwd=deep, env={})
        self.assertEqual(root, self.game.resolve())

    def test_superproject(self):
        from depthdriver.config.find import _superproject
        dd = self.game.parent / "dd-src"
        dd.mkdir()
        (dd / "README.md").write_text("x")
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "protocol.file.allow=always"]
        try:
            for args, cwd in ((["init", "-q"], dd), (["add", "."], dd), (["commit", "-qm", "x"], dd), (["init", "-q"], self.game),
                              (["submodule", "add", "-q", str(dd), "tools/depthdriver"], self.game)):
                subprocess.run(git + args, cwd=cwd, check=True, capture_output=True)
        except (OSError, subprocess.CalledProcessError) as exc:
            self.skipTest(f"git submodule not available: {exc}")
        self.assertEqual(_superproject(self.game / "tools" / "depthdriver").resolve(), self.game.resolve())

    def test_not_found(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(GameNotFound):
            find_game(None, cwd=Path(tmp), env={})


class Loading(unittest.TestCase):
    def test_minigame_clean(self):
        g = load_game(MINIGAME)
        self.assertEqual(g.problems, [])
        self.assertEqual(g.type_ids(), ["hero", "slime", "coin", "lore"])
        self.assertEqual(g.steps("slime"), ["details", "look", "big", "small"])
        self.assertTrue(g.protected("keeper", "body"))
        self.assertFalse(g.protected("keeper", "generate"))
        self.assertEqual(g.reserved, ["keeper"])
        self.assertTrue(g.hidden("secret.png") and g.hidden("x-deadbeef.png"))
        self.assertEqual(len(g.coverage_slots()), 2)

    def test_presets_and_lists_resolve(self):
        g = load_game(MINIGAME)
        details = g.step_spec("hero", "details")["fields"][0]
        self.assertEqual(details["key"], "summary")
        clips = next(f for f in g.step_spec("hero", "animation")["fields"] if f["key"] == "clips")
        self.assertEqual(clips["options"], ["idle", "walk", "jump"])

    def test_style_extend_and_replace(self):
        g = load_game(MINIGAME)
        self.assertEqual(g.style_for("coin")["prompt"], "One shiny coin.")
        self.assertIn("Tiny test sprite.", g.style_for("hero")["prompt"])

    def test_template_game_clean(self):
        game = fresh_game(TEMPLATE)
        try:
            cfg = game / "depthdriver.toml"
            cfg.write_text(cfg.read_text().replace("{name}", "T"))
            g = load_game(game)
            self.assertEqual(g.problems, [])
            self.assertGreaterEqual(len(g.type_ids()), 8)
        finally:
            cleanup(game)

    def test_problems_are_listed_not_raised(self):
        game = fresh_game()
        try:
            (game / "depthdriver" / "types" / "slime.yaml").write_text("schema: dd.type/1\nid: slime\nlabel: Slime\nsteps:\n- id: look\n  fields:\n  - {use: nope}\n")
            (game / "depthdriver" / "recipes" / "ghost").mkdir()
            (game / "depthdriver" / "recipes" / "ghost" / "art.yaml").write_text("schema: dd.recipe/1\nprompt: x\n")
            g = load_game(game)
            text = "\n".join(g.problems)
            self.assertIn("nope", text)
            self.assertIn("ghost", text)
        finally:
            cleanup(game)

    @unittest.skipUnless(os.environ.get("DD_EXTRA_GAME"), "set DD_EXTRA_GAME to also load a real game's config")
    def test_extra_game_clean(self):
        self.assertEqual(load_game(Path(os.environ["DD_EXTRA_GAME"])).problems, [])


class StyleLoras(unittest.TestCase):
    def test_fixture_lock_names_a_lora(self):
        g = load_game(MINIGAME)
        self.assertEqual(g.style_for("hero")["loras"], [{"name": "tiny-test-style.safetensors", "strength": 0.7}])

    def test_style_lora_extend_and_replace(self):
        root = fresh_game()
        try:
            toml = root / "depthdriver.toml"
            text = toml.read_text(encoding="utf-8")
            text = text.replace('loras = [{name = "tiny-test-style.safetensors", strength = 0.7}]',
                                'loras = [{name = "tiny-test-style.safetensors", strength = 0.7},\n'
                                '         {name = "second-style.safetensors", strength = 0.4}]')
            text = text.replace('[style.types.coin]\nmode = "replace"',
                                '[style.types.coin]\nmode = "replace"\nloras = [{name = "coin-only.safetensors"}]')
            toml.write_text(text, encoding="utf-8")
            g = load_game(root)
            self.assertEqual(g.problems, [], g.problems)
            self.assertEqual([l["name"] for l in g.style_for("hero")["loras"]],
                             ["tiny-test-style.safetensors", "second-style.safetensors"])
            self.assertEqual(g.style_for("coin")["loras"], [{"name": "coin-only.safetensors", "strength": 1.0}])
        finally:
            cleanup(root)

    def test_duplicate_lora_name_is_a_problem(self):
        root = fresh_game()
        try:
            toml = root / "depthdriver.toml"
            toml.write_text(toml.read_text(encoding="utf-8").replace(
                'loras = [{name = "tiny-test-style.safetensors", strength = 0.7}]',
                'loras = [{name = "tiny-test-style.safetensors", strength = 0.7},\n'
                '         {name = "tiny-test-style.safetensors", strength = 0.2}]'), encoding="utf-8")
            g = load_game(root)
            self.assertIn("LoRA 'tiny-test-style.safetensors' is listed twice", "\n".join(g.problems))
        finally:
            cleanup(root)

    def test_schema_refuses_bad_loras(self):
        from depthdriver.config.load import validate_loras

        base = {"schema": "dd.config/1", "name": "x", "style": {}}
        for bad in ([{"name": "dir/a.safetensors"}], [{"name": "a.safetensors", "strength": 1.5}],
                    [{"strength": 0.5}], [{"name": "a.safetensors", "file": "x"}]):
            self.assertTrue(validate(dict(base, style={"loras": bad}), "config"))
        for bad, words in (([{"name": "dir/a.safetensors"}], "not a path"),
                           ([{"name": "a.safetensors", "strength": 2}], "0 to 1"),
                           ([{"name": "a.safetensors"}, {"name": "a.safetensors"}], "listed twice"),
                           ([{"name": ""}], "must name a file")):
            with self.assertRaisesRegex(ValueError, words):
                validate_loras(bad)
        self.assertEqual(validate_loras([{"name": "a.safetensors"}]),
                         [{"name": "a.safetensors", "strength": 1.0}])

    def test_set_style_loras_writes_and_clears(self):
        from depthdriver.config.load import set_style_loras

        root = fresh_game()
        try:
            toml = root / "depthdriver.toml"
            before = toml.read_text(encoding="utf-8")
            self.assertTrue(set_style_loras(root, [{"name": "new-style.safetensors", "strength": 0.5}]))
            text = toml.read_text(encoding="utf-8")
            self.assertIn("# A tiny fake game", text, "the game's own file keeps its comments")
            self.assertIn('loras = [{name = "new-style.safetensors", strength = 0.5}]', text)
            self.assertEqual(load_game(root).style_for("hero")["loras"],
                             [{"name": "new-style.safetensors", "strength": 0.5}])
            self.assertTrue(set_style_loras(root, []))
            self.assertNotIn("loras", toml.read_text(encoding="utf-8"))
            self.assertFalse(set_style_loras(root, []), "clearing an empty lock changes nothing")
            self.assertEqual(load_game(root).problems, [])
            self.assertIn('prompt = "Tiny test sprite."', toml.read_text(encoding="utf-8"))
            self.assertNotEqual(before, toml.read_text(encoding="utf-8"))
        finally:
            cleanup(root)

    def test_set_style_loras_refuses_bad_entries(self):
        from depthdriver.config.load import set_style_loras

        root = fresh_game()
        try:
            toml = root / "depthdriver.toml"
            before = toml.read_text(encoding="utf-8")
            for bad in ([{"name": "dir/a.safetensors"}], [{"name": "a.safetensors", "strength": 2}]):
                with self.assertRaises(ValueError):
                    set_style_loras(root, bad)
            self.assertEqual(toml.read_text(encoding="utf-8"), before, "a refused write leaves the file alone")
        finally:
            cleanup(root)


class Catalogs(unittest.TestCase):
    def test_actions_and_workflows_validate(self):
        self.assertEqual(validate({"schema": "dd.actions/1", "actions": catalog.actions()}, "actions"), [])
        self.assertEqual(validate({"schema": "dd.workflows/1", "workflows": catalog.workflows()}, "workflows"), [])

    def test_spec_validates(self):
        from depthdriver.core import buildlist

        self.assertEqual(validate(buildlist.spec(), "spec"), [])
        self.assertEqual(buildlist.spec_problems(), [])

    def test_spec_problems_catch_bad_states(self):
        from unittest import mock

        from depthdriver.core import buildlist

        bad = {"schema": "dd.spec/1", "milestones": {"M1": "x"}, "milestone_states": {"M9": "done", "M1": "halfway"},
               "items": [{"id": "x", "title": "X", "want": "w", "milestone": "M9", "status": "halfway"}]}
        self.assertTrue(any("halfway" in p for p in validate(bad, "spec")))
        with mock.patch.object(buildlist, "spec", return_value=bad):
            problems = buildlist.spec_problems()
        self.assertTrue(any("M9" in p for p in problems), problems)

    def test_every_catalog_entry_carries_a_hardware_need(self):
        from depthdriver.core import buildlist

        # Every workflow runs a model in ComfyUI, so every one needs a card to run or confirm.
        for w in catalog.workflows():
            self.assertEqual(buildlist.needs_of(w, "workflow", w["id"]), "gpu", w["id"])
        # Actions follow their gpu flag (the job lock) unless needs is set outright; only the three
        # where gpu does not answer the question carry one.
        self.assertEqual(sorted(a for a, s in catalog.actions().items() if "needs" in s),
                         ["i2v", "preview", "wang"])
        self.assertEqual(sorted(a for a, s in catalog.actions().items()
                                if buildlist.needs_of(s, "action", a) == "gpu"),
                         ["animate", "body", "correct", "edit", "flatanim", "generate", "guide-redraw", "i2v", "icon",
                          "overlay", "preview", "reference", "review", "smooth", "sound", "tile", "tune",
                          "variant", "wang"])
        self.assertEqual(sorted(a for a, s in catalog.actions().items()
                                if buildlist.needs_of(s, "action", a) == "none"),
                         ["export", "frame", "keyframes", "lone-cleanup", "majority-vote", "mesh", "normal-map", "outline",
                          "palette-snap", "pixel", "proportion", "rig", "shade-steps", "sheet", "unfake"])
        # Every spec item carries needs; a missing value fails the schema, so new items cannot
        # sneak in unlabelled.
        items = {i["id"]: i for i in buildlist.spec()["items"]}
        for i in items.values():
            self.assertEqual(buildlist.needs_of(i, "spec item", i["id"]), i["needs"], i["id"])
        self.assertEqual([items[k]["needs"] for k in
                          ("starter-model", "scunet-denoise", "studio-drivers", "benchmarks")],
                         ["gpu"] * 4)
        self.assertEqual([items[k]["needs"] for k in
                          ("hold-to-edit", "game-data", "mcp-server", "bricks-rename")],
                         ["none"] * 4)
        self.assertEqual(validate(buildlist.spec(), "spec"), [])
        self.assertEqual(validate({"schema": "dd.workflows/1", "workflows": catalog.workflows()},
                                  "workflows"), [])
        self.assertEqual(validate({"schema": "dd.actions/1", "actions": catalog.actions()},
                                  "actions"), [])
        with self.assertRaises(ValueError):
            buildlist.needs_of({"id": "x"}, "workflow", "x")

    def test_unscheduled_spec_items_carry_area_and_priority(self):
        from depthdriver.core import buildlist

        items = {i["id"]: i for i in buildlist.spec()["items"]}
        nulls = [i for i in items.values() if i.get("milestone") is None]
        for i in nulls:
            self.assertIn(i["area"], ("foundations", "studio", "agents", "art", "hardware"), i["id"])
            self.assertIn(i["priority"], ("high", "medium", "low"), i["id"])
        # The pinned assignments: high first because other work builds on them or the
        # API hardens without them; low last because they wait on measured work.
        self.assertEqual([(k, items[k]["area"], items[k]["priority"]) for k in
                          ("game-data", "mcp-server", "measure-estimates", "bricks-rename")],
                         [("game-data", "foundations", "high"), ("mcp-server", "agents", "high"),
                          ("measure-estimates", "hardware", "high"), ("bricks-rename", "foundations", "high")])
        self.assertEqual([(k, items[k]["priority"]) for k in
                          ("profile-8gb", "profile-12gb", "profile-24gb", "telemetry", "interaction-history")],
                         [(k, "low") for k in ("profile-8gb", "profile-12gb", "profile-24gb", "telemetry",
                                               "interaction-history")])
        # The schema refuses a missing value, so a new unscheduled item cannot sneak in unlabelled.
        from depthdriver.config.schema import validate

        import copy

        bad = copy.deepcopy(buildlist.spec())
        next(i for i in bad["items"] if i["id"] == "interaction-history").pop("priority")
        self.assertTrue(any("missing priority" in p for p in validate(bad, "spec")), validate(bad, "spec"))
        bad = copy.deepcopy(buildlist.spec())
        next(i for i in bad["items"] if i["id"] == "style-packs")["area"] = "misc"
        self.assertTrue(any("misc" in p for p in validate(bad, "spec")), validate(bad, "spec"))

    def test_roadmap_splits_by_hardware_need(self):
        from depthdriver.core import buildlist
        from depthdriver.core.buildlist import NEEDS_WORDS

        road = buildlist.roadmap_markdown()
        wf = road.split("## Workflows not saved yet")[1].split("## Actions not wired yet")[0]
        acts = road.split("## Actions not wired yet")[1].split("## Open spec items")[0]
        items = road.split("## Open spec items")[1]

        def assert_groups(section, entries):
            # Group sizes are emergent from the catalog, not decisions: derive them
            # from the same entries the roadmap groups, and check the roadmap
            # renders them. A new catalog entry must not break this test.
            counts = {}
            for milestone, needs, _row in entries:
                counts.setdefault(milestone or "Not scheduled", {}).setdefault(needs, 0)
                counts[milestone or "Not scheduled"][needs] += 1
            for milestone, by_needs in counts.items():
                self.assertIn(f"### {milestone} ({sum(by_needs.values())})", section, milestone)
                for need, count in by_needs.items():
                    self.assertIn(f"#### {NEEDS_WORDS[need]} ({count})", section, milestone)

        wf_missing = [(w.get("port"), buildlist.needs_of(w, "workflow", w["id"]), w["id"])
                      for w in catalog.workflows() if catalog.workflow_state(w) == "missing"]
        assert_groups(wf, wf_missing)
        unwired = [(s.get("port"), buildlist.needs_of(s, "action", a), a)
                   for a, s in sorted(catalog.actions().items()) if not s.get("wired")]
        assert_groups(acts, unwired)
        assert_groups(items, [(i.get("milestone"), buildlist.needs_of(i, "spec item", i["id"]), i["id"])
                              for i in buildlist.open_items(roadmap=True)])
        # Workflows group by milestone first, then by need.
        self.assertIn("(`scunet-denoise`, denoise, M3)", wf)
        self.assertLess(wf.index("### M3"), wf.index("### M5"))
        self.assertLess(wf.index("### M5"), wf.index("### M6"))
        self.assertLess(wf.index("### M6"), wf.index("### M7"))
        # Unwired actions are all GPU work now: mesh, proportion, keyframes, rig and sheet
        # are wired, so no unwired action needs no card at all. That follows from the
        # gpu/none lists in test_every_catalog_entry_carries_a_hardware_need (every
        # no-hardware action is wired), so it is not re-pinned here.
        self.assertLess(acts.index("### M6"), acts.index("(`wang`"))
        self.assertLess(acts.index("(`wang`"), acts.index("### M7"))
        # Open spec items group by milestone (M3, M4, M5, M8) then Not scheduled, and keep the
        # needs split inside each group. M10 has no open items left (normal-maps, its last one,
        # is done), so the first group is M3, which holds the GPU picture work and the VRAM
        # measurement; its first item in catalog order is starter-model, which takes the pin
        # normal-maps held. Not scheduled keeps only the two deliberate
        # leftovers (mcp-job-control is pending verification, interaction-history is deferred).
        self.assertNotIn("### M10", items)
        self.assertLess(items.index("### M3"), items.index("### Not scheduled"))
        self.assertLess(items.index("### M3"), items.index("(`starter-model`"))
        self.assertLess(items.index("(`starter-model`"), items.index("### M4"))
        self.assertLess(items.index("### M3"), items.index("(`measure-estimates`"))
        self.assertLess(items.index("### Not scheduled"), items.index("(`mcp-job-control`"))
        self.assertLess(items.index("### Not scheduled"), items.index("(`interaction-history`"))

    def test_roadmap_orders_unscheduled_items_high_first(self):
        from depthdriver.core import buildlist

        road = buildlist.roadmap_markdown()
        rest = road.split("### Not scheduled")[1]
        # Within each hardware subgroup of Not scheduled, high comes before medium before low.
        rank = {"high": 0, "medium": 1, "low": 2}
        for group in rest.split("#### ")[1:]:
            rows = [ln for ln in group.splitlines() if ln.startswith("- **")]
            self.assertTrue(rows, group[:40])
            prios = [next(p for p in rank if f"{p} priority" in ln) for ln in rows]
            self.assertEqual(prios, sorted(prios, key=rank.get), prios)
            self.assertIn("area: ", rows[0])
        # The first checks an agent meets are the high-priority ones, then the
        # mediums in roadmap order. The expected order is derived from the spec
        # data, not pinned: unscheduled items sorted high-first (catalog order
        # inside a priority), no-hardware before GPU, as the roadmap groups them.
        items = buildlist.open_items(roadmap=True)
        nulls = sorted([i for i in items if i.get("milestone") is None],
                       key=lambda i: buildlist.PRIORITY_ORDER.get(i.get("priority"), 1))
        expected = ([i["id"] for i in nulls if buildlist.needs_of(i, "spec item", i["id"]) == "none"]
                    + [i["id"] for i in nulls if buildlist.needs_of(i, "spec item", i["id"]) == "gpu"])
        got = [ln.split("(`")[1].split("`")[0] for ln in rest.splitlines() if ln.startswith("- **")]
        self.assertEqual(got, expected)

    def test_milestone_states_are_pinned(self):
        from depthdriver.core import buildlist

        # M1 and M2 are done; M3 is in progress (scunet has no saved workflow, starter-model is
        # blocked, studio-drivers still has unwired actions); M10 is the current phase, also in
        # progress; M4 and later are planned, blank.
        self.assertEqual([buildlist.milestone_state(m) for m in ("M1", "M2", "M3", "M4", "M10")],
                         ["Done", "Done", "In Progress", "", "In Progress"])
        self.assertEqual([buildlist.milestone_state(m) for m in ("M5", "M6", "M7", "M8", "M9")],
                         ["", "", "", "", ""])
        self.assertEqual(buildlist.MILESTONE_STATES["pending-verification"], "Pending Verification")
        states = {i["id"]: i.get("status", "open") for i in buildlist.open_items(roadmap=True)}
        self.assertEqual(states["studio-drivers"], "in-progress")
        self.assertNotIn("picker-fit", states, "done items leave the open list")
        self.assertNotIn("mark-the-model", states)
        road = buildlist.roadmap_markdown()
        self.assertIn("| M3 | ComfyUI client, titled-input workflows, pictures, style lock, model picker.", road)
        self.assertIn("| M10 | Current work that does not need a GPU:", road)
        self.assertIn("| In Progress |", road)
        self.assertIn("(`studio-drivers`, roadmap only, in progress)", road)

    def test_wired_actions_are_the_ported_ones(self):
        # Every action flipped to wired has a real driver behind it; flip this list
        # deliberately when the next action lands (M3: pixel, frame, generate, variant, icon;
        # M1: export; M5: mesh, proportion; M7: keyframes, rig; M8: sheet; M10: palette-snap, normal-map, unfake,
        # majority-vote, lone-cleanup, outline, shade-steps).
        self.assertEqual(sorted(a for a, s in catalog.actions().items() if s.get("wired")),
                         ["export", "frame", "generate", "icon", "keyframes", "lone-cleanup", "majority-vote", "mesh",
                          "normal-map", "outline", "palette-snap", "pixel", "proportion", "rig", "shade-steps", "sheet",
                          "unfake", "variant"])

    def test_every_action_kind_has_a_workflow(self):
        kinds = {w["kind"] for w in catalog.workflows()}
        for a, s in catalog.actions().items():
            if s.get("workflow_kind"):
                self.assertIn(s["workflow_kind"], kinds, a)


if __name__ == "__main__":
    unittest.main()
