"""The triage dashboard build: parsing, rendering, and the CLI contract.

The dashboard formats the GameRight roadmap machinery's triage listing
(``gameright doc roadmap list --triage``) into one HTML page; it derives
nothing itself. These tests feed the builder canned listings in the
machinery's exact output shapes — groups, item lines with gates and
markers, disputed groups, and the provenance lines a degraded read
produces — and check that the page carries them all verbatim, and that
the stdout-budget overflow contract and the missing-surface failure
behave as the build promises.
"""
from __future__ import annotations

import importlib.util
import os
import stat
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BUILD = REPO / "tools" / "build_triage_page.py"

_spec = importlib.util.spec_from_file_location("build_triage_page", BUILD)
builder = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(builder)

ROW_BODY = """\
# roadmap triage by row under /x (4 items, 1 done)
row: studio (2) — door: studio
  smoke-review — Smoke review surfaces (buildable) — #890 [row: studio (measured)] [needs: none]
  walk-first — The walk (gated) — #1823 gate: the Author's word [row: studio (predicted)]
row: repo-tooling (1) — GPU-serial (a member carries needs:gpu)
  gpu-queue — The GPU queue (in-progress) — #1741 [row: repo-tooling (measured)] [needs: gpu]
row: (uncited) (1)
  loose-end — Loose end (planned)
state derived live from GitHub issues: 932 read, 126 cited by roadmap items
"""

STATE_BODY = """\
# roadmap triage by state under /x (4 items, 1 done)
state: gated (1)
  walk-first — The walk (gated) — #1823 gate: the Author's word
state: buildable (2)
  smoke-review — Smoke review surfaces (buildable) — #890
  loose-end — Loose end (buildable)
disputed state (1)
  contested — Contested item (in-progress)
state NOT derived: no gh on PATH; the state shown is the source's stored status — source-state, UNMEASURED against the board
door axis UNMEASURED: no design/routes.yaml in this tree — doors not derived
"""

DESK_BODY = """\
# roadmap triage by desk under /x (4 items, 1 done)
desk: hq (2)
  walk-first — The walk (gated) — #1823 gate: the Author's word
  gpu-queue — The GPU queue (in-progress) — #1741
desk: pool (2)
  smoke-review — Smoke review surfaces (buildable) — #890
  loose-end — Loose end (buildable)
state derived live from GitHub issues: 932 read, 126 cited by roadmap items
"""


def parsed(body: str, axis: str):
    lines, provenance = builder.split_provenance(body.splitlines())
    return builder.parse_view(lines, axis), provenance


class ParseTest(unittest.TestCase):
    def test_row_view_groups_items_and_extras(self):
        view, provenance = parsed(ROW_BODY, "row")
        self.assertEqual((view.items, view.done), (4, 1))
        self.assertEqual([g.key for g in view.groups],
                         ["studio", "repo-tooling", "(uncited)"])
        studio = view.groups[0]
        self.assertEqual(studio.count, 2)
        self.assertIn("door: studio", studio.extra)
        self.assertEqual(len(studio.items), 2)
        self.assertIn("gate: the Author's word", studio.items[1])
        gpu = view.groups[1]
        self.assertIn("GPU-serial", gpu.extra)
        self.assertIn("needs:gpu", gpu.extra)
        self.assertEqual(
            provenance,
            ["state derived live from GitHub issues: 932 read, "
             "126 cited by roadmap items"],
        )

    def test_state_view_disputed_group_and_degraded_provenance(self):
        view, provenance = parsed(STATE_BODY, "state")
        disputed = view.groups[-1]
        self.assertTrue(disputed.disputed)
        self.assertEqual(disputed.axis, "state")
        self.assertEqual(len(disputed.items), 1)
        self.assertEqual(len(provenance), 2)
        self.assertTrue(provenance[0].startswith("state NOT derived:"))
        self.assertIn("UNMEASURED", provenance[0])
        self.assertTrue(provenance[1].startswith("door axis UNMEASURED:"))

    def test_desk_view(self):
        view, _ = parsed(DESK_BODY, "desk")
        self.assertEqual([g.key for g in view.groups], ["hq", "pool"])
        self.assertEqual(view.groups[0].items[0].split(" — ")[0], "walk-first")


class RenderTest(unittest.TestCase):
    def render(self) -> str:
        views, provenance, results = [], [], []
        for body, axis in ((ROW_BODY, "row"), (STATE_BODY, "state"),
                           (DESK_BODY, "desk")):
            view, prov = parsed(body, axis)
            views.append(view)
            for line in prov:
                if line not in provenance:
                    provenance.append(line)
            results.append(f"{axis}: RESULT PASS items=4 done=1")
        return builder.render_page(
            views, provenance, results, "ViraXVespa/DepthDriver",
            "gameright 0.0.0 (test machinery)", "2026-12-13 12:00 UTC",
        )

    def test_page_carries_the_derivation_verbatim(self):
        # Content needles are checked against the unescaped page: HTML
        # escaping is the renderer's duty, the words are the record's.
        import html as html_mod
        page = html_mod.unescape(self.render())
        # Items, gates, markers and group extras survive onto the face.
        for needle in ("smoke-review", "walk-first", "gpu-queue",
                       "gate: the Author's word", "[needs: gpu]",
                       "GPU-serial (a member carries needs:gpu)",
                       "disputed state"):
            self.assertIn(needle, page)
        # Provenance is lifted verbatim, including the degraded read's.
        self.assertIn("state derived live from GitHub issues: 932 read",
                      page)
        self.assertIn("state NOT derived: no gh on PATH", page)
        self.assertIn("door axis UNMEASURED:", page)
        # The page says what it is.
        self.assertIn("never edited by hand", page)
        self.assertIn('id="generated-at"', page)
        # Issue references link to the repo they were read from.
        self.assertIn(
            '<a href="https://github.com/ViraXVespa/DepthDriver/issues/890">'
            "#890</a>", page)
        # The tool's own RESULT lines are on the face.
        self.assertIn("row: RESULT PASS items=4 done=1", page)
        # The machinery is named in its own words, as composed by
        # the build (machinery_note) — the render prints it verbatim.
        self.assertIn("gameright 0.0.0 (test machinery)", page)

    def test_render_is_deterministic(self):
        self.assertEqual(self.render(), self.render())


