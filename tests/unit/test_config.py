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

    def test_template_steps_have_their_recipes(self):
        # A step whose actions read a recipe is unwired in the studio until
        # recipes/<type>/<step>.yaml exists (flow.available's recipe gap).
        # The starter template must ship every such recipe — no exceptions:
        # #323 made character's traits step declaration-only (no recipe-reading
        # actions) and gave customization its piece recipe, emptying this pin.
        from depthdriver.core import flow
        game = fresh_game(TEMPLATE)
        try:
            cfg = game / "depthdriver.toml"
            cfg.write_text(cfg.read_text().replace("{name}", "T"))
            g = load_game(game)
            acts = catalog.actions()
            missing = {(t, st["id"]) for t in g.type_ids() for st in flow.plan(g, t)
                       for a in st["actions"]
                       if (acts.get(a) or {}).get("wired") and (acts.get(a) or {}).get("recipe")
                       and g.recipe(t, st["id"]) is None}
            self.assertEqual(missing, set())
        finally:
            cleanup(game)

    def test_template_smooth_steps_have_views(self):
        # smooth reads its per-view prompts from the step recipe's `views:`
        # block and refuses in plain words without one (drivers/views).
        # Every starter step that offers smooth must ship a recipe whose
        # views compose into the four body pictures — #278: the enemy, boss
        # and sub-boss model recipes shipped without a block, so smooth
        # could never run for those types in a fresh game.
        from depthdriver.core import flow
        from depthdriver.drivers import views
        game = fresh_game(TEMPLATE)
        try:
            cfg = game / "depthdriver.toml"
            cfg.write_text(cfg.read_text().replace("{name}", "T"))
            g = load_game(game)
            bad = []
            for t in g.type_ids():
                for st in flow.plan(g, t):
                    if "smooth" not in st["actions"]:
                        continue
                    recipe = g.recipe(t, st["id"])
                    if recipe is None:
                        bad.append(f"{t}/{st['id']}: no recipe")
                        continue
                    try:
                        rows = views.view_rows(recipe)
                    except ValueError as e:
                        bad.append(f"{t}/{st['id']}: {e}")
                        continue
                    if [r["slot"] for r in rows] != ["front", "left", "right", "back"]:
                        bad.append(f"{t}/{st['id']}: views do not make the four body pictures")
            self.assertEqual(bad, [])
        finally:
            cleanup(game)

    def test_template_reaches_every_wired_action(self):
        # A wired action no step offers is a dead end in the studio: every
        # wired action must be offered on some step of a fresh template
        # game's plans (type steps plus the synthetic start and export
        # steps), run on pictures through the finish chain, or be named
        # here as deliberately step-less. #286: guide-redraw was wired but
        # offered on no starter step, so the guide loop's redraw half was
        # unreachable out of the box.
        from depthdriver.core import chain, flow
        game = fresh_game(TEMPLATE)
        try:
            cfg = game / "depthdriver.toml"
            cfg.write_text(cfg.read_text().replace("{name}", "T"))
            g = load_game(game)
            offered = {a for t in g.type_ids() for st in flow.plan(g, t) for a in st["actions"]}
            # correct is a prepare action for the review flow: it takes a
            # review (not a step's fields) and makes no picture of its own.
            step_less = {"correct"}
            unreachable = {a for a, s in catalog.actions().items() if s.get("wired")}
            unreachable -= offered | set(chain.FINISH_ACTIONS) | step_less
            self.assertEqual(unreachable, set())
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
        # Actions follow their gpu flag (the job lock) unless needs is set outright; only the four
        # where gpu does not answer the question carry one.
        self.assertEqual(sorted(a for a, s in catalog.actions().items() if "needs" in s),
                         ["i2v", "preview", "preview-run", "wang"])
        self.assertEqual(sorted(a for a, s in catalog.actions().items()
                                if buildlist.needs_of(s, "action", a) == "gpu"),
                         ["animate", "body", "correct", "cutout", "edit", "flatanim", "generate", "guide-redraw", "i2v", "icon",
                          "overlay", "preview", "preview-run", "reference", "review", "smooth", "sound", "tile", "tune",
                          "variant", "wang"])
        self.assertEqual(sorted(a for a, s in catalog.actions().items()
                                if buildlist.needs_of(s, "action", a) == "none"),
                         ["export", "frame", "ingest", "keyframes", "lone-cleanup", "majority-vote", "material-maps", "mesh", "normal-map", "outline",
                          "palette-snap", "pixel", "proportion", "rig", "shade-steps", "sheet", "unfake"])
        # Every spec item carries needs; a missing value fails the schema, so new items cannot
        # sneak in unlabelled.
        items = {i["id"]: i for i in buildlist.spec()["items"]}
        for i in items.values():
            self.assertEqual(buildlist.needs_of(i, "spec item", i["id"]), i["needs"], i["id"])
        # Spot pins on live items (the 0.2.0 pins — starter-model, studio-drivers,
        # mcp-server and the rest — were cleaned out with that line, issue #513).
        self.assertEqual([items[k]["needs"] for k in
                          ("second-clear-readiness", "generation-support", "animate-piece-refinement")],
                         ["gpu"] * 3)
        self.assertEqual([items[k]["needs"] for k in
                          ("pin-move-support", "real-store-export", "studio-rebuild-completion", "readme-currency")],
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
        # The pinned assignments that stood here (game-data, mcp-server and the rest)
        # retired with the 0.2.0 line: those items are done and were cleaned out of
        # the spec with it (issue #513); docs/ROADMAP-0.2.0.md carries their record,
        # area and priority included. No unscheduled items are open today, so the
        # loop above is the standing rule for any that reopen.
        # The 8/12/24 GB profile measurements left the roadmap on 2026-12-07 (they need
        # hardware the baseline 16 GB machine does not have); they live in
        # docs/FUTURE-WORK.md, not in the spec.
        for gone in ("profile-8gb", "profile-12gb", "profile-24gb"):
            self.assertNotIn(gone, items)
        # The schema refuses a missing value, so a new unscheduled item cannot sneak
        # in unlabelled — probed with synthetic items, since no live unscheduled
        # item is left to mutate.
        from depthdriver.config.schema import validate

        import copy

        bad = copy.deepcopy(buildlist.spec())
        bad["items"].append({"id": "unscheduled-probe", "title": "Probe", "want": "Probe.",
                             "milestone": None, "needs": "none", "area": "foundations"})
        self.assertTrue(any("missing priority" in p for p in validate(bad, "spec")), validate(bad, "spec"))
        bad = copy.deepcopy(buildlist.spec())
        bad["items"].append({"id": "unscheduled-probe", "title": "Probe", "want": "Probe.",
                             "milestone": None, "needs": "none", "area": "misc", "priority": "high"})
        self.assertTrue(any("misc" in p for p in validate(bad, "spec")), validate(bad, "spec"))

    def test_roadmap_remaining_is_one_ordered_list(self):
        import re

        from depthdriver.core import buildlist

        road = buildlist.roadmap_markdown()
        rest = road.split("## What remains")[1].split("## What's done")[0]
        rows = [ln for ln in rest.splitlines() if re.match(r"\d+\. \*\*", ln)]
        # The remaining work is one numbered list: spec items not done, workflows
        # not saved, actions not wired. Counts and groups are emergent from the
        # catalogs, not decisions: derive them from the same entries the roadmap
        # lists, so a new catalog entry must not break this test.
        entries = ([(i.get("milestone"), buildlist.needs_of(i, "spec item", i["id"]), i["id"])
                    for i in buildlist.open_items(roadmap=True)]
                   + [(w.get("port"), buildlist.needs_of(w, "workflow", w["id"]), w["id"])
                      for w in catalog.workflows() if catalog.workflow_file_state(w) == "missing"]
                   + [(s.get("port"), buildlist.needs_of(s, "action", a), a)
                      for a, s in sorted(catalog.actions().items()) if not s.get("wired")])
        self.assertEqual(len(rows), len(entries))
        self.assertEqual([int(ln.split(".", 1)[0]) for ln in rows], list(range(1, len(rows) + 1)))
        counts = {}
        for milestone, needs, entry_id in entries:
            counts[milestone or "Not scheduled"] = counts.get(milestone or "Not scheduled", 0) + 1
            row = next(ln for ln in rows if f"(`{entry_id}`" in ln or f"(`{entry_id}," in ln)
            self.assertIn("needs a GPU / ComfyUI" if needs == "gpu" else "no hardware needed", row, entry_id)
        for milestone, count in counts.items():
            self.assertIn(f"### {milestone} ({count})", rest, milestone)
        # Groups run in plan order (milestones as listed in the spec, Not scheduled last).
        heads = [ln[4:].rsplit(" (", 1)[0] for ln in rest.splitlines() if ln.startswith("### ")]
        plan = [m for m in buildlist.spec()["milestones"] if m in heads]
        self.assertEqual(heads, plan + (["Not scheduled"] if "Not scheduled" in heads else []))
        # The mirror rules, derived from the same catalogs (issue #350 —
        # the literal list of done items and finished milestones this
        # replaced staled every time another item flipped): a milestone
        # with no remaining entries gets no group, and finished work
        # leaves the list — spec items done, workflows saved, actions
        # wired name no row.
        for m in buildlist.spec()["milestones"]:
            if m not in counts:
                # The heading carries its count ("### M11 (1)"), so the
                # absence check must match that form: the bare "### M1"
                # is a prefix of "### M11" and would false-fire on it.
                self.assertNotIn(f"### {m} (", rest, m)
        finished = ([i["id"] for i in buildlist.spec()["items"] if i.get("status", "open") == "done"]
                    + [w["id"] for w in catalog.workflows() if catalog.workflow_file_state(w) != "missing"]
                    + [a for a, s in catalog.actions().items() if s.get("wired")])
        for entry_id in finished:
            self.assertFalse(any(f"(`{entry_id}`" in ln or f"(`{entry_id}," in ln for ln in rows), entry_id)

    # The unscheduled-ordering test that stood here retired with the last
    # unscheduled item: it derived its expectations from the live remaining
    # list, which is now empty, so there is no order left to pin. If
    # unscheduled items reopen, the ordering rule (no-hardware before GPU,
    # high priority first) is buildlist's to re-pin then.

    def test_roadmap_progress_and_done_match_the_catalogs(self):
        from depthdriver.core import buildlist

        road = buildlist.roadmap_markdown()
        items = buildlist.spec()["items"]
        # The roadmap's universe is the current line: the spec items (they live in
        # the spec) plus the workflows and actions whose port milestone the spec
        # still declares. A cleaned-out line's pieces keep their ports as history
        # but no longer count or list here — the line's archive carries them
        # (the 0.2.0 line's is docs/ROADMAP-0.2.0.md; issue #513).
        miles = buildlist.spec()["milestones"]
        workflows = [w for w in catalog.workflows() if w.get("port") in miles]
        actions = {a: s for a, s in catalog.actions().items() if s.get("port") in miles}
        spec_done = sum(1 for i in items if i.get("status", "open") == "done")
        wf_saved = sum(1 for w in workflows if catalog.workflow_file_state(w) != "missing")
        act_wired = sum(1 for s in actions.values() if s.get("wired"))
        done = spec_done + wf_saved + act_wired
        total = len(items) + len(workflows) + len(actions)
        self.assertIn(f"**{done} of {total} pieces of work are done", road)
        self.assertIn(f"- Spec items: {spec_done} of {len(items)} done", road)
        if workflows:
            self.assertIn(f"- Workflows: {wf_saved} of {len(workflows)} saved.", road)
        if actions:
            self.assertIn(f"- Actions: {act_wired} of {len(actions)} wired.", road)
        done_sec = road.split("## What's done")[1]
        self.assertTrue(done_sec.startswith(f" ({done})"), done_sec[:30])
        checked = [ln for ln in done_sec.splitlines() if ln.startswith("- [x]")]
        self.assertEqual(len(checked), done)
        for i in items:
            if i.get("status", "open") == "done":
                self.assertIn(f"(`{i['id']}`", done_sec, i["id"])
            else:
                self.assertNotIn(f"**{i['title']}**", done_sec, i["id"])

    def test_milestone_states_follow_the_mechanical_rule(self):
        from depthdriver.core import buildlist

        # Milestone states are mechanical (see spec.yaml): planned =
        # nothing done, in-progress = some done and not all, done = every
        # piece done; a piece counts by the catalog rules (spec items by
        # status, workflows saved, actions wired). The spec's declared
        # states are checked against that rule, recomputed here from the
        # catalogs, instead of against a second literal copy of them —
        # the literal lists this replaced were the same fact in two
        # files, and every legitimate flip taxed a merge to sync them
        # (issue #350). A milestone part-way may also sit at pending
        # verification: that word is a declared overlay the counts alone
        # do not decide, so either part-way word is accepted there. A
        # milestone with no pieces at all is the other case the counts
        # cannot decide: M9 is planned (its work never started) and M2
        # is done (its work finished without countable pieces), so a
        # zero-piece milestone may read either way.
        spec = buildlist.spec()
        declared = spec.get("milestone_states") or {}
        words = {}
        for m in spec["milestones"]:
            # The reading renders the spec's declared state through the
            # word map — checked against the declaration itself, so a
            # broken milestone_state cannot hide behind its own output.
            words[m] = buildlist.MILESTONE_STATES[declared.get(m, "planned")]
            self.assertEqual(buildlist.milestone_state(m), words[m], m)
            done = total = 0
            for i in spec["items"]:
                if i.get("milestone") == m:
                    total += 1
                    done += i.get("status", "open") == "done"
            for w in catalog.workflows():
                if w.get("port") == m:
                    total += 1
                    done += catalog.workflow_file_state(w) != "missing"
            for s in catalog.actions().values():
                if s.get("port") == m:
                    total += 1
                    done += bool(s.get("wired"))
            if total == 0:
                expected = ("", "Done")  # no pieces: the counts cannot decide
            elif done == 0:
                expected = ("",)  # planned renders blank
            elif done == total:
                expected = ("Done",)
            else:
                expected = ("In Progress", "Pending Verification")
            self.assertIn(words[m], expected, f"{m}: {done} of {total} done")
        self.assertEqual(buildlist.MILESTONE_STATES["pending-verification"], "Pending Verification")
        # The open list is exactly the spec's not-done items, statuses
        # carried through — done items leave it, derived rather than
        # named one by one.
        states = {i["id"]: i.get("status", "open") for i in buildlist.open_items(roadmap=True)}
        self.assertEqual(states, {i["id"]: i.get("status", "open") for i in spec["items"]
                                  if i.get("status", "open") != "done"})
        road = buildlist.roadmap_markdown()
        # Every milestone's table row carries its spec title and the
        # state word the rule gives it (a blank state renders Planned).
        for m, title in spec["milestones"].items():
            self.assertIn(f"| {m} | {title} | {words[m] or 'Planned'} |", road, m)
        # The closing section rides the spec's closing note: it is
        # present exactly when the spec carries one.
        self.assertEqual("## Initial Work Completed" in road, bool(spec.get("closing_note")))
        # Done spec items render as checked rows in the done section, derived
        # from the spec rather than named one by one: the literal row this
        # replaces (studio-drivers) was cleaned out with the 0.2.0 line
        # (issue #513) and its row lives in docs/ROADMAP-0.2.0.md now. The
        # current line has no done items yet, so today this also pins the
        # section present-but-empty.
        done_rows = {ln for ln in road.splitlines() if ln.startswith("- [x]")}
        self.assertEqual(done_rows,
                         {f"- [x] **{i['title']}** (`{i['id']}`" + (", roadmap only)" if i.get("roadmap_only") else ")")
                          for i in spec["items"] if i.get("status", "open") == "done"})

    def test_wired_actions_are_the_ported_ones(self):
        # Every action flipped to wired has a real driver behind it; flip this list
        # deliberately when the next action lands (M3: pixel, frame, generate, variant, icon;
        # M1: export; M4: review, correct, tune, reference; M5: mesh, proportion, body, edit, smooth;
        # M6: tile, wang; M7: keyframes, rig, animate, flatanim, i2v, overlay; M8: sheet, sound, preview, preview-run, ingest;
        # M10: palette-snap, normal-map, material-maps, unfake, majority-vote, lone-cleanup, outline, shade-steps;
        # the M5 guide loop: guide-redraw; M7's cutout rig: cutout).
        self.assertEqual(sorted(a for a, s in catalog.actions().items() if s.get("wired")),
                         ["animate", "body", "correct", "cutout", "edit", "export", "flatanim", "frame", "generate", "guide-redraw", "i2v", "icon", "ingest", "keyframes", "lone-cleanup", "majority-vote",
                          "material-maps", "mesh", "normal-map", "outline", "overlay", "palette-snap", "pixel", "preview", "preview-run", "proportion", "reference", "review",
                          "rig", "shade-steps", "sheet", "smooth", "sound", "tile", "tune", "unfake", "variant", "wang"])

    def test_every_action_kind_has_a_workflow(self):
        kinds = {w["kind"] for w in catalog.workflows()}
        for a, s in catalog.actions().items():
            if s.get("workflow_kind"):
                self.assertIn(s["workflow_kind"], kinds, a)


if __name__ == "__main__":
    unittest.main()
