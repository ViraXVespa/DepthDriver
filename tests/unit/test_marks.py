"""Working / Broken marks, notes, "Did that work?", kept pictures and the Build list."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from depthdriver.config.load import load_game
from depthdriver.core import buildlist
from depthdriver.core.status import Status
from depthdriver.core.store import Layout, Store
from depthdriver.studio.server import make_api
from tests.helpers import MINIGAME, cleanup, fresh_game
from tests.unit.test_cli import run
from tests.walk import Walk


class Marks(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        self.game = load_game(self.root)
        self.status = Status(self.game, Store(self.game, Layout.real(self.game)))

    def tearDown(self):
        cleanup(self.root)

    def test_missing_means_untested(self):
        self.assertEqual(self.status.state("workflows", "qwen-int8"), "untested")
        self.assertFalse(self.status.path.exists())

    def test_scopes_are_the_status_schemas_own_property_set(self):
        # #1421: SCOPES used to be a hand-kept copy of the schema's
        # properties, and the two could diverge in both directions — a
        # schema-only scope the loader never defaulted, or a code-only
        # scope whose saved documents the schema then refused. SCOPES is
        # now read from the schema; this pins that it stays read, not
        # copied, and that a fresh document carries every scope.
        from depthdriver.config.schema import schema as schema_doc
        from depthdriver.core import status as status_mod

        self.assertEqual(status_mod.SCOPES,
                         tuple(k for k in schema_doc("status")["properties"] if k != "schema"))
        doc = self.status.load()
        for scope in status_mod.SCOPES:
            self.assertEqual(doc[scope], {}, scope)

    def test_a_remark_without_a_name_drops_the_previous_author(self):
        self.status.mark("workflows", "qwen-int8", state="broken", by="Vira")
        row = self.status.mark("workflows", "qwen-int8", state="working")
        self.assertEqual(row["state"], "working")
        self.assertNotIn("by", row)
        row = self.status.mark("workflows", "qwen-int8", note="Still checking.")
        self.assertNotIn("by", row)
        self.assertNotIn("by", row["notes"][-1])
        row = self.status.mark("workflows", "qwen-int8", state="broken", by="Sam")
        self.assertEqual(row["by"], "Sam")

    def test_mark_note_and_clear(self):
        self.status.mark("workflows", "qwen-int8", state="broken", note="Hands melt.")
        self.status.mark("workflows", "qwen-int8", note="Also too dark.")
        doc = json.loads(self.status.path.read_text())
        row = doc["workflows"]["qwen-int8"]
        self.assertEqual(row["state"], "broken")
        self.assertEqual([n["text"] for n in row["notes"]], ["Hands melt.", "Also too dark."])
        self.status.delete_note("workflows", "qwen-int8", 0)
        self.status.mark("workflows", "qwen-int8", state="untested")
        row = self.status.load()["workflows"]["qwen-int8"]
        self.assertNotIn("state", row)
        self.assertEqual([n["text"] for n in row["notes"]], ["Also too dark."])
        self.status.delete_note("workflows", "qwen-int8", 0)
        self.assertEqual(self.status.load()["workflows"], {}, "empty rows are dropped")

    def test_keys_are_checked(self):
        self.status.mark("actions", "hero/body/generate", state="working")
        self.status.mark("steps", "slime/look", note="Needs a wetter shine.")
        for scope, key, kw in (("workflows", "nope", {"state": "working"}),
                               ("actions", "hero/body/nope", {"state": "working"}),
                               ("actions", "dragon/body/generate", {"state": "working"}),
                               ("actions", "hero/body", {"state": "working"}),
                               ("steps", "hero/body", {"state": "working"}),
                               ("workflows", "qwen-int8", {"state": "fine"}),
                               ("workflows", "qwen-int8", {})):
            with self.assertRaises(ValueError, msg=(scope, key, kw)):
                self.status.mark(scope, key, **kw)

    def test_kind_and_instance_marks_drive_the_build_list(self):
        self.status.mark("kinds", "pixelate", state="broken", note="Squares too big.")
        self.status.mark("instances", "hero/body", state="working")
        self.status.mark("kinds", "generate", note="Slow on first run.")
        rows = buildlist.game_rows(self.game, self.status.load())
        self.assertEqual(rows["counts"]["broken"], 1)
        self.assertEqual(rows["counts"]["working"], 1)
        broken = [r for s in rows["sections"] if s["id"] == "broken" for r in s["rows"]]
        self.assertEqual([(r["scope"], r["key"]) for r in broken], [("kinds", "pixelate")])
        notes = [r for s in rows["sections"] if s["id"] == "notes" for r in s["rows"]]
        self.assertEqual([(r["scope"], r["key"]) for r in notes], [("kinds", "generate")])

    def test_kind_and_instance_keys_are_checked(self):
        for scope, key, kw in (("kinds", "nope", {"state": "working"}),
                               ("instances", "hero/nope", {"state": "working"}),
                               ("instances", "dragon/body", {"state": "working"}),
                               ("instances", "hero/body", {})):
            with self.assertRaises(ValueError, msg=(scope, key, kw)):
                self.status.mark(scope, key, **kw)
        self.status.mark("instances", "hero/body", state="working")
        self.assertEqual(self.status.state("instances", "hero/body"), "working")
        self.status.mark("kinds", "pixelate", note="Fine at the end.")
        self.assertEqual(self.status.state("kinds", "pixelate"), "untested")

    def test_pixel_marks_migrate_to_the_kind(self):
        from depthdriver.core.status import migrate_pixel_marks

        self.status.mark("actions", "hero/animation/pixel", state="broken", note="Smears.")
        self.status.mark("kinds", "pixelate", state="working", note="Fine at the end.")
        moved = migrate_pixel_marks(self.game, self.status.store)
        self.assertEqual(moved, ["moved hero/animation/pixel -> kinds/pixelate (kept kinds/pixelate as working)"])
        doc = self.status.load()
        self.assertNotIn("hero/animation/pixel", doc["actions"])
        self.assertEqual(doc["kinds"]["pixelate"]["state"], "working")
        self.assertEqual([n["text"] for n in doc["kinds"]["pixelate"]["notes"]],
                         ["Fine at the end.", "Smears."])
        self.assertEqual(migrate_pixel_marks(self.game, self.status.store), [])

    def test_pixel_migration_moves_the_state_when_the_kind_is_unmarked(self):
        from depthdriver.core.status import migrate_pixel_marks

        self.status.mark("actions", "hero/animation/pixel", state="working", note="Crisp.")
        moved = migrate_pixel_marks(self.game, self.status.store)
        self.assertEqual(moved, ["moved hero/animation/pixel -> kinds/pixelate"])
        doc = self.status.load()
        self.assertEqual(doc["kinds"]["pixelate"]["state"], "working")
        self.assertEqual([n["text"] for n in doc["kinds"]["pixelate"]["notes"]], ["Crisp."])

    def test_dd_check_notes_an_unmigrated_pixel_mark(self):
        from depthdriver.core.check import run_check

        self.status.mark("actions", "hero/animation/pixel", state="working")
        notes = run_check(self.game, "test")["notes"]
        self.assertTrue(any("hero/animation/pixel" in n and "dd migrate" in n for n in notes), notes)

    def test_dd_migrate_cli(self):
        self.status.mark("actions", "hero/animation/pixel", state="working")
        code, out = run("migrate", "--game", str(self.root))
        self.assertEqual(code, 0)
        self.assertIn("moved hero/animation/pixel -> kinds/pixelate", out)
        code, out = run("migrate", "--game", str(self.root))
        self.assertIn("Nothing to migrate", out)
        self.assertIn("pixelate", run("status", "--game", str(self.root))[1])

    def test_build_list_order_and_notes(self):
        self.status.mark("workflows", "zimage-turbo", state="broken", note="Seams show at the corners.")
        self.status.mark("actions", "hero/body/review", state="broken", note="Checks the wrong side.")
        self.status.mark("steps", "slime/look", note="Room list should come from the game.")
        text = buildlist.game_markdown(self.game, self.status.load())
        order = [text.index(h) for h in ("## Broken (2)", "## Not marked yet", "## Missing workflows", "## Missing actions",
                                         "## Game seams", "## Notes on steps and actions (1)")]
        self.assertEqual(order, sorted(order))
        broken = text[text.index("## Broken"):text.index("## Not marked yet")]
        self.assertIn("Seams show at the corners.", broken)
        self.assertIn("Checks the wrong side.", broken)
        self.assertNotIn("`zimage-turbo`", text[text.index("## Missing workflows"):])
        self.assertIn("Room list should come from the game.", text)
        self.assertEqual(text, buildlist.game_markdown(self.game, self.status.load()), "deterministic")

    def test_build_list_hardware_split(self):
        # Every row carries its hardware need; each section groups its rows
        # by it (no hardware first), in the data and in BUILD.md alike.
        self.status.mark("workflows", "zimage-turbo", state="broken", note="Seams show at the corners.")
        self.status.mark("kinds", "pixelate", state="broken", note="Rounds the corners off.")
        data = buildlist.game_rows(self.game, self.status.load())
        for sec in data["sections"]:
            for row in sec["rows"]:
                self.assertIn(row["needs"], ("none", "gpu"), f"{sec['id']} row {row.get('key')} has no needs")
            flat = [r for g in sec["groups"] for r in g["rows"]]
            self.assertEqual(sorted(r["md"] for r in flat), sorted(r["md"] for r in sec["rows"]),
                             f"{sec['id']} groups do not cover exactly the section's rows")
            self.assertEqual([g["needs"] for g in sec["groups"]],
                             sorted((g["needs"] for g in sec["groups"]), key=("none", "gpu").index))
        broken = next(s for s in data["sections"] if s["id"] == "broken")
        self.assertEqual([(g["title"], len(g["rows"])) for g in broken["groups"]],
                         [("No hardware needed", 1), ("Needs a GPU / ComfyUI", 1)],
                         "the pixelate kind needs no hardware; the workflow does")
        text = buildlist.game_markdown(self.game, self.status.load())
        untested = text[text.index("## Not marked yet"):text.index("## Missing workflows")]
        self.assertIn("### Needs a GPU / ComfyUI (35)", untested)
        self.assertNotIn("### No hardware needed", untested)
        # The "Open spec items" section that closed this list retired
        # with spec.yaml (issue #588): it only ever carried
        # non-roadmap-only spec items, of which there were none left —
        # preview-v2, the fixture's one visible item, left the roadmap
        # on 2026-12-07 — and DepthDriver's roadmap items now live in
        # design/roadmap.yaml, off games' lists by construction
        # (test_roadmap_items_stay_off_the_game_list pins that).
        self.assertNotIn("## Open spec items", text)

    def test_build_rows_carry_the_ids_behind_their_words(self):
        # §7.7.4's deepest action for a missing action or recipe is "open
        # the step", so the rows carry the ids behind their display words:
        # a missing action's where_ids align with its where strings, and a
        # missing recipe names its type, step, action and recipe file
        # outright. The studio never recovers ids from labels (#508).
        from depthdriver.core import flow

        data = buildlist.game_rows(self.game, self.status.load())
        unwired_sec = next(s for s in data["sections"] if s["id"] == "unwired")
        recipes = [r for r in unwired_sec["rows"] if r["kind"] == "recipe"]
        self.assertTrue(recipes, "the fixture owes default recipes")
        for r in recipes:
            self.assertIn(r["type"], self.game.type_ids())
            self.assertIn(r["step"], [st["id"] for st in flow.plan(self.game, r["type"])])
            self.assertEqual(r["recipe"], f"depthdriver/recipes/{r['type']}/{r['step']}.yaml")
            self.assertTrue(r["action"])
        for r in unwired_sec["rows"]:
            if r["kind"] != "unwired":
                continue
            self.assertEqual(len(r["where_ids"]), len(r["where"]))
            for t, st_id in r["where_ids"]:
                self.assertIn(t, self.game.type_ids())
                self.assertIn(st_id, [st["id"] for st in flow.plan(self.game, t)])

    def test_cli_build_list_check(self):
        self.assertEqual(run("build-list", "--game", str(self.root), "--check")[0], 0, "fixture BUILD.md is current")
        self.status.mark("workflows", "qwen-int8", state="working")
        code, out = run("build-list", "--game", str(self.root), "--check")
        self.assertEqual(code, 1)
        self.assertIn("stale", out)
        self.assertEqual(run("build-list", "--game", str(self.root))[0], 0)
        self.assertEqual(run("build-list", "--game", str(self.root), "--check")[0], 0)
        self.assertIn("qwen-int8", run("status", "--game", str(self.root))[1])

    def test_roadmap_is_current(self):
        # The roadmap's currency gate is the GameRight check now
        # (tools/roadmap_check.py): design/roadmap.yaml valid and its
        # renders fresh. It replaces `dd build-list --roadmap --check`,
        # which guarded the retired spec.yaml-generated docs/ROADMAP.md
        # (issue #588). Without the tooling installed the gate says so
        # in plain words and passes; with it, a stale render fails here.
        # The gate's required mode (ROADMAP_CHECK_REQUIRED, issue #996)
        # is the workflows' contract, not this test's: CI sets it on the
        # check steps, under which this suite also runs, so it is
        # cleared here — a machine whose install is absent or cannot
        # name its version must not fail this test for its environment
        # rather than its tree. Required mode itself is pinned in
        # test_roadmap_check.
        import importlib.util
        import os
        from unittest import mock

        from tests.helpers import REPO

        spec = importlib.util.spec_from_file_location("roadmap_check", REPO / "tools" / "roadmap_check.py")
        gate = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gate)
        with mock.patch.dict(os.environ):
            os.environ.pop(gate.REQUIRED_ENV, None)
            self.assertEqual(gate.main(), 0)

    def test_committed_fixture_list_is_current(self):
        game = load_game(MINIGAME)
        self.assertEqual((MINIGAME / "depthdriver" / "BUILD.md").read_text(), buildlist.game_markdown(game, {}))

    def test_roadmap_items_stay_off_the_game_list(self):
        # The old rule in its new shape: the Build list carried only
        # non-roadmap_only spec items, and every piece was roadmap_only,
        # so the section was always empty; the new source
        # (design/roadmap.yaml) is roadmap-only by construction, so no
        # roadmap item reaches a game's list and the section retired
        # with spec.yaml (issue #588).
        from depthdriver.core import roadmap

        game = load_game(MINIGAME)
        text = buildlist.game_markdown(game, {})
        self.assertNotIn("Open spec items", text)
        for i in roadmap.items():
            self.assertNotIn(i["title"], text, i["id"])

    def test_a_stale_action_mark_is_skipped(self):
        # A marks file can name an action the catalog dropped, or a key too
        # short to be an action. The API refuses those on the way in; this
        # is the file already on disk. The Build list skips them.
        status = {
            "actions": {
                "hero/body/generate": {"state": "working"},
                "hero/body/retired": {"state": "broken", "notes": [{"text": "gone"}]},
                "hero/body/also-gone": {"state": "working", "notes": [{"text": "also gone"}]},
                "hero/body": {"state": "broken"},
                "hero": {"state": "working"},
                "nope/body/generate": {"state": "working"},
            }
        }
        rows = buildlist.game_rows(self.game, status)
        self.assertEqual(rows["counts"]["working"], 1)
        self.assertEqual(rows["counts"]["broken"], 0)
        notes = [r for s in rows["sections"] if s["id"] == "notes" for r in s["rows"]]
        self.assertNotIn("hero/body/also-gone", [r.get("key") for r in notes])
        self.assertNotIn("hero/body/retired", [r.get("key") for r in notes])


class DidThatWork(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        self.w = Walk(make_api(load_game(self.root), True), "marks")
        self.sim = self.root / "depthdriver" / "wip" / "_sim"

    def tearDown(self):
        cleanup(self.root)

    def make_art(self) -> dict:
        self.w.finish("sim-coin", "start")
        self.w.fill("sim-coin", self.w.row("sim-coin", "art"))
        return self.w.run("sim-coin", "generate", "art")

    def test_ask_answer_and_build_list(self):
        job = self.make_art()
        self.assertEqual(self.w.bad, [])
        self.assertTrue(job["ask"])
        self.assertEqual(job["ask_about"], {"action": "coin/art/generate", "workflow": "klein-base-4b"})
        code, out = self.w.call("POST", f"/jobs/{job['id']}/worked", {"state": "broken", "note": "Read the wrong colour."})
        self.assertEqual(code, 200, out)
        self.assertFalse(out["ask"])
        self.assertEqual(out["answer"]["state"], "broken")
        marks = self.w.call("GET", "/status")[1]["marks"]
        self.assertEqual(marks["actions"]["coin/art/generate"]["state"], "broken")
        self.assertEqual(marks["workflows"]["klein-base-4b"]["notes"][0]["text"], "Read the wrong colour.")
        text = (self.sim / "BUILD.md").read_text()
        self.assertIn("Read the wrong colour.", text[text.index("## Broken"):text.index("## Not marked yet")])
        self.assertFalse((self.root / "depthdriver" / "status.json").exists(), "practice marks stay in the practice store")
        build = self.w.call("GET", "/build")[1]
        self.assertTrue(build["current"])
        # Once both rows are Working, the next run does not ask.
        for scope, key in (("actions", "coin/art/generate"), ("workflows", "klein-base-4b")):
            self.assertEqual(self.w.call("POST", "/status", {"scope": scope, "key": key, "state": "working"})[0], 200)
        again = self.w.run("sim-coin", "generate", "art")
        self.assertFalse(again["ask"])

    def test_worked_with_the_model_unmarked_marks_only_the_action(self):
        job = self.make_art()
        code, out = self.w.call("POST", f"/jobs/{job['id']}/worked", {"state": "working", "marks": ["action"]})
        self.assertEqual(code, 200, out)
        marks = self.w.call("GET", "/status")[1]["marks"]
        self.assertEqual(marks["actions"]["coin/art/generate"]["state"], "working")
        self.assertNotIn("klein-base-4b", marks["workflows"], "the workflow keeps its old mark")

    def test_worked_needs_a_finished_job_and_a_known_state(self):
        job = self.make_art()
        self.assertEqual(self.w.call("POST", f"/jobs/{job['id']}/worked", {"state": "fine"})[0], 400)
        self.assertEqual(self.w.call("POST", "/jobs/abc123/worked", {"state": "working"})[0], 404)
        code, out = self.w.call("POST", f"/jobs/{job['id']}/worked", {"state": "skip"})
        self.assertEqual(code, 200)
        self.assertFalse(out["ask"])
        self.assertEqual(self.w.call("GET", "/status")[1]["marks"]["actions"], {})

    def test_info_sends_and_omits_by(self):
        self.assertIsNone(self.w.info.get("me"))
        job = self.make_art()
        self.w.call("POST", f"/jobs/{job['id']}/worked", {"state": "working"})
        marks = self.w.call("GET", "/status")[1]["marks"]
        self.assertNotIn("by", marks["actions"]["coin/art/generate"])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "host.toml"
            path.write_text('[me]\nname = "Vira"\n')
            with mock.patch.dict("os.environ", {"DD_HOST_FILE": str(path)}):
                from depthdriver.studio.server import make_api
                from depthdriver.config.load import load_game
                w = Walk(make_api(load_game(self.root), True), "named")
                self.assertEqual(w.info["me"], "Vira")
                self.assertEqual(w.call("POST", "/status", {"scope": "workflows", "key": "qwen-int8", "state": "working"})[0], 200)
                row = w.call("GET", "/status")[1]["marks"]["workflows"]["qwen-int8"]
                self.assertEqual(row["by"], "Vira")

    def test_step_notes_and_delete(self):
        code, out = self.w.call("POST", "/status", {"scope": "steps", "key": "hero/body", "note": "Arms too long."})
        self.assertEqual(code, 200, out)
        self.assertIn("Arms too long.", (self.sim / "BUILD.md").read_text())
        code, out = self.w.call("POST", "/status/notes/delete", {"scope": "steps", "key": "hero/body", "index": 0})
        self.assertEqual(code, 200, out)
        self.assertNotIn("Arms too long.", (self.sim / "BUILD.md").read_text())
        self.assertEqual(self.w.call("POST", "/status", {"scope": "steps", "key": "hero/body", "state": "working"})[0], 400)


class MyName(unittest.TestCase):
    """POST /me: the studio asks for a name instead of recording by: None (#577)."""

    def setUp(self):
        self.root = fresh_game()
        self.tmp = tempfile.TemporaryDirectory()
        self.host_file = Path(self.tmp.name) / "host.toml"
        self.env = mock.patch.dict("os.environ", {"DD_HOST_FILE": str(self.host_file)})
        self.env.start()
        self.w = Walk(make_api(load_game(self.root), True), "me")

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()
        cleanup(self.root)

    def test_no_name_until_one_is_given(self):
        self.assertIsNone(self.w.info.get("me"))
        code, out = self.w.call("POST", "/status", {"scope": "workflows", "key": "qwen-int8", "state": "working"})
        self.assertEqual(code, 200, out)
        row = self.w.call("GET", "/status")[1]["marks"]["workflows"]["qwen-int8"]
        self.assertNotIn("by", row)

    def test_setting_the_name_writes_the_host_file_and_signs_from_then_on(self):
        code, out = self.w.call("POST", "/me", {"name": "  Vira  "})
        self.assertEqual(code, 200, out)
        self.assertEqual(out["me"], "Vira")
        from depthdriver.config.host import load_host, who
        self.assertEqual(who(load_host()), "Vira")
        self.assertIn('name = "Vira"', self.host_file.read_text())
        self.assertEqual(self.w.call("GET", "/info")[1]["me"], "Vira")
        code, out = self.w.call("POST", "/status", {"scope": "workflows", "key": "qwen-int8", "state": "working"})
        self.assertEqual(code, 200, out)
        row = self.w.call("GET", "/status")[1]["marks"]["workflows"]["qwen-int8"]
        self.assertEqual(row["by"], "Vira")

    def test_setting_the_name_keeps_the_rest_of_the_host_file(self):
        self.host_file.write_text('[comfy]\nurl = "http://example:1"  # keep me\n\n[me]\nname = ""\n')
        code, out = self.w.call("POST", "/me", {"name": "Pat"})
        self.assertEqual(code, 200, out)
        text = self.host_file.read_text()
        self.assertIn('url = "http://example:1"  # keep me', text)
        self.assertIn('name = "Pat"', text)

    def test_a_blank_or_huge_name_is_refused_and_nothing_is_written(self):
        for body in ({"name": ""}, {"name": "   "}, {}, {"name": "x" * 61}):
            code, out = self.w.call("POST", "/me", body)
            self.assertEqual(code, 400, (body, out))
        self.assertFalse(self.host_file.exists())


class KeptPictures(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        self.w = Walk(make_api(load_game(self.root), True), "kept")
        self.sim = self.root / "depthdriver" / "wip" / "_sim"

    def tearDown(self):
        cleanup(self.root)

    def test_approve_keeps_a_copy_in_the_store(self):
        sid = "sim-coin"
        start = self.w.row(sid, "start")
        self.w.finish(sid, "start")
        art = self.w.row(sid, "art")
        self.w.fill(sid, art)
        self.w.run(sid, "generate", "art")
        pic = self.w.pics(sid, "art")[0]
        self.assertEqual(self.w.judge(sid, pic["path"], "approved"), 200)
        kept = self.sim / "subjects" / "coin" / sid / pic["path"].rsplit("/", 1)[-1]
        self.assertTrue(kept.is_file())
        (self.root / pic["path"]).unlink()  # scratch is not committed; the approved copy still shows
        rows = [s for s in self.w.pics(sid, "art") if s["state"] == "approved"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["path"], kept.relative_to(self.root).as_posix())
        self.assertEqual(self.w.judge(sid, rows[0]["path"], "rejected"), 200)
        self.assertFalse(kept.exists())
        self.assertEqual(self.w.bad, [])
        self.assertTrue(start)


# A realistic pre-unification marks file: every scope, working and broken
# marks, notes, and a cleared mark (a row whose state was cleared, its notes
# kept) — the shape a real game's status.json holds.
LEGACY_MARKS = {
    "schema": "dd.status/1",
    "workflows": {
        "qwen-int8": {"state": "working", "at": "2026-12-06T10:00", "by": "Vira",
                      "notes": [{"at": "2026-12-06T10:00", "by": "Vira", "text": "Hands look right."}]},
        "zimage-turbo": {"state": "broken", "at": "2026-12-06T11:00",
                         "notes": [{"at": "2026-12-06T11:00", "text": "Seams show at the corners."}]},
    },
    "actions": {
        "hero/body/generate": {"state": "working", "at": "2026-12-06T10:05"},
        "hero/body/review": {"notes": [{"at": "2026-12-06T10:06", "text": "Mark cleared; the note stays."}]},
    },
    "steps": {"slime/look": {"notes": [{"at": "2026-12-06T10:07", "text": "Needs a wetter shine."}]}},
    "kinds": {"pixelate": {"state": "broken", "at": "2026-12-06T10:08"}},
    "instances": {"hero/body": {"state": "working", "at": "2026-12-06T10:09"}},
}
LEGACY_TEXT = json.dumps(LEGACY_MARKS, indent=2, ensure_ascii=False) + "\n"
LEGACY_ROWS = sum(len(rows) for scope, rows in LEGACY_MARKS.items() if scope != "schema")


class MarksMigration(unittest.TestCase):
    """The pre-unification status.json moves into the store (issue #193)."""

    def game(self, backend: str | None):
        from tests.unit.test_storage_backends import game_with

        root = game_with(backend)
        self.addCleanup(cleanup, root)
        game = load_game(root)
        (root / "depthdriver" / "status.json").write_text(LEGACY_TEXT, encoding="utf-8")
        return root, game, Store(game, Layout.real(game))

    def test_sqlite_store_moves_the_marks_in_verified(self):
        root, game, store = self.game("sqlite")
        store.create("hero", "Hero", "hero")  # a pre-unification store: subjects in the database already
        moved = store.migrate_marks()
        self.assertEqual(len(moved), 1)
        self.assertIn(f"moved {LEGACY_ROWS} mark row(s)", moved[0])
        status = Status(game, store)
        self.assertEqual(status.load(), LEGACY_MARKS, "the store serves the marks exactly as the file held them")
        legacy = root / "depthdriver" / "status.json"
        self.assertFalse(legacy.exists())
        backup = root / "depthdriver" / "status.json.bak"
        self.assertEqual(backup.read_text(encoding="utf-8"), LEGACY_TEXT, "the original file is kept, byte for byte")
        # And the marks keep working from the store: a new mark lands there, no file reappears.
        status.mark("kinds", "generate", state="working")
        self.assertEqual(status.state("kinds", "generate"), "working")
        self.assertFalse(legacy.exists())

    def test_the_move_is_idempotent(self):
        root, game, store = self.game("sqlite")
        store.migrate_marks()
        backup = root / "depthdriver" / "status.json.bak"
        before = backup.read_bytes()
        self.assertEqual(store.migrate_marks(), [], "a second run finds nothing to do")
        self.assertEqual(Status(game, store).load(), LEGACY_MARKS)
        self.assertEqual(backup.read_bytes(), before)
        self.assertFalse((root / "depthdriver" / "status.json.bak-2").exists(), "no second backup appeared")

    def test_files_store_keeps_the_marks_in_status_json(self):
        root, game, store = self.game("files")
        self.assertEqual(store.migrate_marks(), [], "a file store's marks are already home")
        self.assertEqual(Status(game, store).load(), LEGACY_MARKS)
        legacy = root / "depthdriver" / "status.json"
        self.assertEqual(legacy.read_text(encoding="utf-8"), LEGACY_TEXT, "the file is untouched")
        self.assertFalse((root / "depthdriver" / "status.json.bak").exists())

    def test_an_unconfigured_file_store_is_never_orphaned(self):
        # Records and marks on disk the old way, then the [storage] block
        # removed: the store keeps serving both from their files (Vira's
        # selection rule, now covering the marks too).
        from tests.unit.test_storage_backends import STORAGE_BLOCK

        root, game, store = self.game("files")
        store.create("hero", "Hero", "hero")
        toml = root / "depthdriver.toml"
        toml.write_text(STORAGE_BLOCK.sub("", toml.read_text(encoding="utf-8")), encoding="utf-8")
        game = load_game(root)
        store = Store(game, Layout.real(game))
        self.assertEqual(store.backend.kind, "files")
        self.assertEqual(Status(game, store).load(), LEGACY_MARKS)
        self.assertTrue((root / "depthdriver" / "status.json").exists())
        self.assertFalse((root / "depthdriver" / "status.json.bak").exists())

    def test_no_marks_migrates_trivially(self):
        from tests.unit.test_storage_backends import game_with

        root = game_with("sqlite")
        self.addCleanup(cleanup, root)
        game = load_game(root)
        store = Store(game, Layout.real(game))
        self.assertEqual(store.migrate_marks(), [])
        self.assertEqual(Status(game, store).load(),
                         {"schema": "dd.status/1", "workflows": {}, "actions": {},
                          "steps": {}, "kinds": {}, "instances": {}})
        self.assertIsNone(store.backend.read_marks(), "no empty document was written")

    def test_a_damaged_file_is_refused_and_left_in_place(self):
        from tests.unit.test_storage_backends import game_with

        root = game_with("sqlite")
        self.addCleanup(cleanup, root)
        game = load_game(root)
        legacy = root / "depthdriver" / "status.json"
        legacy.write_text(json.dumps({"schema": "dd.status/1",
                                      "workflows": {"qwen-int8": {"state": "fine"}}}), encoding="utf-8")
        store = Store(game, Layout.real(game))
        with self.assertRaises(ValueError):
            store.migrate_marks()
        self.assertTrue(legacy.exists(), "the damaged file was not renamed or removed")
        self.assertIsNone(store.backend.read_marks(), "nothing was moved into the store")

    def test_dd_migrate_cli_reports_the_move(self):
        root, game, store = self.game("sqlite")
        code, out = run("migrate", "--game", str(root))
        self.assertEqual(code, 0)
        self.assertIn(f"moved {LEGACY_ROWS} mark row(s)", out)
        code, out = run("migrate", "--game", str(root))
        self.assertIn("Nothing to migrate", out)
        self.assertEqual(Status(game, Store(game, Layout.real(game))).load(), LEGACY_MARKS)


if __name__ == "__main__":
    unittest.main()