FAKE_OVERFLOW = """\
#!/usr/bin/env python3
import sys
from pathlib import Path
detail = Path({detail!r})
detail.write_text({body!r}, encoding="utf-8")
print("# roadmap triage by row under /x (1 items, 0 done)")
print("... 40 line(s) omitted (stdout budget) detail=" + str(detail))
print("RESULT PASS items=1 done=0")
"""

FAKE_NO_SURFACE = """\
#!/usr/bin/env python3
import sys
print("usage: gameright doc roadmap list ...", file=sys.stderr)
print("gameright: error: unrecognized arguments: --triage", file=sys.stderr)
sys.exit(2)
"""

FAKE_FAIL = """\
#!/usr/bin/env python3
import sys
print("the read failed for another reason", file=sys.stderr)
sys.exit(1)
"""

FAKE_VERSION = """\
#!/usr/bin/env python3
print("gameright 9.9.9")
"""

FAKE_ARGV = """\
#!/usr/bin/env python3
import sys
from pathlib import Path
Path({record!r}).write_text("\\n".join(sys.argv[1:]), encoding="utf-8")
print("# roadmap triage by row under /x (0 items, 0 done)")
print("RESULT PASS items=0 done=0")
"""


class RunTriageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="triage-test-")
        self.scratch = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def fake(self, source: str) -> str:
        path = self.scratch / "fameright"
        path.write_text(source, encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IEXEC)
        return str(path)

    def test_overflow_body_is_read_from_the_detail_file(self):
        body_text = "\n".join(
            ["# roadmap triage by row under /x (1 items, 0 done)"]
            + [f"row: r{i} (0)" for i in range(40)]
        ) + "\n"
        detail = self.scratch / "overflow.txt"
        fake = self.fake(FAKE_OVERFLOW.format(detail=str(detail),
                                              body=body_text))
        lines, result = builder.run_triage(
            fake, "row", self.scratch, None, self.scratch)
        self.assertEqual(len(lines), 41)
        self.assertEqual(result, "RESULT PASS items=1 done=0")

    def test_missing_surface_fails_loud(self):
        fake = self.fake(FAKE_NO_SURFACE)
        with self.assertRaises(builder.MissingSurface) as ctx:
            builder.run_triage(fake, "row", self.scratch, None, self.scratch)
        self.assertIn("no `doc roadmap list --triage` surface",
                      str(ctx.exception))

    def test_other_failures_are_not_missing_surface(self):
        fake = self.fake(FAKE_FAIL)
        with self.assertRaises(builder.TriageError) as ctx:
            builder.run_triage(fake, "row", self.scratch, None, self.scratch)
        self.assertNotIsInstance(ctx.exception, builder.MissingSurface)

    def test_no_repo_is_passed_by_default(self):
        """Issue #2233: the derivation resolves its own repo from
        the root — the builder passes --repo only as an explicit
        override, never a locally derived default."""
        record = self.scratch / "argv.txt"
        fake = self.fake(FAKE_ARGV.format(record=str(record)))
        builder.run_triage(fake, "row", self.scratch, None, self.scratch)
        argv = record.read_text(encoding="utf-8").splitlines()
        self.assertNotIn("--repo", argv)

    def test_an_explicit_repo_is_passed_through(self):
        record = self.scratch / "argv.txt"
        fake = self.fake(FAKE_ARGV.format(record=str(record)))
        builder.run_triage(fake, "row", self.scratch,
                           "ViraXVespa/DepthDriver", self.scratch)
        argv = record.read_text(encoding="utf-8").splitlines()
        self.assertIn("--repo", argv)
        self.assertEqual(argv[argv.index("--repo") + 1],
                         "ViraXVespa/DepthDriver")


class MachineryNoteTest(unittest.TestCase):
    """Issue #2233: the page names the machinery in the executable's
    own words (its --version) — never from a scan of this builder's
    environment, whose packages are not necessarily the ones that
    ran the listing."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="triage-note-")
        self.scratch = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def fake(self, source: str) -> str:
        path = self.scratch / "fameright"
        path.write_text(source, encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IEXEC)
        return str(path)

    def test_the_executables_own_version_names_it(self):
        note = builder.machinery_note(self.fake(FAKE_VERSION), None)
        self.assertEqual(note, "gameright 9.9.9")

    def test_the_source_note_rides_along(self):
        note = builder.machinery_note(self.fake(FAKE_VERSION),
                                      "installed from a named source")
        self.assertEqual(note,
                         "gameright 9.9.9; installed from a named source")

    def test_a_silent_executable_is_named_as_such(self):
        note = builder.machinery_note(self.fake(FAKE_FAIL), None)
        self.assertEqual(
            note, "gameright (version not reported by the install)")

    def test_a_missing_executable_is_named_as_such(self):
        note = builder.machinery_note(str(self.scratch / "nope"), None)
        self.assertEqual(
            note, "gameright (version not reported by the install)")


if __name__ == "__main__":
    unittest.main()
