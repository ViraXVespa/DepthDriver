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
