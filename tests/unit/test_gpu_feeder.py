"""The GPU channel feeder (tools/gpu_feeder.py, issue #2025).

The starvation shape these tests exist to keep impossible: staged,
buildable needs:gpu work standing while the queue sits idle and the
card's only tenant is background verification. The feeder's decision
logic is exercised here on fake queue state in temp dirs — no
laptop, no GPU: dispatch into a genuinely idle queue in the plan's
order, hold behind any running or pending job, skip-and-name
malformed entries without letting them block the rest, and never
dispatch the same entry twice.
"""
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path

from tests.helpers import REPO

spec = importlib.util.spec_from_file_location(
    "gpu_feeder", REPO / "tools" / "gpu_feeder.py")
gf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gf)


def entry(entry_id="e1", **over):
    base = {
        "id": entry_id, "title": f"job {entry_id}", "issue": "DepthDriver#797",
        "submitted_by": "hq", "staged_at": "2026-12-14T10:00:00-06:00",
        "priority": 5, "timeout_minutes": 240, "checkout": {"mode": "as-is"},
        "kind": "command", "command": "Get-Date", "status": "staged",
        "route": "test-route",
    }
    base.update(over)
    return base


class FeederCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "queue"
        for folder in ("pending", "running", "done",
                       "pending-cpu", "running-cpu"):
            (self.root / folder).mkdir(parents=True)
        self.feeder = self.root / "feeder"
        self.feeder.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def stage(self, entries):
        (self.feeder / "staged.json").write_text(
            json.dumps({"entries": entries}), encoding="utf-8")

    def registry(self):
        return json.loads((self.feeder / "staged.json").read_text(
            encoding="utf-8"))["entries"]

    def pending_jobs(self):
        return [json.loads(p.read_text(encoding="utf-8"))
                for p in sorted((self.root / "pending").glob("*.json"))]

    def cpu_pending_jobs(self):
        return [json.loads(p.read_text(encoding="utf-8"))
                for p in sorted((self.root / "pending-cpu").glob("*.json"))]

    def cpu_job_file(self, name, **fields):
        (self.root / "running-cpu" / f"{name}.json").write_text(
            json.dumps(fields), encoding="utf-8")

    def cycle(self, **kw):
        kw.setdefault("script_exists", lambda p: True)
        kw.setdefault("subcommands", {"smoke"})
        return gf.run_cycle(self.root, **kw)


class DispatchTests(FeederCase):
    def test_idle_queue_dispatches_in_plan_order(self):
        low = entry("low", priority=1, staged_at="2026-12-14T09:00:00-06:00")
        high = entry("high", priority=9, staged_at="2026-12-14T11:00:00-06:00")
        self.stage([low, high])
        state = self.cycle()
        jobs = self.pending_jobs()
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["feeder_entry"], "high")
        self.assertEqual(jobs[0]["submitted_by"], "gpu-feeder")
        self.assertEqual(jobs[0]["staged_by"], "hq")
        self.assertEqual(jobs[0]["issue"], "DepthDriver#797")
        self.assertEqual(jobs[0]["kind"], "command")
        self.assertEqual(jobs[0]["command"], "Get-Date")
        by_id = {e["id"]: e for e in self.registry()}
        self.assertEqual(by_id["high"]["status"], "dispatched")
        self.assertEqual(by_id["high"]["dispatched_job_id"], jobs[0]["id"])
        self.assertEqual(by_id["low"]["status"], "staged")
        self.assertEqual(state["last_dispatch"]["entry"], "high")
        self.assertEqual(state["staged"], ["low"])

    def test_priority_tie_breaks_by_staging_time(self):
        later = entry("later", staged_at="2026-12-14T12:00:00-06:00")
        sooner = entry("sooner", staged_at="2026-12-14T08:00:00-06:00")
        self.stage([later, sooner])
        self.cycle()
        self.assertEqual(self.pending_jobs()[0]["feeder_entry"], "sooner")

    def test_dd_entry_builds_a_dd_job(self):
        self.stage([entry(kind="dd", args=["smoke", "--coverage"],
                          command=None)])
        self.cycle()
        job = self.pending_jobs()[0]
        self.assertEqual(job["kind"], "dd")
        self.assertEqual(job["args"], ["smoke", "--coverage"])
        self.assertNotIn("command", job)

    def test_dispatched_entry_is_never_redispatched(self):
        self.stage([entry()])
        self.cycle()
        # The runner has taken the job: pending drains, the job is done.
        for p in (self.root / "pending").glob("*.json"):
            p.unlink()
        state = self.cycle()
        self.assertEqual(self.pending_jobs(), [])
        self.assertEqual(state["staged_count"], 0)
        self.assertIn("no staged work", state["last_action"])


class HoldTests(FeederCase):
    def test_running_job_holds_the_feed(self):
        (self.root / "running" / "some-job.json").write_text("{}")
        self.stage([entry()])
        state = self.cycle()
        self.assertEqual(self.pending_jobs(), [])
        self.assertEqual(self.registry()[0]["status"], "staged")
        self.assertIn("some-job", state["last_action"])

    def test_pending_job_holds_the_feed(self):
        (self.root / "pending" / "queued-job.json").write_text("{}")
        self.stage([entry()])
        state = self.cycle()
        self.assertEqual(len(list((self.root / "pending").glob("*.json"))), 1)
        self.assertIn("queued-job", state["last_action"])

    def test_empty_registry_is_a_no_op(self):
        state = self.cycle()
        self.assertEqual(state["staged_count"], 0)
        self.assertEqual(self.pending_jobs(), [])
        # The state file still lands: a stale one is how a dead
        # feeder would name itself.
        on_disk = json.loads((self.feeder / "gpu-feeder-state.json")
                             .read_text(encoding="utf-8"))
        self.assertEqual(on_disk["staged_count"], 0)


class MalformedTests(FeederCase):
    def test_malformed_entry_is_skipped_named_and_never_blocks(self):
        bad = entry("bad", kind="teleport")
        good = entry("good", priority=1)
        self.stage([bad, good])
        self.cycle()
        by_id = {e["id"]: e for e in self.registry()}
        self.assertEqual(by_id["bad"]["status"], "skipped")
        self.assertIn("bad kind", by_id["bad"]["skip_reason"])
        self.assertEqual(by_id["good"]["status"], "dispatched")
        log = (self.feeder / "gpu-feeder.log").read_text(encoding="utf-8")
        self.assertIn("skip bad", log)
        self.assertIn("dispatch good", log)

    def test_dd_entry_naming_no_real_subcommand_is_skipped_named(self):
        # The gicg shape (issue #2310): the issue ref itself staged
        # as a dd entry's only argument — no dd command at all.
        gicg = entry("gicg", kind="dd", args=["DepthDriver#1699"],
                     command=None)
        good = entry("good", priority=1)
        self.stage([gicg, good])
        self.cycle()
        by_id = {e["id"]: e for e in self.registry()}
        self.assertEqual(by_id["gicg"]["status"], "skipped")
        self.assertIn("no real dd subcommand",
                      by_id["gicg"]["skip_reason"])
        self.assertIn("DepthDriver#1699", by_id["gicg"]["skip_reason"])
        self.assertEqual(by_id["good"]["status"], "dispatched")

    def test_dd_entry_with_no_args_is_skipped(self):
        self.stage([entry("bare", kind="dd", args=[], command=None)])
        self.cycle()
        self.assertEqual(self.pending_jobs(), [])
        self.assertEqual(self.registry()[0]["status"], "skipped")
        self.assertIn("carries no args", self.registry()[0]["skip_reason"])

    def test_dd_entry_with_non_string_args_is_skipped(self):
        self.stage([entry("mixed", kind="dd", args=["smoke", 3],
                          command=None)])
        self.cycle()
        self.assertEqual(self.pending_jobs(), [])
        self.assertEqual(self.registry()[0]["status"], "skipped")
        self.assertIn("not all strings", self.registry()[0]["skip_reason"])

    def test_blank_command_is_skipped(self):
        self.stage([entry("blank", command="   ")])
        self.cycle()
        self.assertEqual(self.pending_jobs(), [])
        self.assertEqual(self.registry()[0]["status"], "skipped")
        self.assertIn("blank command text",
                      self.registry()[0]["skip_reason"])

    def test_unreadable_subcommand_set_skips_dd_not_command(self):
        dd_entry = entry("ddx", kind="dd", args=["smoke", "--coverage"],
                         command=None, priority=9)
        cmd = entry("cmd", priority=1)
        self.stage([dd_entry, cmd])
        self.cycle(subcommands=None)
        by_id = {e["id"]: e for e in self.registry()}
        self.assertEqual(by_id["ddx"]["status"], "skipped")
        self.assertIn("could not be read", by_id["ddx"]["skip_reason"])
        self.assertEqual(by_id["cmd"]["status"], "dispatched")

    def test_unreadable_subcommand_set_leaves_script_entries_alone(self):
        script = entry("scr", kind="script", script=r"C:\x\a.ps1",
                       command=None)
        self.stage([script])
        self.cycle(subcommands=None)
        self.assertEqual(self.registry()[0]["status"], "dispatched")
        self.assertEqual(len(self.pending_jobs()), 1)

    def test_missing_script_file_skips_the_entry(self):
        gone = entry("gone", kind="script", script=r"C:\nope\gone.ps1",
                     command=None)
        self.stage([gone])
        state = gf.run_cycle(self.root, script_exists=lambda p: False)
        self.assertEqual(self.pending_jobs(), [])
        self.assertEqual(self.registry()[0]["status"], "skipped")
        self.assertIn("not on the laptop", self.registry()[0]["skip_reason"])
        self.assertIn("malformed", state["last_action"])

    def test_unreadable_registry_is_a_no_op_not_an_invention(self):
        (self.feeder / "staged.json").write_text("{not json", encoding="utf-8")
        state = self.cycle()
        self.assertIn("unreadable", state["last_action"])
        # The unreadable registry is left exactly as found.
        self.assertEqual((self.feeder / "staged.json").read_text(
            encoding="utf-8"), "{not json")
        self.assertEqual(self.pending_jobs(), [])

    def test_dry_run_writes_nothing(self):
        self.stage([entry()])
        state = self.cycle(dry_run=True)
        self.assertEqual(state["last_dispatch"]["entry"], "e1")
        self.assertEqual(self.pending_jobs(), [])
        self.assertEqual(self.registry()[0]["status"], "staged")
        self.assertFalse((self.feeder / "gpu-feeder-state.json").exists())


