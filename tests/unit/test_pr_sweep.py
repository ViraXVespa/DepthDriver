"""tools/pr_sweep.py with a fake GitHub: the zero-runs leg, the directive
leg, blocking, idempotence, lifting, and the label that is not ours.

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
CFG = {"label": "ci-suppressed", "grace_minutes": 10}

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

    def add_pr(self, n, head, draft=False, labels=(), updated_at=None, message="A tidy change", runs=3):
        self.prs[n] = {"number": n, "draft": draft, "head_sha": head, "labels": list(labels),
                       "updated_at": ps.fmt_time(updated_at or T0), "author": "someone",
                       "comments": []}
        self.commits[head] = {"message": message, "date": ps.fmt_time(updated_at or T0)}
        self.runs[head] = runs

    def push(self, n, head, message="A tidy change", runs=3, at=None):
        pr = self.prs[n]
        pr["head_sha"] = head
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
        gh = FakeGh()
        gh.add_pr(1, sha(1), runs=0, updated_at=T0)
        sweep(gh, now=T0 + timedelta(hours=2))
        out = sweep(gh, now=T0 + timedelta(hours=3))
        self.assertEqual(out, {1: "already-blocked"})
        self.assertEqual(len(gh.bot_comments(1)), 1)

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
        self.assertEqual(out, {1: "lifted"})
        self.assertNotIn("ci-suppressed", gh.prs[1]["labels"])
        self.assertEqual(len(gh.bot_comments(1)), 2)
        self.assertIn("Block lifted", gh.bot_comments(1)[1]["body"])

    def test_new_bad_head_blocks_again(self):
        gh = FakeGh()
        gh.add_pr(1, sha(1), runs=0, updated_at=T0)
        sweep(gh, now=T0 + timedelta(hours=2))
        gh.push(1, sha(2), runs=0, at=T0 + timedelta(hours=3))
        out = sweep(gh, now=T0 + timedelta(hours=4))
        self.assertEqual(out, {1: "blocked"})
        self.assertEqual(len(gh.bot_comments(1)), 2)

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
        self.assertEqual(out, {1: "blocked"})
        self.assertEqual(len(gh.bot_comments(1)), 1)

    def test_dry_run_changes_nothing(self):
        gh = FakeGh()
        gh.add_pr(1, sha(1), runs=0, updated_at=T0)
        out = sweep(gh, now=T0 + timedelta(hours=2), dry_run=True)
        self.assertEqual(out, {1: "blocked"})
        self.assertEqual(gh.bot_comments(1), [])
        self.assertNotIn("ci-suppressed", gh.prs[1]["labels"])


class Config(unittest.TestCase):
    def test_defaults_and_overrides(self):
        self.assertEqual(ps.parse_config(""), {"label": "ci-suppressed", "grace_minutes": 10})
        cfg = ps.parse_config("label: hold\ngrace_minutes: 30\n# a comment\n")
        self.assertEqual(cfg, {"label": "hold", "grace_minutes": 30})


class HttpClient(unittest.TestCase):
    def test_open_prs_and_counts_parse(self):
        gh = ps.Gh("owner/repo", "token")
        calls = []

        def fake_req(method, path, body=None, params=None):
            calls.append(path)
            if path.endswith("/pulls"):
                return ([{"number": 7, "draft": False, "head": {"sha": sha(7)},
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
        self.assertEqual(prs[0]["labels"], ["x"])
        self.assertEqual(gh.check_run_count(sha(7)), 0)
        self.assertEqual(gh.head_commit(sha(7))["message"], "A tidy change")


if __name__ == "__main__":
    unittest.main()
