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
        self.events = {}
        self.assignable = True
        self.label = label
        self.repo_label_set = ["claimed", "blocked", "desk:pool", "desk:hq", "desk:cutter", "desk:hub", "desk:marketing"]

    def add_issue(self, n, state="open", labels=(), assignees=()):
        self.issues[n] = {"number": n, "state": state, "labels": list(labels), "assignees": list(assignees),
                          "comments": [], "prs": []}
        self.events[n] = [{"event": "labeled", "label": l, "at": cl.fmt_time(self.clock)} for l in labels]

    def say(self, n, who, body, at=None, association="NONE"):
        at = at or self.clock
        self.issues[n]["comments"].append({"id": self.next_id, "user": who, "body": body, "created_at": cl.fmt_time(at), "author_association": association})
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
            self.events[n].append({"event": "labeled", "label": label, "at": cl.fmt_time(self.clock)})

    def remove_label(self, n, label):
        self.issues[n]["labels"].remove(label)
        self.events[n].append({"event": "unlabeled", "label": label, "at": cl.fmt_time(self.clock)})

    def label_events(self, n):
        return list(self.events[n])

    def add_assignees(self, n, logins):
        if self.assignable:
            self.issues[n]["assignees"] += [l for l in logins if l not in self.issues[n]["assignees"]]
        return list(self.issues[n]["assignees"])

    def remove_assignees(self, n, logins):
        self.issues[n]["assignees"] = [a for a in self.issues[n]["assignees"] if a not in logins]

    def claimed_issues(self):
        # Mirrors the real client: claimed issues in any state, so the
        # sweep can see (and release) claims left on closed issues (#2147).
        return [n for n, i in self.issues.items() if self.label in i["labels"]]

    def repo_labels(self):
        return list(self.repo_label_set)

    def linked_prs(self, n):
        return [self.prs[p] | {"number": p} for p in self.issues[n]["prs"]]

    def pr_events(self, p):
        return self.prs[p]["events"]

    def add_pr(self, number, issue, author, at, events=(), state="open", merged_at=None):
        self.prs[number] = {"author": author, "created_at": cl.fmt_time(at), "state": state,
                            "merged_at": merged_at,
                            "events": [{"at": cl.fmt_time(a), "who": w, "kind": k} for a, w, k in events]}
        self.issues[issue]["prs"].append(number)

    def open_issues(self):
        return sorted(n for n, i in self.issues.items() if i["state"] == "open")


def make(now=T0, **cfg):
    gh = FakeGh()
    config = dict(cl.DEFAULTS) | cfg
    return gh, cl.Claims(gh, config, now=now)


def claim_act(gh, c, n, who, desk=None):
    """The production shape (issue #2532): the claimant's /claim comment
    stands on the issue first — it is the act and its record — and the
    bot answers it. Tests that read the hold back must go through here,
    not call claim() on a bare face."""
    body = "/claim" + (f" desk:{desk}" if desk else "")
    gh.say(n, user(who), body, at=c.now)
    return c.claim(n, who, desk)


def at(minutes):
    return T0 + timedelta(minutes=minutes)


class Commands(unittest.TestCase):
    def test_first_line_commands(self):
        self.assertEqual(cl.command_of("/claim"), "claim")
        self.assertEqual(cl.command_of("\n  /Claim please"), "claim")
        self.assertEqual(cl.command_of("/release"), "release")
        self.assertEqual(cl.command_of("/checkin pushed the parser"), "checkin")
        self.assertIsNone(cl.command_of("I would /claim this"))
        self.assertIsNone(cl.command_of("thanks\n/claim"))
        self.assertIsNone(cl.command_of("/claimed already"))

    def test_events(self):
        gh, c = make()
        gh.add_issue(1)
        ev = lambda body, who="ana", **kw: {"action": "created", "issue": {"number": 1}, "comment": {"body": body, "user": user(who), **kw}}  # noqa: E731
        self.assertEqual(cl.run_event(c, "issue_comment", ev("hello")), "ignored")
        pr = {**ev("/claim"), "issue": {"number": 1, "pull_request": {}}}
        self.assertIn("ignored", cl.run_event(c, "issue_comment", pr))      # /claim means nothing on a PR
        bot = ev("/claim"); bot["comment"]["user"] = BOT
        self.assertIn("ignored", cl.run_event(c, "issue_comment", bot))
        # The comment stands on the issue before the bot answers it — it
        # is the act and its record (#2532), so the fake says it first.
        gh.say(1, user("ana"), "/claim")
        self.assertEqual(cl.run_event(c, "issue_comment", ev("/claim")), "claimed")
        gh.say(1, user("ana"), "/checkin")
        self.assertEqual(cl.run_event(c, "issue_comment", ev("/checkin")), "checked-in")
        gh.say(1, user("ana"), "/release")
        self.assertEqual(cl.run_event(c, "issue_comment", ev("/release", author_association="NONE")), "released")
        # The whole cycle posted nothing of the bot's: the three comments
        # on the face are the claimant's own binding acts.
        self.assertEqual([cm["user"]["login"] for cm in gh.issues[1]["comments"]], ["ana", "ana", "ana"])

    def test_checkin_from_the_pull_request(self):
        gh, c = make()
        gh.add_issue(1); gh.add_issue(30)          # 30 is the pull request's own conversation
        claim_act(gh, c, 1, "ana")
        pr_event = lambda who, body: {"action": "created", "issue": {"number": 30, "pull_request": {}, "body": "Closes #1"},  # noqa: E731
                                      "comment": {"body": body, "user": user(who)}}
        self.assertEqual(cl.run_event(c, "issue_comment", pr_event("ana", "/checkin")), "checked-in")
        self.assertEqual(len(gh.issues[1]["comments"]), 1)                 # a checkin is answered by silence (#2532)
        self.assertEqual(cl.run_event(c, "issue_comment", pr_event("bo", "/checkin")), "pr-checkin-unlinked")
        self.assertEqual(cl.run_event(c, "issue_comment", pr_event("ana", "looks good")), "ignored (pull request)")


