import importlib.util
import unittest
from pathlib import Path

from tests.helpers import REPO

spec = importlib.util.spec_from_file_location(
    "front_door_check", REPO / "tools" / "front_door_check.py")
fd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fd)


def entry(**overrides):
    base = {
        "id": "a-claim",
        "surface": "README.md",
        "quote": "the thing works",
        "status": "proved",
        "canon": "DD situation 1",
        "proof": "the record",
    }
    base.update(overrides)
    return base


README = """# Front door

## Proved, not promised

- **Machinery:** the thing works, measured on the bench.
- **Still arriving:** the big generation run, judged piece by piece.

## Later

- not in the section
"""

FEATURES = """# Feature tour

| | Feature | State |
|---|---|---|
| 🧪 | The thing itself | works |
| 🖥️ | The scoped thing | works (16 GB measured; others untested) |
"""


class RegistryHygiene(unittest.TestCase):
    def test_a_complete_entry_passes(self):
        self.assertEqual(fd.check_registry([entry()]), [])

    def test_missing_proof_pointer_fails(self):
        problems = fd.check_registry([entry(proof="  ")])
        self.assertTrue(any("'proof'" in p for p in problems), problems)

    def test_status_outside_the_vocabulary_fails(self):
        problems = fd.check_registry([entry(status="demonstrated")])
        self.assertTrue(any("status" in p for p in problems), problems)

    def test_duplicate_ids_fail(self):
        problems = fd.check_registry([entry(), entry()])
        self.assertTrue(any("duplicate" in p for p in problems), problems)


def readme_entries():
    """Entries covering both bullets of the fixture's proved section,
    so a test of one rule is not polluted by another rule's verdict."""
    return [
        entry(id="machinery", quote="the thing works"),
        entry(id="arriving", quote="the big generation run",
              status="arriving"),
    ]


class Presence(unittest.TestCase):
    def test_registered_wording_present_passes(self):
        problems = fd.check_claims(readme_entries(), {"README.md": README}, {})
        self.assertEqual(problems, [])

    def test_strengthened_copy_fails(self):
        drifted = README.replace("the thing works", "the thing is demonstrated")
        problems = fd.check_claims(readme_entries(), {"README.md": drifted}, {})
        self.assertTrue(any("not on README.md" in p for p in problems), problems)

    def test_matching_survives_wraps_and_emphasis(self):
        wrapped = README.replace(
            "the thing works, measured", "the thing\nworks, **measured**")
        problems = fd.check_claims(readme_entries(), {"README.md": wrapped}, {})
        self.assertEqual(problems, [])


class Figures(unittest.TestCase):
    def fig_entry(self):
        return entry(
            id="suite-size", quote="live smoke cases",
            figure={"pattern": r"(\d+) live smoke cases",
                    "derive": "smoke-cases"})

    def test_figure_agreeing_with_the_derivation_passes(self):
        text = README + "\n103 live smoke cases in the suite.\n"
        problems = fd.check_claims(
            readme_entries() + [self.fig_entry()],
            {"README.md": text}, {"smoke-cases": (103,)})
        self.assertEqual(problems, [])

    def test_stale_figure_fails(self):
        text = README + "\n99 live smoke cases in the suite.\n"
        problems = fd.check_claims(
            readme_entries() + [self.fig_entry()],
            {"README.md": text}, {"smoke-cases": (103,)})
        self.assertTrue(any("drifted" in p for p in problems), problems)


class FeatureTour(unittest.TestCase):
    def entries(self):
        return [
            entry(id="the-thing", surface="docs/FEATURES.md",
                  quote="The thing itself"),
            entry(id="the-scoped", surface="docs/FEATURES.md",
                  quote="The scoped thing", status="scoped"),
        ]

    def test_rows_registered_and_states_agree_passes(self):
        problems = fd.check_claims(
            self.entries(), {"docs/FEATURES.md": FEATURES}, {})
        self.assertEqual(problems, [])

    def test_unregistered_row_fails(self):
        bigger = FEATURES + "| 🎨 | A brand new claim | works |\n"
        problems = fd.check_claims(
            self.entries(), {"docs/FEATURES.md": bigger}, {})
        self.assertTrue(any("not in the registry" in p for p in problems),
                        problems)

    def test_plain_works_on_a_scoped_claim_fails(self):
        entries = self.entries()
        entries[0] = entry(id="the-thing", surface="docs/FEATURES.md",
                           quote="The thing itself", status="arriving")
        problems = fd.check_claims(
            entries, {"docs/FEATURES.md": FEATURES}, {})
        self.assertTrue(any("plain 'works'" in p for p in problems), problems)

    def test_qualified_state_on_a_proved_claim_fails(self):
        entries = self.entries()
        entries[1] = entry(id="the-scoped", surface="docs/FEATURES.md",
                           quote="The scoped thing", status="proved")
        problems = fd.check_claims(
            entries, {"docs/FEATURES.md": FEATURES}, {})
        self.assertTrue(any("not 'scoped'" in p for p in problems), problems)


class ProvedSection(unittest.TestCase):
    def test_every_bullet_registered_passes(self):
        entries = [
            entry(id="machinery", quote="the thing works, measured on the bench"),
            entry(id="arriving", quote="the big generation run",
                  status="arriving"),
        ]
        problems = fd.check_claims(entries, {"README.md": README}, {})
        self.assertEqual(problems, [])

    def test_unregistered_bullet_fails(self):
        text = README.replace(
            "- **Still arriving:**",
            "- **A fresh claim:** something never registered.\n- **Still arriving:**")
        entries = [entry(id="machinery",
                         quote="the thing works, measured on the bench"),
                   entry(id="arriving", quote="the big generation run",
                         status="arriving")]
        problems = fd.check_claims(entries, {"README.md": text}, {})
        self.assertTrue(any("no registered claim" in p for p in problems),
                        problems)

    def test_arriving_without_the_label_fails(self):
        text = README.replace("**Still arriving:**", "**Generation:**")
        entries = [
            entry(id="machinery", quote="the thing works, measured on the bench"),
            entry(id="arriving", quote="the big generation run",
                  status="arriving"),
        ]
        problems = fd.check_claims(entries, {"README.md": text}, {})
        self.assertTrue(any("arriving label" in p for p in problems), problems)

    def test_missing_section_fails(self):
        text = README.replace("## Proved, not promised", "## Claims")
        problems = fd.check_claims([entry()], {"README.md": text}, {})
        self.assertTrue(any("section is missing" in p for p in problems),
                        problems)


class TheRealRegistry(unittest.TestCase):
    """The registry as committed must be well-formed — the guard's own
    input is part of what the guard vouches for."""

    def test_registry_is_well_formed(self):
        entries = fd.load_registry(Path(REPO) / "design" / "front-door-claims.yaml")
        self.assertEqual(fd.check_registry(entries), [])
        self.assertGreater(len(entries), 40)


if __name__ == "__main__":
    unittest.main()
