"""``dd smoke --why`` (issue #356): the read that names which part of a
stale case's fingerprint moved — the question that took a hand diff of
ledger payloads against git history when the two Qwen cases staled on
2026-12-08 (the answer was a machinery bug, #339).

The runner records the parts a case's fingerprint is made of; these
tests pin the comparison: a planted change to one part is the one part
named, and the states with nothing to compare get honest answers
instead of guesses. Git attribution is injected, never read from this
checkout's real history.
"""
from __future__ import annotations

import argparse
import copy
import dataclasses
import unittest
from unittest import mock

from depthdriver.smoke import cases as cases_mod
from depthdriver.smoke import cli as smoke_cli
from depthdriver.smoke import why as why_mod


def _no_commits(paths, since):
    return []


def _entry(case, **over):
    entry = {"at": "2026-12-08T01:00:00-06:00", "verdict": "pass",
             "fingerprint": case.fingerprint,
             "parts": cases_mod.fingerprint_parts(case)}
    entry.update(over)
    return entry


class WhyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = cases_mod.derive_cases()
        cls.wcase = next(c for c in cls.cases if c.id == "workflow:klein-base-4b")
        cls.acase = next(c for c in cls.cases if c.id == "action:tile")

    def explain(self, name, doc, cases=None, commits_since=_no_commits):
        return why_mod.explain(name, doc, self.cases if cases is None else cases,
                               commits_since=commits_since)

    def _planted(self, case, key, mutate):
        """The case as it stands after one part changed: the entry keeps
        the parts the run recorded; the case carries the mutated part and
        a different fingerprint, as a real change would leave it."""
        parts = cases_mod.fingerprint_parts(case)
        parts[key] = mutate(copy.deepcopy(parts[key]))
        now = dataclasses.replace(case, parts=parts, fingerprint="planted-change")
        doc = {"cases": {case.id: _entry(case)}}
        text, ok = self.explain(case.id, doc, cases=[now])
        self.assertTrue(ok)
        return text

    def _changed_lines(self, text):
        return [ln for ln in text.splitlines() if ln.startswith("  changed: ")]

    # -- the states with nothing to diff --------------------------------

    def test_a_fresh_case_says_so(self):
        text, ok = self.explain(self.wcase.id, {"cases": {self.wcase.id: _entry(self.wcase)}})
        self.assertTrue(ok)
        self.assertIn("Up to date", text)
        self.assertIn("nothing the case is made of has changed", text)

    def test_a_case_that_never_ran_says_so(self):
        text, ok = self.explain(self.wcase.id, {"cases": {}})
        self.assertTrue(ok)
        self.assertIn("Never run", text)

    def test_an_unknown_name_is_a_usage_miss(self):
        text, ok = self.explain("nope", {"cases": {}})
        self.assertFalse(ok)
        self.assertIn("No smoke case matches 'nope'", text)

    def test_a_case_that_no_longer_exists_says_so(self):
        gone = {"at": "2026-12-01T09:00:00-06:00", "verdict": "pass",
                "fingerprint": "whatever-it-was"}
        text, ok = self.explain("gone-case", {"cases": {"workflow:gone-case": gone}})
        self.assertTrue(ok)
        self.assertIn("no case by that name exists now", text)
        self.assertIn("renamed or removed", text)

    def test_an_entry_recorded_before_parts_were_kept_says_so(self):
        old = _entry(self.wcase, fingerprint="the-old-shape")
        del old["parts"]
        text, ok = self.explain(self.wcase.id, {"cases": {self.wcase.id: old}})
        self.assertTrue(ok)
        self.assertIn("Stale", text)
        self.assertIn("before the ledger kept the parts", text)
        self.assertIn("not which part", text)

    def test_matching_parts_under_a_new_fingerprint_blame_the_machinery(self):
        """Every recorded part matches but the fingerprint moved: the
        honest reading is that the fingerprint's own recipe changed,
        not the case's ingredients."""
        entry = _entry(self.wcase, fingerprint="a-different-recipe")
        text, ok = self.explain(self.wcase.id, {"cases": {self.wcase.id: entry}})
        self.assertTrue(ok)
        self.assertIn("how the fingerprint itself is put together", text)
        self.assertEqual(self._changed_lines(text), [])

    # -- a planted change is the one named -------------------------------

    def test_a_declaration_change_is_named(self):
        text = self._planted(self.wcase, "decl",
                             lambda d: {**d, "size": [999, 999]})
        self.assertEqual(len(self._changed_lines(text)), 1, text)
        self.assertIn("its declaration in smoke.yaml", text)
        self.assertIn("size", text)  # the leaf that moved is named too
        self.assertIn("unchanged:", text)
        self.assertIn("the workflow file's contents", text)  # unchanged, and says so

    def test_a_workflow_file_change_is_named(self):
        text = self._planted(self.wcase, "file", lambda h: "0" * 16)
        self.assertEqual(len(self._changed_lines(text)), 1, text)
        self.assertIn("the workflow file's contents", text)
        self.assertIn("the file's fingerprint was", text)

    def test_a_catalog_row_change_is_named(self):
        text = self._planted(self.wcase, "row", lambda r: {**r, "kind": "bogus"})
        self.assertEqual(len(self._changed_lines(text)), 1, text)
        self.assertIn("catalog row", text)
        self.assertIn("kind", text)

    def test_a_derived_run_change_is_named(self):
        text = self._planted(self.wcase, "run", lambda r: {**r, "size": [64, 64]})
        self.assertEqual(len(self._changed_lines(text)), 1, text)
        self.assertIn("the derived run", text)
        self.assertIn("size", text)

    def test_an_action_declaration_change_is_named(self):
        text = self._planted(self.acase, "decl",
                             lambda d: {**d, "args": {"planted": True}})
        self.assertEqual(len(self._changed_lines(text)), 1, text)
        self.assertIn("its declaration in smoke.yaml", text)

    def test_an_action_workflow_family_change_is_named(self):
        text = self._planted(self.acase, "workflows",
                             lambda ws: [*ws, "planted-workflow"])
        self.assertEqual(len(self._changed_lines(text)), 1, text)
        self.assertIn("the workflows the action can pick", text)
        self.assertIn("planted-workflow", text)

    def test_an_action_model_change_is_named(self):
        text = self._planted(self.acase, "models",
                             lambda ms: [*ms, "planted.safetensors"])
        self.assertEqual(len(self._changed_lines(text)), 1, text)
        self.assertIn("the model files those workflows load", text)
        self.assertIn("planted.safetensors", text)

    def test_an_action_inputs_change_is_named(self):
        text = self._planted(self.acase, "inputs",
                             lambda i: {**i, "planted": "card"})
        self.assertEqual(len(self._changed_lines(text)), 1, text)
        self.assertIn("the declared inputs", text)

    def test_a_judge_change_is_named(self):
        """A stale read whose judge moved names the judge (issue #717):
        the verdict and measure code behind the verdict, and the
        review's identity for reviewed cases — not a bare 'something
        changed'."""
        text = self._planted(self.wcase, "judge",
                             lambda j: {**j, "code": "0" * 16})
        self.assertEqual(len(self._changed_lines(text)), 1, text)
        self.assertIn("the judge that read the result", text)

    def test_a_driver_change_is_named(self):
        """A stale read whose driver moved names the driver (issue
        #1754): the code that turns the saved workflow into the graph
        ComfyUI receives — not a bare 'something changed'."""
        text = self._planted(
            self.wcase, "driver",
            lambda d: {**d, "files": {**d["files"],
                                      "depthdriver.comfy.client": "0" * 16}})
        self.assertEqual(len(self._changed_lines(text)), 1, text)
        self.assertIn("the driver the run travels", text)
        self.assertIn("depthdriver.comfy.client", text)  # the leaf that moved

    def test_the_recorded_server_build_is_named(self):
        """An entry that records the server build (issue #1754) reads
        it beside the run: the ComfyUI version and the node packs the
        pass was proved against. An entry whose server stated
        nothing names no build."""
        entry = _entry(self.wcase, server={
            "comfyui": "0.48.0",
            "packs": ["custom_nodes.ComfyUI_IPAdapter_plus", "nodes"]})
        text, ok = self.explain(self.wcase.id, {"cases": {self.wcase.id: entry}})
        self.assertTrue(ok)
        self.assertIn("on ComfyUI 0.48.0", text)
        self.assertIn("custom_nodes.ComfyUI_IPAdapter_plus", text)
        silent = _entry(self.wcase, server={"comfyui": None, "packs": None})
        text, ok = self.explain(self.wcase.id, {"cases": {self.wcase.id: silent}})
        self.assertTrue(ok)
        self.assertNotIn("on ComfyUI", text)

    def test_an_action_expectation_change_is_named(self):
        text = self._planted(self.acase, "expect",
                             lambda e: {**e, "planted": 1})
        self.assertEqual(len(self._changed_lines(text)), 1, text)
        self.assertIn("what the judge expects", text)

    def test_a_declaration_change_through_real_derivation(self):
        """End to end: a smoke.yaml declaration gains a field derivation
        does not consume, cases re-derive, and --why names the
        declaration — and only the declaration."""
        real = cases_mod.declarations()

        def planted():
            doc = copy.deepcopy(real)
            doc["workflows"]["klein-base-4b"] = {
                **doc["workflows"].get("klein-base-4b", {}), "note": "planted"}
            return doc

        with mock.patch.object(cases_mod, "declarations", planted):
            now_cases = cases_mod.derive_cases()
        now = next(c for c in now_cases if c.id == self.wcase.id)
        self.assertNotEqual(now.fingerprint, self.wcase.fingerprint)
        states = dict(why_mod.diff_parts(cases_mod.fingerprint_parts(self.wcase),
                                         cases_mod.fingerprint_parts(now)))
        self.assertEqual(states["decl"], "changed")
        self.assertTrue(all(s == "same" for k, s in states.items() if k != "decl"), states)
        doc = {"cases": {self.wcase.id: _entry(self.wcase)}}
        text, ok = self.explain(self.wcase.id, doc, cases=now_cases)
        self.assertTrue(ok)
        self.assertEqual(len(self._changed_lines(text)), 1, text)
        self.assertIn("its declaration in smoke.yaml", text)

    def test_a_commit_that_touched_the_part_is_named(self):
        def commits(paths, since):
            return ["abc1234 2026-12-08 Plant the change"] if paths else []

        parts = cases_mod.fingerprint_parts(self.wcase)
        parts["file"] = "0" * 16
        now = dataclasses.replace(self.wcase, parts=parts, fingerprint="planted-change")
        doc = {"cases": {self.wcase.id: _entry(self.wcase)}}
        text, ok = self.explain(self.wcase.id, doc, cases=[now], commits_since=commits)
        self.assertTrue(ok)
        self.assertIn("commit abc1234 2026-12-08 Plant the change", text)

    # -- the CLI surface ---------------------------------------------------

    def test_the_cli_takes_a_why_case(self):
        parser = argparse.ArgumentParser()
        smoke_cli.add_parser(parser.add_subparsers())
        args = parser.parse_args(["smoke", "--why", "klein-base-4b"])
        self.assertEqual(args.why, "klein-base-4b")
        self.assertIs(args.fn, smoke_cli.cmd_smoke)


if __name__ == "__main__":
    unittest.main()