def cpu_entry(entry_id="c1", **over):
    """A staged CPU-class entry as the client writes it: the
    declaration and the stamp, computed at stage time (#2353)."""
    base = {"class": "cpu", "touches": [], "cpus": 2,
            "class_effective": "cpu",
            "class_reason": "declared class cpu with touches [] "
                            "and no derived touches"}
    base.update(over)
    return entry(entry_id, **base)


class ClassTests(FeederCase):
    def test_cpu_entry_dispatches_alongside_a_busy_gpu_lane(self):
        (self.root / "running" / "gpu-job.json").write_text("{}")
        self.stage([entry("gpu-next"), cpu_entry("cpu-next")])
        state = self.cycle()
        self.assertEqual(self.pending_jobs(), [])
        jobs = self.cpu_pending_jobs()
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["feeder_entry"], "cpu-next")
        by_id = {e["id"]: e for e in self.registry()}
        self.assertEqual(by_id["cpu-next"]["status"], "dispatched")
        self.assertEqual(by_id["gpu-next"]["status"], "staged")
        self.assertIn("gpu-job", state["last_action"])
        self.assertIn("cpu lane", state["last_action"])

    def test_build_job_carries_the_class_declaration_unchanged(self):
        self.stage([cpu_entry()])
        self.cycle()
        job = self.cpu_pending_jobs()[0]
        self.assertEqual(job["class"], "cpu")
        self.assertEqual(job["touches"], [])
        self.assertEqual(job["cpus"], 2)
        self.assertEqual(job["class_effective"], "cpu")
        self.assertIn("declared class cpu", job["class_reason"])

    def test_unstamped_entry_is_gpu_class(self):
        self.stage([entry("plain")])
        self.cycle()
        self.assertEqual(len(self.pending_jobs()), 1)
        self.assertEqual(self.cpu_pending_jobs(), [])
        self.assertNotIn("class_effective", self.pending_jobs()[0])

    def test_cpu_entry_held_when_the_core_budget_is_spent(self):
        self.cpu_job_file("tenant-a", cpus=7)
        self.stage([cpu_entry(cpus=2)])
        state = self.cycle()
        self.assertEqual(self.cpu_pending_jobs(), [])
        self.assertEqual(self.registry()[0]["status"], "staged")
        self.assertIn("core budget", state["last_action"])

    def test_cpu_entry_held_at_the_lane_cap(self):
        self.cpu_job_file("tenant-a", cpus=1)
        self.cpu_job_file("tenant-b", cpus=1)
        self.stage([cpu_entry(cpus=1)])
        state = self.cycle()
        self.assertEqual(self.cpu_pending_jobs(), [])
        self.assertIn("at cap 2", state["last_action"])

    def test_undeclared_cpus_counts_the_whole_budget(self):
        self.cpu_job_file("tenant-a", cpus=1)
        self.stage([cpu_entry(cpus=None)])
        state = self.cycle()
        self.assertEqual(self.cpu_pending_jobs(), [])
        self.assertIn("core budget", state["last_action"])

    def test_settings_file_declares_the_lane(self):
        (self.root / "settings.json").write_text(
            json.dumps({"cpu_lane_cores": 16, "cpu_lane_cap": 3}),
            encoding="utf-8")
        self.cpu_job_file("tenant-a", cpus=5)
        self.cpu_job_file("tenant-b", cpus=3)
        self.stage([cpu_entry(cpus=2)])
        state = self.cycle()
        self.assertEqual(len(self.cpu_pending_jobs()), 1)
        self.assertEqual(state["cpu_lane"]["cores"], 16)
        self.assertEqual(state["cpu_lane"]["settings_source"],
                         "settings.json")

    def test_unknown_class_entry_is_skipped_and_named(self):
        bad = cpu_entry("bad", **{"class": "quantum"})
        good = cpu_entry("good")
        self.stage([bad, good])
        self.cycle()
        by_id = {e["id"]: e for e in self.registry()}
        self.assertEqual(by_id["bad"]["status"], "skipped")
        self.assertIn("unknown class 'quantum'",
                      by_id["bad"]["skip_reason"])
        self.assertEqual(by_id["good"]["status"], "dispatched")

    def test_unknown_touch_entry_is_skipped_and_named(self):
        bad = cpu_entry("bad", touches=["scratch", "vibes"])
        self.stage([bad])
        self.cycle()
        self.assertEqual(self.registry()[0]["status"], "skipped")
        self.assertIn("unknown touch 'vibes'",
                      self.registry()[0]["skip_reason"])
        self.assertEqual(self.cpu_pending_jobs(), [])


class PrepCheckTests(FeederCase):
    """The declared prep check (issue #2334): the declaration
    belongs on the entry. The stage route runs the check before
    the entry registers; the feeder's half is carriage and shape —
    a well-formed declaration rides the entry onto the job file,
    and a declaration that cannot be run as declared is skipped
    and named, never dispatched blind."""

    def test_declared_prep_check_rides_the_job(self):
        self.stage([entry(prep_check="python prep.py --ledger")])
        self.cycle()
        job = self.pending_jobs()[0]
        self.assertEqual(job["prep_check"], "python prep.py --ledger")
        self.assertEqual(self.registry()[0]["status"], "dispatched")

    def test_no_prep_check_no_key_on_the_job(self):
        self.stage([entry()])
        self.cycle()
        self.assertNotIn("prep_check", self.pending_jobs()[0])

    def test_blank_prep_check_is_skipped_named_and_never_blocks(self):
        bad = entry("bad", prep_check="   ", priority=9)
        good = entry("good", priority=1)
        self.stage([bad, good])
        self.cycle()
        by_id = {e["id"]: e for e in self.registry()}
        self.assertEqual(by_id["bad"]["status"], "skipped")
        self.assertIn("prep_check", by_id["bad"]["skip_reason"])
        self.assertEqual(by_id["good"]["status"], "dispatched")

    def test_non_string_prep_check_is_skipped_named(self):
        self.stage([entry(prep_check=42)])
        self.cycle()
        self.assertEqual(self.pending_jobs(), [])
        self.assertEqual(self.registry()[0]["status"], "skipped")
        self.assertIn("prep_check is not a command string",
                      self.registry()[0]["skip_reason"])


