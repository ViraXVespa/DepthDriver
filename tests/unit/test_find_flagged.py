import contextlib
import importlib.util
import io
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.helpers import REPO


def _load(name):
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ff = _load("find_flagged")
rc = ff.rc  # the release_check module find_flagged itself loaded: patch THIS one

PLANTED = "purple monkey"  # a made-up pair; its hash goes in a scratch list only


def _scratch_list(tmp: Path, *phrases: str) -> Path:
    hashes = Path(tmp) / "denylist.sha256"
    hashes.write_text("\n".join(rc._h(p) for p in phrases) + "\n", encoding="utf-8")
    return hashes


class LineHits(unittest.TestCase):
    def test_planted_pair_is_the_span_named(self):
        hashed = {rc._h(PLANTED)}
        hits = ff.line_hits("the purple monkey hangs", hashed, set())
        self.assertEqual([(h.gram, h.kind) for h in hits], [(PLANTED, "hashed")])
        line = "the purple monkey hangs"
        self.assertEqual(line[hits[0].start:hits[0].end], "purple monkey")

    def test_camel_case_pair_names_the_run_as_written(self):
        # The PR #379 shape: the words as written are one run; the guard's
        # camelCase reading splits them, and the span is the whole run.
        hashed = {rc._h(PLANTED)}
        line = "a PurpleMonkey hangs here"
        hits = ff.line_hits(line, hashed, set())
        self.assertEqual(len(hits), 1)
        self.assertEqual(line[hits[0].start:hits[0].end], "PurpleMonkey")

    def test_single_and_three_word_groups(self):
        hashed = {rc._h("zorblax"), rc._h("one two three")}
        hits = ff.line_hits("zorblax counts one two three", hashed, set())
        self.assertEqual([h.gram for h in hits], ["zorblax", "one two three"])

    def test_plain_list_hit_is_named_as_plain(self):
        hits = ff.line_hits("a grue appears", set(), {"grue"})
        self.assertEqual([(h.gram, h.kind) for h in hits], [("grue", "plain")])

    def test_clean_text_has_no_hits(self):
        hashed = {rc._h(PLANTED), rc._h("zorblax")}
        self.assertEqual(ff.line_hits("plain words only, nothing listed", hashed, {"grue"}), [])

    def test_agrees_with_the_guard(self):
        # Wherever release_check.word_hits flags a line, line_hits names a
        # span; wherever it does not, line_hits stays silent.
        hashed = {rc._h(PLANTED), rc._h("zorblax")}
        plain = {"grue"}
        for line in ("the purple monkey hangs", "a PurpleMonkey hangs", "zorblax!",
                     "a grue appears", "nothing to see here", "purple soup, monkey bread"):
            self.assertEqual(bool(rc.word_hits(line, hashed, plain)),
                             bool(ff.line_hits(line, hashed, plain)), line)


class MainRuns(unittest.TestCase):
    def _run(self, argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = ff.main(argv)
        return code, out.getvalue()

    def test_planted_span_in_a_scratch_file_is_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            hashes = _scratch_list(Path(tmp), PLANTED)
            bad = Path(tmp) / "bad.txt"
            bad.write_text("the PurpleMonkey files\n", encoding="utf-8")
            good = Path(tmp) / "good.txt"
            good.write_text("nothing listed here\n", encoding="utf-8")
            with mock.patch.object(rc, "HASHES", hashes), \
                    mock.patch.object(rc, "PLAIN", Path(tmp) / "absent"):
                code, out = self._run([str(bad)])
                self.assertEqual(code, 1)
                self.assertIn("bad.txt:1", out)
                self.assertIn("'PurpleMonkey'", out)
                code, out = self._run([str(good)])
                self.assertEqual(code, 0)
                self.assertIn("nothing flagged", out)

    def test_a_clean_tree_reports_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "a.txt").write_text("ordinary words\n", encoding="utf-8")
            (Path(tmp) / "b.md").write_text("more ordinary words\n", encoding="utf-8")
            with mock.patch.object(rc, "HASHES", _scratch_list(Path(tmp), PLANTED)), \
                    mock.patch.object(rc, "PLAIN", Path(tmp) / "absent"):
                code, out = self._run([tmp])
            self.assertEqual(code, 0)
            self.assertIn("nothing flagged", out)

    def test_unknown_guard_is_a_usage_error(self):
        code, out = self._run(["--guard", "nope", "--text", "anything"])
        self.assertEqual(code, 2)
        self.assertIn("unknown guard", out)

    def test_missing_file_is_a_usage_error(self):
        code, out = self._run(["/nonexistent/definitely-not-here.txt"])
        self.assertEqual(code, 2)
        self.assertIn("no such file", out)

    def test_the_real_tree_is_clean(self):
        # The helper run over everything git would publish, with the real
        # lists, must agree with the release check: no hit on a line that
        # does not carry release-check: allow (the check lists those but
        # does not fail; server.py's kept alias is one). The files the
        # guard itself exempts from the game-word scan by ruling (the
        # root NOTICE, issue #2429) stand outside this agreement read,
        # exactly as they stand outside the check.
        hashed, plain, _ = rc.load_words()
        for path in rc.files():
            if path.resolve().relative_to(rc.REPO.resolve()).as_posix() in rc.GAME_WORD_EXEMPT_FILES:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            for lineno, line, hits in ff.scan_text(text, hashed, plain):
                self.assertIn(rc.ALLOW, line, f"{path}:{lineno}")


@unittest.skipUnless(shutil.which("git"), "needs git")
class GuardHint(unittest.TestCase):
    def test_a_hashed_failure_points_at_find_flagged(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            (root / "bad.txt").write_text("the PurpleMonkey files\n", encoding="utf-8")
            out = io.StringIO()
            with mock.patch.object(rc, "REPO", root), \
                    mock.patch.object(rc, "HASHES", _scratch_list(root, PLANTED)), \
                    mock.patch.object(rc, "PLAIN", root / "absent"), \
                    mock.patch.object(rc, "stale_generated", return_value=[]), \
                    mock.patch.object(rc, "stale_demo", return_value=[]), \
                    mock.patch.object(rc, "stale_packages", return_value=[]), \
                    contextlib.redirect_stdout(out):
                code = rc.main()
            self.assertEqual(code, 1)
            self.assertIn("find_flagged", out.getvalue())
            # The guard's own output still names no phrase: only the hint.
            self.assertNotIn("PurpleMonkey", out.getvalue())


if __name__ == "__main__":
    unittest.main()
