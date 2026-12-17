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

    def test_build_job_carries_the_class_denomination_unchanged(self):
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

    def test_settings_file_denominates_the_lane(self):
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
    """The declared prep check (issue #2334): the denomination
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
    never a guess past a failure."""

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
        self.assertIn("failed", hold["state"])
        self.assertIn("agent act", hold["state"])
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
        self.assertEqual([j["feeder_entry"] for j in self.pending_jobs()],
                         ["met"])
        hold = state["condition_holds"][0]
        self.assertEqual(hold["entry"], "unmet")
        self.assertTrue(hold["dead"])
        self.assertIn("not found", hold["state"])

    def test_withdrawn_predecessor_holds_dead(self):
        pred = entry("pred", status="withdrawn")
        succ = entry("succ", after_entry="pred")
        self.stage([pred, succ])
        state = self.cycle()
        self.assertEqual(self.pending_jobs(), [])
        self.assertTrue(state["condition_holds"][0]["dead"])
        self.assertIn("withdrawn", state["condition_holds"][0]["state"])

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
        self.assertIn("route not denominated", hold["state"])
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


if __name__ == "__main__":
    unittest.main()