class ConditionTests(FeederCase):
    """Release conditions (issue #2394): an entry held on its
    predecessor's success promotes itself when that job completes
    — no agent act in the path — and a hold is a named wait in the
    feeder's own state, never a block on the entries behind it and
    never a guess past a failure. Under the queue principle
    (issue #3173) the holds stand in the taxonomy's forms: a live
    wait is sequencing (the cycle releases it), a dead condition
    over a failure is a safety hold (the cycle announces it; the
    gating stands), and a condition whose ground is gone is a
    relic (the cycle dissolves it, recorded on the entry)."""

    def job_result(self, job_id, status):
        (self.root / "done" / f"{job_id}.result.json").write_text(
            json.dumps({"id": job_id, "status": status}),
            encoding="utf-8")

    def test_successor_promotes_itself_when_the_predecessor_succeeds(self):
        pred = entry("pred", priority=5,
                     staged_at="2026-12-14T09:00:00-06:00")
        succ = entry("succ", priority=9, after_entry="pred",
                     staged_at="2026-12-14T09:05:00-06:00")
        self.stage([pred, succ])
        state = self.cycle()
        # The successor outranks the predecessor and is still held:
        # the predecessor dispatches, the successor waits, named.
        jobs = self.pending_jobs()
        self.assertEqual([j["feeder_entry"] for j in jobs], ["pred"])
        self.assertEqual(state["condition_holds"][0]["entry"], "succ")
        self.assertIn("not yet dispatched",
                      state["condition_holds"][0]["state"])
        self.assertFalse(state["condition_holds"][0]["dead"])
        self.assertEqual(state["condition_holds"][0]["kind"],
                         "sequencing")
        self.assertEqual(state["announcements"], [])
        # The runner finishes the predecessor's job, successfully.
        pred_job = jobs[0]["id"]
        (self.root / "pending" / f"{pred_job}.json").unlink()
        self.job_result(pred_job, "succeeded")
        state = self.cycle()
        jobs = self.pending_jobs()
        self.assertEqual([j["feeder_entry"] for j in jobs], ["succ"])
        # The condition rides onto the job file as provenance.
        self.assertEqual(jobs[0]["after_entry"], "pred")
        self.assertEqual(state["condition_holds"], [])
        by_id = {e["id"]: e for e in self.registry()}
        self.assertEqual(by_id["succ"]["status"], "dispatched")

    def test_failed_predecessor_holds_the_successor_dead(self):
        pred = entry("pred", priority=5,
                     staged_at="2026-12-14T09:00:00-06:00")
        succ = entry("succ", priority=9, after_entry="pred",
                     staged_at="2026-12-14T09:05:00-06:00")
        free = entry("free", priority=1,
                     staged_at="2026-12-14T09:10:00-06:00")
        self.stage([pred, succ, free])
        self.cycle()
        pred_job = self.pending_jobs()[0]["id"]
        (self.root / "pending" / f"{pred_job}.json").unlink()
        self.job_result(pred_job, "failed")
        state = self.cycle()
        # The dead hold names the failure — and blocks nothing:
        # the releasable entry behind it dispatches on the idle lane.
        self.assertEqual([j["feeder_entry"] for j in self.pending_jobs()],
                         ["free"])
        hold = state["condition_holds"][0]
        self.assertEqual(hold["entry"], "succ")
        self.assertTrue(hold["dead"])
        self.assertEqual(hold["kind"], "safety")
        self.assertIn("failed", hold["state"])
        self.assertIn("agent act", hold["state"])
        # The safety hold announces itself in the same cycle:
        # the entry, its owner, the ground.
        self.assertEqual(len(state["announcements"]), 1)
        note = state["announcements"][0]
        self.assertEqual(note["entry"], "succ")
        self.assertEqual(note["owner"], "DepthDriver#797")
        self.assertEqual(note["hold"], "safety")
        self.assertIn("failed", note["ground"])
        by_id = {e["id"]: e for e in self.registry()}
        self.assertEqual(by_id["succ"]["status"], "staged")

    def test_held_cpu_entry_never_blocks_the_cpu_lane(self):
        pred = entry("pred", priority=5)
        succ = cpu_entry("cpu-succ", after_entry="pred")
        free = cpu_entry("cpu-free")
        self.stage([pred, succ, free])
        state = self.cycle()
        self.assertEqual([j["feeder_entry"] for j in self.pending_jobs()],
                         ["pred"])
        self.assertEqual([j["feeder_entry"]
                          for j in self.cpu_pending_jobs()], ["cpu-free"])
        self.assertEqual(state["condition_holds"][0]["entry"], "cpu-succ")

    def test_after_job_condition_reads_the_job_record(self):
        self.job_result("job-done", "succeeded")
        met = entry("met", after_job="job-done")
        unmet = entry("unmet", after_job="job-gone", priority=9)
        self.stage([met, unmet])
        state = self.cycle()
        # The met condition releases its entry; the gone job's
        # condition is a relic — dissolved in the same cycle, so
        # its entry dispatches too, first by plan order.
        self.assertEqual([j["feeder_entry"] for j in self.pending_jobs()],
                         ["unmet"])
        self.assertEqual(state["condition_holds"], [])
        self.assertEqual(len(state["dissolutions"]), 1)
        self.assertEqual(state["dissolutions"][0]["entry"], "unmet")
        self.assertIn("not found", state["dissolutions"][0]["ground"])
        by_id = {e["id"]: e for e in self.registry()}
        self.assertIsNone(by_id["unmet"]["after_job"])
        self.assertIn("condition_dissolved", by_id["unmet"])
        # The runner takes the dissolved entry's job; the met
        # entry dispatches on the next cycle.
        for p in (self.root / "pending").glob("*.json"):
            p.unlink()
        self.cycle()
        self.assertEqual([j["feeder_entry"] for j in self.pending_jobs()],
                         ["met"])

    def test_withdrawn_predecessor_dissolves_as_relic(self):
        pred = entry("pred", status="withdrawn")
        succ = entry("succ", after_entry="pred")
        self.stage([pred, succ])
        state = self.cycle()
        # The withdrawn predecessor's condition is a relic: the
        # cycle dissolves it and the successor starts in the
        # same cycle — no agent act in the path.
        self.assertEqual([j["feeder_entry"] for j in self.pending_jobs()],
                         ["succ"])
        self.assertEqual(state["condition_holds"], [])
        self.assertEqual(state["dissolutions"][0]["entry"], "succ")
        self.assertIn("withdrawn", state["dissolutions"][0]["ground"])
        by_id = {e["id"]: e for e in self.registry()}
        self.assertEqual(by_id["succ"]["status"], "dispatched")
        self.assertIsNone(by_id["succ"]["after_entry"])
        record = by_id["succ"]["condition_dissolved"]
        self.assertEqual(record["condition"], "entry pred")
        self.assertIn("withdrawn", record["ground"])

    def test_both_conditions_is_skipped_named(self):
        bad = entry("bad", after_entry="pred", after_job="job-x")
        good = entry("good", priority=1)
        self.stage([bad, good])
        self.cycle()
        by_id = {e["id"]: e for e in self.registry()}
        self.assertEqual(by_id["bad"]["status"], "skipped")
        self.assertIn("one release condition only",
                      by_id["bad"]["skip_reason"])
        self.assertEqual(by_id["good"]["status"], "dispatched")

    def test_blank_condition_is_skipped_named(self):
        self.stage([entry("bad", after_entry="  ")])
        self.cycle()
        self.assertEqual(self.pending_jobs(), [])
        self.assertEqual(self.registry()[0]["status"], "skipped")
        self.assertIn("after_entry is not a non-blank id string",
                      self.registry()[0]["skip_reason"])

    def test_self_referencing_condition_is_skipped_named(self):
        self.stage([entry("loop", after_entry="loop")])
        self.cycle()
        self.assertEqual(self.pending_jobs(), [])
        self.assertEqual(self.registry()[0]["status"], "skipped")
        self.assertIn("names the entry itself",
                      self.registry()[0]["skip_reason"])


