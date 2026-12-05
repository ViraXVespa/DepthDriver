"""tools/claims.py with a fake GitHub: claim, already claimed, release, warning, expiry, the per-person limit."""
import importlib.util
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from datetime import datetime, timedelta, timezone

from tests.helpers import REPO

spec = importlib.util.spec_from_file_location("claims", REPO / "tools" / "claims.py")
cl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cl)

T0 = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
BOT = {"login": "github-actions[bot]", "type": "Bot"}


def user(login):
    return {"login": login, "type": "User"}


class FakeGh:
    """The same methods as tools/claims.Gh, kept in memory."""
    def __init__(self, label="claimed"):
        self.issues, self.prs, self.next_id, self.clock = {}, {}, 1, T0
        self.assignable = True
        self.label = label

    def add_issue(self, n, state="open", labels=(), assignees=()):
        self.issues[n] = {"number": n, "state": state, "labels": list(labels), "assignees": list(assignees),
                          "comments": [], "prs": []}

    def say(self, n, who, body, at=None):
        at = at or self.clock
        self.issues[n]["comments"].append({"id": self.next_id, "user": who, "body": body, "created_at": cl.fmt_time(at), "author_association": "NONE"})
        self.next_id += 1

    # the client interface
    def issue(self, n):
        i = self.issues[n]
        return {"number": n, "state": i["state"], "labels": list(i["labels"]), "assignees": list(i["assignees"])}

    def comments(self, n):
        return list(self.issues[n]["comments"])

    def comment(self, n, body):
        self.say(n, BOT, body)

    def add_label(self, n, label):
        if label not in self.issues[n]["labels"]:
            self.issues[n]["labels"].append(label)

    def remove_label(self, n, label):
        self.issues[n]["labels"].remove(label)

    def add_assignees(self, n, logins):
        if self.assignable:
            self.issues[n]["assignees"] += [l for l in logins if l not in self.issues[n]["assignees"]]
        return list(self.issues[n]["assignees"])

    def remove_assignees(self, n, logins):
        self.issues[n]["assignees"] = [a for a in self.issues[n]["assignees"] if a not in logins]

    def claimed_issues(self):
        return [n for n, i in self.issues.items() if self.label in i["labels"] and i["state"] == "open"]

    def linked_prs(self, n):
        return [self.prs[p] | {"number": p} for p in self.issues[n]["prs"]]

    def pr_events(self, p):
        return self.prs[p]["events"]

    def add_pr(self, number, issue, author, at, events=()):
        self.prs[number] = {"author": author, "created_at": cl.fmt_time(at), "events": [{"at": cl.fmt_time(a), "who": w, "kind": k} for a, w, k in events]}
        self.issues[issue]["prs"].append(number)


def make(now=T0, **cfg):
    gh = FakeGh()
    config = dict(cl.DEFAULTS) | cfg
    return gh, cl.Claims(gh, config, now=now)


def at(days, hours=0):
    return T0 + timedelta(days=days, hours=hours)


class Commands(unittest.TestCase):
    def test_first_line_commands(self):
        self.assertEqual(cl.command_of("/claim"), "claim")
        self.assertEqual(cl.command_of("\n  /Claim please"), "claim")
        self.assertEqual(cl.command_of("/release"), "release")
        self.assertIsNone(cl.command_of("I would /claim this"))
        self.assertIsNone(cl.command_of("thanks\n/claim"))
        self.assertIsNone(cl.command_of("/claimed already"))

    def test_events(self):
        gh, c = make()
        gh.add_issue(1)
        ev = lambda body, who="ana", **kw: {"action": "created", "issue": {"number": 1}, "comment": {"body": body, "user": user(who), **kw}}  # noqa: E731
        self.assertEqual(cl.run_event(c, "issue_comment", ev("hello")), "ignored")
        self.assertIn("ignored", cl.run_event(c, "issue_comment", {**ev("/claim"), "issue": {"number": 1, "pull_request": {}}}))
        bot = ev("/claim"); bot["comment"]["user"] = BOT
        self.assertIn("ignored", cl.run_event(c, "issue_comment", bot))
        self.assertEqual(cl.run_event(c, "issue_comment", ev("/claim")), "claimed")
        self.assertEqual(cl.run_event(c, "issue_comment", ev("/release", author_association="NONE")), "released")


