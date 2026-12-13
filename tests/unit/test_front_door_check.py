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
        "status": "proved",
        "canon": "DD situation 1",
        "proof": "the record",
    }
    base.update(overrides)
    return base


README = """# Front door

## Proved, not promised

- <!-- claim: machinery --> **Machinery:** the thing works, measured on the bench.
- <!-- claim: arriving --> **Still arriving:** the big generation run, judged piece by piece.

## Later

- not in the section
"""

FEATURES = """# Feature tour

| | Feature | State |
|---|---|---|
| 🧪 | <!-- claim: the-thing --> The thing itself | works |
| 🖥️ | <!-- claim: the-scoped --> The scoped thing | works (16 GB measured; others untested) |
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

    def test_stored_wording_fails(self):
        """The registry is not a second copy of the copy: an entry
        carrying a quote rebuilds the lock #1887 removed."""
        problems = fd.check_registry([entry(quote="the thing works")])
        self.assertTrue(any("no longer stores" in p for p in problems),
                        problems)

    def test_arriving_without_a_hedge_fails(self):
        problems = fd.check_registry([entry(status="arriving")])
        self.assertTrue(any("'hedge'" in p for p in problems), problems)

    def test_scoped_without_a_scope_fails(self):
        problems = fd.check_registry([entry(status="scoped")])
        self.assertTrue(any("'scope'" in p for p in problems), problems)


def readme_entries():
    """Entries covering both bullets of the fixture's proved section,
    so a test of one rule is not polluted by another rule's verdict."""
    return [
        entry(id="machinery"),
        entry(id="arriving", status="arriving", hedge="arriving"),
    ]


class Registration(unittest.TestCase):
    def test_marked_claims_pass(self):
        problems = fd.check_claims(readme_entries(), {"README.md": README}, {})
        self.assertEqual(problems, [])

    def test_reworded_claim_still_passes(self):
        """The copy is a baseline, not a lock: with the markers in
        place and the statuses honest, the wording may change freely
        (#1887 — the Author's ruling)."""
        reworded = (README
                    .replace("the thing works, measured on the bench",
                             "the machinery is demonstrated, in full, today")
                    .replace("the big generation run, judged piece by piece",
                             "the large generation phase, assessed run by run"))
        problems = fd.check_claims(
            readme_entries(), {"README.md": reworded}, {})
        self.assertEqual(problems, [])

    def test_registered_claim_without_a_marker_fails(self):
        unmarked = README.replace("<!-- claim: machinery --> ", "")
        problems = fd.check_claims(
            readme_entries(), {"README.md": unmarked}, {})
        self.assertTrue(any("not marked" in p for p in problems), problems)

    def test_marker_for_an_unregistered_claim_fails(self):
        ghosted = README.replace(
            "## Later", "<!-- claim: ghost -->\n\n## Later")
        problems = fd.check_claims(
            readme_entries(), {"README.md": ghosted}, {})
        self.assertTrue(any("not in the registry" in p for p in problems),
                        problems)

    def test_marker_on_the_wrong_surface_fails(self):
        entries = readme_entries() + [
            entry(id="the-thing", surface="docs/FEATURES.md"),
            entry(id="the-scoped", surface="docs/FEATURES.md",
                  status="scoped"),
        ]
        strayed = FEATURES + "\n<!-- claim: machinery -->\n"
        problems = fd.check_claims(
            entries, {"README.md": README, "docs/FEATURES.md": strayed}, {})
        self.assertTrue(
            any("marked on docs/FEATURES.md" in p for p in problems),
            problems)

    def test_duplicate_marker_fails(self):
        doubled = README.replace(
            "<!-- claim: machinery -->",
            "<!-- claim: machinery --> <!-- claim: machinery -->")
        problems = fd.check_claims(
            readme_entries(), {"README.md": doubled}, {})
        self.assertTrue(any("marked 2 times" in p for p in problems),
                        problems)


class Figures(unittest.TestCase):
    def fig_entry(self):
        return entry(
            id="suite-size",
            figure={"pattern": r"(\d+) live smoke cases",
                    "derive": "smoke-cases"})

    def test_figure_agreeing_with_the_derivation_passes(self):
        text = README + "\n<!-- claim: suite-size --> 103 live smoke cases in the suite.\n"
        problems = fd.check_claims(
            readme_entries() + [self.fig_entry()],
            {"README.md": text}, {"smoke-cases": (103,)})
        self.assertEqual(problems, [])

    def test_stale_figure_fails(self):
        text = README + "\n<!-- claim: suite-size --> 99 live smoke cases in the suite.\n"
        problems = fd.check_claims(
            readme_entries() + [self.fig_entry()],
            {"README.md": text}, {"smoke-cases": (103,)})
        self.assertTrue(any("drifted" in p for p in problems), problems)


