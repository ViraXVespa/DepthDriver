"""tools/pr_sweep.py with a fake GitHub: the zero-runs leg, the directive
leg, blocking, idempotence, lifting, and the label that is not ours;
and the head-movement axis (issue #2213): cure-ready naming on an
unmoved conflicted or unverifiable head, its window, and its lift.

The directive inputs are assembled from fragments in this file too, split
at different points than the module's own assembly, so the literal
directive appears nowhere in the repo (issue #2133's amendment) and the
two independent fragmentations agreeing is itself part of the check.
"""
import importlib.util
import unittest
from datetime import datetime, timedelta, timezone

from tests.helpers import REPO

spec = importlib.util.spec_from_file_location("pr_sweep", REPO / "tools" / "pr_sweep.py")
ps = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ps)

T0 = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
BOT = {"login": "github-actions[bot]", "type": "Bot"}
CFG = {"label": "ci-suppressed", "grace_minutes": 10,
       "cure_label": "cure-ready", "stale_minutes": 30}

# Directive forms, fragment-assembled (see the module docstring above).
DIR_A = "[" + "s" + "kip " + "c" + "i" + "]"
DIR_B = "[" + "CI" + " SK" + "IP" + "]"
DIR_C = "[" + "n" + "o c" + "i" + "]"
DIR_D = "[" + "act" + "ions sk" + "ip" + "]"
TRAILER = "sk" + "ip-" + "checks: true"


def sha(n: int) -> str:
    return f"{n:040d}"


class FakeGh:
    """The same methods as tools/pr_sweep.Gh, kept in memory."""

    def __init__(self):
        self.prs = {}
        self.commits = {}
        self.runs = {}
        self.next_id = 1

    def add_pr(self, n, head, draft=False, labels=(), updated_at=None, message="A tidy change", runs=3,
               state="clean"):
        self.prs[n] = {"number": n, "draft": draft, "head_sha": head, "labels": list(labels),
                       "mergeable_state": state,
                       "updated_at": ps.fmt_time(updated_at or T0), "author": "someone",
                       "comments": []}
        self.commits[head] = {"message": message, "date": ps.fmt_time(updated_at or T0)}
        self.runs[head] = runs

    def push(self, n, head, message="A tidy change", runs=3, at=None, state="clean"):
        pr = self.prs[n]
        pr["head_sha"] = head
        pr["mergeable_state"] = state
        pr["updated_at"] = ps.fmt_time(at or T0)
        self.commits[head] = {"message": message, "date": ps.fmt_time(at or T0)}
        self.runs[head] = runs

    def say(self, n, who, body):
        self.prs[n]["comments"].append({"id": self.next_id, "user": who, "body": body,
                                        "created_at": ps.fmt_time(T0)})
        self.next_id += 1

    def bot_comments(self, n):
        return [c for c in self.prs[n]["comments"] if c["user"] is BOT]

    # the client interface
    def open_prs(self):
        return [{k: (list(v) if k == "labels" else v) for k, v in pr.items() if k != "comments"}
                for pr in self.prs.values()]

    def pr_comments(self, n):
        return list(self.prs[n]["comments"])

    def comment(self, n, body):
        self.say(n, BOT, body)

    def add_label(self, n, label):
        if label not in self.prs[n]["labels"]:
            self.prs[n]["labels"].append(label)

    def remove_label(self, n, label):
        self.prs[n]["labels"].remove(label)

    def head_commit(self, s):
        return dict(self.commits[s])

    def check_run_count(self, s):
        return self.runs[s]


def sweep(gh, now=T0, dry_run=False):
    return dict(ps.PrSweep(gh, CFG, now=now).sweep(dry_run=dry_run))


class DirectiveScan(unittest.TestCase):
    def test_each_bracketed_form_matches(self):
        for form in (DIR_A, DIR_B, DIR_C, DIR_D):
            self.assertTrue(ps.carries_directive(f"Carry the thing {form}"), form)

    def test_trailer_form_matches(self):
        self.assertTrue(ps.carries_directive(f"Some subject\n\n{TRAILER}\n"))

    def test_prose_mentions_do_not_match(self):
        self.assertFalse(ps.carries_directive("Skip the cache warm-up step"))
        self.assertFalse(ps.carries_directive("This change does not suppress ci"))
        self.assertFalse(ps.carries_directive("Document the directive in prose"))
        self.assertFalse(ps.carries_directive(""))


