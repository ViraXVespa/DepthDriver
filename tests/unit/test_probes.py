"""tools/probes.py — the prover's own mechanics, fixture-tested before
any real injection (DD #2354's settled form: the sandbox falsifies the
suite, never the chain). Each test here is the sole proof of a piece of
the harness whose failure would file a false divergence or lose a true
one: the ledger's append-only order, the window refusal, and the
divergence filing shape."""
import importlib.util
import tempfile
import unittest
from pathlib import Path

from tests.helpers import REPO

spec = importlib.util.spec_from_file_location("probes", REPO / "tools" / "probes.py")
pr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pr)


class LedgerTests(unittest.TestCase):
    def test_records_append_in_order_and_survive_reopen(self):
        with tempfile.TemporaryDirectory() as td:
            led = pr.Ledger(Path(td))
            led.record("injection", "P-01", known_answer="a claim stands")
            led.record("readback", "P-01", verdict="pass")
            again = pr.Ledger(Path(td))
            kinds = [r["kind"] for r in again.records()]
            self.assertEqual(kinds, ["injection", "readback"])
            self.assertEqual([r["seq"] for r in again.records()], [1, 2])
            self.assertEqual(again.injection("P-01")["known_answer"], "a claim stands")

    def test_window_refusal_before_the_window_elapses(self):
        with tempfile.TemporaryDirectory() as td:
            led = pr.Ledger(Path(td))
            led.record("injection", "P-05", merge_sha="abc123")
            with self.assertRaises(pr.ProbeInvalid):
                pr.require_window(led, "P-05")


class FilingShapeTests(unittest.TestCase):
    def test_verdict_records_a_divergence_without_collision(self):
        with tempfile.TemporaryDirectory() as td:
            led = pr.Ledger(Path(td))
            result = pr.verdict(led, "P-01", "a surface", False,
                                "the truth", "the actual")
            self.assertEqual(result, "divergence")
            divs = led.divergences()
            self.assertEqual(len(divs), 1)
            self.assertEqual(divs[0]["hop"], "H1")
            self.assertEqual(divs[0]["probe_id"], "P-01")

    def test_a_reread_never_duplicates_a_divergence(self):
        with tempfile.TemporaryDirectory() as td:
            led = pr.Ledger(Path(td))
            pr.verdict(led, "P-01", "a surface", False, "the truth", "the actual")
            pr.verdict(led, "P-01", "a surface", False, "the truth", "the actual")
            self.assertEqual(len(led.divergences()), 1)

    def test_budgeted_output_resolves_to_its_store(self):
        with tempfile.TemporaryDirectory() as td:
            store = Path(td) / "q99.txt"
            store.write_text("line one\nDepthDriver #2450: held by probe — live\n")
            printed = (f"line one\n... 12 line(s) omitted (stdout budget) "
                       f"output=q99 detail={store}\n")
            self.assertIn("#2450", pr.resolve_budget(printed))
            self.assertEqual(pr.resolve_budget("short output"), "short output")

    def test_a_reread_after_a_strike_records_fresh(self):
        with tempfile.TemporaryDirectory() as td:
            led = pr.Ledger(Path(td))
            pr.verdict(led, "P-01", "a surface", False, "the truth", "the actual")
            led.record("note", "P-01", invalidates=led.divergences()[0]["seq"],
                       note="struck")
            pr.verdict(led, "P-01", "a surface", False, "the truth", "the actual")
            self.assertEqual(len(led.divergences()), 2)
            self.assertEqual(len(pr.standing_divergences(led)), 1)

    def test_a_struck_divergence_files_nothing(self):
        with tempfile.TemporaryDirectory() as td:
            led = pr.Ledger(Path(td))
            pr.verdict(led, "P-01", "a surface", False, "the truth", "the actual")
            div = led.divergences()[0]
            self.assertEqual(len(pr.standing_divergences(led)), 1)
            led.record("note", "P-01", invalidates=div["seq"],
                       note="struck: a machinery artifact")
            self.assertEqual(pr.standing_divergences(led), [])

    def test_filing_body_carries_the_five_parts(self):
        probe = pr.BY_ID["P-01"]
        div = pr.divergence_record(probe, "claims-check", "no live claim",
                                   "a live claim stands", probe["tolerance"])
        title, body = pr.filing_body(div, "pass1", 7)
        self.assertIn("H1", title)
        self.assertIn("no live claim", body)
        self.assertIn("a live claim stands", body)
        self.assertIn("seq 7", body)


if __name__ == "__main__":
    unittest.main()
