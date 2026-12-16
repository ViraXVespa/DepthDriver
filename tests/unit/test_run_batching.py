"""The run batching planner (tools/run_batching.py, issue #2030).

The shape these tests exist to keep impossible: a cross-model set
staged in interleaved order, discovered mid-run hours in — the
#797 driver swapping models every three readings because the
staged order alternated them. The planner is exercised here on
synthetic staged sets only — no laptop, no GPU: the computed order
groups each model's work into one batch per priority band, the
staged order's interleavings are warned with the runs named, and a
run with no models declaration is named, never guessed, and never
grouped.
"""
import importlib.util
import json
import unittest

from tests.helpers import REPO

spec = importlib.util.spec_from_file_location(
    "run_batching", REPO / "tools" / "run_batching.py")
rb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rb)


def entry(entry_id, models=None, **over):
    base = {
        "id": entry_id, "title": f"run {entry_id}",
        "submitted_by": "hq",
        "staged_at": f"2026-12-15T10:0{len(entry_id)}:00-06:00",
        "priority": 5, "timeout_minutes": 240,
        "checkout": {"mode": "as-is"}, "kind": "command",
        "command": "Get-Date", "status": "staged",
    }
    if models is not None:
        base["models"] = models
    base.update(over)
    return base


def order_ids(entries):
    return [e["id"] for e in entries]


class SingleModelTests(unittest.TestCase):
    def test_one_batch_and_no_warnings(self):
        plan = rb.compute_plan([
            entry("a1", ["incumbent"], staged_at="2026-12-15T10:00:00-06:00"),
            entry("a2", ["incumbent"], staged_at="2026-12-15T10:01:00-06:00"),
            entry("a3", ["incumbent"], staged_at="2026-12-15T10:02:00-06:00"),
        ])
        self.assertEqual(len(plan["batches"]), 1)
        self.assertEqual(plan["batches"][0]["models"], ("incumbent",))
        self.assertEqual(order_ids(plan["batched"]), ["a1", "a2", "a3"])
        self.assertEqual(plan["warnings"], [])
        self.assertEqual(plan["undeclared"], [])


class InterleavedTests(unittest.TestCase):
    def setUp(self):
        self.plan = rb.compute_plan([
            entry("a1", ["incumbent"], staged_at="2026-12-15T10:00:00-06:00"),
            entry("b1", ["qwen35"], staged_at="2026-12-15T10:01:00-06:00"),
            entry("a2", ["incumbent"], staged_at="2026-12-15T10:02:00-06:00"),
            entry("b2", ["qwen35"], staged_at="2026-12-15T10:03:00-06:00"),
        ])

    def test_batched_order_groups_each_model(self):
        self.assertEqual(order_ids(self.plan["batched"]),
                         ["a1", "a2", "b1", "b2"])
        self.assertEqual(len(self.plan["batches"]), 2)
        self.assertEqual(len(self.plan["staged_batches"]), 4)

    def test_interleave_warnings_name_the_runs(self):
        by_model = {w["model"]: w for w in self.plan["warnings"]}
        self.assertEqual(set(by_model), {"incumbent", "qwen35"})
        self.assertEqual(by_model["incumbent"]["carriers"], ["a1", "a2"])
        self.assertEqual(by_model["incumbent"]["between"], ["b1"])
        self.assertEqual(by_model["qwen35"]["carriers"], ["b1", "b2"])
        self.assertEqual(by_model["qwen35"]["between"], ["a2"])

    def test_read_names_batches_and_warnings(self):
        read = rb.render_read(self.plan)
        self.assertIn("model: incumbent", read)
        self.assertIn("model: qwen35", read)
        self.assertIn("left and revisited", read)


class UndeclaredTests(unittest.TestCase):
    def test_missing_declaration_is_named_never_grouped(self):
        plan = rb.compute_plan([
            entry("a1", ["incumbent"], staged_at="2026-12-15T10:00:00-06:00"),
            entry("u1", staged_at="2026-12-15T10:01:00-06:00"),
            entry("a2", ["incumbent"], staged_at="2026-12-15T10:02:00-06:00"),
        ])
        self.assertEqual([u["id"] for u in plan["undeclared"]], ["u1"])
        self.assertEqual(plan["undeclared"][0]["why"],
                         "no models declaration")
        own = [b for b in plan["batches"]
               if [e["id"] for e in b["entries"]] == ["u1"]]
        self.assertEqual(len(own), 1)
        self.assertIsNone(own[0]["models"])
        declared = [b for b in plan["batches"]
                    if b["models"] == ("incumbent",)]
        self.assertEqual([e["id"] for e in declared[0]["entries"]],
                         ["a1", "a2"])

    def test_malformed_declaration_is_named_as_malformed(self):
        plan = rb.compute_plan([entry("m1", "incumbent")])
        self.assertEqual(len(plan["undeclared"]), 1)
        self.assertIn("malformed", plan["undeclared"][0]["why"])

    def test_empty_declaration_is_malformed_not_a_model(self):
        plan = rb.compute_plan([entry("m1", [])])
        self.assertEqual(len(plan["undeclared"]), 1)