class Sweep(unittest.TestCase):
    def test_healthy_pr_is_clean(self):
        gh = FakeGh()
        gh.add_pr(1, sha(1))
        self.assertEqual(sweep(gh), {1: "clean"})
        self.assertEqual(gh.bot_comments(1), [])
        self.assertNotIn("ci-suppressed", gh.prs[1]["labels"])

    def test_zero_runs_within_grace_waits(self):
        gh = FakeGh()
        gh.add_pr(1, sha(1), runs=0, updated_at=T0)
        self.assertEqual(sweep(gh, now=T0 + timedelta(minutes=9)), {1: "clean"})

    def test_zero_runs_past_grace_blocks(self):
        gh = FakeGh()
        gh.add_pr(1, sha(1), runs=0, updated_at=T0)
        out = sweep(gh, now=T0 + timedelta(minutes=11))
        self.assertEqual(out, {1: "blocked"})
        self.assertIn("ci-suppressed", gh.prs[1]["labels"])
        self.assertEqual(len(gh.bot_comments(1)), 1)
        self.assertIn("zero check runs", gh.bot_comments(1)[0]["body"])

    def test_block_is_idempotent_for_the_same_head(self):
        # At these ages the unmoved zero-runs head is also cure-ready
        # (issue #2213): both namings stand, and neither repeats.
        gh = FakeGh()
        gh.add_pr(1, sha(1), runs=0, updated_at=T0)
        sweep(gh, now=T0 + timedelta(hours=2))
        out = sweep(gh, now=T0 + timedelta(hours=3))
        self.assertEqual(out, {1: "already-blocked+already-cure-ready"})
        self.assertEqual(len(gh.bot_comments(1)), 2)

    def test_directive_blocks_even_with_runs(self):
        gh = FakeGh()
        gh.add_pr(1, sha(1), runs=5, message=f"Carry the table {DIR_A}")
        out = sweep(gh)
        self.assertEqual(out, {1: "blocked"})
        self.assertIn("suppression directive", gh.bot_comments(1)[0]["body"])

    def test_directive_blocks_a_draft(self):
        gh = FakeGh()
        gh.add_pr(1, sha(1), draft=True, runs=0, message=f"WIP {DIR_B}")
        self.assertEqual(sweep(gh, now=T0 + timedelta(hours=2)), {1: "blocked"})

    def test_draft_with_zero_runs_is_not_blocked(self):
        gh = FakeGh()
        gh.add_pr(1, sha(1), draft=True, runs=0, updated_at=T0)
        self.assertEqual(sweep(gh, now=T0 + timedelta(hours=2)), {1: "clean"})

    def test_clean_head_lifts_the_block(self):
        gh = FakeGh()
        gh.add_pr(1, sha(1), runs=0, updated_at=T0)
        sweep(gh, now=T0 + timedelta(hours=2))
        gh.push(1, sha(2), runs=4, at=T0 + timedelta(hours=3))
        out = sweep(gh, now=T0 + timedelta(hours=3))
        self.assertEqual(out, {1: "lifted+cure-lifted"})
        self.assertNotIn("ci-suppressed", gh.prs[1]["labels"])
        self.assertNotIn("cure-ready", gh.prs[1]["labels"])
        self.assertEqual(len(gh.bot_comments(1)), 4)
        self.assertIn("Block lifted", gh.bot_comments(1)[2]["body"])
        self.assertIn("Cure-ready lifted", gh.bot_comments(1)[3]["body"])

    def test_new_bad_head_blocks_again(self):
        gh = FakeGh()
        gh.add_pr(1, sha(1), runs=0, updated_at=T0)
        sweep(gh, now=T0 + timedelta(hours=2))
        gh.push(1, sha(2), runs=0, at=T0 + timedelta(hours=3))
        out = sweep(gh, now=T0 + timedelta(hours=4))
        self.assertEqual(out, {1: "blocked+cure-ready"})
        self.assertEqual(len(gh.bot_comments(1)), 4)

    def test_label_without_our_block_is_left_alone(self):
        gh = FakeGh()
        gh.add_pr(1, sha(1), labels=("ci-suppressed",))
        self.assertEqual(sweep(gh), {1: "label-not-ours"})
        self.assertIn("ci-suppressed", gh.prs[1]["labels"])
        self.assertEqual(gh.bot_comments(1), [])

    def test_quoted_marker_in_a_human_comment_is_not_state(self):
        gh = FakeGh()
        gh.add_pr(1, sha(1), runs=0, updated_at=T0)
        gh.say(1, {"login": "someone", "type": "User"},
               ps.marker("block", head=sha(1)))
        out = sweep(gh, now=T0 + timedelta(hours=2))
        self.assertEqual(out, {1: "blocked+cure-ready"})
        self.assertEqual(len(gh.bot_comments(1)), 2)
        self.assertIn("zero check runs", gh.bot_comments(1)[0]["body"])

    def test_dry_run_changes_nothing(self):
        gh = FakeGh()
        gh.add_pr(1, sha(1), runs=0, updated_at=T0)
        out = sweep(gh, now=T0 + timedelta(hours=2), dry_run=True)
        self.assertEqual(out, {1: "blocked+cure-ready"})
        self.assertEqual(gh.bot_comments(1), [])
        self.assertNotIn("ci-suppressed", gh.prs[1]["labels"])
        self.assertNotIn("cure-ready", gh.prs[1]["labels"])


