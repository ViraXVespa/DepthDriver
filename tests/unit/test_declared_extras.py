"""tools/declared_extras.py — the declared conditional sets, derived
and judged (issue #2946).

The population derives from pyproject.toml's declaration, never a
list kept beside it; the studio set's starlette line is the
specimen's cure pinned (the product imports starlette directly, so
the declaration carries it — it no longer rides in under fastapi).
The completeness verdict judges the declaration, not the judging
environment's installed set (issue #2990): a distribution that does
not stand installed answers from the declaration's own module
mapping, and the mapping is verified against installed metadata
wherever the metadata stands to be read — so the verdict stands in
any environment, and the completeness test below carries no
environment premise.
"""
from __future__ import annotations

import importlib.metadata
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import declared_extras as dx  # noqa: E402
import declared_loads as dl  # noqa: E402


def _installed(name: str) -> bool:
    try:
        importlib.metadata.distribution(name)
        return True
    except importlib.metadata.PackageNotFoundError:
        return False


class DeclarationTests(unittest.TestCase):
    def test_the_sets_derive_from_the_declaration(self):
        core, extras = dx.declaration()
        self.assertEqual(set(extras), {"cv", "studio", "e2e"})
        self.assertEqual(extras["cv"], ["opencv-python-headless"])
        self.assertEqual(extras["e2e"], ["playwright"])
        self.assertIn("PyYAML", core)
        self.assertIn("numpy", core)

    def test_studio_declares_what_the_product_imports_directly(self):
        # The #2946 specimen's cure: starlette stands declared in the
        # set that names its surface, not ridden in transitively.
        _, extras = dx.declaration()
        self.assertIn("starlette", extras["studio"])
        self.assertIn("websockets", extras["studio"])

    def test_requirement_names_parse(self):
        self.assertEqual(dx._dist_name("opencv-python-headless>=4.8"),
                         "opencv-python-headless")
        self.assertEqual(dx._dist_name("playwright==1.65.3"), "playwright")
        self.assertEqual(dx._dist_name("uvicorn[standard]>=0.29"), "uvicorn")


class ImportNameTests(unittest.TestCase):
    def test_installed_metadata_names_the_modules(self):
        self.assertEqual(dx.import_names("PyYAML"), {"yaml", "_yaml"})
        self.assertIn("PIL", dx.import_names("Pillow"))

    def test_an_uninstalled_distribution_answers_by_its_normalised_name(self):
        self.assertEqual(dx.import_names("no-such-dist-2946"),
                         {"no_such_dist_2946"})

    def test_an_uninstalled_mapped_distribution_answers_by_the_table(self):
        # Issue #2990: with no metadata to read, the declaration's
        # own mapping answers — cv2 is carried by the cv set's
        # declaration in any environment, not only where the set
        # stands installed.
        absent = mock.Mock(
            side_effect=importlib.metadata.PackageNotFoundError("absent"))
        with mock.patch.object(importlib.metadata, "distribution", absent):
            self.assertEqual(dx.import_names("opencv-python-headless"),
                             {"cv2"})
            self.assertEqual(dx.import_names("PyYAML"), {"yaml", "_yaml"})
            self.assertEqual(dx.import_names("Pillow"), {"PIL"})


class DeclaredModulesTests(unittest.TestCase):
    def test_the_table_names_exactly_the_unanswerable_distributions(self):
        table = dl.declared_modules()
        self.assertEqual(set(table), {"pyyaml", "pillow",
                                      "opencv-python-headless"})
        self.assertEqual(table["opencv-python-headless"], {"cv2"})
        self.assertEqual(table["pyyaml"], {"yaml", "_yaml"})
        self.assertEqual(table["pillow"], {"PIL"})


class CheckSetTests(unittest.TestCase):
    def test_an_undeclared_set_is_named(self):
        problems = dx.check_set("no-such-set")
        self.assertEqual(len(problems), 1)
        self.assertIn("no such set stands declared", problems[0])

    @unittest.skipUnless(_installed("opencv-python-headless"),
                         "the cv set does not stand installed in this env")
    def test_the_cv_set_loads(self):
        self.assertEqual(dx.check_set("cv"), [])


