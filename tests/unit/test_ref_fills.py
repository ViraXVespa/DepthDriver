"""Gap fills (refs slice 4, #768): the fill record, worth-filling targets,
the auto-accept reading, the approve/reject verbs, and the fill pipeline
— generation, the checklist gate, the tune repair chance, the settle.

The minigame's types plan identity and detail for a hero (the `all`
families). The pipeline runs on fakes throughout: `generate` writes a
real PNG, `ask` answers checklist asks from a script, `edit` copies the
current still — no model runs.
"""
import json
import re
import unittest
from pathlib import Path

from PIL import Image

from depthdriver.config.load import load_game
from depthdriver.core.store import Layout, Store
from depthdriver.data import (add_ref, approve_fill, auto_accept_families,
                              fill_picture_path, fill_targets, record_fill,
                              ref_tree, reject_fill, seed_ref, set_ref_rules,
                              subject_fills)
from depthdriver.drivers import ref_fill
from tests.helpers import GameCase, RootCase, fresh_game
from tests.unit.test_data_refs import run


def png(path: Path, size: int = 8) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (size, size), (120, 40, 90)).save(path)
    return path


class FillsBase(GameCase):
    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")
        self.outside = self.root.parent / "outside"
        self.outside.mkdir()
        self.sample = png(self.outside / "sheet.png")
        add_ref(self.store, "hero", "hero", self.sample)
        seed_ref(self.store, "hero", "hero", "sheet.png")

    def fills(self):
        return subject_fills(self.store, "hero", "hero")

    def propose_one(self, family="detail", slot="face"):
        record_path, dest = fill_picture_path(self.store, "hero", "hero", family, slot)
        png(dest)
        doc = self.store.load("hero")
        record_fill(self.store, "hero", "hero",
                    {"family": family, "slot": slot, "state": "proposed",
                     "path": record_path, "from": doc["refs"]["sample"],
                     "checks": {"verdict": "pass", "failed": [], "unjudged": []}})
        return record_path


class RecordShape(FillsBase):
    def test_new_records_start_with_no_fills(self):
        self.assertEqual(self.store.load("hero")["refs"]["fills"], [])

    def test_a_record_written_before_fills_heals_on_load(self):
        doc = self.store.load("hero")
        del doc["refs"]["fills"]
        self.store.save(doc, propagate=False)
        self.assertEqual(self.store.load("hero")["refs"]["fills"], [])

    def test_a_fill_without_a_state_is_refused(self):
        doc = self.store.load("hero")
        doc["refs"]["fills"] = [{"family": "detail", "slot": "face"}]
        with self.assertRaisesRegex(ValueError, "family, slot and state"):
            self.store.save(doc, propagate=False)


class AutoAccept(FillsBase):
    def test_no_config_means_no_auto_accept(self):
        accepted, warnings = auto_accept_families(self.game)
        self.assertEqual(accepted, set())
        self.assertEqual(warnings, [])

    def test_a_named_family_is_accepted(self):
        self.game.config["refs"] = {"auto_accept": ["expressions"]}
        accepted, warnings = auto_accept_families(self.game)
        self.assertEqual(accepted, {"expressions"})
        self.assertEqual(warnings, [])

    def test_identity_is_never_auto_accepted(self):
        self.game.config["refs"] = {"auto_accept": ["identity", "detail"]}
        accepted, warnings = auto_accept_families(self.game)
        self.assertEqual(accepted, {"detail"})
        self.assertTrue(any("identity is never auto-accepted" in w for w in warnings))

    def test_an_unknown_family_is_warned_and_ignored(self):
        self.game.config["refs"] = {"auto_accept": ["aura"]}
        accepted, warnings = auto_accept_families(self.game)
        self.assertEqual(accepted, set())
        self.assertTrue(any("'aura'" in w for w in warnings))


