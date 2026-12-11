import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from tests.helpers import REPO

spec = importlib.util.spec_from_file_location("release_check", REPO / "tools" / "release_check.py")
rc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rc)


class ReleaseCheck(unittest.TestCase):
    def test_secret_patterns(self):
        hits = lambda line: [n for n, rx in rc.SECRETS if rx.search(line)]  # noqa: E731
        self.assertEqual(hits("token = " + "ghp_" + "a" * 36), ["GitHub token"])
        self.assertTrue(hits("-----BEGIN " + "PRIVATE KEY-----"))
        self.assertFalse(hits("ghp_ is a prefix"))

    def test_paths(self):
        for bad in ("/home/someone/x", "C:\\Users\\me", "C:/meshes/crate.obj", "/workspace/x", "x\\AppData\\Roaming"):  # release-check: allow (test sample)
            self.assertTrue(rc.PATHS.search(bad), bad)
        for ok in ("https://github.com/a/b", "res://data/export", "~/.config/depthdriver/host.toml"):
            self.assertFalse(rc.PATHS.search(ok), ok)

    def test_words_hashed_and_camel_case(self):
        hashed = {rc._h("acme quest"), rc._h("zorblax")}
        self.assertEqual(rc.word_hits("the AcmeQuest game", hashed, set()), [f"<hashed word #{rc._h('acme quest')[:8]}>"])
        self.assertTrue(rc.word_hits("ZORBLAX_STUDIO=1", hashed, set()))
        self.assertEqual(rc.word_hits("plain words only", hashed, {"grue"}), [])
        self.assertEqual(rc.word_hits("a grue appears", hashed, {"grue"}), ["grue"])

    def test_workflow_rules(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "w.json"
            path.write_text(json.dumps({"nodes": [
                {"id": 1, "type": "LoadImage", "widgets_values": ["my-photo.png", "image"]},
                {"id": 2, "type": "CLIPTextEncode", "title": "DD:prompt", "widgets_values": ["a castle"]},
                {"id": 3, "type": "SaveImage", "widgets_values": ["C:/out/x"]}]}))  # release-check: allow (test sample)
            bad = []
            rc.check_workflow(path, "workflows/w.json", bad)
            self.assertEqual(len(bad), 3, bad)
            path.write_text(json.dumps({"1": {"class_type": "KSampler"}}))
            bad = []
            rc.check_workflow(path, "workflows/w.json", bad)
            self.assertIn("UI-format", bad[0])

    def test_pictures_only_in_docs_media_and_small(self):
        self.assertEqual(rc.media_problem("docs/media/home.png", 120 * 1024), [])
        self.assertIn("over the 400 KB", rc.media_problem("docs/media/home.png", 500 * 1024)[0])
        self.assertIn("belong in docs/media/", rc.media_problem("depthdriver/templates/art.png", 10)[0])
        # The published demo's fixture pictures live in demo/files/, not docs/media/.
        self.assertEqual(rc.media_problem("demo/files/hero-1.png", 5 * 1024), [])
        self.assertIn("over the 400 KB", rc.media_problem("demo/files/hero-1.png", 500 * 1024)[0])
        # Anywhere else under demo/ is still refused: only demo/files/ is allowed.
        self.assertIn("belong in docs/media/", rc.media_problem("demo/hero-1.png", 10)[0])

    def test_generated_files_must_be_current(self):
        from unittest import mock
        self.assertEqual(rc.stale_generated(), [])
        # The generated file this check still guards is the fixture
        # game's BUILD.md (the roadmap's renders are the GameRight
        # check's to guard — tools/roadmap_check.py — since issue #588
        # retired the in-repo roadmap generator). Mocking the generator
        # must make the staleness bite name that file.
        with mock.patch("depthdriver.core.buildlist.game_markdown", return_value="# changed\n"):
            self.assertIn("BUILD.md is stale", " ".join(rc.stale_generated()))

    def test_demo_must_be_current(self):
        # demo/ is a generated snapshot of the studio's answers (catalog,
        # profiles, build list, scenarios); a stale copy fails here, not
        # silently on the public Pages site.
        self.assertEqual(rc.stale_demo(), [])

    def test_demo_check_ignores_the_machines_own_host_name(self):
        # #666: the comparison build runs under a pinned nameless host
        # file, so a machine whose host.toml carries a [me] name must read
        # the same verdict as CI (nameless) — before the pin, the build
        # inherited the ambient host file, wrote the name into the
        # snapshot's note records (updated_by), and a fresh demo reported
        # stale on exactly the machines people develop on.
        import os
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            named = Path(tmp) / "host.toml"
            named.write_text('[me]\nname = "Some Developer"\n', encoding="utf-8")
            with mock.patch.dict(os.environ, {"DD_HOST_FILE": str(named)}):
                self.assertEqual(rc.stale_demo(), [])

    def test_packages_must_be_listed(self):
        self.assertEqual(rc.stale_packages(), [])

    def test_namespace_package_without_init_is_still_listed(self):
        # PR #32: depthdriver/catalog/ held .py files but no __init__.py, so the old
        # guard (which only looked for __init__.py) missed it and the wheel shipped
        # without bricks.py. A directory with .py files is a package either way.
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "depthdriver" / "ns").mkdir(parents=True)
            (root / "depthdriver" / "__init__.py").write_text("", encoding="utf-8")
            (root / "depthdriver" / "ns" / "mod.py").write_text("x = 1\n", encoding="utf-8")
            (root / "pyproject.toml").write_text(
                "[tool.setuptools]\npackages = [\"depthdriver\"]\n", encoding="utf-8")
            with mock.patch.object(rc, "REPO", root):
                self.assertIn("depthdriver.ns", " ".join(rc.stale_packages()))
            (root / "pyproject.toml").write_text(
                "[tool.setuptools]\npackages = [\"depthdriver\", \"depthdriver.ns\", "
                "\"depthdriver.schemas\", \"depthdriver.workflows\", \"depthdriver.profiles\"]\n",
                encoding="utf-8")
            with mock.patch.object(rc, "REPO", root):
                self.assertEqual(rc.stale_packages(), [])

    def test_dependency_lists_agree(self):
        self.assertEqual(rc.dependency_lists(), [])

    def test_a_drifted_dependency_list_fails(self):
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "requirements.txt").write_text("PyYAML>=6\n", encoding="utf-8")
            (root / "pyproject.toml").write_text(
                '[project]\ndependencies = ["PyYAML>=6", "numpy>=1.24"]\n',
                encoding="utf-8")
            with mock.patch.object(rc, "REPO", root):
                problems = rc.dependency_lists()
        self.assertEqual(len(problems), 1)
        self.assertIn("disagree", problems[0])

    def test_repo_is_clean(self):
        self.assertEqual(rc.main(), 0)


if __name__ == "__main__":
    unittest.main()