class CureLeg(unittest.TestCase):
    """Issue #2213's acceptance: the head-movement axis names a stalled
    branch cure-ready with the head's last movement time on its face,
    and a head that moved inside the window is left alone."""

    def test_conflicted_unmoved_head_is_cure_ready(self):
        gh = FakeGh()
        gh.add_pr(1, sha(1), runs=6, state="dirty", updated_at=T0)
        out = sweep(gh, now=T0 + timedelta(minutes=31))
        self.assertEqual(out, {1: "cure-ready"})
        self.assertIn("cure-ready", gh.prs[1]["labels"])
        self.assertNotIn("ci-suppressed", gh.prs[1]["labels"])
        self.assertEqual(len(gh.bot_comments(1)), 1)
        body = gh.bot_comments(1)[0]["body"]
        # The head's last movement time stands on the report's face.
        self.assertIn(ps.fmt_time(T0), body)
        self.assertIn("in conflict", body)
        self.assertIn("not branch movement", body)

    def test_conflicted_head_inside_the_window_is_left_alone(self):
        gh = FakeGh()
        gh.add_pr(1, sha(1), runs=6, state="dirty", updated_at=T0)
        out = sweep(gh, now=T0 + timedelta(minutes=29))
        self.assertEqual(out, {1: "clean"})
        self.assertEqual(gh.bot_comments(1), [])
        self.assertNotIn("cure-ready", gh.prs[1]["labels"])

    def test_owner_activity_does_not_count_as_movement(self):
        # The PR's updated_at is fresh (the owner is visibly active)
        # while the head commit itself is hours old: still cure-ready.
        gh = FakeGh()
        gh.add_pr(1, sha(1), runs=6, state="dirty", updated_at=T0)
        gh.prs[1]["updated_at"] = ps.fmt_time(T0 + timedelta(hours=3))
        out = sweep(gh, now=T0 + timedelta(hours=3))
        self.assertEqual(out, {1: "cure-ready"})

    def test_zero_runs_and_unmoved_head_gets_both_namings(self):
        gh = FakeGh()
        gh.add_pr(1, sha(1), runs=0, updated_at=T0)
        out = sweep(gh, now=T0 + timedelta(hours=1))
        self.assertEqual(out, {1: "blocked+cure-ready"})
        self.assertIn("ci-suppressed", gh.prs[1]["labels"])
        self.assertIn("cure-ready", gh.prs[1]["labels"])
        self.assertEqual(len(gh.bot_comments(1)), 2)

    def test_cure_naming_is_idempotent_for_the_same_head(self):
        gh = FakeGh()
        gh.add_pr(1, sha(1), runs=6, state="dirty", updated_at=T0)
        sweep(gh, now=T0 + timedelta(hours=1))
        out = sweep(gh, now=T0 + timedelta(hours=2))
        self.assertEqual(out, {1: "already-cure-ready"})
        self.assertEqual(len(gh.bot_comments(1)), 1)

    def test_head_movement_lifts_the_cure_naming(self):
        gh = FakeGh()
        gh.add_pr(1, sha(1), runs=6, state="dirty", updated_at=T0)
        sweep(gh, now=T0 + timedelta(hours=1))
        gh.push(1, sha(2), runs=6, at=T0 + timedelta(hours=2))
        out = sweep(gh, now=T0 + timedelta(hours=2))
        self.assertEqual(out, {1: "cure-lifted"})
        self.assertNotIn("cure-ready", gh.prs[1]["labels"])
        self.assertEqual(len(gh.bot_comments(1)), 2)
        self.assertIn("Cure-ready lifted", gh.bot_comments(1)[1]["body"])

    def test_draft_conflicted_head_is_not_named(self):
        gh = FakeGh()
        gh.add_pr(1, sha(1), draft=True, runs=0, state="dirty", updated_at=T0)
        out = sweep(gh, now=T0 + timedelta(hours=3))
        self.assertEqual(out, {1: "clean"})
        self.assertEqual(gh.bot_comments(1), [])

    def test_uncomputed_mergeable_state_is_not_a_conflict(self):
        gh = FakeGh()
        gh.add_pr(1, sha(1), runs=6, state="unknown", updated_at=T0)
        out = sweep(gh, now=T0 + timedelta(hours=3))
        self.assertEqual(out, {1: "clean"})

    def test_cure_label_without_our_naming_is_left_alone(self):
        gh = FakeGh()
        gh.add_pr(1, sha(1), runs=6, labels=("cure-ready",))
        self.assertEqual(sweep(gh), {1: "cure-label-not-ours"})
        self.assertIn("cure-ready", gh.prs[1]["labels"])
        self.assertEqual(gh.bot_comments(1), [])