class Claim(unittest.TestCase):
    def test_claim_assigns_labels_and_posts_nothing(self):
        # The claim's record is the claimant's own /claim comment (#2532):
        # the bot's acts are its writes — label, assignment — and its
        # success path posts no notice of its own.
        gh, c = make()
        gh.add_issue(7)
        gh.add_pr(20, 7, "cy", at(-200))                     # earlier work by someone else: still no pointer comment
        self.assertEqual(claim_act(gh, c, 7, "ana"), "claimed")
        self.assertEqual(gh.issues[7]["assignees"], ["ana"])
        self.assertEqual(gh.issues[7]["labels"], ["claimed"])
        self.assertEqual([cm["body"] for cm in gh.issues[7]["comments"]], ["/claim"])
        self.assertEqual(c.holder(gh.issue(7), gh.comments(7)), ("ana", T0, True))

    def test_already_claimed_names_the_holder_and_expiry(self):
        gh, c = make()
        gh.add_issue(7)
        claim_act(gh, c, 7, "ana")
        c2 = cl.Claims(gh, c.cfg, now=at(30))
        self.assertEqual(c2.claim(7, "bo"), "taken")
        self.assertEqual(gh.issues[7]["assignees"], ["ana"])              # one claimant only
        reply = gh.issues[7]["comments"][-1]["body"]
        self.assertIn("@ana", reply)
        self.assertIn("14:30 UTC", reply)
        self.assertIn("Thanks", reply)

    def test_expiry_shown_moves_with_activity(self):
        gh, c = make()
        gh.add_issue(7)
        claim_act(gh, c, 7, "ana")
        gh.say(7, user("ana"), "still here", at=at(60))
        c.claim(7, "bo")
        self.assertIn("15:30 UTC", gh.issues[7]["comments"][-1]["body"])

    def test_holder_claiming_again_is_told_so(self):
        gh, c = make()
        gh.add_issue(7)
        claim_act(gh, c, 7, "ana")
        self.assertEqual(c.claim(7, "ana"), "already-yours")
        self.assertEqual(gh.issues[7]["assignees"], ["ana"])

    def test_hand_assigned_issue_is_not_claimable(self):
        gh, c = make()
        gh.add_issue(7, assignees=["maint"])
        self.assertEqual(c.claim(7, "ana"), "taken")
        self.assertIn("maintainer", gh.issues[7]["comments"][-1]["body"])
        self.assertEqual(gh.issues[7]["assignees"], ["maint"])

    def test_hand_assignee_claiming_stands_the_claim_up(self):
        # Issue #2455 (probe P-01 at H1): the fixed form — a hand-set assignee
        # plus the holder's own /claim — drew "you already hold this one" and
        # stood nothing up: no `claimed` label, no claim record, while the
        # release of the same hold took effect. The claim convention's
        # moves are one act, so the holder's /claim converts the hand hold
        # into the bot's claim in the same act, desk move included; the
        # /claim comment itself is the record the ledger read answers from.
        gh, c = make()
        gh.add_issue(7, labels=["desk:pool"], assignees=["ana"])
        self.assertEqual(claim_act(gh, c, 7, "ana", desk="hq"), "claimed")
        self.assertEqual(sorted(gh.issues[7]["labels"]), ["claimed", "desk:hq"])
        self.assertEqual(c.holder(gh.issue(7), gh.comments(7)), ("ana", T0, True))
        # The release half of the same two-phase shape frees it, silently.
        self.assertEqual(c.release_by(7, "ana", "NONE"), "released")
        self.assertEqual(gh.issues[7]["assignees"], [])
        self.assertEqual(gh.issues[7]["labels"], ["desk:pool"])
        self.assertEqual([cm["user"]["login"] for cm in gh.issues[7]["comments"]], ["ana"])

    def test_hand_assignee_claiming_without_a_desk_keeps_the_standing_labels(self):
        # The probe issue's own shape (#2450): desk:pool standing, no desk
        # named — the claim stands its label up and moves nothing else.
        gh, c = make()
        gh.add_issue(7, labels=["desk:pool", "probe"], assignees=["ana"])
        self.assertEqual(claim_act(gh, c, 7, "ana"), "claimed")
        self.assertEqual(sorted(gh.issues[7]["labels"]), ["claimed", "desk:pool", "probe"])

    def test_closed_issue_cannot_be_claimed(self):
        gh, c = make()
        gh.add_issue(7, state="closed")
        self.assertEqual(c.claim(7, "ana"), "closed")
        self.assertEqual(gh.issues[7]["labels"], [])

    def test_claim_still_works_when_github_will_not_assign(self):
        # The claim is tracked by the label and the claim comment itself;
        # the ledger read needs no assignee for a hold in the record.
        gh, c = make()
        gh.assignable = False
        gh.add_issue(7)
        self.assertEqual(claim_act(gh, c, 7, "ana"), "claimed")
        self.assertEqual(gh.issues[7]["assignees"], [])
        self.assertEqual(c.holder(gh.issue(7), gh.comments(7))[0], "ana")
        self.assertEqual(c.claim(7, "bo"), "taken")

    def test_per_person_limit(self):
        gh, c = make()
        for n in range(1, 13):
            gh.add_issue(n)
        for n in range(1, 11):
            self.assertEqual(claim_act(gh, c, n, "ana"), "claimed")
        self.assertEqual(c.claim(11, "ana"), "limit")
        self.assertEqual(gh.issues[11]["labels"], [])
        self.assertIn("#1, ..., #10", gh.issues[11]["comments"][-1]["body"])
        self.assertEqual(claim_act(gh, c, 11, "bo"), "claimed")             # others are not affected
        c.release_by(1, "ana", "NONE")
        self.assertEqual(claim_act(gh, c, 12, "ana"), "claimed")             # a free slot again

    def test_limit_is_configurable(self):
        gh, c = make(max_active_claims=1)
        gh.add_issue(1); gh.add_issue(2)
        c.claim(1, "ana")
        self.assertEqual(c.claim(2, "ana"), "limit")