class FeatureTour(unittest.TestCase):
    def entries(self):
        return [
            entry(id="the-thing", surface="docs/FEATURES.md"),
            entry(id="the-scoped", surface="docs/FEATURES.md",
                  status="scoped", scope="16 GB"),
        ]

    def test_rows_marked_and_states_agree_passes(self):
        problems = fd.check_claims(
            self.entries(), {"docs/FEATURES.md": FEATURES}, {})
        self.assertEqual(problems, [])

    def test_unmarked_row_fails(self):
        bigger = FEATURES + "| 🎨 | A brand new claim | works |\n"
        problems = fd.check_claims(
            self.entries(), {"docs/FEATURES.md": bigger}, {})
        self.assertTrue(any("no claim marker" in p for p in problems),
                        problems)

    def test_plain_works_on_an_arriving_claim_fails(self):
        """A surface overstating a claim's proof: the tour states
        plain 'works' for a claim the registry holds as arriving."""
        entries = self.entries()
        entries[0] = entry(id="the-thing", surface="docs/FEATURES.md",
                           status="arriving")
        problems = fd.check_claims(
            entries, {"docs/FEATURES.md": FEATURES}, {})
        self.assertTrue(any("plain 'works'" in p for p in problems),
                        problems)

    def test_qualified_state_on_a_proved_claim_fails(self):
        entries = self.entries()
        entries[1] = entry(id="the-scoped", surface="docs/FEATURES.md",
                           status="proved")
        problems = fd.check_claims(
            entries, {"docs/FEATURES.md": FEATURES}, {})
        self.assertTrue(any("not 'scoped'" in p for p in problems), problems)


class ProvedSection(unittest.TestCase):
    def test_every_bullet_marked_passes(self):
        problems = fd.check_claims(
            readme_entries(), {"README.md": README}, {})
        self.assertEqual(problems, [])

    def test_unmarked_bullet_fails(self):
        text = README.replace(
            "- <!-- claim: arriving -->",
            "- **A fresh claim:** something never registered.\n"
            "- <!-- claim: arriving -->")
        problems = fd.check_claims(
            readme_entries(), {"README.md": text}, {})
        self.assertTrue(any("no claim marker" in p for p in problems),
                        problems)

    def test_arriving_without_the_label_fails(self):
        """A surface overstating a claim's proof: an arriving claim
        in the proved section whose bullet drops the arriving label."""
        text = README.replace("**Still arriving:**", "**Generation:**")
        problems = fd.check_claims(
            readme_entries(), {"README.md": text}, {})
        self.assertTrue(any("arriving label" in p for p in problems),
                        problems)

    def test_missing_section_fails(self):
        text = README.replace("## Proved, not promised", "## Claims")
        problems = fd.check_claims([entry(id="machinery")],
                                   {"README.md": text}, {})
        self.assertTrue(any("section is missing" in p for p in problems),
                        problems)


class HedgesAndScopes(unittest.TestCase):
    """The qualification is part of the proof status: an arriving
    claim's passage carries its hedge, a scoped claim's passage its
    scope — rewording around the qualification is free, dropping it
    presents the claim as more than its registered status."""

    SECTION = ("\n## Proved, not promised\n\n"
               "- <!-- claim: machinery --> **Machinery:** the thing "
               "works.\n")

    def readme(self, paragraph):
        return "# Front door\n\n" + paragraph + self.SECTION

    def test_arriving_hedge_carried_passes(self):
        text = self.readme(
            "<!-- claim: gen --> Generation is built in; it is the "
            "arriving proof, not the premise.\n")
        entries = [entry(id="gen", status="arriving", hedge="arriving"),
                   entry(id="machinery")]
        problems = fd.check_claims(entries, {"README.md": text}, {})
        self.assertEqual(problems, [])

    def test_arriving_hedge_reworded_but_carried_passes(self):
        text = self.readme(
            "<!-- claim: gen --> The generation phase is still "
            "arriving, however the sentence is phrased.\n")
        entries = [entry(id="gen", status="arriving", hedge="arriving"),
                   entry(id="machinery")]
        problems = fd.check_claims(entries, {"README.md": text}, {})
        self.assertEqual(problems, [])

    def test_arriving_hedge_dropped_fails(self):
        text = self.readme(
            "<!-- claim: gen --> Generation is built in; it is the "
            "finished proof, demonstrated today.\n")
        entries = [entry(id="gen", status="arriving", hedge="arriving"),
                   entry(id="machinery")]
        problems = fd.check_claims(entries, {"README.md": text}, {})
        self.assertTrue(any("registered hedge" in p for p in problems),
                        problems)

    def test_scoped_scope_carried_passes(self):
        text = self.readme(
            "<!-- claim: pipe --> A full pipeline, proved end to end "
            "for Godot.\n")
        entries = [entry(id="pipe", status="scoped", scope="Godot"),
                   entry(id="machinery")]
        problems = fd.check_claims(entries, {"README.md": text}, {})
        self.assertEqual(problems, [])

    def test_scoped_scope_dropped_fails(self):
        text = self.readme(
            "<!-- claim: pipe --> A full pipeline, proved end to end "
            "for every engine.\n")
        entries = [entry(id="pipe", status="scoped", scope="Godot"),
                   entry(id="machinery")]
        problems = fd.check_claims(entries, {"README.md": text}, {})
        self.assertTrue(any("registered scope" in p for p in problems),
                        problems)

    def test_another_passages_hedge_does_not_cover(self):
        """The hedge must stand in the claim's own passage: a
        neighbouring block carrying the word does not qualify it."""
        text = self.readme(
            "An arriving note in an unrelated block.\n\n"
            "<!-- claim: gen --> Generation is the finished proof, "
            "demonstrated today.\n")
        entries = [entry(id="gen", status="arriving", hedge="arriving"),
                   entry(id="machinery")]
        problems = fd.check_claims(entries, {"README.md": text}, {})
        self.assertTrue(any("registered hedge" in p for p in problems),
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
