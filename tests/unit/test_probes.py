"""tools/probes.py — the prover's own mechanics, fixture-tested before
any real injection (DD #2354's settled form: the sandbox falsifies the
suite, never the chain). Each test here is the sole proof of a piece of
the harness whose failure would file a false divergence or lose a true
one: the ledger's append-only order, the window refusal, the surface
parsers, and the divergence filing shape."""
import importlib.util
import json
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


class ClaimsParseTests(unittest.TestCase):
    def test_bot_state_reads_the_latest_act(self):
        # The bot's state is its ledger now (#2532): the binding
        # comments themselves, read through the bot's own latest_act.
        claims = pr.load_claims_module()
        vira = {"login": "ViraXVespa", "type": "User"}
        comments = [
            {"body": "/claim\nAgent: probe\nAddress: claims\nDate: 2026-12-18", "user": vira},
            {"body": "/release\nAgent: probe", "user": vira},
        ]
        state = pr.bot_state(comments, claims)
        self.assertEqual(state["marker"], "release")
        self.assertEqual(state["holder"], "ViraXVespa")
        self.assertEqual(pr.bot_state(comments[:1], claims), {"marker": "claim", "holder": "ViraXVespa"})
        self.assertEqual(pr.bot_state([], claims), {"marker": None, "holder": None})

    def test_claims_check_live_and_released_lines(self):
        text = ("DepthDriver #999: held by probe (DD #2354 P-01 claims probe) "
                "(row probe) since 2026-12-18 — live, last activity 2026-12-18T13:00:00Z.\n"
                "DepthDriver #999: probe (DD #2354 P-01 claims probe)'s claim "
                "(row probe), claimed 2026-12-18 — released 2026-12-18T13:20:00Z, "
                "the issue back in the pool.\n")
        agent = "probe (DD #2354 P-01 claims probe)"
        self.assertTrue(pr.claims_check_live(text, 999, agent))
        self.assertTrue(pr.claims_check_released(text, 999, agent))
        self.assertFalse(pr.claims_check_live(text, 998, agent))


class PacketParseTests(unittest.TestCase):
    PACKET = {
        "claims": {"repos": [{"repo": "ViraXVespa/DepthDriver", "issues": [
            {"issue": 999, "verdict": "read",
             "claims": [{"agent": "probe", "released": "2026-12-18T13:20:00Z"}]},
            {"issue": 998, "verdict": "read", "claims": [{"agent": "someone"}]},
        ]}]},
        "repos": [{"repo": "ViraXVespa/DepthDriver",
                   "issues": {"new": [{"number": 999, "title": "probe"}],
                              "remaining_open": 190},
                   "prs": {"open": [{"number": 77}], "open_count": 7}}],
    }

    def test_packet_claims_entry_and_liveness(self):
        entry = pr.packet_claims_entry(self.PACKET, "ViraXVespa/DepthDriver", 999)
        self.assertFalse(any(pr.claim_is_live(c) for c in entry["claims"]))
        entry = pr.packet_claims_entry(self.PACKET, "ViraXVespa/DepthDriver", 998)
        self.assertTrue(any(pr.claim_is_live(c) for c in entry["claims"]))
        self.assertIsNone(pr.packet_claims_entry(self.PACKET, "ViraXVespa/DepthDriver", 997))

    def test_packet_items_and_counts(self):
        self.assertTrue(pr.packet_has_new_issue(self.PACKET, "ViraXVespa/DepthDriver", 999))
        self.assertFalse(pr.packet_has_new_issue(self.PACKET, "ViraXVespa/DepthDriver", 996))
        self.assertTrue(pr.packet_has_open_pr(self.PACKET, "ViraXVespa/DepthDriver", 77))
        self.assertEqual(pr.packet_counts(self.PACKET, "ViraXVespa/DepthDriver"), (190, 7))


