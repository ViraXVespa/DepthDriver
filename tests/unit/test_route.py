"""tools/route.py with a fake GitHub: selection derives each issue's address from its
record, the routing statement speaks the claims grammar, and no post happens before
the membership is printed."""
import importlib.util
import unittest

from tests.helpers import REPO

spec = importlib.util.spec_from_file_location("route", REPO / "tools" / "route.py")
rt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rt)

ROWS = {"smoke": "Smoke", "studio": "Studio", "repo-tooling": "Repo tooling", "mesh": "Mesh"}
DOORS = {"story-scenes": ["Studio"], "index": [],
         "benchmarks": ["Smoke", "Studio"], "studio-rebuild": ["Studio"]}
JOBS = {"studio-rebuild": ["screens", "components"], "benchmarks": ["suites"]}


class FakeGh:
    """The route client's shape, in memory; every call lands in `calls` in order."""

    def __init__(self):
        self.issues = {}
        self.calls = []

    def add_issue(self, n, title="", labels=(), body="", comments=()):
        self.issues[n] = {"number": n, "state": "open", "title": title,
                          "labels": list(labels), "assignees": [], "body": body,
                          "comments": list(comments)}

    def open_issues(self):
        return sorted(self.issues)

    def issue(self, n):
        return self.issues[n]

    def comment(self, n, body):
        self.calls.append(("comment", n, body))
        self.issues[n].setdefault("comments", []).append(body)

    def add_label(self, n, label):
        self.calls.append(("add_label", n, label))
        if label not in self.issues[n]["labels"]:
            self.issues[n]["labels"].append(label)

    def remove_label(self, n, label):
        self.calls.append(("remove_label", n, label))
        if label in self.issues[n]["labels"]:
            self.issues[n]["labels"].remove(label)


def board():
    gh = FakeGh()
    gh.add_issue(1, "smoke fix", labels=["row:smoke", "desk:pool"],
                 body="1. **Predicted row:** Smoke\n2. **State at birth:** buildable")
    gh.add_issue(2, "studio fix", labels=["row:studio", "desk:pool"],
                 body="1. **Predicted row:** Studio")
    gh.add_issue(3, "stale cache", labels=["row:studio", "desk:pool"],
                 body="1. **Predicted row:** Smoke — the case surfaces")
    gh.add_issue(4, "a programme", labels=["desk:hq"],
                 body="1. **Predicted row:** programme — organized by its citation")
    gh.add_issue(5, "a door item", labels=["awaiting-verdict", "desk:hq"],
                 body="1. **Predicted row:** door:story-scenes (design-doc work)")
    gh.add_issue(6, "gpu smoke", labels=["row:smoke", "desk:pool", "needs:gpu"],
                 body="Labels only; the cache is its derivation.")
    gh.add_issue(7, "underived", labels=["desk:pool"], body="No fields here.")
    gh.add_issue(8, "programme by derivation comment", labels=["desk:pool"],
                 body="No fields here either.",
                 comments=["Board finish (DD #2116) — derivation under the adopted "
                           "organization: **Predicted row: programme.** Organized by "
                           "its citation, not by an area key."])
    gh.add_issue(9, "smoke by derivation comment", labels=["desk:pool"],
                 body="No fields here either.",
                 comments=["Board finish (DD #2116) — derivation under the adopted "
                           "organization: **Predicted row: Smoke.**"])
    gh.add_issue(10, "a job item", labels=["desk:pool"],
                 body="1. **Predicted address:** studio-rebuild.screens")
    gh.add_issue(11, "a door-only item", labels=["desk:pool"],
                 body="1. **Predicted address:** studio-rebuild")
    return gh


class SelectionTests(unittest.TestCase):
    def router(self, gh, lines):
        return rt.Router(gh, ROWS, DOORS, JOBS, emit=lines.append)

    def test_door_selection_uses_the_derivation_not_the_cache(self):
        lines = []
        members, named = self.router(board(), lines).select({"door": "benchmarks"})
        # #1 by its birth field; #3 by its birth field despite the row:studio cache;
        # #6 by its verified cache; #9 by its derivation comment; #2 by the join.
        self.assertEqual([m["number"] for m in members], [1, 2, 3, 6, 9])
        self.assertTrue(any(n.startswith("#3: stale cache") for n in named), named)

    def test_exceptions_are_excluded_and_named(self):
        lines = []
        members, named = self.router(board(), lines).select({"door": "benchmarks"})
        self.assertTrue(any(n.startswith("#4: programme exception") for n in named), named)
        self.assertTrue(any(n.startswith("#7:") for n in named), named)
        # #8's only derivation is its derivation comment; it is named by it.
        self.assertTrue(any(n.startswith("#8: programme exception") for n in named), named)

    def test_state_desk_and_needs_dimensions(self):
        lines = []
        r = self.router(board(), lines)
        members, _ = r.select({"door": "benchmarks", "state": "buildable", "desk": "pool"})
        self.assertEqual([m["number"] for m in members], [1, 2, 3, 6, 9])
        members, _ = r.select({"door": "benchmarks", "needs": "gpu"})
        self.assertEqual([m["number"] for m in members], [6])
        members, _ = r.select({"door": "benchmarks", "state": "awaiting-verdict"})
        self.assertEqual(members, [])
        members, _ = r.select({"state": "awaiting-verdict"})
        self.assertEqual([m["number"] for m in members], [5])

    def test_door_selection_by_record_and_by_join(self):
        lines = []
        r = self.router(board(), lines)
        members, _ = r.select({"door": "story-scenes"})
        # #5 by its door: record; #2 by the join (story-scenes governs the Studio row).
        self.assertEqual([m["number"] for m in members], [2, 5])

    def test_job_selection_names_the_job_under_the_door(self):
        lines = []
        r = self.router(board(), lines)
        members, named = r.select({"door": "studio-rebuild"})
        self.assertEqual([m["number"] for m in members], [2, 10, 11])
        members, named = r.select({"door": "studio-rebuild", "job": "screens"})
        # Only #10 names the job; #11 (door, no job) and #2 (the join, no job) are named.
        self.assertEqual([m["number"] for m in members], [10])
        self.assertTrue(any(n.startswith("#11: at door:studio-rebuild with no job named") for n in named), named)