class Claim(unittest.TestCase):
    def test_claim_assigns_labels_and_says_when_it_expires(self):
        gh, c = make()
        gh.add_issue(7)
        self.assertEqual(c.claim(7, "ana"), "claimed")
        self.assertEqual(gh.issues[7]["assignees"], ["ana"])
        self.assertEqual(gh.issues[7]["labels"], ["claimed"])
        body = gh.issues[7]["comments"][-1]["body"]
        self.assertIn("@ana is on it", body)
        self.assertIn("2026-12-08 12:00 UTC", body)        # 7 days after the claim
        self.assertIn("Closes #7", body)
        self.assertEqual(cl.read_marker(body)[0], "claim")

    def test_already_claimed_names_the_holder_and_expiry(self):
        gh, c = make()
        gh.add_issue(7)
        c.claim(7, "ana")
        c2 = cl.Claims(gh, c.cfg, now=at(1))
        self.assertEqual(c2.claim(7, "bo"), "taken")
        self.assertEqual(gh.issues[7]["assignees"], ["ana"])              # one claimant only
        reply = gh.issues[7]["comments"][-1]["body"]
        self.assertIn("@ana", reply)
        self.assertIn("2026-12-08 12:00 UTC", reply)
        self.assertIn("Thanks", reply)

    def test_holder_claiming_again_is_told_so(self):
        gh, c = make()
        gh.add_issue(7)
        c.claim(7, "ana")
        self.assertEqual(c.claim(7, "ana"), "already-yours")
        self.assertEqual(gh.issues[7]["assignees"], ["ana"])

    def test_hand_assigned_issue_is_not_claimable(self):
        gh, c = make()
        gh.add_issue(7, assignees=["maint"])
        self.assertEqual(c.claim(7, "ana"), "taken")
        self.assertIn("maintainer", gh.issues[7]["comments"][-1]["body"])
        self.assertEqual(gh.issues[7]["assignees"], ["maint"])

    def test_closed_issue_cannot_be_claimed(self):
        gh, c = make()
        gh.add_issue(7, state="closed")
        self.assertEqual(c.claim(7, "ana"), "closed")
        self.assertEqual(gh.issues[7]["labels"], [])

    def test_claim_still_works_when_github_will_not_assign(self):
        gh, c = make()
        gh.assignable = False
        gh.add_issue(7)
        self.assertEqual(c.claim(7, "ana"), "claimed")
        self.assertIn("tracked by the label", gh.issues[7]["comments"][-1]["body"])
        self.assertEqual(c.holder(gh.issue(7), gh.comments(7))[0], "ana")
        self.assertEqual(c.claim(7, "bo"), "taken")

    def test_per_person_limit(self):
        gh, c = make()
        for n in range(1, 6):
            gh.add_issue(n)
        for n in (1, 2, 3):
            self.assertEqual(c.claim(n, "ana"), "claimed")
        self.assertEqual(c.claim(4, "ana"), "limit")
        self.assertEqual(gh.issues[4]["labels"], [])
        self.assertIn("#1, #2, #3", gh.issues[4]["comments"][-1]["body"])
        self.assertEqual(c.claim(4, "bo"), "claimed")                      # others are not affected
        c.release_by(1, "ana", "NONE")
        self.assertEqual(c.claim(5, "ana"), "claimed")                     # a free slot again

    def test_limit_is_configurable(self):
        gh, c = make(max_active_claims=1)
        gh.add_issue(1); gh.add_issue(2)
        c.claim(1, "ana")
        self.assertEqual(c.claim(2, "ana"), "limit")


class Release(unittest.TestCase):
    def setUp(self):
        self.gh, self.c = make()
        self.gh.add_issue(7)
        self.c.claim(7, "ana")

    def test_holder_releases(self):
        self.assertEqual(self.c.release_by(7, "ana", "NONE"), "released")
        self.assertEqual(self.gh.issues[7]["assignees"], [])
        self.assertEqual(self.gh.issues[7]["labels"], [])
        self.assertIn("free again", self.gh.issues[7]["comments"][-1]["body"])
        self.assertEqual(self.c.claim(7, "bo"), "claimed")                 # and someone else can take it

    def test_maintainer_releases_anyones_claim(self):
        self.assertEqual(self.c.release_by(7, "maint", "OWNER"), "released")
        self.assertEqual(self.gh.issues[7]["assignees"], [])

    def test_stranger_cannot(self):
        self.assertEqual(self.c.release_by(7, "bo", "NONE"), "denied")
        self.assertEqual(self.gh.issues[7]["assignees"], ["ana"])
        self.assertIn("@ana", self.gh.issues[7]["comments"][-1]["body"])

    def test_nothing_to_release(self):
        self.gh.add_issue(8)
        self.assertEqual(self.c.release_by(8, "ana", "NONE"), "nothing")

    def test_closing_removes_the_label(self):
        self.gh.issues[7]["state"] = "closed"
        self.assertEqual(self.c.on_closed(7), "label-removed")
        self.assertEqual(self.gh.issues[7]["labels"], [])