class PrincipleTests(FeederCase):
    """The queue's default motion is forward (issue #3173): a
    hold the cycle cannot release is never silent — a safety
    hold and the gap form announce themselves to the entry's
    owner in the state's announcements, in every cycle that
    finds them standing, and keep gating; a relic dissolves.
    The specimens run on scratch queue state, as every test in
    this file does."""

    def job_result(self, job_id, status):
        (self.root / "done" / f"{job_id}.result.json").write_text(
            json.dumps({"id": job_id, "status": status}),
            encoding="utf-8")

    def test_safety_hold_announced_every_cycle_never_released(self):
        pred = entry("pred", priority=5,
                     staged_at="2026-12-14T09:00:00-06:00")
        succ = entry("succ", priority=9, after_entry="pred",
                     staged_at="2026-12-14T09:05:00-06:00")
        self.stage([pred, succ])
        self.cycle()
        pred_job = self.pending_jobs()[0]["id"]
        (self.root / "pending" / f"{pred_job}.json").unlink()
        self.job_result(pred_job, "failed")
        for _ in range(2):
            state = self.cycle()
            self.assertEqual(self.pending_jobs(), [])
            self.assertEqual(len(state["announcements"]), 1)
            note = state["announcements"][0]
            self.assertEqual(note["entry"], "succ")
            self.assertEqual(note["owner"], "DepthDriver#797")
            self.assertEqual(note["hold"], "safety")
            self.assertIn("failed", note["ground"])
            by_id = {e["id"]: e for e in self.registry()}
            self.assertEqual(by_id["succ"]["status"], "staged")
            self.assertEqual(by_id["succ"]["after_entry"], "pred")

    def test_gap_hold_announced_and_never_released(self):
        # The predecessor stands dispatched without a job id:
        # its course can be neither proved nor cleared.
        pred = entry("pred", status="dispatched")
        succ = entry("succ", after_entry="pred")
        self.stage([pred, succ])
        for _ in range(2):
            state = self.cycle()
            self.assertEqual(self.pending_jobs(), [])
            hold = state["condition_holds"][0]
            self.assertEqual(hold["entry"], "succ")
            self.assertEqual(hold["kind"], "gap")
            self.assertTrue(hold["dead"])
            note = state["announcements"][0]
            self.assertEqual(note["entry"], "succ")
            self.assertEqual(note["hold"], "gap")
            self.assertIn("without a job id", note["ground"])
            by_id = {e["id"]: e for e in self.registry()}
            self.assertEqual(by_id["succ"]["status"], "staged")

    def test_broken_route_hold_is_announced(self):
        a1 = entry("a1", priority=9, route="route-a")
        self.stage([a1])
        self.cycle()
        a_job = self.pending_jobs()[0]
        (self.root / "pending" / f"{a_job['id']}.json").unlink()
        (self.root / "done" / f"{a_job['id']}.job.json").write_text(
            json.dumps(a_job), encoding="utf-8")
        (self.root / "done" / f"{a_job['id']}.result.json").write_text(
            json.dumps({"id": a_job["id"], "status": "failed",
                        "finished_at": "2026-12-14T11:00:00-06:00"}),
            encoding="utf-8")
        entries = self.registry()
        entries.append(entry("a2", priority=8, route="route-a",
                             staged_at="2026-12-14T10:30:00-06:00"))
        self.stage(entries)
        state = self.cycle()
        self.assertEqual(self.pending_jobs(), [])
        notes = [n for n in state["announcements"]
                 if n["entry"] == "a2"]
        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0]["hold"], "safety")
        self.assertEqual(notes[0]["owner"], "DepthDriver#797")
        self.assertIn("route route-a broken", notes[0]["ground"])

    def test_routeless_entry_is_announced(self):
        self.stage([entry("noroute", route=None)])
        state = self.cycle()
        self.assertEqual(self.pending_jobs(), [])
        self.assertEqual(len(state["announcements"]), 1)
        note = state["announcements"][0]
        self.assertEqual(note["entry"], "noroute")
        self.assertEqual(note["hold"], "safety")
        self.assertIn("route not declared", note["ground"])


class RouteTests(FeederCase):
    """Route standing (issue #2394, as amended by the Author
    2026-12-17): a failure flags its route, not the channel — the
    feeder records the outcome on the entry, holds the broken
    route's entries by name, and promotes the next promotable job
    whose route differs. A route is re-entered by a success on it
    or by a re-stage after the failure."""

    def finish_job(self, job, status, finished_at):
        """The runner's completion, as the queue records it: the
        job file and its result, both standing in done."""
        job_id = job["id"]
        pending = self.root / "pending" / f"{job_id}.json"
        if pending.exists():
            pending.unlink()
        (self.root / "done" / f"{job_id}.job.json").write_text(
            json.dumps(job), encoding="utf-8")
        (self.root / "done" / f"{job_id}.result.json").write_text(
            json.dumps({"id": job_id, "status": status,
                        "finished_at": finished_at}), encoding="utf-8")

    def restage(self, extra):
        entries = self.registry()
        entries.append(extra)
        self.stage(entries)

    def test_routeless_entry_is_held_named_and_never_blocks(self):
        noroute = entry("noroute", priority=9, route=None)
        routed = entry("routed", priority=1)
        self.stage([noroute, routed])
        state = self.cycle()
        self.assertEqual([j["feeder_entry"] for j in self.pending_jobs()],
                         ["routed"])
        hold = state["route_holds"][0]
        self.assertEqual(hold["entry"], "noroute")
        self.assertIsNone(hold["route"])
        self.assertIn("route not declared", hold["state"])
        by_id = {e["id"]: e for e in self.registry()}
        self.assertEqual(by_id["noroute"]["status"], "staged")

    def test_failure_flags_the_route_and_the_promoter_moves_on(self):
        a1 = entry("a1", priority=9, route="route-a")
        b1 = entry("b1", priority=1, route="route-b")
        self.stage([a1, b1])
        self.cycle()
        a_job = self.pending_jobs()[0]
        self.assertEqual(a_job["feeder_entry"], "a1")
        self.assertEqual(a_job["route"], "route-a")
        self.finish_job(a_job, "failed", "2026-12-14T11:00:00-06:00")
        self.restage(entry("a2", priority=8, route="route-a",
                           staged_at="2026-12-14T10:30:00-06:00"))
        state = self.cycle()
        # The channel moved on to the different route; the broken
        # route's next entry is held, named; the flag stands on
        # the failed entry's own record and in the feeder's state.
        self.assertEqual([j["feeder_entry"] for j in self.pending_jobs()],
                         ["b1"])
        self.assertEqual(state["broken_routes"][0]["route"], "route-a")
        self.assertEqual(state["broken_routes"][0]["job"], a_job["id"])
        hold = state["route_holds"][0]
        self.assertEqual(hold["entry"], "a2")
        self.assertIn("route route-a broken", hold["state"])
        by_id = {e["id"]: e for e in self.registry()}
        self.assertEqual(by_id["a1"]["outcome"]["status"], "failed")
        self.assertTrue(by_id["a1"]["outcome"]["route_broken"])
        self.assertEqual(by_id["a2"]["status"], "staged")

    def test_restage_after_the_failure_reenters_the_route(self):
        a1 = entry("a1", priority=9, route="route-a")
        b1 = entry("b1", priority=1, route="route-b")
        self.stage([a1, b1])
        self.cycle()
        self.finish_job(self.pending_jobs()[0], "failed",
                        "2026-12-14T11:00:00-06:00")
        self.restage(entry("a2", priority=8, route="route-a",
                           staged_at="2026-12-14T10:30:00-06:00"))
        self.cycle()
        b_job = self.pending_jobs()[0]
        self.assertEqual(b_job["feeder_entry"], "b1")
        # The desk re-stages the route after the failure; the
        # b-route job completes; the a-route's held entry goes.
        self.restage(entry("a3", priority=7, route="route-a",
                           staged_at="2026-12-14T12:00:00-06:00"))
        self.finish_job(b_job, "succeeded", "2026-12-14T12:30:00-06:00")
        state = self.cycle()
        self.assertEqual(state["broken_routes"], [])
        self.assertEqual([j["feeder_entry"] for j in self.pending_jobs()],
                         ["a2"])

    def test_success_on_the_route_clears_the_flag(self):
        a1 = entry("a1", priority=9, route="route-a")
        self.stage([a1])
        self.cycle()
        self.finish_job(self.pending_jobs()[0], "failed",
                        "2026-12-14T11:00:00-06:00")
        self.restage(entry("a2", priority=8, route="route-a",
                           staged_at="2026-12-14T10:30:00-06:00"))
        state = self.cycle()
        self.assertEqual(state["broken_routes"][0]["route"], "route-a")
        self.assertEqual(self.pending_jobs(), [])
        other = {"id": "job-elsewhere", "feeder_entry": "not-ours",
                 "route": "route-a"}
        (self.root / "done" / "job-elsewhere.job.json").write_text(
            json.dumps(other), encoding="utf-8")
        (self.root / "done" / "job-elsewhere.result.json").write_text(
            json.dumps({"id": "job-elsewhere", "status": "succeeded",
                        "finished_at": "2026-12-14T12:00:00-06:00"}),
            encoding="utf-8")
        state = self.cycle()
        self.assertEqual(state["broken_routes"], [])
        self.assertEqual([j["feeder_entry"] for j in self.pending_jobs()],
                         ["a2"])

    def test_route_standing_compares_instants_not_strings(self):
        # The live shape that taught this: staged_at is stamped by
        # the staging machine in ITS offset (here UTC), a result's
        # finished_at by the laptop's runner in its own (-06:00).
        # As strings, 21:35Z reads AFTER 15:40-06:00; as instants,
        # the staging (15:35 local) precedes the failure (15:40
        # local) — the route stands broken.
        a1 = entry("a1", priority=9, route="route-a",
                   staged_at="2026-12-14T21:35:44+00:00")
        self.stage([a1])
        self.cycle()
        self.finish_job(self.pending_jobs()[0], "refused",
                        "2026-12-14T15:40:29-06:00")
        self.restage(entry("a2", priority=8, route="route-a",
                           staged_at="2026-12-14T21:36:06+00:00"))
        state = self.cycle()
        self.assertEqual(state["broken_routes"][0]["route"], "route-a")
        self.assertEqual(state["route_holds"][0]["entry"], "a2")
        # A re-stage genuinely after the failure — 23:00Z is
        # 17:00 local — re-enters the route, in any offset.
        self.restage(entry("a3", priority=7, route="route-a",
                           staged_at="2026-12-14T23:00:00+00:00"))
        state = self.cycle()
        self.assertEqual(state["broken_routes"], [])

    def test_blank_route_is_skipped_named(self):
        self.stage([entry("bad", route="  ")])
        self.cycle()
        self.assertEqual(self.pending_jobs(), [])
        self.assertEqual(self.registry()[0]["status"], "skipped")
        self.assertIn("route is not a non-blank string",
                      self.registry()[0]["skip_reason"])


