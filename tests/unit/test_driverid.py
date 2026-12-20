"""The driver identity (issue #1754): a workflow or action case's
fingerprint carries which run path its run travels and which version
of that path — the code that turns the saved workflow into the graph
ComfyUI receives — so a run-path change stales the case through the
ordinary machinery, the way a judge change does since #717. The op
and command cases travel no ComfyUI path and carry no driver part.

Since issue #2601 the part is one hash per exercised leg of the run
path: the shared core, and the gated legs (the review asker, the
panels composition, the subject-record read and its consumers, the
request's panel identity) a case's run actually travels. A leg's
change stales exactly its carriers; a leg no case exercises stands
in no fingerprint and stales none.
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

    def test_the_part_names_kind_and_legs_only(self):
        """The part is the kind and one hash per exercised leg,
        nothing else: issue #2132 retired the whole-file component,
        and issue #2601 split the single closure hash into legs, so
        no code stands behind the part that the case's own exercised
        legs do not name."""
        part = self.by_id["workflow:sdxl"].parts["driver"]
        self.assertEqual(part["kind"], "still")
        self.assertEqual(set(part), {"kind", "legs"})
        self.assertEqual(part["legs"]["core"], judgeid._hash(
            {"kind": "still", "leg": "core",
             "units": driverid.leg_sources("core")}))

    def test_material_no_case_travels_stands_in_no_leg(self):
        """The #1928 regression pin, at the grain issue #2601
        recorded: `comfy.workflows.splice` is exercised only by
        the studio's chain compile, a route no smoke case travels,
        so it stands in no leg — and neither do the module's other
        run-path-external functions. Under the retired whole-file
        hash a splice edit staled 95 of 122 cases; under the legs
        it stales none, because no leg's closure reaches it."""
        for leg in driverid.LEGS:
            units = driverid.leg_sources(leg)
            for dotted in ("depthdriver.comfy.workflows.splice",
                           "depthdriver.comfy.workflows.api_to_ui",
                           "depthdriver.comfy.workflows.graph_problems"):
                self.assertNotIn(dotted, units, (leg, dotted))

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

    def test_the_core_walks_the_run_path(self):
        units = driverid.leg_sources("core")
        for dotted in ("depthdriver.drivers.run.plan", "depthdriver.drivers.run.run",
                       "depthdriver.comfy.workflows.to_api",
                       "depthdriver.comfy.client.Client"):
            self.assertIn(dotted, units)

    def test_the_review_leg_alone_walks_the_asker(self):
        self.assertIn("depthdriver.drivers.review.comfy_asker",
                      driverid.leg_sources("review"))
        self.assertNotIn("depthdriver.drivers.review.comfy_asker",
                         driverid.leg_sources("core"))


class LegPartitionTests(unittest.TestCase):
    """The legs partition the run path (issue #2601): each leg's
    roots stand in its own closure alone, so a gated subtree's code
    stands in exactly one leg's identity — the core holds none of
    the legs' code, and no leg re-imports another's subtree."""

    ROOTS = {
        "core": ("depthdriver.drivers.run.plan", "depthdriver.drivers.run.run",
                 "depthdriver.drivers.backends.ComfyBackend.execute"),
        "review": ("depthdriver.drivers.review.comfy_asker",),
        "panels": ("depthdriver.style.panels.panel_words",
                   "depthdriver.style.panels.cast_lend"),
        "subject-record": ("depthdriver.drivers.run._subject_record",
                           "depthdriver.drivers.run._voiceless_floor",
                           "depthdriver.drivers.run._subject_tier"),
        "agent-request": ("depthdriver.drivers.backends.panel_identity",),
    }

    def test_each_legs_roots_stand_in_its_own_closure(self):
        for leg, roots in self.ROOTS.items():
            units = driverid.leg_sources(leg)
            for dotted in roots:
                self.assertIn(dotted, units, (leg, dotted))

    def test_no_legs_roots_stand_in_another_legs_closure(self):
        for leg, roots in self.ROOTS.items():
            for other in driverid.LEGS:
                if other == leg:
                    continue
                units = driverid.leg_sources(other)
                for dotted in roots:
                    self.assertNotIn(dotted, units, (leg, other, dotted))

    def test_the_gated_legs_stand_extracted(self):
        """The legs the specimen turns on are units of their own:
        the floor and the LoRA tier's heading stand in the
        subject-record leg and out of the core, so a change to them
        is a leg change, not a plan change."""
        core = driverid.leg_sources("core")
        subject_record = driverid.leg_sources("subject-record")
        for dotted in ("depthdriver.data.lora.head_subject_lora",
                       "depthdriver.data.lora.subject_entry"):
            self.assertIn(dotted, subject_record, dotted)
            self.assertNotIn(dotted, core, dotted)


class CarrierSetTests(unittest.TestCase):
    """Which cases carry which leg, pinned over the live census
    (issue #2601): the derivation's carrier rule, read off every
    case. A change in what cases exercise — a declaration learning
    to present record content, a case naming a route — trips these
    pins in the act that makes it, so the derivation is re-read
    there instead of silently under-staling."""

    @classmethod
    def setUpClass(cls):
        cls.carriers: dict[str, set[str]] = {leg: set() for leg in driverid.LEGS}
        for case in cases_mod.derive_cases():
            part = case.parts.get("driver")
            if part:
                for leg in part["legs"]:
                    cls.carriers[leg].add(case.id)

    def test_every_driver_case_carries_the_core(self):
        self.assertEqual(len(self.carriers["core"]), 96)

    def test_the_review_leg_rides_the_review_kind_alone(self):
        self.assertEqual(self.carriers["review"],
                         {"workflow:qwen3-vl-int8", "action:correct",
                          "action:reference", "action:review", "action:tune"})

    def test_the_panels_leg_rides_exactly_the_panels_case(self):
        """Move 109's specimen, standing: the panels composition is
        exercised by the one case whose step declares `needs:
        panels` and whose runs name a panel — so a panels-words
        change owes that case and no other. Move 111 (#2542) adds
        the film case beside it: the panels step executing video
        plans through the same composition, so the film case's
        runs exercise the panels leg too, and a panels-words
        change owes it the same re-run."""
        self.assertEqual(self.carriers["panels"],
                         {"action:generate@story-scene/panels",
                          "action:film"})

    def test_no_case_carries_the_subject_record_leg(self):
        """Moves 104 and 105's specimen, standing: the floor and the
        subject-LoRA tier read subject-record content — a lore
        description, a `lora` entry — that no case's declaration or
        construction presents, so the leg stands in no fingerprint
        and its changes owe zero re-runs."""
        self.assertEqual(self.carriers["subject-record"], set())

    def test_no_case_carries_the_agent_request_leg(self):
        """Move 107's specimen, standing: the request's panel
        identity is consumed only on the agent route, which no case
        names a backend for, so the leg stands in no fingerprint
        and its changes owe zero re-runs."""
        self.assertEqual(self.carriers["agent-request"], set())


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
        units = driverid.leg_sources("core")
        recorded = ast.literal_eval(units["depthdriver.comfy.workflows.SEED_CONTROL"])
        self.assertEqual(recorded, set(workflows_mod.SEED_CONTROL))
        self.assertEqual(units["depthdriver.comfy.workflows.SEED_CONTROL"],
                         judgeid._stable(workflows_mod.SEED_CONTROL))


if __name__ == "__main__":
    unittest.main()
