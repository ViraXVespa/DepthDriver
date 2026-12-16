"""tools/route.py with a fake GitHub: selection derives from each issue's record, the routing
statement speaks the claims grammar, and no post happens before the membership is printed."""
import importlib.util
import unittest

from tests.helpers import REPO

spec = importlib.util.spec_from_file_location("route", REPO / "tools" / "route.py")
rt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rt)

ROWS = {"smoke": "Smoke", "studio": "Studio", "repo-tooling": "Repo tooling", "mesh": "Mesh"}
DOORS = {"story-scenes": ["Studio"], "index": []}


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
    gh.add_issue(8, "denominated programme", labels=["desk:pool"],
                 body="No fields here either.",
                 comments=["Board finish (DD #2116) — derivation under the adopted "
                           "organization: **Predicted row: programme.** Organized by "
                           "its citation, not by an area key."])
    gh.add_issue(9, "denominated smoke", labels=["desk:pool"],
                 body="No fields here either.",
                 comments=["Board finish (DD #2116) — derivation under the adopted "
                           "organization: **Predicted row: Smoke.**"])
    return gh


class SelectionTests(unittest.TestCase):
    def router(self, gh, lines):
        return rt.Router(gh, ROWS, DOORS, emit=lines.append)

    def test_row_selection_uses_the_derivation_not_the_cache(self):
        lines = []
        members, named = self.router(board(), lines).select({"row": "smoke"})
        # #1 by its birth field; #3 by its birth field despite the row:studio cache; #6 by its verified cache.
        self.assertEqual([m["number"] for m in members], [1, 3, 6, 9])
        self.assertTrue(any(n.startswith("#3: stale cache") for n in named), named)

    def test_exceptions_are_excluded_and_named(self):
        lines = []
        members, named = self.router(board(), lines).select({"row": "smoke"})
        self.assertTrue(any(n.startswith("#4: programme exception") for n in named), named)
        self.assertTrue(any(n.startswith("#5: door:story-scenes exception") for n in named), named)
        self.assertTrue(any(n.startswith("#7:") for n in named), named)
        # #8's only derivation is its denomination comment; it is named by it.
        self.assertTrue(any(n.startswith("#8: programme exception") for n in named), named)

    def test_state_desk_and_needs_dimensions(self):
        lines = []
        r = self.router(board(), lines)
        members, _ = r.select({"row": "smoke", "state": "buildable", "desk": "pool"})
        self.assertEqual([m["number"] for m in members], [1, 3, 6, 9])
        members, _ = r.select({"row": "smoke", "needs": "gpu"})
        self.assertEqual([m["number"] for m in members], [6])
        members, _ = r.select({"row": "smoke", "state": "awaiting-verdict"})
        self.assertEqual(members, [])
        members, _ = r.select({"state": "awaiting-verdict"})
        self.assertEqual([m["number"] for m in members], [5])

    def test_door_selection_by_exception_and_by_join(self):
        lines = []
        r = self.router(board(), lines)
        members, _ = r.select({"door": "story-scenes"})
        # #5 by its door: exception; #2 by the join (story-scenes governs the Studio row).
        self.assertEqual([m["number"] for m in members], [2, 5])