class ChainTests(FeederCase):
    """Chain precedence (GameRight #1326, DepthDriver #2522): a
    staged entry on a declared chain route is its lane's
    candidate ahead of non-chain entries, and its declared cores
    stand reserved against non-chain dispatches — while work
    already running is never preempted and a held chain entry
    reserves nothing."""

    CHAIN_ROUTE = "chain-route"

    def declare(self, routes=None, **over):
        decl = {"declared_by": "dd-desk",
                "declared_at": "2026-12-19T02:00:00-06:00",
                "window_minutes": 10, "issue": "DepthDriver#2340"}
        decl.update(over)
        record = {"routes": routes if routes is not None
                  else {self.CHAIN_ROUTE: decl}}
        (self.feeder / "chain-routes.json").write_text(
            json.dumps(record), encoding="utf-8")

    def chain_cpu(self, entry_id="chain-cpu", **over):
        over.setdefault("route", self.CHAIN_ROUTE)
        over.setdefault("issue", "DepthDriver#2340")
        return cpu_entry(entry_id, **over)

    def test_chain_cpu_entry_dispatches_ahead_of_higher_priority(self):
        self.declare()
        spill = cpu_entry("spill", priority=9, cpus=2)
        chain = self.chain_cpu(priority=1, cpus=2)
        self.stage([spill, chain])
        state = self.cycle()
        jobs = self.cpu_pending_jobs()
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["feeder_entry"], "chain-cpu")
        by_id = {e["id"]: e for e in self.registry()}
        self.assertEqual(by_id["spill"]["status"], "staged")
        self.assertEqual(state["chain_routes"][0]["route"],
                         self.CHAIN_ROUTE)

    def test_chain_gpu_entry_dispatches_ahead_of_higher_priority(self):
        self.declare()
        other = entry("other", priority=9)
        chain = entry("chain-gpu", priority=1, route=self.CHAIN_ROUTE,
                      issue="DepthDriver#2340")
        self.stage([other, chain])
        self.cycle()
        jobs = self.pending_jobs()
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["feeder_entry"], "chain-gpu")

    def test_nonchain_cpu_entry_waits_outside_the_reserved_cores(self):
        self.declare()
        # With 5 cores standing and the chain reserving 4 of 8,
        # a 2-core non-chain entry would fit the lane as it
        # stands (5+2<=8) but not the capacity the reservation
        # leaves (5+4+2>8): it waits, and the hold names the
        # reservation. The chain entry itself also waits this
        # cycle (5+4>8) — nothing preempts the standing tenant.
        self.cpu_job_file("tenant-a", cpus=5)
        chain = self.chain_cpu(cpus=4)
        spill = cpu_entry("spill", priority=9, cpus=2)
        self.stage([chain, spill])
        state = self.cycle()
        self.assertEqual(self.cpu_pending_jobs(), [])
        by_id = {e["id"]: e for e in self.registry()}
        self.assertEqual(by_id["spill"]["status"], "staged")
        self.assertIn("chain reservation", state["last_action"])
        reservations = state["chain_reservations"]
        self.assertEqual(len(reservations), 1)
        self.assertEqual(reservations[0]["entry"], "chain-cpu")
        self.assertEqual(reservations[0]["cpus"], 4)

    def test_plain_entry_never_crosses_a_whole_budget_reservation(self):
        self.declare()
        chain = self.chain_cpu(cpus=8)
        # A standing tenant takes 6 cores; the chain reserves
        # the whole budget and waits (6+8>8). A 2-core non-chain
        # entry could run beside the tenant (6+2<=8) — but the
        # moment the tenant finished, that entry would stand
        # across the chain's cores. It does not dispatch.
        self.cpu_job_file("tenant-a", cpus=6)
        spill = cpu_entry("spill", priority=9, cpus=2)
        self.stage([chain, spill])
        self.cycle()
        self.assertEqual(self.cpu_pending_jobs(), [])

    def test_chain_takes_the_next_freed_capacity(self):
        self.declare()
        # A tenant admitted before the chain staged runs to its
        # end — nothing preempts it. While it stands, the chain
        # waits; when it finishes, the chain dispatches and the
        # non-chain entry behind it does not jump it.
        self.cpu_job_file("tenant-a", cpus=7)
        chain = self.chain_cpu(cpus=4)
        spill = cpu_entry("spill", priority=9, cpus=2)
        self.stage([chain, spill])
        self.cycle()
        self.assertEqual(self.cpu_pending_jobs(), [])
        (self.root / "running-cpu" / "tenant-a.json").unlink()
        self.cycle()
        jobs = self.cpu_pending_jobs()
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["feeder_entry"], "chain-cpu")

    def test_reservation_counts_against_the_cap(self):
        self.declare()
        # Default fixture lane: cap 2. One job standing, the
        # chain reserving the second slot — a non-chain entry
        # may not take the slot the chain is waiting for.
        self.cpu_job_file("tenant-a", cpus=1)
        chain = self.chain_cpu(cpus=8)
        spill = cpu_entry("spill", priority=9, cpus=1)
        self.stage([chain, spill])
        state = self.cycle()
        self.assertEqual(self.cpu_pending_jobs(), [])
        self.assertIn("chain reservation(s) held",
                      state["last_action"])

    def test_condition_held_chain_entry_reserves_nothing(self):
        self.declare()
        # The chain successor waits on its predecessor, a staged
        # non-chain entry: reserving for the successor would
        # starve the very job it waits on. The predecessor
        # dispatches; the successor reserves nothing this cycle.
        pred = cpu_entry("pred", priority=5, cpus=2)
        succ = self.chain_cpu("chain-succ", priority=9, cpus=8,
                              after_entry="pred")
        self.stage([pred, succ])
        state = self.cycle()
        jobs = self.cpu_pending_jobs()
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["feeder_entry"], "pred")
        self.assertEqual(state["chain_reservations"], [])
        self.assertEqual(len(state["condition_holds"]), 1)

    def test_chain_gpu_reservation_does_not_bind_the_cpu_lane(self):
        self.declare()
        # The chain's GPU entry reserves the card, not cores:
        # both lanes dispatch in the same cycle, the CPU entry
        # into the CPU lane exactly as if no chain stood.
        chain_gpu = entry("chain-gpu", route=self.CHAIN_ROUTE,
                          issue="DepthDriver#2340")
        plain_cpu = cpu_entry("plain-cpu", cpus=2)
        self.stage([chain_gpu, plain_cpu])
        state = self.cycle()
        self.assertEqual(self.pending_jobs()[0]["feeder_entry"],
                         "chain-gpu")
        self.assertEqual(self.cpu_pending_jobs()[0]["feeder_entry"],
                         "plain-cpu")
        reservations = state["chain_reservations"]
        self.assertEqual(len(reservations), 1)
        self.assertEqual(reservations[0]["class"], "gpu")
        self.assertIsNone(reservations[0]["cpus"])

    def test_undeclared_route_entry_is_no_chain_entry(self):
        self.declare()
        spill = cpu_entry("spill", priority=9, cpus=2,
                          route="some-other-route")
        chain = self.chain_cpu(priority=1, cpus=2)
        self.stage([spill, chain])
        self.cycle()
        jobs = self.cpu_pending_jobs()
        self.assertEqual(jobs[0]["feeder_entry"], "chain-cpu")

    def test_declaration_gap_is_named(self):
        self.declare()
        stray = cpu_entry("stray", route="next-phase-route",
                          issue="DepthDriver#2340")
        self.stage([stray])
        state = self.cycle()
        gaps = state["chain_declaration_gaps"]
        self.assertEqual(len(gaps), 1)
        self.assertEqual(gaps[0]["entry"], "stray")
        self.assertEqual(gaps[0]["declared_routes"],
                         [self.CHAIN_ROUTE])

    def test_no_gap_for_an_entry_of_another_issue(self):
        self.declare()
        other = cpu_entry("other", route="some-route",
                          issue="DepthDriver#999")
        self.stage([other])
        state = self.cycle()
        self.assertEqual(state["chain_declaration_gaps"], [])

    def test_malformed_declaration_is_named_and_honors_nothing(self):
        self.declare(routes={self.CHAIN_ROUTE: {
            "declared_by": "dd-desk", "window_minutes": -3,
            "issue": "DepthDriver#2340"}})
        spill = cpu_entry("spill", priority=9, cpus=2)
        chain = self.chain_cpu(priority=1, cpus=2)
        self.stage([spill, chain])
        state = self.cycle()
        self.assertEqual(state["chain_routes"], [])
        self.assertTrue(state["chain_routes_problems"])
        # No claim honored: plain plan order decides, spill first.
        jobs = self.cpu_pending_jobs()
        self.assertEqual(jobs[0]["feeder_entry"], "spill")

    def test_unreadable_chain_record_is_named(self):
        (self.feeder / "chain-routes.json").write_text(
            "{not json", encoding="utf-8")
        self.stage([cpu_entry("spill")])
        state = self.cycle()
        self.assertTrue(state["chain_routes_problems"])
        self.assertIn("unreadable", state["chain_routes_problems"][0])