class Sweep(unittest.TestCase):
    def claimed(self):
        gh, c = make(now=T0)
        gh.add_issue(7)
        c.claim(7, "ana")
        return gh

    def sweep(self, gh, now, **cfg):
        gh.clock = now                     # comments the sweep posts are stamped with the sweep time
        return cl.Claims(gh, dict(cl.DEFAULTS) | cfg, now=now).sweep()

    def test_quiet_claim_is_left_alone_before_the_warning(self):
        gh = self.claimed()
        self.assertEqual(self.sweep(gh, at(4, 23)), [(7, "active")])
        self.assertEqual(len(gh.issues[7]["comments"]), 1)

    def test_warning_after_five_days_once(self):
        gh = self.claimed()
        self.assertEqual(self.sweep(gh, at(5)), [(7, "warned")])
        warn = gh.issues[7]["comments"][-1]["body"]
        self.assertIn("@ana", warn)
        self.assertIn("2026-12-08 12:00 UTC", warn)
        self.assertEqual(gh.issues[7]["assignees"], ["ana"])               # still held
        self.assertEqual(self.sweep(gh, at(6)), [(7, "already-warned")])   # no second warning
        self.assertEqual(len(gh.issues[7]["comments"]), 2)

    def test_release_after_seven_days(self):
        gh = self.claimed()
        self.assertEqual(self.sweep(gh, at(7)), [(7, "released")])
        self.assertEqual(gh.issues[7]["assignees"], [])
        self.assertEqual(gh.issues[7]["labels"], [])
        self.assertIn("free again", gh.issues[7]["comments"][-1]["body"])
        self.assertEqual(self.sweep(gh, at(8)), [])                         # nothing left to look at

    def test_holder_comment_resets_the_clock(self):
        gh = self.claimed()
        gh.say(7, user("ana"), "making progress", at=at(4))
        self.assertEqual(self.sweep(gh, at(8)), [(7, "active")])            # 4 idle days
        self.assertEqual(self.sweep(gh, at(9)), [(7, "warned")])
        self.assertEqual(self.sweep(gh, at(11)), [(7, "released")])

    def test_other_peoples_comments_are_not_activity(self):
        gh = self.claimed()
        gh.say(7, user("bo"), "any news?", at=at(6))
        self.assertEqual(self.sweep(gh, at(7)), [(7, "released")])

    def test_pr_by_holder_counts_and_commits_extend_it(self):
        gh = self.claimed()
        gh.add_pr(20, 7, "ana", at(3), events=[(at(6), "ana", "commit")])
        self.assertEqual(self.sweep(gh, at(8)), [(7, "active")])            # last commit 2 days ago
        self.assertEqual(self.sweep(gh, at(11)), [(7, "warned")])
        self.assertEqual(self.sweep(gh, at(13)), [(7, "released")])

    def test_pr_by_someone_else_does_not_count(self):
        gh = self.claimed()
        gh.add_pr(20, 7, "bo", at(6), events=[(at(6), "bo", "commit")])
        self.assertEqual(self.sweep(gh, at(7)), [(7, "released")])

    def test_warning_is_sent_again_after_new_activity_goes_quiet(self):
        gh = self.claimed()
        self.sweep(gh, at(5))
        gh.say(7, user("ana"), "back", at=at(5, 1))
        self.assertEqual(self.sweep(gh, at(10, 1)), [(7, "warned")])

    def test_days_are_configured_in_one_place(self):
        gh = self.claimed()
        self.assertEqual(self.sweep(gh, at(2), warn_days=2, release_days=3), [(7, "warned")])
        self.assertEqual(self.sweep(gh, at(3), warn_days=2, release_days=3), [(7, "released")])

    def test_dry_run_changes_nothing(self):
        gh = self.claimed()
        result = cl.Claims(gh, dict(cl.DEFAULTS), now=at(9)).sweep(dry_run=True)
        self.assertEqual(result, [(7, "released")])
        self.assertEqual(gh.issues[7]["assignees"], ["ana"])
        self.assertEqual(len(gh.issues[7]["comments"]), 1)

    def test_hand_assigned_issues_never_expire(self):
        gh, c = make(now=at(30))
        gh.add_issue(8, labels=["claimed"], assignees=["maint"])
        self.assertEqual(c.sweep(), [(8, "skip")])
        self.assertEqual(gh.issues[8]["assignees"], ["maint"])

    def test_closed_claimed_issue_loses_the_label(self):
        gh = self.claimed()
        gh.issues[7]["state"] = "closed"
        gh.claimed_issues = lambda: [7]
        self.assertEqual(self.sweep(gh, at(1)), [(7, "closed")])
        self.assertEqual(gh.issues[7]["labels"], [])

    def test_released_claim_does_not_come_back_from_old_markers(self):
        gh = self.claimed()
        self.sweep(gh, at(7))
        gh.add_label(7, "claimed")            # a stray label with no claim marker after the release
        self.assertEqual(self.sweep(gh, at(8)), [(7, "skip")])


