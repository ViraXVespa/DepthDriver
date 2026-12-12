"""tools/build_app.py: the dependency currency proof behind --check.

The freshness guard's verdict is only about the locked build when the
tree it builds with is the locked install. These tests pin the proof:
npm's install record (node_modules/.package-lock.json) against the
committed package-lock.json, on fixture trees — no Node needed.
"""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.helpers import REPO, cleanup

spec = importlib.util.spec_from_file_location("build_app", REPO / "tools" / "build_app.py")
ba = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ba)

MACHINE = ("linux", "x64")

ROOT = {"name": "app", "version": "0.0.0", "dependencies": {"a": "1.0.0"}}
PKG_A = {"version": "1.0.0", "resolved": "https://example/a.tgz", "integrity": "sha512-a"}
BINDING_OTHER = {"version": "2.0.0", "os": ["darwin"], "cpu": ["arm64"], "optional": True}
BINDING_HERE = {"version": "2.0.0", "os": ["linux"], "cpu": ["x64"], "optional": True}


_SEQ = [0]


def write_tree(root: Path, lock_packages: dict, installed_packages: dict | None) -> Path:
    _SEQ[0] += 1
    app = root / f"app{_SEQ[0]}"
    app.mkdir(parents=True)
    (app / "package-lock.json").write_text(
        json.dumps({"lockfileVersion": 3, "packages": lock_packages}), encoding="utf-8")
    if installed_packages is not None:
        modules = app / "node_modules"
        modules.mkdir()
        (modules / ".package-lock.json").write_text(
            json.dumps({"lockfileVersion": 3, "packages": installed_packages}),
            encoding="utf-8")
    return app


class DepsCurrent(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dd-build-app-"))
        self.addCleanup(cleanup, self.tmp)

    def current(self, lock, installed):
        return ba.deps_current(write_tree(self.tmp, lock, installed), MACHINE)

    def test_the_recorded_install_is_current(self):
        lock = {"": ROOT, "node_modules/a": PKG_A, "node_modules/binding": BINDING_OTHER}
        self.assertTrue(self.current(lock, {"node_modules/a": PKG_A}))

    def test_a_package_for_this_machine_is_owed(self):
        lock = {"": ROOT, "node_modules/a": PKG_A, "node_modules/binding": BINDING_HERE}
        self.assertFalse(self.current(lock, {"node_modules/a": PKG_A}))
        self.assertTrue(self.current(
            lock, {"node_modules/a": PKG_A, "node_modules/binding": BINDING_HERE}))

    def test_a_drifted_version_is_stale(self):
        lock = {"": ROOT, "node_modules/a": PKG_A}
        older = {"node_modules/a": {**PKG_A, "version": "0.9.0"}}
        self.assertFalse(self.current(lock, older))

    def test_a_package_added_to_the_lock_is_stale(self):
        lock = {"": ROOT, "node_modules/a": PKG_A, "node_modules/b": {"version": "3.0.0"}}
        self.assertFalse(self.current(lock, {"node_modules/a": PKG_A}))

    def test_a_package_removed_from_the_lock_is_stale(self):
        lock = {"": ROOT, "node_modules/a": PKG_A}
        installed = {"node_modules/a": PKG_A, "node_modules/b": {"version": "3.0.0"}}
        self.assertFalse(self.current(lock, installed))

    def test_no_install_record_proves_nothing(self):
        lock = {"": ROOT, "node_modules/a": PKG_A}
        self.assertFalse(self.current(lock, None))

    def test_an_unreadable_record_proves_nothing(self):
        app = write_tree(self.tmp, {"": ROOT, "node_modules/a": PKG_A}, {"node_modules/a": PKG_A})
        (app / "node_modules" / ".package-lock.json").write_text("{not json", encoding="utf-8")
        self.assertFalse(ba.deps_current(app, MACHINE))


class EnsureDeps(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dd-build-app-"))
        self.addCleanup(cleanup, self.tmp)

    def run_ensure(self, app: Path) -> list:
        calls = []

        def fake_run(cmd, cwd):
            calls.append(cmd)
            return 0

        with mock.patch.object(ba, "APP", app), mock.patch.object(ba, "run", fake_run):
            self.assertEqual(ba.ensure_deps("npm"), 0)
        return calls

    def test_a_current_tree_is_not_reinstalled(self):
        app = write_tree(self.tmp, {"": ROOT, "node_modules/a": PKG_A},
                         {"node_modules/a": PKG_A})
        with mock.patch.object(ba, "_machine", return_value=MACHINE):
            self.assertEqual(self.run_ensure(app), [])

    def test_a_stale_tree_is_reinstalled_from_the_lock(self):
        app = write_tree(self.tmp, {"": ROOT, "node_modules/a": PKG_A},
                         {"node_modules/a": {**PKG_A, "version": "0.9.0"}})
        calls = self.run_ensure(app)
        self.assertEqual(len(calls), 1)
        self.assertIn("ci", calls[0])


if __name__ == "__main__":
    unittest.main()
