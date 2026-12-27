"""tools/declared_extras.py — the declared conditional sets, derived
and judged (issue #2946).

The population derives from pyproject.toml's declaration, never a
list kept beside it; the studio set's starlette line is the
specimen's cure pinned (the product imports starlette directly, so
the declaration carries it — it no longer rides in under fastapi).
The ambient-environment reads (an installed set's check, the
completeness verdict) premise the suite environment's standing
installs — the repo venv and the CI test env both carry the cv set —
and skip where that premise does not stand, naming it.
"""
from __future__ import annotations

import importlib.metadata
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import declared_extras as dx  # noqa: E402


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


@unittest.skipUnless(_installed("opencv-python-headless"),
                     "the cv set does not stand installed in this env")
class CompletenessTests(unittest.TestCase):
    def test_the_declaration_covers_the_product(self):
        # The prove guard's verdict on the standing tree: every
        # conditional import carries a declared dep.
        self.assertEqual(dx.completeness(), [])


if __name__ == "__main__":
    unittest.main()