class Targets(FillsBase):
    def test_identity_gaps_are_always_worth_filling(self):
        targets, skipped = fill_targets(self.store, "hero", "hero")
        got = {(t["family"], t["slot"]) for t in targets}
        self.assertEqual(got, {("identity", "side"), ("identity", "back"),
                               ("identity", "three-quarter")})
        self.assertTrue(all("identity" in t["consumer"] for t in targets))
        self.assertEqual(skipped, [])

    def test_another_family_needs_a_consumer(self):
        targets, _ = fill_targets(self.store, "hero", "hero")
        self.assertFalse(any(t["family"] == "detail" for t in targets))
        set_ref_rules(self.store, "hero", "hero",
                      [{"when": {"step": "details"}, "use": ["detail"]}])
        targets, _ = fill_targets(self.store, "hero", "hero")
        detail = [t for t in targets if t["family"] == "detail"]
        self.assertEqual({t["slot"] for t in detail},
                         {"face", "hands", "signature", "material", "marking"})
        self.assertTrue(all("Situation" in t["consumer"] for t in detail))

    def test_naming_a_slot_is_its_own_consumer(self):
        targets, _ = fill_targets(self.store, "hero", "hero", only=["detail/face"])
        self.assertEqual([(t["family"], t["slot"]) for t in targets], [("detail", "face")])

    def test_a_filled_slot_is_passed_over_and_answered_when_named(self):
        add_ref(self.store, "hero", "hero", png(self.outside / "side.png"),
                family="identity", slot="side")
        targets, skipped = fill_targets(self.store, "hero", "hero")
        self.assertNotIn(("identity", "side"), {(t["family"], t["slot"]) for t in targets})
        self.assertEqual(skipped, [])
        targets, skipped = fill_targets(self.store, "hero", "hero", only=["identity/side"])
        self.assertEqual(targets, [])
        self.assertTrue(any("already filled" in s["why"] for s in skipped))

    def test_a_waiting_fill_blocks_a_second_one(self):
        self.propose_one("identity", "side")
        targets, skipped = fill_targets(self.store, "hero", "hero")
        self.assertNotIn(("identity", "side"), {(t["family"], t["slot"]) for t in targets})
        targets, skipped = fill_targets(self.store, "hero", "hero", only=["identity/side"])
        self.assertEqual(targets, [])
        self.assertTrue(any("already waits" in s["why"] for s in skipped))

    def test_a_rejected_slot_is_not_reoffered_but_can_be_named(self):
        path = self.propose_one("identity", "side")
        reject_fill(self.store, "hero", "hero", path, reason="the face is not hers")
        targets, skipped = fill_targets(self.store, "hero", "hero")
        self.assertNotIn(("identity", "side"), {(t["family"], t["slot"]) for t in targets})
        self.assertTrue(any("rejected" in s["why"] for s in skipped))
        targets, _ = fill_targets(self.store, "hero", "hero", only=["identity/side"])
        self.assertEqual([(t["family"], t["slot"]) for t in targets], [("identity", "side")])