class SuiteDerivationTests(unittest.TestCase):
    def test_studio_suites_carry_the_studio_surface(self):
        self.assertIn("tests.unit.test_studio", dx.suites_for("studio"))

    def test_cv_suites_carry_the_cv_surfaces(self):
        suites = dx.suites_for("cv")
        self.assertIn("tests.unit.test_meshset", suites)
        self.assertIn("tests.unit.test_practice_shapes", suites)

    def test_a_suite_whose_hard_loads_cross_sets_stands_in_no_leg(self):
        # The proportion suite is a cv suite by the importer scan,
        # but it borrows the studio suite's figure helper and so
        # hard-loads the studio's server: no single-set leg carries
        # it; the full
        # suite, whose environment carries every set, does.
        self.assertNotIn("tests.unit.test_proportion", dx.suites_for("cv"))
        self.assertNotIn("tests.unit.test_proportion", dx.suites_for("studio"))

    def test_e2e_has_no_unit_suites(self):
        # Its exercising suites are the e2e jobs' scripts, not unit
        # modules — the derivation says so with an empty answer.
        self.assertEqual(dx.suites_for("e2e"), set())


class TerrainAgreementTests(unittest.TestCase):
    """The classifier's extras terrains name the legs' suites
    (issue #3126): design/affected.yaml's extras section carries
    each gated set's suite files as exact paths, and they are
    exactly the files of the suites the derivation above selects
    for the set — a suite joining or leaving a set without its
    terrain line, or the reverse, fails here, on the change that
    makes it. The selector's own pins for the terrains' rules
    stand in tests/unit/test_affected_tests.py."""

    def test_the_declared_terrains_name_the_derivations_suites(self):
        import affected_tests as at
        for extra in ("cv", "studio"):
            declared = {p for p in at.EXTRA_TERRAINS[extra]
                        if p.startswith("tests/unit/")}
            derived = {"tests/unit/" + module.rsplit(".", 1)[1] + ".py"
                       for module in dx.suites_for(extra)}
            self.assertEqual(declared, derived, extra)


class CompletenessTests(unittest.TestCase):
    def test_the_declaration_covers_the_product(self):
        # The prove guard's verdict on the standing tree: every
        # conditional import carries a declared dep. No environment
        # premise stands on this test (issue #2990): the verdict
        # judges the declaration in any environment.
        self.assertEqual(dx.completeness(), [])

    def test_an_import_no_declared_dep_carries_is_named(self):
        # The guard is not weakened by the mapping: an import no
        # declared dep carries still reads as a problem, by name.
        specimen = {dx.REPO / "depthdriver" / "drivers" / "proportion.py"}
        with mock.patch.object(dx, "_product_imports",
                               return_value={"no_such_module_2990": specimen}):
            problems = dx.completeness()
        self.assertTrue(any(p.startswith("no_such_module_2990:")
                            for p in problems), problems)

    def test_a_table_entry_the_metadata_contradicts_is_named(self):
        real = dl._installed_modules

        def lying(name):
            if name == "opencv-python-headless":
                return {"cv2", "cv3"}
            return real(name)

        with mock.patch.object(dx, "_installed_modules", lying):
            problems = dx.completeness()
        self.assertTrue(any(p.startswith("opencv-python-headless:")
                            and "declared-modules table" in p
                            for p in problems), problems)

    def test_a_missing_table_entry_is_named_where_metadata_stands(self):
        real = dl._installed_modules
        with mock.patch.object(dx, "declared_modules", return_value={}), \
                mock.patch.object(dx, "_installed_modules",
                                  lambda name: {"cv2"}
                                  if name == "opencv-python-headless"
                                  else real(name)):
            problems = dx.completeness()
        self.assertTrue(any(p.startswith("opencv-python-headless:")
                            and "declared-modules" in p
                            for p in problems), problems)


if __name__ == "__main__":
    unittest.main()
