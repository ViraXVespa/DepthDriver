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

    def test_the_studio_extra_is_part_of_the_environment_list(self):
        # requirements.txt is the repo's own environment list, so it
        # carries the [studio] extra beside the core list (issue #1782):
        # the two agree only when the extra's lines stand in both.
        from unittest import mock

        proj = ('[project]\ndependencies = ["PyYAML>=6"]\n'
                '[project.optional-dependencies]\n'
                'studio = ["fastapi>=0.110", "uvicorn>=0.29"]\n')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "pyproject.toml").write_text(proj, encoding="utf-8")
            (root / "requirements.txt").write_text(
                "PyYAML>=6\nfastapi>=0.110\nuvicorn>=0.29\n", encoding="utf-8")
            with mock.patch.object(rc, "REPO", root):
                self.assertEqual(rc.dependency_lists(), [])
            (root / "requirements.txt").write_text(
                "PyYAML>=6\nfastapi>=0.110\n", encoding="utf-8")
            with mock.patch.object(rc, "REPO", root):
                problems = rc.dependency_lists()
        self.assertEqual(len(problems), 1)
        self.assertIn("disagree", problems[0])

    def test_the_studio_packages_live_in_the_extra_not_the_core(self):
        import tomllib

        project = tomllib.loads(
            (rc.REPO / "pyproject.toml").read_text(encoding="utf-8"))["project"]
        core = " ".join(project["dependencies"])
        for name in ("fastapi", "uvicorn", "websockets"):
            self.assertNotIn(name, core)
        studio = project["optional-dependencies"]["studio"]
        self.assertEqual([s.split(">")[0].split("=")[0] for s in studio],
                         ["fastapi", "uvicorn", "websockets"])

    def test_project_names_scope(self):
        for rel in ("README.md", "ROADMAP.md", "docs/GUIDE.md", "design/roadmap.yaml"):
            self.assertTrue(rc.in_name_scope(rel), rel)
        for rel in ("CHANGELOG.md", "changelog/unreleased/x.md", "depthdriver/core/x.py",
                    "tests/unit/test_x.py", "protocol/laptop-queue.md", "docs.md", "design.md"):
            self.assertFalse(rc.in_name_scope(rel), rel)

    def test_project_names_planted_cases(self):
        # The guarded names are assembled from parts so this file does not
        # itself publish them in plain text.
        names = {rc._h(g) for g in ("stanky" + "verse", "ise" + "kai",
                                    "video b", "mu" + "se", "ika" + "el")}
        self.assertEqual(rc.load_project_names(), names)
        # "Video A" is deliberately NOT on the list: it has zero true
        # occurrences in the tree, and as a two-word gram it matches
        # ordinary prose about the tool's own subject ("a video, a motion
        # reference") — design/mcp-server.md and docs/INDEX.md both carry
        # that sentence. Guarding it would tax every future page about
        # video. Issue #1743's inventory addendum records the call.
        self.assertEqual(rc.project_name_hits(
            "docs/GUIDE.md", "a picture — or a video, a motion reference", names), [])
        planted = "the " + "Stanky" + "verse audit found it"
        self.assertTrue(rc.project_name_hits("docs/GUIDE.md", planted, names))
        self.assertTrue(rc.project_name_hits("design/roadmap.yaml", "the Ise" + "kai contest", names))
        # CamelCase splits count, like the game-word list.
        self.assertTrue(rc.project_name_hits("README.md", "the VideoB outtakes", names))
        # Out of scope: history and provenance keep their names until a
        # ruling says otherwise (issue #1743 holds the inventory).
        self.assertEqual(rc.project_name_hits("changelog/unreleased/x.md", planted, names), [])
        self.assertEqual(rc.project_name_hits("depthdriver/core/x.py", planted, names), [])

    def test_allow_reason_is_the_text_after_the_marker(self):
        self.assertEqual(rc.allow_reason("x <!-- release-check: allow (the keeper's reason) -->"),
                         "(the keeper's reason)")
        self.assertEqual(rc.allow_reason("| row | names <!-- release-check: allow (the reason) --> — more prose |"),
                         "(the reason)")
        self.assertEqual(rc.allow_reason("x  # release-check: allow (test sample)"), "(test sample)")
        self.assertEqual(rc.allow_reason("x <!-- release-check: allow -->"), "")
        self.assertEqual(rc.allow_reason("no marker here"), "")
        # Syntax after the marker (a JSON note field) is not a reason.
        self.assertEqual(rc.allow_reason('{"note": "release-check: allow"},'), "")

    def test_name_allowlist_parsing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "allow.txt"
            path.write_text(
                "# a comment\n"
                "\n"
                "docs/a.md | #a87acd53 | the reason it stands\n"
                "docs/b.md | #4016c3db | another reason\n", encoding="utf-8")
            entries, problems = rc.load_name_allowlist(path)
            self.assertEqual(problems, [])
            self.assertEqual(entries, {("docs/a.md", "a87acd53"): "the reason it stands",
                                       ("docs/b.md", "4016c3db"): "another reason"})
            # No reason written, no allowance: the line is a problem.
            path.write_text("docs/a.md | #a87acd53 |\n", encoding="utf-8")
            entries, problems = rc.load_name_allowlist(path)
            self.assertEqual(entries, {})
            self.assertEqual(len(problems), 1)
            # A missing file is an empty list, not a problem.
            self.assertEqual(rc.load_name_allowlist(Path(tmp) / "absent.txt"), ({}, []))

    def test_project_names_end_to_end(self):
        # A seeded occurrence in a doc fails the run; an allowlist entry for
        # that file + name passes it and the run prints the entry's reason;
        # an entry whose name no longer stands is stale and fails.
        import io
        import subprocess
        from contextlib import redirect_stdout
        from unittest import mock

        planted = "the " + "Stanky" + "verse audit"
        hash8 = rc._h("stanky" + "verse")[:8]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "docs").mkdir()
            (root / "tools").mkdir()
            names_file = root / "tools" / "project-names.sha256"
            names_file.write_text(rc._h("stanky" + "verse") + "\n", encoding="utf-8")
            page = root / "docs" / "page.md"
            page.write_text(planted + "\n", encoding="utf-8")
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            patches = [mock.patch.object(rc, "REPO", root),
                       mock.patch.object(rc, "HASHES", root / "tools" / "denylist.sha256"),
                       mock.patch.object(rc, "NAMES", names_file),
                       mock.patch.object(rc, "NAMES_ALLOW", root / "tools" / "project-names-allowlist.txt"),
                       mock.patch.object(rc, "PLAIN", root / ".depthdriver-denylist"),
                       mock.patch.object(rc, "stale_generated", lambda: []),
                       mock.patch.object(rc, "stale_demo", lambda: []),
                       mock.patch.object(rc, "stale_packages", lambda: []),
                       mock.patch.object(rc, "dependency_lists", lambda: [])]
            for p in patches:
                p.start()
            try:
                out = io.StringIO()
                with redirect_stdout(out):
                    self.assertEqual(rc.main(), 1)
                self.assertIn("project name", out.getvalue())
                # The inline marker does not rescue a project name.
                page.write_text(planted + " <!-- release-check: allow (a planted case) -->\n",
                                encoding="utf-8")
                out = io.StringIO()
                with redirect_stdout(out):
                    self.assertEqual(rc.main(), 1)
                page.write_text(planted + "\n", encoding="utf-8")
                allow = {("docs/page.md", hash8): "a planted case, kept to prove the list"}
                out = io.StringIO()
                with redirect_stdout(out):
                    self.assertEqual(rc.main(name_allow=allow), 0)
                self.assertIn("a planted case, kept to prove the list", out.getvalue())
                # The name removed, the entry stands: stale, and it fails.
                page.write_text("a clean page\n", encoding="utf-8")
                out = io.StringIO()
                with redirect_stdout(out):
                    self.assertEqual(rc.main(name_allow=allow), 1)
                self.assertIn("stale entry", out.getvalue())
            finally:
                for p in patches:
                    p.stop()

    def test_notice_game_word_exemption_end_to_end(self):
        # Issue #2429: the root NOTICE stands exempt from the game-word
        # scan by the Author's ruling of 2026-12-17 (her template against
        # her guard, uniformity chosen) — and from that scan only. A game
        # word standing in NOTICE passes the run; the same word in any
        # other file fails it; a secret standing in NOTICE still fails it.
        import io
        import subprocess
        from contextlib import redirect_stdout
        from unittest import mock

        gram = "zor" + "blax"  # a made-up word, hashed locally like the planted cases above
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "tools").mkdir()
            (root / "tools" / "denylist.sha256").write_text(rc._h(gram) + "\n", encoding="utf-8")
            notice = root / "NOTICE"
            notice.write_text(f"the {gram} donations paragraph\n", encoding="utf-8")
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            patches = [mock.patch.object(rc, "REPO", root),
                       mock.patch.object(rc, "HASHES", root / "tools" / "denylist.sha256"),
                       mock.patch.object(rc, "NAMES", root / "tools" / "project-names.sha256"),
                       mock.patch.object(rc, "NAMES_ALLOW", root / "tools" / "project-names-allowlist.txt"),
                       mock.patch.object(rc, "PLAIN", root / ".depthdriver-denylist"),
                       mock.patch.object(rc, "stale_generated", lambda: []),
                       mock.patch.object(rc, "stale_demo", lambda: []),
                       mock.patch.object(rc, "stale_packages", lambda: []),
                       mock.patch.object(rc, "dependency_lists", lambda: [])]
            for p in patches:
                p.start()
            try:
                out = io.StringIO()
                with redirect_stdout(out):
                    self.assertEqual(rc.main(), 0)
                # The exemption names NOTICE alone: the word anywhere else fails.
                other = root / "OTHER.md"
                other.write_text(f"the {gram} files\n", encoding="utf-8")
                out = io.StringIO()
                with redirect_stdout(out):
                    self.assertEqual(rc.main(), 1)
                self.assertIn("game word", out.getvalue())
                other.unlink()
                # And it is the game-word scan only: a secret in NOTICE still fails.
                notice.write_text("token = " + "ghp_" + "a" * 36 + "\n", encoding="utf-8")
                out = io.StringIO()
                with redirect_stdout(out):
                    self.assertEqual(rc.main(), 1)
                self.assertIn("GitHub token", out.getvalue())
            finally:
                for p in patches:
                    p.stop()

    def test_repo_is_clean(self):
        self.assertEqual(rc.main(), 0)


if __name__ == "__main__":
    unittest.main()