class PullRequests(unittest.TestCase):
    def test_links(self):
        self.assertEqual(cl.linked_issues("Closes #7 and fixes #9, resolves: #12. Mentions #3."), [7, 9, 12])
        self.assertEqual(cl.linked_issues("no link"), [])

    def test_check(self):
        gh, c = make()
        gh.add_issue(7); gh.add_issue(8)
        c.claim(7, "ana")
        self.assertEqual(c.check_pr({"author": "ana", "body": "Closes #7"}), [])
        self.assertIn("claimed by @ana", c.check_pr({"author": "bo", "body": "Closes #7"})[0])
        self.assertIn("not claimed", c.check_pr({"author": "bo", "body": "Closes #8"})[0])
        self.assertIn("does not say", c.check_pr({"author": "bo", "body": "tidy"})[0])


class Config(unittest.TestCase):
    def test_repo_config_is_valid(self):
        cfg = cl.load_config()
        self.assertEqual((cfg["warn_days"], cfg["release_days"], cfg["max_active_claims"]), (5, 7, 3))
        self.assertEqual(cfg["label"], "claimed")
        self.assertIn("OWNER", cfg["maintainer_associations"])

    def test_parse_and_validate(self):
        cfg = cl.parse_config("warn_days: 2  # x\nrelease_days: 4\nmax_active_claims: 1\nmaintainer_associations: [OWNER]\n")
        self.assertEqual((cfg["warn_days"], cfg["release_days"], cfg["max_active_claims"]), (2, 4, 1))
        self.assertEqual(cfg["maintainer_associations"], ["OWNER"])
        with self.assertRaises(ValueError):
            cl.parse_config("warn_days: 7\nrelease_days: 7\n")


class HttpClient(unittest.TestCase):
    """The real client against a tiny local server: paths, bodies and parsing."""
    def test_requests(self):
        seen = []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def reply(self, code, obj):
                raw = json.dumps(obj).encode()
                self.send_response(code); self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)

            def handle_any(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n)) if n else None
                seen.append((self.command, self.path, body, self.headers.get("Authorization")))
                path = self.path.split("?")[0]
                if path.endswith("/assignees") and self.command == "POST":
                    return self.reply(201, {"assignees": [{"login": a} for a in body["assignees"]]})
                if path.endswith("/issues") and self.command == "GET":
                    return self.reply(200, [{"number": 3}, {"number": 4, "pull_request": {}}])
                if path.endswith("/timeline"):
                    return self.reply(200, [{"event": "labeled"}, {"event": "cross-referenced", "source": {"issue": {"number": 9, "pull_request": {}, "user": {"login": "ana"}, "created_at": "2026-12-02T10:00:00Z"}}}])
                if path.endswith("/commits"):
                    return self.reply(200, [{"commit": {"committer": {"date": "2026-12-03T10:00:00Z"}}, "author": {"login": "ana"}}])
                if self.command == "DELETE" and "/labels/" in path:
                    return self.reply(404, {})
                return self.reply(200, [] if path.endswith("/comments") else {})

            do_GET = do_POST = do_DELETE = handle_any

        server = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            gh = cl.Gh("o/r", "tok", f"http://127.0.0.1:{server.server_port}")
            self.assertEqual(gh.add_assignees(5, ["ana"]), ["ana"])
            gh.remove_assignees(5, ["ana"])
            gh.remove_label(5, "claimed")                     # a 404 on delete is fine
            self.assertEqual(gh.claimed_issues(), [3])        # pull requests are not issues to claim
            self.assertEqual(gh.linked_prs(5), [{"number": 9, "author": "ana", "created_at": "2026-12-02T10:00:00Z"}])
            self.assertEqual(gh.pr_events(9), [{"at": "2026-12-03T10:00:00Z", "who": "ana", "kind": "commit"}])
        finally:
            server.shutdown(); server.server_close()
        self.assertTrue(all(auth == "Bearer tok" for *_, auth in seen))
        self.assertIn(("DELETE", "/repos/o/r/issues/5/assignees", {"assignees": ["ana"]}, "Bearer tok"), seen)


if __name__ == "__main__":
    unittest.main()
