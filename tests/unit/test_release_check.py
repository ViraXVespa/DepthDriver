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

    def test_generated_files_must_be_current(self):
        from unittest import mock
        self.assertEqual(rc.stale_generated(), [])
        with mock.patch("depthdriver.core.buildlist.roadmap_markdown", return_value="# changed\n"):
            self.assertIn("ROADMAP.md is stale", " ".join(rc.stale_generated()))

    def test_packages_must_be_listed(self):
        self.assertEqual(rc.stale_packages(), [])

    def test_repo_is_clean(self):
        self.assertEqual(rc.main(), 0)


if __name__ == "__main__":
    unittest.main()
