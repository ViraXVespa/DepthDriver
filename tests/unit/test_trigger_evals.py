"""Trigger evals for the MCP tool descriptions (depthdriver/mcp/evals.py).

Runs the offline eval set in unit-test time: every operation must carry
at least one `should` prompt, and description-only selection (the
term-matching proxy scorer, not an LLM judge) must stay above the floors
below, per prompt type. Since the surface consolidated (issue #563),
selection is two-stage — root from the root descriptions, then the
operation inside it — and the eval scores it that way. A description
edit that makes two operations collide fails here instead of confusing
an agent later.
"""
import unittest

from depthdriver.mcp.evals import (evaluate, load_evals, op_descriptions,
                                   root_descriptions, tool_descriptions)

# Stated floors, per prompt type. On the flat surface the scores sat at
# 100% for every type; on the consolidated two-stage surface (issue
# #563, measured 2026-12-13) they sit at should 98%, near-miss 92%,
# combo 78%, none 100% — the floors are unchanged, and still leave room
# for honest new prompts while catching a description regression that
# swaps a pair of operations.
FLOORS = {"should": 0.95, "near-miss": 0.90, "combo": 0.75, "none": 0.80}


class TriggerEvalsCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tools = tool_descriptions()
        cls.prompts = load_evals()
        cls.result = evaluate(root_descriptions(), op_descriptions(), cls.prompts)

    def test_every_tool_has_a_should_prompt(self):
        self.assertEqual(self.result["uncovered"], [],
                         "tools with no should prompt: "
                         + ", ".join(self.result["uncovered"]))

    def test_scenario_tools_are_in_the_set(self):
        covered = set(self.result["should_coverage"])
        for name in ("scenarios", "scenario", "find_scenarios", "apply_scenario"):
            self.assertIn(name, covered)

    def test_accuracy_floors_per_type(self):
        for kind, floor in FLOORS.items():
            bucket = self.result["by_type"].get(kind)
            self.assertIsNotNone(bucket, f"no {kind} prompts in the eval set")
            misses = [m for m in self.result["misses"] if m["type"] == kind]
            self.assertGreaterEqual(
                bucket["accuracy"], floor,
                f"{kind} accuracy {bucket['accuracy']:.0%} is below the "
                f"{floor:.0%} floor; misses: {misses}")

    def test_eval_set_shape(self):
        kinds = {}
        for row in self.prompts:
            kinds[row["type"]] = kinds.get(row["type"], 0) + 1
            known = {t["name"] for t in self.tools}
            for name in row.get("expect") or []:
                self.assertIn(name, known, f"prompt names an unknown tool: {row}")
            if row["type"] == "combo":
                self.assertEqual(len(row["expect"]), 2, row)
            elif row["type"] == "none":
                self.assertEqual(row["expect"], [], row)
            else:
                self.assertEqual(len(row["expect"]), 1, row)
        for kind in FLOORS:
            self.assertGreater(kinds.get(kind, 0), 0, f"no {kind} prompts")


if __name__ == "__main__":
    unittest.main()