class MergeTests(FeederCase):
    def test_mutations_preserve_entries_staged_mid_cycle(self):
        # script_exists is consulted after the feeder's first
        # registry read and before its write-back: staging a second
        # entry from inside it lands the write squarely in the gap
        # the merge exists to survive.
        self.stage([entry("first", kind="script", script=r"C:\x\a.ps1",
                          command=None)])

        def stage_mid_cycle(_path):
            entries = self.registry()
            entries.append(entry("second"))
            (self.feeder / "staged.json").write_text(
                json.dumps({"entries": entries}), encoding="utf-8")
            return True

        gf.run_cycle(self.root, script_exists=stage_mid_cycle)
        by_id = {e["id"]: e for e in self.registry()}
        self.assertEqual(by_id["first"]["status"], "dispatched")
        self.assertEqual(by_id["second"]["status"], "staged")


class HostGuardTests(unittest.TestCase):
    """The host guard (issue #2589): the feeder resolves its root
    locally, so a Windows-shaped root on a non-Windows host is a
    phantom queue beside the caller. The refusal fires before the
    first filesystem act; a Windows host and this host's own path
    shapes stand unaffected."""

    def test_windows_shaped(self):
        # The shapes are built, not written: the release check
        # refuses literal absolute paths anywhere in the tree —
        # which is the discipline this guard's own specimens
        # stand under too.
        bs, sl = chr(92), "/"
        self.assertTrue(gf.windows_shaped(
            f"D:{bs}Users{bs}Somewhere{bs}queue"))
        self.assertTrue(gf.windows_shaped(
            f"D:{sl}Users{sl}Somewhere{sl}queue"))
        self.assertTrue(gf.windows_shaped(r"\\host\share\queue"))
        self.assertFalse(gf.windows_shaped(
            str(Path("home", "user", "queue").absolute())))
        self.assertFalse(gf.windows_shaped("relative/queue"))
        self.assertFalse(gf.windows_shaped(""))

    def test_refusal_only_for_the_wrong_host_shape(self):
        root = gf.DEFAULT_QUEUE_ROOT
        self.assertIsNone(gf.wrong_host_refusal(root, host_os="nt"))
        self.assertIsNone(gf.wrong_host_refusal("/tmp/queue",
                                                host_os="posix"))
        self.assertIsNone(gf.wrong_host_refusal("queue",
                                                host_os="posix"))
        refusal = gf.wrong_host_refusal(root, host_os="posix")
        self.assertIn(root, refusal)
        self.assertIn("phantom", refusal)

    def test_cycle_refuses_the_default_root_on_this_host(self):
        if os.name == "nt":
            self.skipTest("the guard's refusal is for non-Windows hosts")
        with tempfile.TemporaryDirectory() as tmp:
            cwd = os.getcwd()
            os.chdir(tmp)
            try:
                with self.assertRaises(SystemExit) as raised:
                    gf.run_cycle(Path(gf.DEFAULT_QUEUE_ROOT))
                # Nothing was written: no phantom tree stands in
                # the caller's working directory.
                self.assertEqual(os.listdir(tmp), [])
            finally:
                os.chdir(cwd)
        self.assertIn("refused", str(raised.exception))


if __name__ == "__main__":
    unittest.main()