class Verbs(FillsBase):
    def test_approve_moves_the_picture_into_the_pool(self):
        path = self.propose_one()
        doc = approve_fill(self.store, "hero", "hero", "detail/face")
        entry = doc["refs"]["pool"][-1]
        self.assertEqual(entry["path"], path)
        self.assertEqual(entry["family"], "detail")
        self.assertEqual(entry["slot"], "face")
        self.assertEqual(entry["source"], "generated")
        self.assertEqual(entry["from"], doc["refs"]["sample"])
        self.assertEqual(self.fills()[0]["state"], "approved")
        tree = ref_tree(self.store, "hero", "hero")
        slot = tree["families"][1]["slots"][0]
        self.assertEqual(slot["state"], "filled")

    def test_the_tree_shows_a_waiting_fill_as_awaiting(self):
        self.propose_one("identity", "side")
        tree = ref_tree(self.store, "hero", "hero")
        slot = tree["families"][0]["slots"][1]
        self.assertEqual(slot["state"], "awaiting")
        self.assertEqual(len(slot["fills"]), 1)
        self.assertEqual(tree["counts"]["awaiting"], 1)

    def test_reject_keeps_the_reason_on_the_slot(self):
        path = self.propose_one()
        reject_fill(self.store, "hero", "hero", path, reason="too stern for her")
        self.assertEqual(self.fills()[0]["state"], "rejected")
        self.assertEqual(self.fills()[0]["reason"], "too stern for her")
        tree = ref_tree(self.store, "hero", "hero")
        slot = tree["families"][1]["slots"][0]
        self.assertEqual(slot["attempt"]["state"], "rejected")
        self.assertEqual(slot["attempt"]["reason"], "too stern for her")
        self.assertEqual(self.store.load("hero")["refs"]["pool"], [
            e for e in self.store.load("hero")["refs"]["pool"] if e["source"] != "generated"])

    def test_reject_without_a_reason_is_refused(self):
        self.propose_one()
        with self.assertRaisesRegex(ValueError, "keeps its reason"):
            reject_fill(self.store, "hero", "hero", "detail/face", reason="  ")

    def test_approve_a_fill_whose_picture_is_gone_is_refused(self):
        path = self.propose_one()
        (self.root / "depthdriver" / path).unlink()
        with self.assertRaisesRegex(ValueError, "not there"):
            approve_fill(self.store, "hero", "hero", "detail/face")

    def test_fill_picture_names_do_not_collide(self):
        first, _ = fill_picture_path(self.store, "hero", "hero", "detail", "face")
        self.propose_one()
        second, _ = fill_picture_path(self.store, "hero", "hero", "detail", "face")
        self.assertNotEqual(first, second)
        self.assertTrue(second.endswith("-2.png"))


# ---- the pipeline, on fakes ------------------------------------------------------

_ID = re.compile(r"^- ([^:]+): Fail if:", re.M)


def scripted_ask(fail_first: dict | None = None, always_fail: set | None = None,
                 unjudged: bool = False):
    """An asker answering one check per ask from a script: ids in
    `fail_first` fail their first ask and pass after; ids in
    `always_fail` never pass; with `unjudged`, no check is answered."""
    seen: dict[str, int] = {}
    fail_first = fail_first or {}
    always_fail = always_fail or set()

    def ask(picture, text):
        if unjudged:
            return json.dumps({"verdict": "pass", "checks": []})
        match = _ID.search(text)
        cid = match.group(1) if match else "?"
        seen[cid] = seen.get(cid, 0) + 1
        ok = cid not in always_fail and seen[cid] > fail_first.get(cid, 0)
        return json.dumps({"verdict": "pass" if ok else "fail",
                           "checks": [{"id": cid, "pass": ok,
                                       "reason": "scripted"}]})
    return ask


def copying_generate(made: list):
    def generate(*, source, prompt, adjust, dest, seed, step):
        made.append({"source": Path(source), "prompt": prompt, "adjust": adjust,
                     "step": step})
        return png(Path(dest) / "fill.png")
    return generate


def copying_edit(prompt, negatives, turn, current, target):
    return png(Path(target), size=9)


TEMPLATE = Path(__file__).resolve().parents[2] / "depthdriver" / "templates" / "project"


class TemplateBase(RootCase):
    """The shipped template game: a character plans the full shipped tree
    (identity, expressions, reactions, actions, detail), its steps have
    recipes (body declares the matched views), and its checks carry the
    ref-fill role — the game a fill run actually runs against."""

    def setUp(self):
        self.root = fresh_game(TEMPLATE)
        cfg = self.root / "depthdriver.toml"
        cfg.write_text(cfg.read_text(encoding="utf-8").replace("{name}", "Fills"),
                       encoding="utf-8")
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("character", "Hero", "hero")
        self.outside = self.root.parent / "outside"
        self.outside.mkdir()
        self.sample = png(self.outside / "sheet.png")
        add_ref(self.store, "character", "hero", self.sample)
        seed_ref(self.store, "character", "hero", "sheet.png")

    def fills(self):
        return subject_fills(self.store, "character", "hero")


