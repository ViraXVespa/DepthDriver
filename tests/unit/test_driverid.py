"""The driver identity (issue #1754): a workflow or action case's
fingerprint carries which run path its run travels and which version
of that path — the code that turns the saved workflow into the graph
ComfyUI receives — so a run-path change stales the case through the
ordinary machinery, the way a judge change does since #717. The op
and command cases travel no ComfyUI path and carry no driver part.
"""
from __future__ import annotations

import ast
import unittest

from depthdriver.comfy import workflows as workflows_mod
from depthdriver.core import catalog
from depthdriver.smoke import cases as cases_mod
from depthdriver.smoke import driverid, judgeid


class DriverPartTests(unittest.TestCase):
    """The part itself: its shape, its kind keying, and the code it
    names — read off the live derivation, the way a run records it."""

    @classmethod
    def setUpClass(cls):
        cls.by_id = {c.id: c for c in cases_mod.derive_cases()}

    def test_every_workflow_and_action_case_carries_the_part(self):
        for case in self.by_id.values():
            if case.kind in ("workflow", "action"):
                self.assertIn("driver", case.parts, case.id)
            else:
                self.assertNotIn("driver", case.parts, case.id)

    def test_the_part_names_kind_and_code_only(self):
        """The part is the kind and the closure's identity, nothing
        else: issue #2132 retired the whole-file component (the
        three run-path modules hashed whole), so no file's bytes
        stand behind the part for an edit outside the closure to
        move — the part is exactly the per-action closure."""
        part = self.by_id["workflow:sdxl"].parts["driver"]
        self.assertEqual(part["kind"], "still")
        self.assertEqual(set(part), {"kind", "code"})
        self.assertEqual(part["code"], judgeid._hash(
            {"kind": "still", "units": driverid.driver_sources("still")}))

    def test_material_no_case_travels_stands_in_no_closure(self):
        """The #1928 regression pin, at the grain issue #2132
        denominated: `comfy.workflows.splice` is exercised only by
        the studio's chain compile, a route no smoke case travels,
        so it stands in no kind's closure — and neither do the
        module's other run-path-external functions. Under the
        retired whole-file hash a splice edit staled 95 of 122
        cases; under the closure it stales none, because no case's
        fingerprint covers it."""
        for kind in ("still", "edit", "review", "mesh", None):
            units = driverid.driver_sources(kind)
            for dotted in ("depthdriver.comfy.workflows.splice",
                           "depthdriver.comfy.workflows.api_to_ui",
                           "depthdriver.comfy.workflows.graph_problems"):
                self.assertNotIn(dotted, units, (kind, dotted))

    def test_workflow_cases_key_on_their_workflows_kind(self):
        for case in self.by_id.values():
            if case.kind == "workflow":
                self.assertEqual(case.parts["driver"]["kind"], case.run["driver_kind"],
                                 case.id)

    def test_action_cases_key_on_their_actions_workflow_kind(self):
        for case in self.by_id.values():
            if case.kind == "action":
                spec = catalog.actions().get(case.run["action"]) or {}
                self.assertEqual(case.parts["driver"]["kind"], spec.get("workflow_kind"),
                                 case.id)

    def test_the_kind_keys_the_identity(self):
        self.assertNotEqual(driverid.part("still"), driverid.part("edit"))
        self.assertNotEqual(driverid.part("review"), driverid.part("still"))
        self.assertEqual(driverid.part("still"), driverid.part("still"))

    def test_the_closure_walks_the_run_path(self):
        units = driverid.driver_sources("still")
        for dotted in ("depthdriver.drivers.run.plan", "depthdriver.drivers.run.run",
                       "depthdriver.comfy.workflows.to_api",
                       "depthdriver.comfy.client.Client"):
            self.assertIn(dotted, units)

    def test_the_review_kind_alone_walks_the_asker(self):
        self.assertIn("depthdriver.drivers.review.comfy_asker",
                      driverid.driver_sources("review"))
        self.assertNotIn("depthdriver.drivers.review.comfy_asker",
                         driverid.driver_sources("still"))


class StableSetTests(unittest.TestCase):
    """The closure records module constants as stable text; a set's
    repr is ordered by hash, randomised per process, so a set
    recorded by repr would give one checkout a different identity
    in every process that derived it. comfy.workflows' node-type
    sets are the constants the driver closure first reached."""

    def test_a_set_renders_sorted_by_its_elements_texts(self):
        self.assertEqual(judgeid._stable({"b", "a", "c"}), '{"a", "b", "c"}')
        self.assertEqual(judgeid._stable(frozenset({"y", "x"})), '{"x", "y"}')

    def test_the_workflows_sets_record_in_sorted_order(self):
        units = driverid.driver_sources("still")
        recorded = ast.literal_eval(units["depthdriver.comfy.workflows.SEED_CONTROL"])
        self.assertEqual(recorded, set(workflows_mod.SEED_CONTROL))
        self.assertEqual(units["depthdriver.comfy.workflows.SEED_CONTROL"],
                         judgeid._stable(workflows_mod.SEED_CONTROL))


if __name__ == "__main__":
    unittest.main()