class Checkin(unittest.TestCase):
    def test_checkin_counts_and_posts_nothing(self):
        # The /checkin comment itself is the activity the expiry reads;
        # a successful checkin is answered by silence (#2532).
        gh, c = make()
        gh.add_issue(7)
        claim_act(gh, c, 7, "ana")
        gh.say(7, user("ana"), "/checkin", at=at(80))
        c2 = cl.Claims(gh, c.cfg, now=at(80))
        self.assertEqual(c2.checkin(7, "ana"), "checked-in")
        self.assertEqual(len(gh.issues[7]["comments"]), 2)                 # the /claim and the /checkin, both hers
        self.assertEqual(c2.claim(7, "bo"), "taken")
        self.assertIn("15:50 UTC", gh.issues[7]["comments"][-1]["body"])    # checkin at 13:20 + 2½ hours

    def test_others_cannot_check_in(self):
        gh, c = make()
        gh.add_issue(7)
        claim_act(gh, c, 7, "ana")
        self.assertEqual(c.checkin(7, "bo"), "not-holder")
        self.assertIn("@ana", gh.issues[7]["comments"][-1]["body"])

    def test_checkin_counts_as_activity(self):
        gh, c = make()
        gh.add_issue(7)
        claim_act(gh, c, 7, "ana")
        gh.say(7, user("ana"), "/checkin", at=at(100))      # the comment is what counts
        self.assertEqual(cl.Claims(gh, c.cfg, now=at(130)).sweep(), [(7, "active")])