class StagingPickupTests(FeederCase):
    """Staging pickup (issue #2638): a job that declared a keep
    kept its staging past its terminal state, because its records
    are harvested from it afterwards. The feeder removes the
    staging when the harvest is confirmed landed, keeps it —
    named — when the harvest failed, and names the wait while no
    harvest record stands."""

    KEEP = "the bar's records are harvested by its packet seat"

    def kept_job(self, route="vl-tune-test"):
        """Dispatch an entry carrying a keep, plant its staging
        set under the staging root (the queue root's parent), and
        finish its job with the runner's kept record standing."""
        self.stage([entry("bar", route=route, staging_keep=self.KEEP)])
        self.cycle()
        job = self.pending_jobs()[0]
        self.assertEqual(job["staging_keep"], self.KEEP)
        root = self.root.parent
        planted = []
        for suffix in ("", "-dd", "-out"):
            d = root / f"{route}{suffix}"
            d.mkdir(exist_ok=True)
            (d / "record.txt").write_text("x", encoding="utf-8")
            planted.append(d)
        (self.root / "pending" / f"{job['id']}.json").unlink()
        (self.root / "done" / f"{job['id']}.job.json").write_text(
            json.dumps(job), encoding="utf-8")
        (self.root / "done" / f"{job['id']}.result.json").write_text(
            json.dumps({
                "id": job["id"], "status": "succeeded",
                "finished_at": "2026-12-20T12:00:00-06:00",
                "staging": {"action": "kept", "reason": self.KEEP,
                            "kept": [str(root / route)],
                            "removed": [], "refused": [],
                            "left_standing": []}}),
            encoding="utf-8")
        return job, planted

    def harvest(self, job_id, outcome, note=None):
        hd = self.feeder / "harvested"
        hd.mkdir(exist_ok=True)
        rec = {"job": job_id, "outcome": outcome, "by": "test-seat",
               "at": "2026-12-20T12:30:00-06:00"}
        if note:
            rec["note"] = note
        (hd / f"{job_id}.json").write_text(json.dumps(rec),
                                           encoding="utf-8")

    def test_landed_harvest_removes_the_kept_staging(self):
        job, planted = self.kept_job()
        self.harvest(job["id"], "landed")
        state = self.cycle()
        for d in planted:
            self.assertFalse(d.exists(), d)
        by_id = {e["id"]: e for e in self.registry()}
        pickup = by_id["bar"]["staging_pickup"]
        self.assertEqual(pickup["action"], "removed")
        self.assertEqual(pickup["job"], job["id"])
        self.assertEqual(sorted(pickup["removed"]),
                         sorted(str(d) for d in planted))
        self.assertEqual(state["staging_holds"], [])
        self.assertEqual(state["staging_awaiting_harvest"], [])

    def test_failed_harvest_keeps_the_staging_and_names_the_hold(self):
        job, planted = self.kept_job()
        self.harvest(job["id"], "failed", note="the pull died at 40%")
        state = self.cycle()
        for d in planted:
            self.assertTrue(d.exists(), d)
        by_id = {e["id"]: e for e in self.registry()}
        pickup = by_id["bar"]["staging_pickup"]
        self.assertEqual(pickup["action"], "kept-harvest-failed")
        self.assertIn("the pull died at 40%", pickup["reason"])
        self.assertEqual([h["entry"] for h in state["staging_holds"]],
                         ["bar"])

    def test_no_harvest_record_names_the_wait(self):
        job, planted = self.kept_job()
        state = self.cycle()
        for d in planted:
            self.assertTrue(d.exists(), d)
        self.assertEqual(
            [a["entry"] for a in state["staging_awaiting_harvest"]],
            ["bar"])
        by_id = {e["id"]: e for e in self.registry()}
        self.assertNotIn("staging_pickup", by_id["bar"])

    def test_exclusion_named_stem_is_refused_in_the_record(self):
        # The stem is the queue root itself: 'queue' stands on
        # the exclusion list, so the pickup refuses it, named,
        # and the queue root stands untouched.
        self.stage([entry("q", route="queue", staging_keep=self.KEEP)])
        self.cycle()
        job = self.pending_jobs()[0]
        (self.root / "pending" / f"{job['id']}.json").unlink()
        (self.root / "done" / f"{job['id']}.job.json").write_text(
            json.dumps(job), encoding="utf-8")
        (self.root / "done" / f"{job['id']}.result.json").write_text(
            json.dumps({"id": job["id"], "status": "succeeded",
                        "finished_at": "2026-12-20T12:00:00-06:00",
                        "staging": {"action": "kept",
                                    "reason": self.KEEP,
                                    "kept": [str(self.root)],
                                    "removed": [], "refused": [],
                                    "left_standing": []}}),
            encoding="utf-8")
        self.harvest(job["id"], "landed")
        self.cycle()
        self.assertTrue(self.root.exists())
        by_id = {e["id"]: e for e in self.registry()}
        pickup = by_id["q"]["staging_pickup"]
        self.assertEqual(pickup["action"], "refused")
        self.assertEqual(pickup["removed"], [])
        self.assertIn("queue", pickup["refused"][0])
        self.assertIn("standing name", pickup["refused"][0])

    def test_dry_run_removes_nothing_and_records_nothing(self):
        job, planted = self.kept_job()
        self.harvest(job["id"], "landed")
        self.cycle(dry_run=True)
        for d in planted:
            self.assertTrue(d.exists(), d)
        by_id = {e["id"]: e for e in self.registry()}
        self.assertNotIn("staging_pickup", by_id["bar"])


class HarvestKeyedPickupTests(FeederCase):
    """Harvest-keyed pickup (issue #2656): the runner leaves every
    job's staging standing at its terminal state -- kept under a
    declared keep, or kept-unharvested with no declaration -- and
    the feeder's cycle is the release act for everything standing,
    feeder-dispatched and direct-submit jobs alike. The pickup's
    question is the harvest state, never the stager's memory:
    landed or released removes, failed holds, no record names the
    wait."""

    def plant(self, stem):
        root = self.root.parent
        planted = []
        for suffix in ("", "-dd", "-out"):
            d = root / f"{stem}{suffix}"
            d.mkdir(exist_ok=True)
            (d / "record.txt").write_text("x", encoding="utf-8")
            planted.append(d)
        return planted

    def finish_job(self, job, action, keep=None):
        (self.root / "pending" / f"{job['id']}.json").unlink(
            missing_ok=True)
        (self.root / "done" / f"{job['id']}.job.json").write_text(
            json.dumps(job), encoding="utf-8")
        staging = {"action": action,
                   "reason": keep or "no harvest stands recorded",
                   "kept": [], "removed": [], "refused": [],
                   "left_standing": []}
        (self.root / "done" / f"{job['id']}.result.json").write_text(
            json.dumps({
                "id": job["id"], "status": "succeeded",
                "finished_at": "2026-12-21T12:00:00-06:00",
                "staging": staging}),
            encoding="utf-8")

    def direct_job(self, job_id="20261221-120000-direct-job-abcd",
                   stem="specimen-direct", action="kept-unharvested",
                   keep=None):
        planted = self.plant(stem)
        job = {"id": job_id, "title": "a direct proof job",
               "submitted_by": "hq", "kind": "command",
               "command": "Get-Date", "route": stem}
        if keep:
            job["staging_keep"] = keep
        self.finish_job(job, action, keep=keep)
        return job, planted

    def harvest(self, job_id, outcome, note=None):
        hd = self.feeder / "harvested"
        hd.mkdir(exist_ok=True)
        rec = {"job": job_id, "outcome": outcome, "by": "test-seat",
               "at": "2026-12-21T12:30:00-06:00"}
        if note:
            rec["note"] = note
        (hd / f"{job_id}.json").write_text(json.dumps(rec),
                                           encoding="utf-8")

    def harvest_record(self, job_id):
        return json.loads((self.feeder / "harvested"
                           / f"{job_id}.json").read_text(
                               encoding="utf-8"))

    def test_unharvested_entry_job_names_the_wait(self):
        # The zz5i shape in miniature: a feeder job with NO keep,
        # its runner record kept-unharvested. The wait is named
        # with its paths; the staging stands.
        self.stage([entry("bar", route="vl-tune-test")])
        self.cycle()
        job = self.pending_jobs()[0]
        self.assertNotIn("staging_keep", job)
        planted = self.plant("vl-tune-test")
        self.finish_job(job, "kept-unharvested")
        state = self.cycle()
        for d in planted:
            self.assertTrue(d.exists(), d)
        awaiting = state["staging_awaiting_harvest"]
        self.assertEqual([a["entry"] for a in awaiting], ["bar"])
        self.assertEqual(awaiting[0]["job"], job["id"])
        self.assertEqual(
            sorted(awaiting[0]["staging"]),
            sorted(str(d) for d in planted))
        by_id = {e["id"]: e for e in self.registry()}
        self.assertNotIn("staging_pickup", by_id["bar"])

    def test_unharvested_entry_job_released_by_landed_harvest(self):
        self.stage([entry("bar", route="vl-tune-test")])
        self.cycle()
        job = self.pending_jobs()[0]
        planted = self.plant("vl-tune-test")
        self.finish_job(job, "kept-unharvested")
        self.harvest(job["id"], "landed")
        state = self.cycle()
        for d in planted:
            self.assertFalse(d.exists(), d)
        by_id = {e["id"]: e for e in self.registry()}
        pickup = by_id["bar"]["staging_pickup"]
        self.assertEqual(pickup["action"], "removed")
        self.assertEqual(pickup["harvest"]["outcome"], "landed")
        self.assertEqual(state["staging_awaiting_harvest"], [])

    def test_direct_job_names_the_wait_with_no_entry(self):
        job, planted = self.direct_job()
        state = self.cycle()
        for d in planted:
            self.assertTrue(d.exists(), d)
        awaiting = state["staging_awaiting_harvest"]
        self.assertEqual(len(awaiting), 1)
        self.assertIsNone(awaiting[0]["entry"])
        self.assertEqual(awaiting[0]["job"], job["id"])
        self.assertEqual(
            sorted(awaiting[0]["staging"]),
            sorted(str(d) for d in planted))

    def test_direct_job_landed_harvest_removes_and_settles(self):
        job, planted = self.direct_job()
        self.harvest(job["id"], "landed",
                     note="the packet stands posted")
        state = self.cycle()
        for d in planted:
            self.assertFalse(d.exists(), d)
        record = self.harvest_record(job["id"])
        self.assertEqual(record["pickup"]["action"], "removed")
        self.assertEqual(record["pickup"]["harvest"]["outcome"],
                         "landed")
        self.assertEqual(
            sorted(record["pickup"]["removed"]),
            sorted(str(d) for d in planted))
        self.assertEqual(state["staging_awaiting_harvest"], [])
        self.assertEqual(state["staging_holds"], [])
        # A later cycle leaves the settled record alone.
        self.cycle()
        self.assertEqual(self.harvest_record(job["id"]), record)

    def test_direct_job_released_outcome_releases(self):
        job, planted = self.direct_job()
        self.harvest(job["id"], "released",
                     note="a spent carrier; nothing to harvest")
        self.cycle()
        for d in planted:
            self.assertFalse(d.exists(), d)
        record = self.harvest_record(job["id"])
        self.assertEqual(record["pickup"]["action"], "removed")
        self.assertEqual(record["pickup"]["harvest"]["outcome"],
                         "released")

    def test_direct_job_failed_harvest_holds_named(self):
        job, planted = self.direct_job()
        self.harvest(job["id"], "failed", note="the pull died")
        state = self.cycle()
        for d in planted:
            self.assertTrue(d.exists(), d)
        record = self.harvest_record(job["id"])
        self.assertEqual(record["pickup"]["action"],
                         "kept-harvest-failed")
        holds = state["staging_holds"]
        self.assertEqual(len(holds), 1)
        self.assertIsNone(holds[0]["entry"])
        self.assertEqual(holds[0]["job"], job["id"])
        self.assertIn("the pull died", holds[0]["reason"])

    def test_direct_job_dry_run_removes_and_records_nothing(self):
        job, planted = self.direct_job()
        self.harvest(job["id"], "landed")
        self.cycle(dry_run=True)
        for d in planted:
            self.assertTrue(d.exists(), d)
        self.assertNotIn("pickup", self.harvest_record(job["id"]))