class SurfaceParseTests(unittest.TestCase):
    def test_watcher_stamp_takes_the_last_announcement(self):
        log = ("smoke watch: my code is from checkout aaaa11111111 - if that checkout moves\n"
               "smoke watch: my code is from checkout bbbb22222222 - if that checkout moves\n")
        self.assertEqual(pr.watcher_stamp(log), "bbbb22222222")
        self.assertIsNone(pr.watcher_stamp("nothing announced"))

    def test_find_entry_searches_nested_lists(self):
        state = {"staged": [{"id": "e1", "status": "staged"}],
                 "condition_holds": [{"entry": {"id": "e2"}}]}
        self.assertEqual(pr.find_entry(state, "e1")["status"], "staged")
        self.assertIsNone(pr.find_entry(state, "e3"))

    def test_verify_checks_reads_the_result_line(self):
        out = "PR verify: ...\nRESULT FAIL runs=2 checks=red mergeability=unread\n"
        self.assertEqual(pr.verify_checks(out), "red")
        out = "RESULT PASS runs=2 checks=green state=landed\n"
        self.assertEqual(pr.verify_checks(out), "green")
        self.assertIsNone(pr.verify_checks("no result line"))

    def test_record_contains_reports_only_the_missing(self):
        self.assertEqual(pr.record_contains("a 47 b", ["47", "x9"]), ["x9"])
        self.assertEqual(pr.record_contains("a 47 b x9", ["47", "x9"]), [])


class ReportShapeTests(unittest.TestCase):
    REPORT = ("-- DepthDriver --\nNew Issue - 1\nIssues Closed - 2\n"
              "Remaining Issues - 175\nPRs Merged - 3\nRoadmap Progress - 0%\n\n"
              "-- GameRight --\nNew Issue - 0\nIssues Closed - 0\n"
              "Remaining Issues - 22\nPRs Merged - 0\n")

    def test_the_repo_block_figures_parse(self):
        self.assertEqual(pr.report_repo_figures(self.REPORT, "DepthDriver"),
                         {"new": 1, "closed": 2, "remaining": 175, "merged": 3})
        self.assertIsNone(pr.report_repo_figures(self.REPORT, "NoSuchRepo"))

    def test_the_claims_reading_of_one_claim(self):
        text = ("Claims check: probe (DD #2354 P-01 claims probe)'s claim on "
                "DepthDriver #2450 (row probe, claimed 2026-12-18) was released "
                "(2026-12-18T13:42:04Z) — the issue stands back in the pool.")
        self.assertEqual(pr.report_claims_reading(
            text, 2450, "probe (DD #2354 P-01 claims probe)"), "released")
        self.assertIsNone(pr.report_claims_reading(text, 9999, "probe"))


class FeederShapeTests(unittest.TestCase):
    def test_the_state_files_id_list_and_condition_holds(self):
        state = {"staged": ["20260101-000000-other-x", "ENTRY1"],
                 "condition_holds": [{"entry": "ENTRY1", "state": "held"}]}
        self.assertEqual(pr.feeder_entry_reading(state, "ENTRY1"), (True, "held"))
        self.assertEqual(pr.feeder_entry_reading(state, "20260101-000000-other-x"),
                         (True, "staged"))
        self.assertEqual(pr.feeder_entry_reading(state, "ABSENT"), (False, None))

    def test_the_client_reads_standing_is_the_bracketed_word(self):
        text = ("ENTRY1  [staged]  p3  a title\n"
                "ENTRY2  [withdrawn]  p1  another\n")
        self.assertEqual(pr.client_entry_status(text, "ENTRY1"), "staged")
        self.assertEqual(pr.client_entry_status(text, "ENTRY2"), "withdrawn")
        self.assertIsNone(pr.client_entry_status(text, "ABSENT"))


class HostReadTests(unittest.TestCase):
    def test_the_host_path_stands_quoted_in_the_powershell(self):
        cmd = pr.ps_command(pr.FEEDER_STATE)
        self.assertTrue(cmd.startswith('Get-Content "$env:USERPROFILE'))
        self.assertTrue(cmd.endswith('" -Raw'))
        tailed = pr.ps_command(pr.WATCHER_LOG, tail=400)
        self.assertIn('" -Tail 400', tailed)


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