class PriorityBandTests(unittest.TestCase):
    def test_batching_never_crosses_a_priority_band(self):
        plan = rb.compute_plan([
            entry("hi-b", ["qwen35"], priority=9,
                  staged_at="2026-12-15T10:00:00-06:00"),
            entry("lo-a", ["incumbent"], priority=1,
                  staged_at="2026-12-15T10:01:00-06:00"),
            entry("hi-a", ["incumbent"], priority=9,
                  staged_at="2026-12-15T10:02:00-06:00"),
        ])
        # Plan order is hi-b, hi-a (priority 9), then lo-a; batching
        # groups inside the 9 band only — lo-a never jumps the band
        # to join hi-a's batch, and hi-b never drops behind lo-a.
        self.assertEqual(order_ids(plan["batched"]),
                         ["hi-b", "hi-a", "lo-a"])
        models = [b["models"] for b in plan["batches"]]
        self.assertEqual(models, [("qwen35",), ("incumbent",), ("incumbent",)])
        bands = [b["priority"] for b in plan["batches"]]
        self.assertEqual(bands, [9, 9, 1])

    def test_plan_order_is_the_feeder_key(self):
        plan = rb.compute_plan([
            entry("later", ["incumbent"], priority=5,
                  staged_at="2026-12-15T11:00:00-06:00"),
            entry("earlier", ["incumbent"], priority=5,
                  staged_at="2026-12-15T10:00:00-06:00"),
            entry("urgent", ["incumbent"], priority=9,
                  staged_at="2026-12-15T12:00:00-06:00"),
        ])
        self.assertEqual(order_ids(plan["staged"]),
                         ["urgent", "earlier", "later"])


class MultiModelTests(unittest.TestCase):
    def test_groups_only_with_the_identical_tuple(self):
        plan = rb.compute_plan([
            entry("pair1", ["a", "b"], staged_at="2026-12-15T10:00:00-06:00"),
            entry("solo", ["a"], staged_at="2026-12-15T10:01:00-06:00"),
            entry("pair2", ["a", "b"], staged_at="2026-12-15T10:02:00-06:00"),
        ])
        self.assertEqual(order_ids(plan["batched"]),
                         ["pair1", "pair2", "solo"])
        self.assertEqual(plan["shared"], {"a": [1, 2]})


class InputShapeTests(unittest.TestCase):
    def test_pending_job_shape_plans_by_created_at(self):
        job = {"id": "j1", "title": "job one", "priority": 3,
               "created_at": "2026-12-15T10:05:00-06:00",
               "kind": "command", "command": "Get-Date",
               "models": ["incumbent"]}
        job2 = dict(job, id="j2", title="job two",
                    created_at="2026-12-15T10:01:00-06:00")
        plan = rb.compute_plan([job, job2])
        self.assertEqual(order_ids(plan["staged"]), ["j2", "j1"])
        self.assertEqual(len(plan["batches"]), 1)

    def test_dispatched_and_withdrawn_entries_are_not_proposed(self):
        plan = rb.compute_plan([
            entry("live", ["incumbent"]),
            entry("gone", ["incumbent"], status="dispatched"),
            entry("pulled", ["incumbent"], status="withdrawn"),
        ])
        self.assertEqual(order_ids(plan["staged"]), ["live"])

    def test_load_set_reads_registry_and_set_shapes(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            registry = Path(tmp) / "staged.json"
            registry.write_text(json.dumps(
                {"entries": [entry("a1", ["incumbent"])]}),
                encoding="utf-8")
            args = type("A", (), {"registry": str(registry),
                                  "pending": None, "set": None})()
            entries, err = rb.load_set(args)
            self.assertIsNone(err)
            self.assertEqual([e["id"] for e in entries], ["a1"])
            missing = type("A", (), {"registry": str(Path(tmp) / "nope.json"),
                                     "pending": None, "set": None})()
            entries, err = rb.load_set(missing)
            self.assertIsNone(entries)
            self.assertIn("unreadable", err)


if __name__ == "__main__":
    unittest.main()