class RouteActTests(unittest.TestCase):
    def test_dry_run_posts_nothing(self):
        gh, lines = board(), []
        rt.Router(gh, ROWS, DOORS, JOBS, emit=lines.append).route(
            {"door": "benchmarks", "state": "buildable", "desk": "pool"}, "hq", execute=False)
        self.assertEqual(gh.calls, [])
        self.assertTrue(any("membership: 5 issue(s)" in line for line in lines), lines)

    def test_membership_is_printed_before_the_first_post(self):
        shared = []

        class SharedGh(FakeGh):
            def comment(self, n, body):
                shared.append(("post", n))
                super().comment(n, body)

        gh = board()
        gh.__class__ = SharedGh
        rt.Router(gh, ROWS, DOORS, JOBS, emit=lambda line: shared.append(("emit", line))).route(
            {"door": "benchmarks", "state": "buildable", "desk": "pool"}, "hq", execute=True)
        membership_at = next(i for i, e in enumerate(shared) if e[0] == "emit" and "membership:" in e[1])
        post_at = next(i for i, e in enumerate(shared) if e[0] == "post")
        self.assertLess(membership_at, post_at)

    def test_the_act_moves_the_desk_label_and_speaks_the_grammar(self):
        gh, lines = board(), []
        rt.Router(gh, ROWS, DOORS, JOBS, emit=lines.append).route(
            {"door": "benchmarks", "state": "buildable", "desk": "pool"}, "hq", execute=True)
        for n in (1, 2, 3, 6, 9):
            self.assertIn("desk:hq", gh.issues[n]["labels"])
            self.assertNotIn("desk:pool", gh.issues[n]["labels"])
            body = next(c for c in gh.issues[n]["comments"] if c.startswith("/route"))
            self.assertTrue(body.startswith("/route\n"), body)
            self.assertIn("Routed to desk:hq", body)
            self.assertIn("selection: door:benchmarks + state:buildable + desk:pool", body)
            kind, fields = rt.read_marker(body)
            self.assertEqual(kind, "route")
            self.assertEqual(fields["desk"], "hq")
            self.assertEqual(fields["via"], "door-benchmarks")
        # the unselected keep their desk
        self.assertIn("desk:pool", gh.issues[10]["labels"])
        self.assertFalse(any(c.startswith("/route") for c in gh.issues[10]["comments"]))


class DeriveStateTests(unittest.TestCase):
    def test_no_state_label_derives_buildable(self):
        self.assertEqual(rt.derive_state([]), "buildable")
        self.assertEqual(rt.derive_state(["desk:pool", "row:smoke"]), "buildable")

    def test_each_consolidated_label_is_its_state(self):
        for label in ("blocked", "needs-design-decision", "awaiting-verdict",
                      "waiting-external", "claimed"):
            self.assertEqual(rt.derive_state([label]), label)

    def test_a_wait_outranks_a_claim(self):
        self.assertEqual(rt.derive_state(["claimed", "blocked"]), "blocked")
        self.assertEqual(rt.derive_state(["claimed", "waiting-external"]),
                         "waiting-external")
        self.assertEqual(rt.derive_state(["awaiting-verdict", "needs-design-decision"]),
                         "needs-design-decision")

    def test_retired_spellings_are_not_read(self):
        self.assertEqual(rt.derive_state(["state:buildable"]), "buildable")
        self.assertEqual(rt.derive_state(["state:gated"]), "buildable")
        self.assertEqual(rt.derive_state(["state:in-flight", "claimed"]), "claimed")