class Pipeline(TemplateBase):
    def run_it(self, **kw):
        kw.setdefault("log", lambda _m: None)
        return ref_fill.run_fills(self.game, self.store, "character", "hero", **kw)

    def test_a_clean_pass_stands_proposed_and_out_of_the_pool(self):
        made = []
        report = self.run_it(only=["detail/face"], generate=copying_generate(made),
                             ask=scripted_ask())
        self.assertEqual([r["slot"] for r in report["proposed"]], ["face"])
        fill = self.fills()[0]
        self.assertEqual(fill["state"], "proposed")
        self.assertEqual(fill["checks"]["verdict"], "pass")
        self.assertTrue((self.root / "depthdriver" / fill["path"]).is_file())
        self.assertFalse(any(e.get("source") == "generated"
                             for e in self.store.load("hero")["refs"]["pool"]))

    def test_identity_is_made_from_the_sample_through_the_views_words(self):
        made = []
        self.run_it(only=["identity/side"], generate=copying_generate(made),
                    ask=scripted_ask())
        self.assertEqual(made[0]["source"].name, "sheet.png")
        # The body recipe declares views, so the side fill's ask is the
        # left view's own prompt, not the slot's bare words.
        self.assertIn("In profile, facing left.", made[0]["prompt"])

    def test_a_family_fill_is_made_from_the_identity_front(self):
        self.store.create("character", "Mira", "mira")
        add_ref(self.store, "character", "mira", png(self.outside / "mira-sheet.png"))
        seed_ref(self.store, "character", "mira", "mira-sheet.png", slot="side")
        add_ref(self.store, "character", "mira", png(self.outside / "mira-front.png"),
                family="identity", slot="front")
        made = []
        ref_fill.run_fills(self.game, self.store, "character", "mira",
                           only=["detail/face"], generate=copying_generate(made),
                           ask=scripted_ask(), log=lambda _m: None)
        self.assertEqual(made[0]["source"].name, "mira-front.png")

    def test_auto_accept_takes_a_clean_fill_straight_in(self):
        self.game.config["refs"] = {"auto_accept": ["detail"]}
        report = self.run_it(only=["detail/face"], generate=copying_generate([]),
                             ask=scripted_ask())
        self.assertEqual([r["slot"] for r in report["auto_accepted"]], ["face"])
        fill = self.fills()[0]
        self.assertEqual(fill["state"], "approved")
        self.assertTrue(fill["auto"])
        self.assertTrue(any(e.get("source") == "generated"
                            for e in self.store.load("hero")["refs"]["pool"]))

    def test_identity_never_auto_accepts_even_when_configured(self):
        self.game.config["refs"] = {"auto_accept": ["identity"]}
        report = self.run_it(only=["identity/side"], generate=copying_generate([]),
                             ask=scripted_ask())
        self.assertEqual([r["slot"] for r in report["proposed"]], ["side"])
        self.assertEqual(report["auto_accepted"], [])
        self.assertTrue(any("identity is never auto-accepted" in w
                            for w in report["warnings"]))

    def test_a_fixable_failure_gets_the_tune_repair_chance(self):
        report = self.run_it(only=["detail/face"], generate=copying_generate([]),
                             ask=scripted_ask(fail_first={"no_text": 1}),
                             edit=copying_edit)
        self.assertEqual([r["slot"] for r in report["proposed"]], ["face"])
        fill = self.fills()[0]
        self.assertEqual(fill["tune"]["status"], "pass")

    def test_an_unfixable_failure_is_an_attempt_never_a_proposal(self):
        report = self.run_it(only=["detail/face"], generate=copying_generate([]),
                             ask=scripted_ask(always_fail={"no_text"}),
                             edit=copying_edit, turns=2)
        self.assertEqual(report["proposed"], [])
        self.assertEqual([r["slot"] for r in report["failed"]], ["face"])
        fill = self.fills()[0]
        self.assertEqual(fill["state"], "failed")
        self.assertIn("no_text", fill["checks"]["failed"])
        tree = ref_tree(self.store, "character", "hero")
        detail = [f for f in tree["families"] if f["id"] == "detail"][0]
        self.assertEqual(detail["slots"][0]["attempt"]["state"], "failed")

    def test_unjudged_checks_are_not_a_pass(self):
        report = self.run_it(only=["detail/face"], generate=copying_generate([]),
                             ask=scripted_ask(unjudged=True))
        self.assertEqual(report["proposed"], [])
        self.assertEqual(self.fills()[0]["state"], "unjudged")

    def test_no_sample_means_no_fills_and_a_plain_reason(self):
        self.store.create("character", "Sidekick", "sidekick")
        report = ref_fill.run_fills(self.game, self.store, "character", "sidekick",
                                    only=["identity/side"],
                                    generate=copying_generate([]), ask=scripted_ask(),
                                    log=lambda _m: None)
        self.assertEqual(report["proposed"], [])
        self.assertTrue(any("no sample source" in e["why"] for e in report["errors"]))
        self.assertEqual(subject_fills(self.store, "character", "sidekick"), [])

    def test_a_game_without_the_role_is_refused_before_generating(self):
        del self.game.checks["roles"]["ref-fill"]
        made = []
        with self.assertRaisesRegex(ValueError, "ref-fill"):
            self.run_it(only=["detail/face"], generate=copying_generate(made),
                        ask=scripted_ask())
        self.assertEqual(made, [])


