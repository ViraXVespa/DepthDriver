"""Prevents: a case's kept-run diagnosis going back to hand assembly — packet, outputs, card and graph hunted down one artefact at a time from wherever they happen to live, with a missing artefact silently skipped (issue #2037)."""
from __future__ import annotations

import argparse
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from depthdriver.smoke import artifacts as artifacts_mod
from depthdriver.smoke import cases as cases_mod
from depthdriver.smoke import cli as smoke_cli
from depthdriver.smoke import keptrun as keptrun_mod

CASE = "workflow:klein-base-4b"
AT = "2026-12-14T10:00:00-06:00"


def _file(base: Path, name: str, data: bytes = b"x") -> Path:
    path = base / name
    path.write_bytes(data)
    return path


class KeptRunTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = cases_mod.derive_cases()
        cls.case = next(c for c in cls.cases if c.id == CASE)

    def _store(self, base: Path) -> tuple[dict, Path]:
        """A case with kept runs planted in the store beside a ledger at
        `base`; returns (entry, ledger_file). The latest run passed and
        was fed a card and a guide; its review packet sheet is kept too."""
        ledger_file = base / "smoke.json"
        src = base / "src"
        src.mkdir()
        kept = artifacts_mod.keep(CASE, [_file(src, "out.png", b"out")], "pass", None,
                                  at=AT, ledger_file=ledger_file)
        inputs = artifacts_mod.keep_inputs(
            CASE, [("The test card", _file(src, "card.png", b"card")),
                   ("The guide it had to follow", _file(src, "guide.png", b"guide"))],
            "pass", None, ledger_file=ledger_file)
        sheet = artifacts_mod.keep_review_sheet(CASE, _file(src, "sheet.png", b"sheet"),
                                                ledger_file=ledger_file)
        entry = {"at": AT, "verdict": "pass", "fingerprint": self.case.fingerprint,
                 "measurements": {"saturation": 0.421},
                 "request": {"prompt": "a kept prompt", "negative": None, "seed": 7,
                             "size": [512, 512], "workflow": "klein-base-4b",
                             "models": ["klein.safetensors"], "settings": {}},
                 "review": {"at": AT, "outcome": "pass", "explanation": "looks right",
                            "packet_prompt": "judge this", "packet_sheet": sheet},
                 **kept, **inputs}
        return entry, ledger_file

    def assemble(self, entry, ledger_file, doc_cases=None):
        doc = {"cases": {CASE: entry} if doc_cases is None else doc_cases}
        report, ok = keptrun_mod.assemble(CASE, doc, self.cases, ledger_file=ledger_file)
        self.assertTrue(ok)
        return report

    def test_one_read_assembles_packet_outputs_card_and_graph(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            entry, ledger_file = self._store(base)
            report = self.assemble(entry, ledger_file)
            text = keptrun_mod.render(report)
            # packet
            self.assertEqual(report["packet"]["verdict"], "pass")
            self.assertEqual(report["packet"]["measurements"], {"saturation": 0.421})
            self.assertTrue(report["packet"]["review"]["packet_sheet"]["exists"])
            # outputs, resolved from the store to a real file
            self.assertEqual(len(report["outputs"]), 1)
            out = report["outputs"][0]
            self.assertTrue(out["exists"])
            self.assertEqual(Path(out["path"]).read_bytes(), b"out")
            self.assertIn(str(base / "smoke-artifacts"), out["path"])
            # card, among the inputs the run was fed
            self.assertEqual(len(report["card"]), 1)
            self.assertEqual(report["card"][0]["name"], "card.png")
            self.assertEqual(len(report["inputs"]), 2)
            # graph: the filled workflow's record and its saved file
            self.assertEqual(len(report["graph"]), 1)
            graph = report["graph"][0]
            self.assertEqual(graph["request"]["prompt"], "a kept prompt")
            self.assertTrue(graph["workflow_file_exists"], graph)
            for word in ("packet:", "outputs:", "card:", "graph:"):
                self.assertIn(word, text)
            self.assertEqual(report["gaps"], [], text)

    def test_a_missing_artefact_is_named_as_a_gap_not_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            entry, ledger_file = self._store(base)
            gone = artifacts_mod.locate(entry["artifacts"][0], ledger_file)
            gone.unlink()
            report = self.assemble(entry, ledger_file)
            self.assertFalse(report["outputs"][0]["exists"])
            self.assertTrue(any("out.png" in g or "latest" in g for g in report["gaps"]),
                            report["gaps"])
            text = keptrun_mod.render(report)
            self.assertIn("gap", text)
            self.assertIn("not in the store", text)

    def test_kept_runs_in_more_than_one_location_are_all_assembled(self):
        """The latest run's artefacts sit in the latest/inputs/review
        slots and the kept failing run's in failing/failing-inputs: the
        one read gathers every location, not just the freshest slot."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            entry, ledger_file = self._store(base)
            src = base / "src"
            failing = artifacts_mod.keep(CASE, [_file(src, "bad.png", b"bad")], "fail",
                                         entry, at=AT, ledger_file=ledger_file)
            fail_inputs = artifacts_mod.keep_inputs(
                CASE, [("The test card", _file(src, "card-fail.png", b"cf"))],
                "fail", entry, ledger_file=ledger_file)
            entry = {**entry, **failing, **fail_inputs,
                     "fail_request": {**entry["request"], "seed": 3}}
            report = self.assemble(entry, ledger_file)
            slots = {o["slot"] for o in report["outputs"]}
            self.assertEqual(slots, {"latest", "failing"})
            input_slots = {i["slot"] for i in report["inputs"]}
            self.assertEqual(input_slots, {"inputs", "failing-inputs"})
            # The failing run is the most recent, so its card is the
            # latest run's card too — kept in two locations (inputs and
            # failing-inputs), and the read gathers both.
            self.assertEqual({c["name"] for c in report["card"]}, {"card-fail.png"})
            self.assertEqual(len(report["card"]), 2)
            self.assertEqual(len(report["graph"]), 2)
            self.assertTrue(all(o["exists"] for o in report["outputs"]))

    def test_a_store_file_named_by_no_reference_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            entry, ledger_file = self._store(base)
            stray_dir = (artifacts_mod.root(ledger_file)
                         / artifacts_mod.case_key(CASE) / "failing")
            stray_dir.mkdir(parents=True)
            _file(stray_dir, "orphan.png", b"orphan")
            report = self.assemble(entry, ledger_file)
            self.assertEqual([u["name"] for u in report["unreferenced"]], ["orphan.png"])
            self.assertIn("orphan.png", keptrun_mod.render(report))

    def test_an_entry_predating_the_records_names_every_gap(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            entry = {"at": AT, "verdict": "pass", "fingerprint": "old"}
            report = self.assemble(entry, base / "smoke.json")
            joined = " ".join(report["gaps"])
            self.assertIn("outputs", joined)
            self.assertIn("card", joined)
            self.assertIn("graph", joined)

    def test_a_case_that_never_ran_says_so(self):
        with tempfile.TemporaryDirectory() as tmp:
            report, ok = keptrun_mod.assemble(CASE, {"cases": {}}, self.cases,
                                              ledger_file=Path(tmp) / "smoke.json")
            self.assertTrue(ok)
            self.assertIn("never run", " ".join(report["gaps"]))

    def test_an_unknown_name_is_a_usage_miss(self):
        text, ok = keptrun_mod.explain("nope", {"cases": {}}, self.cases)
        self.assertFalse(ok)
        self.assertIn("No smoke case matches 'nope'", text)


class KeptRunCliTests(unittest.TestCase):
    def _run_cli(self, argv, doc):
        with tempfile.TemporaryDirectory() as tmp:
            ledger_file = Path(tmp) / "smoke.json"
            ledger_file.write_text(json.dumps(doc), encoding="utf-8")
            parser = argparse.ArgumentParser()
            sub = parser.add_subparsers()
            smoke_cli.add_parser(sub)
            args = parser.parse_args(argv)
            out = io.StringIO()
            with mock.patch.dict(os.environ, {"DD_SMOKE_FILE": str(ledger_file)}):
                with redirect_stdout(out):
                    code = args.fn(args)
            return code, out.getvalue()

    def test_both_spellings_reach_the_read(self):
        doc = {"schema": "dd.smoke/1",
               "cases": {CASE: {"at": AT, "verdict": "pass", "fingerprint": "x"}}}
        for argv in (["smoke", "kept-run", CASE], ["smoke", "--kept-run", CASE]):
            code, text = self._run_cli(argv, doc)
            self.assertEqual(code, 0, text)
            self.assertIn("packet:", text)
            self.assertIn("graph:", text)

    def test_kept_run_without_a_case_is_a_usage_miss(self):
        code, text = self._run_cli(["smoke", "kept-run"], {"cases": {}})
        self.assertEqual(code, 2)
        self.assertIn("usage: dd smoke kept-run <case>", text)


if __name__ == "__main__":
    unittest.main()