class BoardListTests(FeederCase):
    """The board list (issue #2864): the feeder holds an entry
    whose card the board's own state blocks, works the ready
    entries behind it, and honors nothing from a list that
    cannot be read or has gone stale."""

    def board_list(self, cards, derived_at=None):
        if derived_at is None:
            derived_at = gf.now_iso()
        (self.feeder / "board-list.json").write_text(
            json.dumps({"derived_at": derived_at, "cards": cards}),
            encoding="utf-8")

    def card(self, number, standing, ground="ground", blockers=(),
             entry=None):
        return {"issue": f"DepthDriver#{number}", "number": number,
                "standing": standing, "ground": ground,
                "blockers": list(blockers), "entry": entry}

    def test_blocked_card_entry_held_next_ready_dispatches(self):
        blocked = entry("blocked", issue="DepthDriver#431",
                        priority=9, route="route-a")
        ready = entry("ready", issue="DepthDriver#797",
                      priority=1, route="route-b")
        self.stage([blocked, ready])
        self.board_list([
            self.card(431, "blocked", blockers=[1008], entry="blocked"),
            self.card(797, "ready", entry="ready"),
        ])
        state = self.cycle()
        jobs = self.pending_jobs()
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["feeder_entry"], "ready")
        by_id = {e["id"]: e for e in self.registry()}
        self.assertEqual(by_id["blocked"]["status"], "staged")
        holds = state["board_holds"]
        self.assertEqual(len(holds), 1)
        self.assertEqual(holds[0]["entry"], "blocked")
        self.assertEqual(holds[0]["issue"], "DepthDriver#431")
        self.assertIn("DepthDriver#1008", holds[0]["state"])
        self.assertIn("board-held: blocked", state["last_action"])

    def test_entry_for_unlisted_card_dispatches_as_before(self):
        self.stage([entry("solo", issue="DepthDriver#797")])
        self.board_list([self.card(431, "blocked", blockers=[1008])])
        self.cycle()
        self.assertEqual(len(self.pending_jobs()), 1)

    def test_no_board_list_record_is_todays_behaviour(self):
        self.stage([entry("solo", issue="DepthDriver#431")])
        state = self.cycle()
        self.assertEqual(len(self.pending_jobs()), 1)
        self.assertEqual(state["board_list"]["standing"],
                         "no board list record stands")
        self.assertEqual(state["board_holds"], [])

    def test_stale_list_honors_nothing_and_names_itself(self):
        self.stage([entry("solo", issue="DepthDriver#431")])
        self.board_list(
            [self.card(431, "blocked", blockers=[1008], entry="solo")],
            derived_at="2020-01-01T00:00:00+00:00")
        state = self.cycle()
        self.assertEqual(len(self.pending_jobs()), 1)
        self.assertIn("stale", state["board_list"]["standing"])
        self.assertEqual(state["board_holds"], [])

    def test_unreadable_list_honors_nothing_and_names_itself(self):
        self.stage([entry("solo", issue="DepthDriver#431")])
        (self.feeder / "board-list.json").write_text(
            "{not json", encoding="utf-8")
        state = self.cycle()
        self.assertEqual(len(self.pending_jobs()), 1)
        self.assertIn("unreadable", state["board_list"]["standing"])

    def test_waiting_external_entry_held_by_its_cards_ground(self):
        held = entry("held", issue="DepthDriver#903", route="route-a")
        ready = entry("ready", issue="DepthDriver#797",
                      priority=1, route="route-b")
        self.stage([held, ready])
        self.board_list([
            self.card(903, "not-ready",
                      ground="waiting-external stands on the "
                             "card's face; staged entry held "
                             "stands held against it",
                      entry="held"),
            self.card(797, "ready", entry="ready"),
        ])
        state = self.cycle()
        self.assertEqual([j["feeder_entry"] for j in self.pending_jobs()],
                         ["ready"])
        self.assertEqual(state["board_holds"][0]["entry"], "held")
        self.assertIn("waiting-external",
                      state["board_holds"][0]["state"])

    def test_fresh_list_cards_stand_in_the_state(self):
        self.stage([entry("solo", issue="DepthDriver#797")])
        self.board_list([self.card(797, "ready", entry="solo")])
        state = self.cycle()
        self.assertEqual(state["board_list"]["standing"], "fresh")
        self.assertEqual(state["board_list"]["cards"][0]["number"], 797)

    def test_malformed_card_is_named_and_never_honored(self):
        self.stage([entry("solo", issue="DepthDriver#431")])
        self.board_list([{"number": "431", "standing": "blocked"}])
        state = self.cycle()
        self.assertEqual(len(self.pending_jobs()), 1)
        self.assertTrue(state["board_list"]["problems"])

    def test_board_list_cards_normalises(self):
        cards, problems = gf.board_list_cards(
            {"cards": [self.card(431, "blocked", blockers=[1008])]})
        self.assertEqual(problems, [])
        self.assertEqual(cards[431]["blockers"], [1008])
        cards, problems = gf.board_list_cards({"nope": 1})
        self.assertEqual(cards, {})
        self.assertEqual(len(problems), 1)

    def test_entry_issue_number_reads_the_registrys_forms(self):
        self.assertEqual(gf.entry_issue_number(
            {"issue": "DepthDriver#2864"}), 2864)
        self.assertEqual(gf.entry_issue_number({"issue": "#2864"}), 2864)
        self.assertEqual(gf.entry_issue_number({"issue": "2864"}), 2864)
        self.assertEqual(gf.entry_issue_number({"issue": 2864}), 2864)
        self.assertIsNone(gf.entry_issue_number({"issue": "a run"}))
        self.assertIsNone(gf.entry_issue_number({}))
