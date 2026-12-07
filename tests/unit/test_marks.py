"""Working / Broken marks, notes, "Did that work?", kept pictures and the Build list."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from depthdriver.config.load import load_game
from depthdriver.core import buildlist
from depthdriver.core.status import Status
from depthdriver.core.store import Layout
from depthdriver.studio.server import make_api
from tests.helpers import MINIGAME, cleanup, fresh_game
from tests.unit.test_cli import run
from tests.walk import Walk


class Marks(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        self.game = load_game(self.root)
        self.status = Status(self.game, Layout.real(self.game).status)

    def tearDown(self):
        cleanup(self.root)

    def test_missing_means_untested(self):
        self.assertEqual(self.status.state("workflows", "qwen-int8"), "untested")
        self.assertFalse(self.status.path.exists())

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
        moved = migrate_pixel_marks(self.game, self.status.path)
        self.assertEqual(moved, ["moved hero/animation/pixel -> kinds/pixelate (kept kinds/pixelate as working)"])
        doc = self.status.load()
        self.assertNotIn("hero/animation/pixel", doc["actions"])
        self.assertEqual(doc["kinds"]["pixelate"]["state"], "working")
        self.assertEqual([n["text"] for n in doc["kinds"]["pixelate"]["notes"]],
                         ["Fine at the end.", "Smears."])
        self.assertEqual(migrate_pixel_marks(self.game, self.status.path), [])

    def test_pixel_migration_moves_the_state_when_the_kind_is_unmarked(self):
        from depthdriver.core.status import migrate_pixel_marks

        self.status.mark("actions", "hero/animation/pixel", state="working", note="Crisp.")
        moved = migrate_pixel_marks(self.game, self.status.path)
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
        order = [text.index(h) for h in ("## Broken (2)", "## Untested", "## Missing workflows", "## Missing actions",
                                         "## Game seams", "## Open spec items", "## Notes on steps and actions (1)")]
        self.assertEqual(order, sorted(order))
        broken = text[text.index("## Broken"):text.index("## Untested")]
        self.assertIn("Seams show at the corners.", broken)
        self.assertIn("Checks the wrong side.", broken)
        self.assertNotIn("`zimage-turbo`", text[text.index("## Missing workflows"):])
        self.assertIn("Room list should come from the game.", text)
        self.assertEqual(text, buildlist.game_markdown(self.game, self.status.load()), "deterministic")

    def test_build_list_hardware_split(self):
        # Every row carries its hardware need; each section groups its rows the
        # roadmap way (no hardware first), in the data and in BUILD.md alike.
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
        untested = text[text.index("## Untested"):text.index("## Missing workflows")]
<<<<<<< HEAD
        self.assertIn("### Needs a GPU / ComfyUI (29)", untested)
=======
        self.assertIn("### Needs a GPU / ComfyUI (30)", untested)
>>>>>>> origin/main
        self.assertNotIn("### No hardware needed", untested)
        spec_sec = text[text.index("## Open spec items"):]
        self.assertLess(spec_sec.index("### Needs a GPU / ComfyUI"), spec_sec.index("`preview-v1`"))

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
        code, out = run("build-list", "--roadmap", "--check")
        self.assertEqual(code, 0, out)

    def test_committed_fixture_list_is_current(self):
        game = load_game(MINIGAME)
        self.assertEqual((MINIGAME / "depthdriver" / "BUILD.md").read_text(), buildlist.game_markdown(game, {}))

    def test_roadmap_only_items_stay_off_the_game_list(self):
        game = load_game(MINIGAME)
        text = buildlist.game_markdown(game, {})
        road = buildlist.roadmap_markdown()
        self.assertNotIn("starter-model", text)
        self.assertNotIn("mark-the-model", text)
        self.assertIn("(`starter-model`, roadmap only)", road)
        self.assertNotIn("(`mark-the-model`, M3, roadmap only)", road, "the checkbox landed, so the item is done")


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
        self.assertIn("Read the wrong colour.", text[text.index("## Broken"):text.index("## Untested")])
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


if __name__ == "__main__":
    unittest.main()