class Release(unittest.TestCase):
    def setUp(self):
        self.gh, self.c = make()
        self.gh.add_issue(7)
        claim_act(self.gh, self.c, 7, "ana")

    def test_holder_releases(self):
        self.assertEqual(self.c.release_by(7, "ana", "NONE"), "released")
        self.assertEqual(self.gh.issues[7]["assignees"], [])
        self.assertEqual(self.gh.issues[7]["labels"], [])
        # A release posts nothing (#2532): the only comment on the face
        # is the claimant's own /claim. The handoff pointer that the old
        # release notice carried now rides the sweep's lapse note alone
        # (see Sweep's release tests).
        self.assertEqual([cm["body"] for cm in self.gh.issues[7]["comments"]], ["/claim"])
        self.assertEqual(claim_act(self.gh, self.c, 7, "bo"), "claimed")   # and someone else can take it

    def test_release_takes_the_active_label_off_with_claimed(self):
        # Issue #2548: the claim's board companion `active` is not this
        # bot's to apply (the claim path stands as it is), but a release
        # that left it standing still read as held. Both labels come off
        # in the same act; a label outside the claim set stays.
        gh, c = make()
        gh.add_issue(7, labels=["desk:pool", "blocked"])
        claim_act(gh, c, 7, "ana", desk="cutter")
        gh.add_label(7, "active")
        self.assertIn("active", gh.issues[7]["labels"])
        self.assertIn("claimed", gh.issues[7]["labels"])
        self.assertIn("desk:cutter", gh.issues[7]["labels"])
        self.assertEqual(c.release_by(7, "ana", "NONE"), "released")
        self.assertEqual(sorted(gh.issues[7]["labels"]), ["blocked", "desk:pool"])
        self.assertEqual(gh.issues[7]["assignees"], [])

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

    def test_closing_frees_the_hold_whole(self):
        # Issue #2649: the close once removed the `claimed` label alone,
        # so the assignee the bot stood up at the claim stayed standing
        # on the closed card for good. The close now runs the release's
        # own free: assignee and label both come off.
        self.gh.issues[7]["state"] = "closed"
        self.assertEqual(self.c.on_closed(7), "freed")
        self.assertEqual(self.gh.issues[7]["labels"], [])
        self.assertEqual(self.gh.issues[7]["assignees"], [])

    def test_closing_takes_the_active_label_off_and_returns_the_desk(self):
        # The close frees exactly what a release frees (issue #2649):
        # `active` comes off with `claimed`, and the claim's desk move
        # is returned, so the closed card reads as nobody's.
        gh, c = make()
        gh.add_issue(7, labels=["desk:pool", "blocked"])
        claim_act(gh, c, 7, "ana", desk="cutter")
        gh.add_label(7, "active")
        gh.issues[7]["state"] = "closed"
        self.assertEqual(c.on_closed(7), "freed")
        self.assertEqual(sorted(gh.issues[7]["labels"]), ["blocked", "desk:pool"])
        self.assertEqual(gh.issues[7]["assignees"], [])

    def test_closing_clears_a_fossil_label_with_no_holder(self):
        # A claim label standing with no claim act behind it (the
        # fossil of #2147) still comes off at the close, `active`
        # beside it, though no holder stands to free.
        self.gh.add_issue(8, state="closed", labels=["claimed", "active"])
        self.assertEqual(self.c.on_closed(8), "freed")
        self.assertEqual(self.gh.issues[8]["labels"], [])

    def test_closing_with_nothing_standing(self):
        self.gh.add_issue(8, state="closed")
        self.assertEqual(self.c.on_closed(8), "nothing")