class Cli(FillsBase):
    """The fill verbs from the command line: list, approve, reject — and
    the tree showing a waiting fill on its slot."""

    def propose(self):
        made = png(self.root / "depthdriver" / "subjects" / "hero" / "hero"
                   / "refs" / "identity-side.png")
        record_fill(self.store, "hero", "hero",
                    {"family": "identity", "slot": "side", "state": "proposed",
                     "path": "subjects/hero/hero/refs/identity-side.png",
                     "from": "subjects/hero/hero/pool/sheet.png"})
        return made

    def test_the_tree_shows_a_waiting_fill_and_the_verbs_settle_it(self):
        self.propose()
        code, out = run("data", "refs", "--game", str(self.root), "hero/hero")
        self.assertEqual(code, 0, out)
        self.assertIn("a generated fill waits for your word (identity-side.png)", out)
        self.assertIn("1 fills waiting", out)
        code, out = run("data", "refs-fills", "--game", str(self.root), "hero/hero")
        self.assertEqual(code, 0, out)
        self.assertIn("identity/side: waiting for your word", out)
        code, out = run("data", "refs-fill-approve", "--game", str(self.root),
                        "hero/hero", "identity/side")
        self.assertEqual(code, 0, out)
        self.assertIn("is now in hero/hero's pool at identity/side", out)
        code, out = run("data", "refs-fills", "--game", str(self.root), "hero/hero")
        self.assertIn("identity/side: approved — in the pool", out)

    def test_reject_from_the_command_line_keeps_the_reason(self):
        self.propose()
        code, out = run("data", "refs-fill-reject", "--game", str(self.root),
                        "hero/hero", "identity-side.png", "she faces front, not side")
        self.assertEqual(code, 0, out)
        self.assertIn("rejected identity/side: she faces front, not side", out)
        code, out = run("data", "refs", "--game", str(self.root), "hero/hero")
        self.assertIn("(last try: rejected — she faces front, not side)", out)

    def test_a_refusal_prints_plain_words_and_exits_1(self):
        code, out = run("data", "refs-fill-approve", "--game", str(self.root),
                        "hero/hero", "identity/side")
        self.assertEqual(code, 1)
        self.assertIn("no fill 'identity/side' waits", out)


