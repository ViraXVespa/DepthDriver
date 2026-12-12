"""Finding 13: the state vocabularies are defined once, in one module each,
and every transcription is either built from that definition (the MCP
argument lists, the studio API) or pinned to it here (the JSON schemas,
the studio JS word maps). Adding a state to its home module fails these
tests until every surface that lists the words has caught up — on purpose.
"""
import re
import unittest
from pathlib import Path

from depthdriver import PKG_DIR
from depthdriver.config.schema import schema as load_schema
from depthdriver.core import jobs, status
from depthdriver.smoke import coverage, verdicts

WEB_JS = PKG_DIR / "studio" / "web" / "js"


def _js_object_keys(filename: str, marker: str) -> set:
    """The keys of the flat object literal that follows `marker` in a
    studio JS file — enough to pin a word map without a JS parser."""
    text = (WEB_JS / filename).read_text(encoding="utf-8")
    start = text.index(marker) + len(marker)
    body = text[start:text.index("}", start)]
    return set(re.findall(r'"?([a-z][a-z0-9-]*)"?\s*:', body))


def _states_table_keys() -> set:
    """Every key the studio's semantics table (states.js) can resolve: the
    canonical STATES entries plus the ALIASES that map data keys onto them."""
    text = (WEB_JS / "states.js").read_text(encoding="utf-8")
    canonical = set(re.findall(r"^  ([a-z_]+): \{ word:", text, re.M))
    return canonical | _js_object_keys("states.js", "const ALIASES = {")


def _js_set_words(filename: str, marker: str) -> set:
    text = (WEB_JS / filename).read_text(encoding="utf-8")
    start = text.index(marker) + len(marker)
    body = text[start:text.index("]", start)]
    return set(re.findall(r'"([a-z-]+)"', body))


class Marks(unittest.TestCase):
    def test_status_schema_stores_only_stored_states(self):
        enum = load_schema("status")["$defs"]["row"]["properties"]["state"]["enum"]
        self.assertEqual(enum, list(status.STORED_STATES))
        self.assertTrue(set(status.STORED_STATES) < set(status.STATES))

    def test_studio_mark_words_are_the_states(self):
        self.assertEqual(_js_object_keys("marks.js", "export const MARK = {"), set(status.STATES))
        self.assertTrue(_js_object_keys("marks.js", "const MARK_ABOUT = {") <= set(status.STATES))

    def test_mcp_mark_lists_derive_from_status(self):
        from depthdriver.mcp import server as mcp

        tools = {t.name: t for t in mcp._status_tools()}
        self.assertEqual(tools["mark"].schema["properties"]["state"]["enum"], list(status.STORED_STATES))
        for name in ("status", "mark", "mark_note_delete"):
            self.assertEqual(tools[name].schema["properties"]["scope"]["enum"], list(status.SCOPES), name)


class RoadmapItems(unittest.TestCase):
    # The spec schema and its buildlist vocabularies retired with
    # spec.yaml (issue #588). The vocabulary now lives in
    # core.roadmap, and the surfaces that speak it must agree with it:
    # the MCP roadmap tool's status list is its open half, and every
    # status the source itself uses is in it.
    def test_mcp_roadmap_status_list_is_the_open_vocabulary(self):
        from depthdriver.core import roadmap
        from depthdriver.mcp import server as mcp

        tools = {t.name: t for t in mcp._build_tools()}
        enum = tools["roadmap"].schema["properties"]["status"]["enum"]
        self.assertEqual(enum, list(roadmap.OPEN_STATUSES))
        self.assertEqual(roadmap.OPEN_STATUSES,
                         tuple(s for s in roadmap.STATUSES if s != "done"))

    def test_the_source_uses_only_the_vocabulary(self):
        from depthdriver.core import roadmap

        for i in roadmap.items():
            self.assertIn(i["status"], roadmap.STATUSES, i["id"])


class Smoke(unittest.TestCase):
    def test_ledger_schema_verdicts_are_the_vocabulary(self):
        enum = load_schema("smoke")["$defs"]["entry"]["properties"]["verdict"]["enum"]
        self.assertEqual(enum, list(verdicts.VERDICTS))
        self.assertEqual(coverage.FRESH, verdicts.JUDGED)

    def test_coverage_words_cover_the_states(self):
        self.assertEqual(set(coverage._STATE_WORDS), set(coverage.STATES))

    def test_studio_smoke_words_are_the_coverage_states(self):
        # The studio's state words live in states.js now (the rebuild's one
        # semantics table): every coverage state must resolve through it —
        # as a canonical state of its own or as an alias onto one.
        self.assertTrue(set(coverage.STATES) <= _states_table_keys())
        self.assertTrue(_js_object_keys("views_smoke.js", "const STATE_NOTES = {") <= set(coverage.STATES))


class Kinds(unittest.TestCase):
    """Issue #1268: the legal workflow kinds live in profiles.KINDS,
    the catalog's KIND_WORDS, and the profile schema's propertyNames
    enum — which the studio reads as data to build its profile form.
    The schema had drifted two kinds behind (denoise, segment), so
    the form could never offer kinds the runtime accepts."""

    def test_profile_schema_kinds_are_the_code_kinds(self):
        from depthdriver.core import catalog, profiles

        enum = (load_schema("profile")["properties"]["models"]
                ["propertyNames"]["enum"])
        self.assertEqual(set(enum), set(profiles.KINDS))
        self.assertEqual(set(enum), set(catalog.KIND_WORDS))


class Jobs(unittest.TestCase):
    def test_api_ask_states_are_finished_job_states(self):
        from depthdriver.studio.api import Api

        self.assertTrue(set(Api.ASK_STATUSES) <= set(jobs.STATUSES))
        self.assertFalse(set(Api.ASK_STATUSES) & set(jobs.ACTIVE))
        self.assertTrue(set(jobs.ACTIVE) <= set(jobs.STATUSES))

    def test_studio_js_job_words_are_the_vocabulary(self):
        self.assertEqual(_js_set_words("jobs.js", "const ACTIVE = new Set(["), set(jobs.ACTIVE))
        # Job statuses resolve through the states.js table's JOB_KEYS map.
        self.assertEqual(_js_object_keys("states.js", "const JOB_KEYS = {"),
                         set(jobs.STATUSES))


if __name__ == "__main__":
    unittest.main()