class Sweep(unittest.TestCase):
    def claimed(self):
        gh, c = make(now=T0)
        gh.add_issue(7)
        claim_act(gh, c, 7, "ana")
        return gh

    def sweep(self, gh, now, **cfg):
        gh.clock = now                     # comments the sweep posts are stamped with the sweep time
        return cl.Claims(gh, dict(cl.DEFAULTS) | cfg, now=now).sweep()

    def test_quiet_claim_is_left_alone_before_the_warning(self):
        gh = self.claimed()
        self.assertEqual(self.sweep(gh, at(89)), [(7, "active")])
        self.assertEqual(len(gh.issues[7]["comments"]), 1)

    def test_warning_at_90_minutes_once(self):
        gh = self.claimed()
        self.assertEqual(self.sweep(gh, at(90)), [(7, "warned")])
        warn = gh.issues[7]["comments"][-1]["body"]
        self.assertIn("@ana", warn)
        self.assertIn("14:30 UTC", warn)
        self.assertIn("Open a **draft pull request**", warn)             # none opened yet
        kind, fields = cl.read_sweep_mark(warn)                          # the sweep's own act record (#2532)
        self.assertEqual(kind, "warned")
        self.assertEqual(fields["holder"], "ana")
        self.assertEqual(gh.issues[7]["assignees"], ["ana"])               # still held
        self.assertEqual(self.sweep(gh, at(105)), [(7, "already-warned")])  # no second warning
        self.assertEqual(len(gh.issues[7]["comments"]), 2)

    def test_warning_when_a_pr_exists_asks_for_a_push(self):
        gh = self.claimed()
        gh.add_pr(20, 7, "ana", at(10))
        self.sweep(gh, at(100))
        self.assertIn("Push your work in progress", gh.issues[7]["comments"][-1]["body"])

    def test_release_at_150_minutes_with_a_link_to_the_draft_pr(self):
        gh = self.claimed()
        gh.add_pr(20, 7, "ana", at(10), events=[(at(11), "ana", "commit")])
        self.assertEqual(self.sweep(gh, at(161)), [(7, "released")])      # last push at minute 11: 150 idle minutes
        self.assertEqual(gh.issues[7]["assignees"], [])
        self.assertEqual(gh.issues[7]["labels"], [])
        body = gh.issues[7]["comments"][-1]["body"]
        kind, fields = cl.read_sweep_mark(body)                          # the lapse note is the sweep's act record
        self.assertEqual(kind, "lapsed")
        self.assertEqual(fields["holder"], "ana")
        self.assertIn("free again", body)
        self.assertIn("#20", body)
        self.assertEqual(self.sweep(gh, at(170)), [])                      # nothing left to look at

    def test_the_idle_release_takes_the_active_label_off_with_claimed(self):
        # The sweep frees a hold through the same act as /release, so the
        # `active` companion comes off there too (issue #2548).
        gh = self.claimed()
        gh.add_label(7, "active")
        self.assertEqual(self.sweep(gh, at(150)), [(7, "released")])
        self.assertEqual(gh.issues[7]["labels"], [])
        self.assertEqual(gh.issues[7]["assignees"], [])

    def test_release_without_any_pr_says_so(self):
        gh = self.claimed()
        self.assertEqual(self.sweep(gh, at(150)), [(7, "released")])
        self.assertIn("nothing to continue from", gh.issues[7]["comments"][-1]["body"])

    def test_exactly_149_minutes_is_not_released(self):
        gh = self.claimed()
        self.assertEqual(self.sweep(gh, at(149)), [(7, "warned")])

    def test_released_work_can_be_continued_by_the_next_claimant(self):
        gh = self.claimed()
        gh.add_pr(20, 7, "ana", at(10))
        self.sweep(gh, at(200))
        # The continuation pointer rides the sweep's lapse note now —
        # the one bot comment the cycle leaves behind (#2532).
        self.assertIn("#20", gh.issues[7]["comments"][-1]["body"])
        self.assertIn("gh pr checkout 20", gh.issues[7]["comments"][-1]["body"])
        c = cl.Claims(gh, dict(cl.DEFAULTS), now=at(205))
        self.assertEqual(claim_act(gh, c, 7, "bo"), "claimed")

    def test_holder_comment_resets_the_clock(self):
        gh = self.claimed()
        gh.say(7, user("ana"), "making progress", at=at(60))
        self.assertEqual(self.sweep(gh, at(140)), [(7, "active")])         # 80 idle minutes
        self.assertEqual(self.sweep(gh, at(150)), [(7, "warned")])
        self.assertEqual(self.sweep(gh, at(210)), [(7, "released")])

    def test_other_peoples_comments_are_not_activity(self):
        gh = self.claimed()
        gh.say(7, user("bo"), "any news?", at=at(100))
        self.assertEqual(self.sweep(gh, at(150)), [(7, "released")])

    def test_push_to_the_linked_pr_counts(self):
        gh = self.claimed()
        gh.add_pr(20, 7, "ana", at(10), events=[(at(60), "ana", "commit")])
        self.assertEqual(self.sweep(gh, at(140)), [(7, "active")])         # last push 80 minutes ago
        self.assertEqual(self.sweep(gh, at(150)), [(7, "warned")])
        self.assertEqual(self.sweep(gh, at(210)), [(7, "released")])

    def test_holder_comment_on_the_pr_counts(self):
        gh = self.claimed()
        gh.add_pr(20, 7, "ana", at(10), events=[(at(100), "ana", "comment"), (at(100), "bo", "comment")])
        self.assertEqual(self.sweep(gh, at(150)), [(7, "active")])

    def test_pr_by_someone_else_does_not_count(self):
        gh = self.claimed()
        gh.add_pr(20, 7, "bo", at(100), events=[(at(100), "bo", "commit")])
        self.assertEqual(self.sweep(gh, at(150)), [(7, "released")])

    def test_warning_is_sent_again_after_new_activity_goes_quiet(self):
        gh = self.claimed()
        self.sweep(gh, at(90))
        gh.say(7, user("ana"), "back", at=at(95))
        self.assertEqual(self.sweep(gh, at(190)), [(7, "warned")])

    def test_timings_are_configured_in_one_place(self):
        gh = self.claimed()
        self.assertEqual(self.sweep(gh, at(20), warn_minutes=20, release_minutes=30), [(7, "warned")])
        self.assertEqual(self.sweep(gh, at(30), warn_minutes=20, release_minutes=30), [(7, "released")])

    def test_dry_run_changes_nothing(self):
        gh = self.claimed()
        result = cl.Claims(gh, dict(cl.DEFAULTS), now=at(500)).sweep(dry_run=True)
        self.assertEqual(result, [(7, "released")])
        self.assertEqual(gh.issues[7]["assignees"], ["ana"])
        self.assertEqual(len(gh.issues[7]["comments"]), 1)

    def test_hand_assigned_issues_never_expire(self):
        gh, c = make(now=at(60 * 24 * 30))
        gh.add_issue(8, labels=["claimed"], assignees=["maint"])
        self.assertEqual(c.sweep(), [(8, "skip")])
        self.assertEqual(gh.issues[8]["assignees"], ["maint"])

    def test_closed_claimed_issue_loses_the_label(self):
        # No stubbing of claimed_issues: the sweep's own read must surface
        # the closed issue (it once read open-only, and this test bypassed
        # the read with a lambda — the backstop was dead code, #2147).
        gh = self.claimed()
        gh.issues[7]["state"] = "closed"
        self.assertEqual(self.sweep(gh, at(1)), [(7, "closed")])
        self.assertEqual(gh.issues[7]["labels"], [])

    def test_released_claim_does_not_come_back_from_a_stray_label(self):
        gh = self.claimed()
        self.sweep(gh, at(160))
        gh.add_label(7, "claimed")            # a stray label with no claim act after the release
        self.assertEqual(self.sweep(gh, at(170)), [(7, "skip")])