class Studio(FillsBase):
    """The References door's fills block and its two settle words."""

    def backend(self):
        from depthdriver.studio.backend import Backend
        return Backend(self.game)

    def propose(self):
        png(self.root / "depthdriver" / "subjects" / "hero" / "hero"
            / "refs" / "identity-side.png")
        record_fill(self.store, "hero", "hero",
                    {"family": "identity", "slot": "side", "state": "proposed",
                     "path": "subjects/hero/hero/refs/identity-side.png",
                     "from": "subjects/hero/hero/pool/sheet.png",
                     "checks": {"verdict": "pass", "failed": [], "unjudged": []}})

    def test_the_payload_carries_the_waiting_fill_and_the_targets(self):
        self.propose()
        payload = self.backend().show("hero")
        block = payload["refs"]["fills"]
        fill = block["fills"][0]
        self.assertEqual(fill["state"], "proposed")
        self.assertTrue(fill["exists"])
        self.assertTrue(fill["file"].endswith("subjects/hero/hero/refs/identity-side.png"))
        self.assertEqual({(t["family"], t["slot"]) for t in block["targets"]},
                         {("identity", "back"), ("identity", "three-quarter")})
        self.assertFalse(block["run"]["running"])

    def test_approve_and_reject_from_the_door(self):
        from depthdriver.studio import ref_fills as studio_fills

        self.propose()
        b = self.backend()
        payload = studio_fills.approve(b, "hero", {"name": "identity/side"})
        self.assertEqual(payload["refs"]["pool"][-1]["source"], "generated")
        self.propose()
        payload = studio_fills.reject(b, "hero", {"name": "identity-side.png",
                                                  "reason": "she faces front"})
        fill = [f for f in payload["refs"]["fills"]["fills"]
                if f["state"] == "rejected"][-1]
        self.assertEqual(fill["reason"], "she faces front")

    def test_the_fills_door_polls_the_run_not_the_subject(self):
        from depthdriver.core.jobs import Registry
        from depthdriver.studio import ref_fills as studio_fills
        from depthdriver.studio.api import Api

        b = self.backend()
        studio_fills._state(b, "hero")["lines"].append("making the side view")
        api = Api(b, Registry(b.layout.wip / "_studio" / "jobs.json"))
        status, data = api.handle("GET", "/api/studio/subjects/hero/refs/fill", {})
        self.assertEqual(status, 200)
        self.assertEqual(set(data), {"running", "lines", "error", "report"})
        self.assertEqual(data["lines"], ["making the side view"])
        self.assertFalse(data["running"])
        missing, _err = api.handle("GET", "/api/studio/subjects/nope/refs/fill", {})
        self.assertEqual(missing, 404)

        # The page's poll discipline, on the app's RefsDoor since the
        # cutover (#2477): while a fill run runs, the door polls the
        # fill endpoint itself — never the whole subject — and the
        # subject refresh rides the run's settling.
        page = (Path(__file__).resolve().parents[2]
                / "depthdriver" / "studio" / "app" / "src" / "surfaces" / "Subject.tsx")
        text = page.read_text(encoding="utf-8")
        door = text.index("function RefsDoor")
        body = text[door:text.index("\nfunction ", door + 10)]
        self.assertIn("refsFillStatus(sid)", body)
        self.assertIn("q.state.data?.run?.running ? 1500 : false", body)
        self.assertLess(body.index("wasRunning.current && !running"),
                        body.index('invalidateQueries({ queryKey: ["subject", sid] })'))


class StudioPractice(TemplateBase):
    """A practice-mode fill run through the studio: the run, the checks
    machinery and the settle are real; generation and the reviewer are
    faked, and the fill stands proposed, marked simulated."""

    def test_a_practice_fill_run_lands_a_proposed_simulated_fill(self):
        import time

        from depthdriver.studio import ref_fills as studio_fills
        from depthdriver.studio.sim import SimBackend

        sim = SimBackend(self.game)
        sim.store.create("character", "Hero", "hero")
        add_ref(sim.store, "character", "hero", self.sample)
        seed_ref(sim.store, "character", "hero", "sheet.png")
        studio_fills.start_fill_run(sim, "hero", {"only": ["identity/side"]})
        for _ in range(120):
            if not studio_fills.run_state(sim, "hero")["running"]:
                break
            time.sleep(0.25)
        state = studio_fills.run_state(sim, "hero")
        self.assertFalse(state["running"])
        self.assertIsNone(state["error"], state)
        self.assertEqual([r["slot"] for r in state["report"]["proposed"]], ["side"])
        payload = sim.show("hero")
        fill = payload["refs"]["fills"]["fills"][0]
        self.assertEqual(fill["state"], "proposed")
        self.assertTrue(fill["simulated"])
        self.assertTrue(fill["exists"])
        self.assertIn("_sim", fill["file"])
        self.assertFalse(any(e.get("source") == "generated"
                             for e in payload["refs"]["pool"]))


