"""Unit tests for tools/message_scan.py — the commit-message scan
for the strings that must not travel in a commit message (issue
#2133). Every refused string in this file is assembled from
fragments, split at different points than the module's own, so the
literal stands nowhere in the guard's tree; the last test class
proves exactly that over the guard's own files."""
import importlib.util
import sys
import unittest
from pathlib import Path

from tests.helpers import REPO

spec = importlib.util.spec_from_file_location("message_scan", REPO / "tools" / "message_scan.py")
ms = importlib.util.module_from_spec(spec)
sys.modules["message_scan"] = ms
spec.loader.exec_module(ms)

# The pieces, split this file's way.
V = "s" + "kip"
C = "c" + "i"
A = "action" + "s"
N = "n" + "o"
F = "check" + "s"
T = "t" + "rue"

BRACKETED = [f"[{V} {C}]", f"[{C} {V}]", f"[{V} {A}]", f"[{A} {V}]", f"[{N} {C}]"]
TRAILER = f"{V}-{F}: {T}"
TERM = "Stanky" + "verse"

BRACKETED_NAME = "CI-skip directive, bracketed form"
TRAILER_NAME = "CI-skip directive, trailer form"
TERM_NAME = "house-private name (the scrubbed term)"


class BracketedForms(unittest.TestCase):
    def test_each_form_is_refused(self):
        for form in BRACKETED:
            hits = ms.scan_message(f"carry the regenerated file {form}")
            self.assertEqual(hits, [BRACKETED_NAME], form)

    def test_case_does_not_matter(self):
        self.assertEqual(ms.scan_message(f"Carry it {BRACKETED[0].upper()}"),
                         [BRACKETED_NAME])
        self.assertEqual(ms.scan_message(f"carry it {BRACKETED[3].title()}"),
                         [BRACKETED_NAME])

    def test_the_form_anywhere_in_the_message_counts(self):
        msg = f"a subject\n\na body that mentions {BRACKETED[1]} in prose\n"
        self.assertEqual(ms.scan_message(msg), [BRACKETED_NAME])


class TrailerForm(unittest.TestCase):
    def test_the_trailer_line_is_refused(self):
        msg = f"a subject\n\nsome body\n\n{TRAILER}\n"
        self.assertEqual(ms.scan_message(msg), [TRAILER_NAME])

    def test_the_untrue_trailer_is_not_a_directive(self):
        msg = f"a subject\n\n{V}-{F}: false\n"
        self.assertEqual(ms.scan_message(msg), [])

    def test_the_trailer_mid_sentence_is_not_a_trailer(self):
        self.assertEqual(ms.scan_message(f"the body says {TRAILER} inline"), [])


class HousePrivateName(unittest.TestCase):
    def test_the_scrubbed_term_is_refused(self):
        self.assertEqual(ms.scan_message(f"notes on the {TERM} audit"),
                         [TERM_NAME])
        self.assertEqual(ms.scan_message(f"the {TERM.upper()} thread"),
                         [TERM_NAME])


class CleanMessages(unittest.TestCase):
    def test_ordinary_prose_passes(self):
        for msg in (
            "fix the flake: do not skip the ci shard on this branch",
            "gate: the [ci] job layout changes",
            "carry the file; the queue may skip a beat",
            f"document the {V} directive class by description only",
            "add a checks trailer to the release notes",
        ):
            self.assertEqual(ms.scan_message(msg), [], msg)

    def test_an_empty_message_passes(self):
        self.assertEqual(ms.scan_message(""), [])


class Redaction(unittest.TestCase):
    def test_a_carrying_subject_is_quotable_only_redacted(self):
        subject = f"carry the regenerated file {BRACKETED[0]}"
        out = ms.redact(subject)
        self.assertNotIn(BRACKETED[0], out)
        self.assertIn(f"<refused: {BRACKETED_NAME}>", out)
        self.assertTrue(out.startswith("carry the regenerated file"))

    def test_redaction_covers_every_class(self):
        self.assertNotIn(TERM, ms.redact(f"the {TERM} audit"))
        out = ms.redact(f"a subject\n\n{TRAILER}\n")
        self.assertNotIn(TRAILER, out)
        self.assertIn(f"<refused: {TRAILER_NAME}>", out)

    def test_clean_text_is_unchanged(self):
        self.assertEqual(ms.redact("an ordinary subject"), "an ordinary subject")


class RegistryShape(unittest.TestCase):
    def test_names_are_unique_and_every_entry_can_match(self):
        names = [entry.name for entry in ms.REGISTRY]
        self.assertEqual(len(names), len(set(names)))
        for entry in ms.REGISTRY:
            self.assertTrue(entry.needles or entry.line_patterns, entry.name)


class TheLiteralStandsNowhere(unittest.TestCase):
    """The guard's own tree carries none of the strings it refuses:
    not the module, not the gate that runs it, not this test file."""

    def test_no_armed_form_in_the_guard_files(self):
        armed = [form.lower() for form in BRACKETED] + [TRAILER.lower(), TERM.lower()]
        for rel in ("tools/message_scan.py", "tools/pre_pr_gate.py",
                    "tests/unit/test_message_scan.py"):
            text = (REPO / rel).read_text(encoding="utf-8").lower()
            for form in armed:
                self.assertNotIn(form, text, f"{rel} carries an armed form")


if __name__ == "__main__":
    unittest.main()