class ClaimDesk(unittest.TestCase):
    """The claim convention's third act (issue #1900): a claim moves the `desk:` label to the
    claiming desk — known by the /claim comment's `desk:` argument first, claims.yml's login
    mapping as the fallback (the Author's ruling, 2026-12-13: both) — and a release, the
    holder's own or the idle sweep's, returns it to the desk that stood before the claim."""

    def test_desk_argument_parsing(self):
        self.assertEqual(cl.desk_of("/claim desk:cutter"), "cutter")
        self.assertEqual(cl.desk_of("\n  /claim desk:video-a please"), "video-a")
        self.assertIsNone(cl.desk_of("/claim"))
        self.assertIsNone(cl.desk_of("taking this one\ndesk:cutter"))   # off the command line: prose, not the argument
        self.assertIsNone(cl.desk_of(""))

    def test_desk_map_reads_login_equals_desk_entries(self):
        cfg = cl.parse_config("desks: [ana=cutter, bo = hub]\n")
        self.assertEqual(cl.desk_map(cfg), {"ana": "cutter", "bo": "hub"})
        self.assertEqual(cl.desk_map(cl.parse_config("")), {})

    def test_claim_with_a_desk_argument_moves_the_label(self):
        gh, c = make()
        gh.add_issue(7, labels=["desk:pool"])
        self.assertEqual(claim_act(gh, c, 7, "ana", desk="cutter"), "claimed")
        self.assertEqual(sorted(gh.issues[7]["labels"]), ["claimed", "desk:cutter"])
        # The prior desk is not recorded in any comment (#2532): the
        # release re-derives it from the label timeline (see below).

    def test_the_event_route_carries_the_argument(self):
        gh, c = make()
        gh.add_issue(7, labels=["desk:pool"])
        gh.say(7, user("ana"), "/claim desk:hub")
        ev = {"action": "created", "issue": {"number": 7}, "comment": {"body": "/claim desk:hub", "user": user("ana")}}
        self.assertEqual(cl.run_event(c, "issue_comment", ev), "claimed")
        self.assertIn("desk:hub", gh.issues[7]["labels"])
        self.assertNotIn("desk:pool", gh.issues[7]["labels"])

    def test_config_mapping_is_the_fallback_and_the_argument_beats_it(self):
        gh, c = make(desks=["ana=hub"])
        gh.add_issue(7, labels=["desk:pool"])
        gh.add_issue(8, labels=["desk:pool"])
        self.assertEqual(claim_act(gh, c, 7, "ana"), "claimed")
        self.assertIn("desk:hub", gh.issues[7]["labels"])
        self.assertEqual(claim_act(gh, c, 8, "ana", desk="cutter"), "claimed")
        self.assertIn("desk:cutter", gh.issues[8]["labels"])
        self.assertNotIn("desk:hub", gh.issues[8]["labels"])

    def test_no_desk_known_moves_nothing(self):
        gh, c = make()
        gh.add_issue(7, labels=["desk:pool"])
        self.assertEqual(claim_act(gh, c, 7, "ana"), "claimed")
        self.assertEqual(sorted(gh.issues[7]["labels"]), ["claimed", "desk:pool"])

    def test_a_desk_the_repo_does_not_carry_refuses_the_claim(self):
        gh, c = make()
        gh.add_issue(7, labels=["desk:pool"])
        self.assertEqual(c.claim(7, "ana", desk="nope"), "bad-desk")
        self.assertEqual(gh.issues[7]["labels"], ["desk:pool"])     # nothing claimed, nothing moved
        self.assertIn("not a desk this repository carries", gh.issues[7]["comments"][-1]["body"])

    def test_claim_under_the_standing_desk_does_not_churn_it(self):
        gh, c = make()
        gh.add_issue(7, labels=["desk:hq"])
        self.assertEqual(claim_act(gh, c, 7, "ana", desk="hq"), "claimed")
        self.assertEqual(sorted(gh.issues[7]["labels"]), ["claimed", "desk:hq"])

    def test_release_after_a_claim_under_the_standing_desk_keeps_that_desk(self):
        # The timeline replay cures the marker form's edge: a claim that
        # named the desk it already stood at recorded no prior desk, so
        # its release returned the issue to the pool. The desk that stood
        # before the claim is the desk itself, and the release keeps it.
        gh, c = make()
        gh.add_issue(7, labels=["desk:hq"])
        claim_act(gh, c, 7, "ana", desk="hq")
        self.assertEqual(c.release_by(7, "ana", "NONE"), "released")
        self.assertEqual(gh.issues[7]["labels"], ["desk:hq"])

    def test_release_returns_the_desk_that_stood_before_the_claim(self):
        gh, c = make()
        gh.add_issue(7, labels=["desk:pool"])
        claim_act(gh, c, 7, "ana", desk="cutter")
        self.assertEqual(c.release_by(7, "ana", "NONE"), "released")
        self.assertEqual(gh.issues[7]["labels"], ["desk:pool"])

    def test_release_of_a_claim_taken_from_no_desk_returns_to_the_pool(self):
        gh, c = make()
        gh.add_issue(7)
        claim_act(gh, c, 7, "ana", desk="hq")
        c.release_by(7, "ana", "NONE")
        self.assertEqual(gh.issues[7]["labels"], ["desk:pool"])

    def test_the_idle_sweeps_release_returns_the_desk_too(self):
        gh, c = make()
        gh.add_issue(7, labels=["desk:pool"])
        claim_act(gh, c, 7, "ana", desk="cutter")
        later = cl.Claims(gh, c.cfg, now=at(200))
        self.assertEqual(later.sweep(), [(7, "released")])
        self.assertEqual(gh.issues[7]["labels"], ["desk:pool"])

    def test_claim_and_release_move_the_derived_state(self):
        # route.py's derive_state is the board's state read (the consolidation, PR #2247):
        # the `claimed` label the claim adds is the state move, the desk move rides with it,
        # and the release restores the buildable derivation — no second hand writes a state.
        spec2 = importlib.util.spec_from_file_location("route", REPO / "tools" / "route.py")
        route = importlib.util.module_from_spec(spec2)
        spec2.loader.exec_module(route)
        gh, c = make()
        gh.add_issue(7, labels=["desk:pool"])
        self.assertEqual(route.derive_state(gh.issues[7]["labels"]), "buildable")
        claim_act(gh, c, 7, "ana", desk="cutter")
        self.assertEqual(route.derive_state(gh.issues[7]["labels"]), "claimed")
        c.release_by(7, "ana", "NONE")
        self.assertEqual(route.derive_state(gh.issues[7]["labels"]), "buildable")