class RouteActTests(unittest.TestCase):
    def test_dry_run_posts_nothing(self):
        gh, lines = board(), []
        rt.Router(gh, ROWS, DOORS, emit=lines.append).route(
            {"row": "smoke", "state": "buildable", "desk": "pool"}, "hq", execute=False)
        self.assertEqual(gh.calls, [])
        self.assertTrue(any("membership: 4 issue(s)" in line for line in lines), lines)

    def test_membership_is_printed_before_the_first_post(self):
        shared = []

        class SharedGh(FakeGh):
            def comment(self, n, body):
                shared.append(("post", n))
                super().comment(n, body)

        gh = board()
        gh.__class__ = SharedGh
        rt.Router(gh, ROWS, DOORS, emit=lambda line: shared.append(("emit", line))).route(
            {"row": "smoke", "state": "buildable", "desk": "pool"}, "hq", execute=True)
        membership_at = next(i for i, e in enumerate(shared) if e[0] == "emit" and "membership:" in e[1])
        post_at = next(i for i, e in enumerate(shared) if e[0] == "post")
        self.assertLess(membership_at, post_at)

    def test_the_act_moves_the_desk_label_and_speaks_the_grammar(self):
        gh, lines = board(), []
        rt.Router(gh, ROWS, DOORS, emit=lines.append).route(
            {"row": "smoke", "state": "buildable", "desk": "pool"}, "hq", execute=True)
        for n in (1, 3, 6, 9):
            self.assertIn("desk:hq", gh.issues[n]["labels"])
            self.assertNotIn("desk:pool", gh.issues[n]["labels"])
            body = next(c for c in gh.issues[n]["comments"] if c.startswith("/route"))
            self.assertTrue(body.startswith("/route\n"), body)
            self.assertIn("Routed to desk:hq", body)
            self.assertIn("selection: row:smoke + state:buildable + desk:pool", body)
            kind, fields = rt.read_marker(body)
            self.assertEqual(kind, "route")
            self.assertEqual(fields["desk"], "hq")
            self.assertEqual(fields["via"], "row-smoke")
        # the unselected keep their desk
        self.assertIn("desk:pool", gh.issues[2]["labels"])
        self.assertFalse(any(c.startswith("/route") for c in gh.issues[2]["comments"]))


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
        self.assertEqual(rt.derive({"labels": [], "body": "**Predicted row:** programme"}, ROWS)[:2],
                         ("programme", None))
        self.assertEqual(rt.derive({"labels": [], "body": "Predicted row: door:index (design)"}, ROWS)[:2],
                         ("door", "index"))
        self.assertEqual(rt.derive({"labels": [], "body": "Predicted row: tools (the gate's home)"}, ROWS)[:2],
                         ("row", "repo-tooling"))
        self.assertEqual(rt.derive({"labels": ["row:bogus"], "body": ""}, ROWS)[0], "underived")
        self.assertEqual(rt.derive({"labels": [], "body": ""}, ROWS)[0], "underived")

    def test_denomination_comment_is_read_when_the_body_has_no_field(self):
        comment = ("Board finish (DD #2116) — derivation under the adopted "
                   "organization: **Predicted row: programme.** Organized by its citation.")
        # The pinned fixture (issue #2118): the comment is the only derivation.
        self.assertEqual(rt.derive({"labels": [], "body": "No fields here.",
                                     "comments": [comment]}, ROWS)[:2],
                         ("programme", None))
        self.assertEqual(rt.derive({"labels": [], "body": "",
                                     "comments": ["Board finish (DD #2116) — x: "
                                                  "**Predicted row: door:index.**"]}, ROWS)[:2],
                         ("door", "index"))
        self.assertEqual(rt.derive({"labels": [], "body": "",
                                     "comments": ["Board finish (DD #2116) — x: "
                                                  "**Predicted row: Smoke.**"]}, ROWS)[:2],
                         ("row", "smoke"))
        # A denominated no-row is named by its denomination, not by an absence.
        kind, _, note = rt.derive({"labels": [], "body": "",
                                   "comments": ["Board finish (DD #2116) — x: "
                                                "**Predicted row: none.**"]}, ROWS)
        self.assertEqual(kind, "underived")
        self.assertIn("denomination comment records no row", note)
        kind, _, note = rt.derive({"labels": [], "body": "",
                                   "comments": ["Board finish (DD #2116) — x: "
                                                "**Predicted row: underdetermined.**"]}, ROWS)
        self.assertEqual(kind, "underived")
        self.assertIn("underdetermined", note)

    def test_denomination_precedence_body_then_comment_then_cache(self):
        comment = "Board finish (DD #2116) — x: **Predicted row: programme.**"
        # The body birth field wins over the denomination comment.
        self.assertEqual(rt.derive({"labels": [], "body": "**Predicted row:** Smoke",
                                     "comments": [comment]}, ROWS)[:2], ("row", "smoke"))
        # The denomination comment wins over the cache label.
        self.assertEqual(rt.derive({"labels": ["row:smoke"], "body": "",
                                     "comments": [comment]}, ROWS)[:2], ("programme", None))
        # A comment that is not a board finish denominates nothing.
        self.assertEqual(rt.derive({"labels": ["row:smoke"], "body": "",
                                     "comments": ["Predicted row: programme"]}, ROWS)[:2],
                         ("row", "smoke"))

    def test_code_map_rows_parse_the_real_map(self):
        rows = rt.code_map_rows()
        for slug in ("smoke", "studio", "repo-tooling", "core-store-flow", "comfyui-client",
                     "package-shell", "mcp-server", "golden"):
            self.assertIn(slug, rows)


if __name__ == "__main__":
    unittest.main()