class Mcp(FillsBase):
    def call(self, name, args=None, write=False):
        import io
        import json

        from depthdriver.mcp.server import serve
        from depthdriver.studio.backend import Backend
        from tests.helpers import mcp_route

        name, args = mcp_route(name, args)
        req = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
               "params": {"name": name, "arguments": args or {}}}
        out = io.StringIO()
        serve(Backend(self.game), write=write, inp=io.StringIO(json.dumps(req) + "\n"),
              out=out)
        row = json.loads(out.getvalue().splitlines()[0])
        content = row["result"]["content"]
        if row["result"].get("isError"):
            return {"isError": True, "text": content[0]["text"]}
        return json.loads(content[0]["text"])

    def test_fills_read_and_the_settle_verbs_need_write_mode(self):
        png(self.root / "depthdriver" / "subjects" / "hero" / "hero"
            / "refs" / "identity-side.png")
        record_fill(self.store, "hero", "hero",
                    {"family": "identity", "slot": "side", "state": "proposed",
                     "path": "subjects/hero/hero/refs/identity-side.png",
                     "from": "subjects/hero/hero/pool/sheet.png"})
        got = self.call("refs_fills", {"type": "hero", "id": "hero"})
        self.assertEqual([f["state"] for f in got["fills"]], ["proposed"])
        refused = self.call("refs_fill_approve",
                            {"type": "hero", "id": "hero", "name": "identity/side"})
        self.assertTrue(refused.get("isError"), refused)
        doc = self.call("refs_fill_approve",
                        {"type": "hero", "id": "hero", "name": "identity/side"}, write=True)
        self.assertEqual(doc["refs"]["pool"][-1]["source"], "generated")
        refused = self.call("refs_fill",
                            {"type": "hero", "id": "hero", "only": ["detail/face"]})
        self.assertTrue(refused.get("isError"), refused)


class PreRoleGame(TemplateBase):
    """Issue #950: the template game as a game initialised before the
    ref-fill role landed holds it — its checks carry no such role, so
    the fill pipeline refuses and names the remedy; the `dd init
    --force` update path adds the role, and the pipeline then runs
    exactly as it does on a fresh game."""

    def setUp(self):
        super().setUp()
        checks = self.root / "depthdriver" / "style" / "checks.yaml"
        text = checks.read_text(encoding="utf-8")
        checks.write_text(text[: text.index("\n  ref-fill:")] + "\n",
                          encoding="utf-8")
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))

    def run_it(self, **kw):
        kw.setdefault("log", lambda _m: None)
        return ref_fill.run_fills(self.game, self.store, "character", "hero", **kw)

    def test_the_pipeline_refuses_until_the_update_runs(self):
        with self.assertRaisesRegex(ValueError, "dd init --force"):
            self.run_it(only=["detail/face"], generate=copying_generate([]),
                        ask=scripted_ask())
        from depthdriver.cli.main import _add_missing_starter_checks

        added = _add_missing_starter_checks(self.root)
        self.assertTrue(any("ref-fill" in line for line in added), added)
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        made = []
        report = self.run_it(only=["detail/face"], generate=copying_generate(made),
                             ask=scripted_ask())
        self.assertEqual([r["slot"] for r in report["proposed"]], ["face"])
        fill = self.fills()[0]
        self.assertEqual(fill["state"], "proposed")
        self.assertEqual(fill["checks"]["verdict"], "pass")


if __name__ == "__main__":
    unittest.main()