class Closeout(unittest.TestCase):
    def test_a_merged_link_is_listed_and_nothing_is_closed(self):
        gh, c = make()
        gh.add_issue(7)
        gh.add_issue(8, state="closed")
        gh.add_pr(90, 7, "ana", T0, state="closed", merged_at="2026-12-11T19:09:31Z")
        gh.add_pr(91, 7, "ana", T0, state="open")
        before = [dict(i) for i in gh.issues[7]["comments"]]
        lines = c.closeout()
        self.assertEqual(lines, ["#7 is still open; pull request #90 merged at 2026-12-11T19:09:31Z"])
        self.assertEqual(gh.issues[7]["state"], "open")
        self.assertEqual(gh.issues[7]["comments"], before)

    def test_an_open_pull_request_is_not_a_landing(self):
        gh, c = make()
        gh.add_issue(7)
        gh.add_pr(91, 7, "ana", T0, state="open")
        self.assertEqual(c.closeout(), [])


class PullRequests(unittest.TestCase):
    def test_links(self):
        self.assertEqual(cl.linked_issues("Closes #7 and fixes #9, resolves: #12. Mentions #3."), [7, 9, 12])
        self.assertEqual(cl.linked_issues("no link"), [])

    def test_check(self):
        gh, c = make()
        gh.add_issue(7); gh.add_issue(8)
        claim_act(gh, c, 7, "ana")
        self.assertEqual(c.check_pr({"author": "ana", "body": "Closes #7"}), [])
        self.assertIn("claimed by @ana", c.check_pr({"author": "bo", "body": "Closes #7"})[0])
        self.assertIn("not claimed", c.check_pr({"author": "bo", "body": "Closes #8"})[0])
        self.assertIn("does not say", c.check_pr({"author": "bo", "body": "tidy"})[0])


class Config(unittest.TestCase):

    def test_parse_and_validate(self):
        cfg = cl.parse_config("warn_minutes: 20  # x\nrelease_minutes: 40\nmax_active_claims: 1\nmaintainer_associations: [OWNER]\n")
        self.assertEqual((cfg["warn_minutes"], cfg["release_minutes"], cfg["max_active_claims"]), (20, 40, 1))
        self.assertEqual(cfg["maintainer_associations"], ["OWNER"])
        with self.assertRaises(ValueError):
            cl.parse_config("warn_minutes: 120\nrelease_minutes: 120\n")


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
                    found = [{"number": 3}, {"number": 4, "pull_request": {}}]
                    if "state=all" in self.path:      # a closed claimed issue is listed only when the read asks for every state
                        found.append({"number": 6})
                    return self.reply(200, found)
                if path.endswith("/timeline"):
                    return self.reply(200, [{"event": "labeled"},
                                            {"event": "labeled", "label": {"name": "desk:pool"}, "created_at": "2026-12-01T09:00:00Z"},
                                            {"event": "unlabeled", "label": {"name": "desk:pool"}, "created_at": "2026-12-01T10:00:00Z"},
                                            {"event": "cross-referenced", "source": {"issue": {"number": 9, "pull_request": {}, "user": {"login": "ana"}, "created_at": "2026-12-02T10:00:00Z"}}}])
                if path.endswith("/commits"):
                    return self.reply(200, [{"commit": {"committer": {"date": "2026-12-03T10:00:00Z"}, "author": {"date": "2026-12-03T09:00:00Z"}}, "author": {"login": "ana"}}])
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
            self.assertEqual(gh.claimed_issues(), [3, 6])     # pull requests are not issues to claim; #6 is closed and still listed (#2147)
            self.assertEqual(gh.linked_prs(5), [{"number": 9, "author": "ana", "created_at": "2026-12-02T10:00:00Z", "state": "open", "merged_at": None}])
            # Label events keep their labels and order; the label-less
            # labeled event and the cross-reference are not label events.
            self.assertEqual(gh.label_events(5), [{"event": "labeled", "label": "desk:pool", "at": "2026-12-01T09:00:00Z"},
                                                  {"event": "unlabeled", "label": "desk:pool", "at": "2026-12-01T10:00:00Z"}])
            self.assertEqual(gh.open_issues(), [3])
            self.assertEqual(gh.pr_events(9), [{"at": "2026-12-03T10:00:00Z", "who": "ana", "kind": "commit"}])
        finally:
            server.shutdown(); server.server_close()
        self.assertTrue(all(auth == "Bearer tok" for *_, auth in seen))
        self.assertIn(("DELETE", "/repos/o/r/issues/5/assignees", {"assignees": ["ana"]}, "Bearer tok"), seen)