class Config(unittest.TestCase):
    def test_defaults_and_overrides(self):
        self.assertEqual(ps.parse_config(""), {"label": "ci-suppressed", "grace_minutes": 10,
                                               "cure_label": "cure-ready", "stale_minutes": 30})
        cfg = ps.parse_config("label: hold\ngrace_minutes: 30\n# a comment\n")
        self.assertEqual(cfg, {"label": "hold", "grace_minutes": 30,
                               "cure_label": "cure-ready", "stale_minutes": 30})
        cfg = ps.parse_config("cure_label: needs-cure\nstale_minutes: 45\n")
        self.assertEqual(cfg["cure_label"], "needs-cure")
        self.assertEqual(cfg["stale_minutes"], 45)


class HttpClient(unittest.TestCase):
    def test_open_prs_and_counts_parse(self):
        gh = ps.Gh("owner/repo", "token")
        calls = []

        def fake_req(method, path, body=None, params=None):
            calls.append(path)
            if path.endswith("/pulls"):
                return ([{"number": 7, "draft": False, "head": {"sha": sha(7)},
                          "mergeable_state": "dirty",
                          "labels": [{"name": "x"}], "updated_at": "2026-12-15T12:00:00Z",
                          "user": {"login": "someone"}}], {})
            if "/check-runs" in path:
                return ({"total_count": 0}, {})
            if "/commits/" in path:
                return ({"commit": {"message": "A tidy change",
                                    "committer": {"date": "2026-12-15T12:00:00Z"}}}, {})
            raise AssertionError(path)

        gh._req = fake_req
        prs = gh.open_prs()
        self.assertEqual(prs[0]["head_sha"], sha(7))
        self.assertEqual(prs[0]["mergeable_state"], "dirty")
        self.assertEqual(prs[0]["labels"], ["x"])
        self.assertEqual(gh.check_run_count(sha(7)), 0)
        self.assertEqual(gh.head_commit(sha(7))["message"], "A tidy change")


if __name__ == "__main__":
    unittest.main()