class DeriveTests(unittest.TestCase):
    def test_birth_field_forms(self):
        d = rt.derive({"labels": [], "body": "**Predicted row:** programme"}, ROWS)
        self.assertEqual((d.kind, d.door, d.system), ("programme", None, None))
        d = rt.derive({"labels": [], "body": "Predicted row: door:index (design)"}, ROWS)
        self.assertEqual((d.kind, d.door, d.job), ("address", "index", None))
        d = rt.derive({"labels": [], "body": "Predicted row: tools (the gate's home)"}, ROWS)
        self.assertEqual((d.kind, d.system), ("address", "repo-tooling"))
        self.assertEqual(rt.derive({"labels": ["row:bogus"], "body": ""}, ROWS).kind, "underived")
        self.assertEqual(rt.derive({"labels": [], "body": ""}, ROWS).kind, "underived")

    def test_address_field_forms(self):
        # The address in its own form, read against the filled map.
        d = rt.derive({"labels": [], "body": "**Predicted address:** studio-rebuild.screens"},
                      ROWS, DOORS, JOBS)
        self.assertEqual((d.kind, d.door, d.job), ("address", "studio-rebuild", "screens"))
        d = rt.derive({"labels": [], "body": "**Predicted address:** studio-rebuild"}, ROWS, DOORS, JOBS)
        self.assertEqual((d.kind, d.door, d.job), ("address", "studio-rebuild", None))
        d = rt.derive({"labels": [], "body": "**Predicted address:** door:studio-rebuild.screens"},
                      ROWS, DOORS, JOBS)
        self.assertEqual((d.kind, d.door, d.job), ("address", "studio-rebuild", "screens"))
        # A job the door does not carry settles nothing: the record is underived, not guessed.
        d = rt.derive({"labels": [], "body": "**Predicted address:** studio-rebuild.bogus"},
                      ROWS, DOORS, JOBS)
        self.assertEqual(d.kind, "underived")
        self.assertIn("names no job under door studio-rebuild", d.note)
        # A name that is both a door and a system reads as the system the standing records name.
        rows2 = dict(ROWS, **{"game-data": "Game data"})
        d = rt.derive({"labels": [], "body": "**Predicted row:** Game data"}, rows2, DOORS, JOBS)
        self.assertEqual((d.kind, d.system), ("address", "game-data"))

    def test_derivation_comment_is_read_when_the_body_has_no_field(self):
        comment = ("Board finish (DD #2116) — derivation under the adopted "
                   "organization: **Predicted row: programme.** Organized by its citation.")
        # The pinned fixture (issue #2118): the comment is the only derivation.
        d = rt.derive({"labels": [], "body": "No fields here.", "comments": [comment]}, ROWS)
        self.assertEqual((d.kind, d.door), ("programme", None))
        d = rt.derive({"labels": [], "body": "",
                       "comments": ["Board finish (DD #2116) — x: "
                                    "**Predicted row: door:index.**"]}, ROWS)
        self.assertEqual((d.kind, d.door), ("address", "index"))
        d = rt.derive({"labels": [], "body": "",
                       "comments": ["Board finish (DD #2116) — x: "
                                    "**Predicted row: Smoke.**"]}, ROWS)
        self.assertEqual((d.kind, d.system), ("address", "smoke"))
        # A recorded no-row is named by its record, not by an absence.
        d = rt.derive({"labels": [], "body": "",
                       "comments": ["Board finish (DD #2116) — x: "
                                    "**Predicted row: none.**"]}, ROWS)
        self.assertEqual(d.kind, "underived")
        self.assertIn("derivation comment records no row", d.note)
        d = rt.derive({"labels": [], "body": "",
                       "comments": ["Board finish (DD #2116) — x: "
                                    "**Predicted row: underdetermined.**"]}, ROWS)
        self.assertEqual(d.kind, "underived")
        self.assertIn("underdetermined", d.note)

    def test_derivation_precedence_body_then_comment_then_cache(self):
        comment = "Board finish (DD #2116) — x: **Predicted row: programme.**"
        # The body birth field wins over the derivation comment.
        d = rt.derive({"labels": [], "body": "**Predicted row:** Smoke",
                       "comments": [comment]}, ROWS)
        self.assertEqual((d.kind, d.system), ("address", "smoke"))
        # The derivation comment wins over the cache label.
        d = rt.derive({"labels": ["row:smoke"], "body": "", "comments": [comment]}, ROWS)
        self.assertEqual(d.kind, "programme")
        # A comment that is not a board finish records nothing.
        d = rt.derive({"labels": ["row:smoke"], "body": "",
                       "comments": ["Predicted row: programme"]}, ROWS)
        self.assertEqual((d.kind, d.system), ("address", "smoke"))

    def test_door_jobs_parse_the_filled_map(self):
        jobs = rt.door_jobs()
        doors = rt.door_systems()
        # Every door carries the key (step 27's fill): filled, or stated empty.
        self.assertEqual(set(jobs), set(doors))
        self.assertIn("screens", jobs["studio-rebuild"])
        self.assertEqual(jobs["index"], [])
        self.assertEqual(sum(len(v) for v in jobs.values()), 91)

    def test_code_map_rows_parse_the_real_map(self):
        rows = rt.code_map_rows()
        for slug in ("smoke", "studio", "repo-tooling", "core-store-flow", "comfyui-client",
                     "package-shell", "mcp-server", "golden"):
            self.assertIn(slug, rows)


if __name__ == "__main__":
    unittest.main()