class LedgerRead(unittest.TestCase):
    """The read the redesign stands on (#2532): the issue's own record —
    the binding comments, the label, the assignee — and nothing else."""

    def test_a_refused_claim_does_not_displace_the_hold(self):
        # Bo's /claim comment stands on the face (it is how he asked), but
        # the bot refused it, so the ledger keeps Ana's hold: a later
        # claim comment under a standing hold is not an act.
        gh, c = make()
        gh.add_issue(7)
        claim_act(gh, c, 7, "ana")
        gh.say(7, user("bo"), "/claim", at=at(10))
        self.assertEqual(c.claim(7, "bo"), "taken")
        self.assertEqual(c.holder(gh.issue(7), gh.comments(7)), ("ana", T0, True))

    def test_a_strangers_release_comment_does_not_clear_the_hold(self):
        gh, c = make()
        gh.add_issue(7)
        claim_act(gh, c, 7, "ana")
        gh.say(7, user("bo"), "/release", at=at(10))
        self.assertEqual(c.release_by(7, "bo", "NONE"), "denied")
        self.assertEqual(c.holder(gh.issue(7), gh.comments(7)), ("ana", T0, True))

    def test_the_holders_own_release_comment_ends_the_hold_in_the_read(self):
        # The release comment is itself the act: the read answers from it
        # before the bot's freeing writes land, so what remains is the
        # hand-assignment reading (assignee standing, no record hold).
        gh, c = make()
        gh.add_issue(7)
        claim_act(gh, c, 7, "ana")
        gh.say(7, user("ana"), "/release", at=at(10))
        self.assertEqual(c.holder(gh.issue(7), gh.comments(7)), ("ana", None, False))

    def test_legacy_marker_comments_are_inert(self):
        # Specimens of the pre-#2532 form, kept as specimens: a legacy
        # claim marker confers nothing — the state it recorded stands
        # or falls by the /claim comment that preceded it, never by
        # the marker itself.
        gh, c = make()
        gh.add_issue(7, labels=["claimed"], assignees=["ana"])
        gh.say(7, BOT, f"<!-- dd-claims:claim holder=bo claimed={cl.fmt_time(T0)} expires={cl.fmt_time(at(150))} -->\n**@bo is on it.**", at=at(1))
        self.assertEqual(c.holder(gh.issue(7), gh.comments(7)), ("ana", None, False))   # the hand assignment, not the marker

    def test_a_legacy_release_marker_ends_the_hold_that_stood_before_it(self):
        # The migration bridge: the old bot posted its release marker
        # only in the act of freeing a hold, so the marker is read as
        # that historical act — a hold the old sweep lapsed does not
        # resurrect under the new read when its label is re-added, and
        # a later claimant of the same issue is read as its holder.
        gh, c = make()
        gh.add_issue(7, labels=["claimed"], assignees=["ana"])
        gh.say(7, user("ana"), "/claim", at=T0)
        gh.say(7, BOT, f"<!-- dd-claims:release holder=ana -->\n**Claim released (claims sweep).**", at=at(160))
        self.assertEqual(c.holder(gh.issue(7), gh.comments(7)), ("ana", None, False))   # freed; the hand reading remains
        gh.say(7, user("bo"), "/claim", at=at(170))
        self.assertEqual(c.holder(gh.issue(7), gh.comments(7)), ("bo", at(170), True))

    def test_a_migration_face_reads_claimed_at_from_the_claim_comment(self):
        # A hold stood up under the old bot: the /claim comment and the
        # bot's notice both stand. The read takes the comment — its
        # author is the holder, its timestamp the claimed-at — and the
        # notice's marker (here stamped later, the bot's posting lag)
        # plays no part.
        gh, c = make()
        gh.add_issue(7, labels=["claimed", "desk:pool"], assignees=["ana"])
        gh.say(7, user("ana"), "/claim", at=T0)
        gh.say(7, BOT, f"<!-- dd-claims:claim holder=ana claimed={cl.fmt_time(at(5))} expires={cl.fmt_time(at(155))} -->\n**@ana is on it.**", at=at(5))
        self.assertEqual(c.holder(gh.issue(7), gh.comments(7)), ("ana", T0, True))


if __name__ == "__main__":
    unittest.main()
