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

APP_SRC = PKG_DIR / "studio" / "app" / "src"


def _js_object_keys(filename: str, marker: str) -> set:
    """The keys of the flat object literal that follows `marker` in a
    studio app file — enough to pin a word map without a JS parser."""
    text = (APP_SRC / filename).read_text(encoding="utf-8")
    start = text.index(marker) + len(marker)
    body = text[start:text.index("}", start)]
    return set(re.findall(r'"?([a-z][a-z0-9-]*)"?\s*:', body))


class Marks(unittest.TestCase):
    def test_status_schema_stores_only_stored_states(self):
        enum = load_schema("status")["$defs"]["row"]["properties"]["state"]["enum"]
        self.assertEqual(enum, list(status.STORED_STATES))
        self.assertTrue(set(status.STORED_STATES) < set(status.STATES))

    def test_studio_mark_words_are_the_states(self):
        # The legacy page carried a MARK word map; the app carries no
        # transcription — it posts the mark states themselves (the
        # judge-api mark types) and renders the backend's words. The
        # pin that survives the cutover (#2477): the states the app
        # can post are the vocabulary's states.
        text = (APP_SRC / "surfaces" / "judge-api.ts").read_text(encoding="utf-8")
        posted = set()
        for union in re.findall(r'state\?:((?: "[a-z]+" \|?)+)', text):
            posted |= set(re.findall(r'"([a-z]+)"', union))
        self.assertTrue(posted <= set(status.STATES), posted)
        self.assertTrue({"working", "broken"} <= posted, posted)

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
        # The studio's smoke state notes live in the app's record
        # module since the cutover (#2477): every note's key is a
        # coverage state.
        self.assertTrue(
            _js_object_keys("smoke/record.tsx", "export const STATE_NOTES") <= set(coverage.STATES))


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
        # Job statuses resolve through the app's JOB_STATE table
        # (home-jobs-api.ts, the legacy page's JOB_KEYS map carried
        # across at the cutover, #2477): its keys are the vocabulary,
        # and the statuses it treats as live are the active set.
        job_text = (APP_SRC / "surfaces" / "home-jobs-api.ts").read_text(encoding="utf-8")
        start = job_text.index("export const JOB_STATE")
        body = job_text[start:job_text.index("};", start)]
        self.assertEqual(set(re.findall(r"^  ([a-z]+): \{", body, re.M)),
                         set(jobs.STATUSES))
        text = (APP_SRC / "surfaces" / "home-jobs-api.ts").read_text(encoding="utf-8")
        live = set(re.findall(r'job.status === "([a-z]+)"', text))
        self.assertEqual(live, set(jobs.ACTIVE))


if __name__ == "__main__":
    unittest.main()
