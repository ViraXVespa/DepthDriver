#!/usr/bin/env python3
"""Claim before you start: one claimant per issue, claims that free themselves when work goes quiet.

Run by .github/workflows/claims.yml with the built-in GITHUB_TOKEN only (standard library, no other service).

    python tools/claims.py event      handle one comment (/claim, /release, /checkin) or issues(closed) event
    python tools/claims.py sweep      warn and release idle claims (hourly; --dry-run only prints)
    python tools/claims.py closeout   list open issues a merged pull request is linked to; change nothing
    python tools/claims.py check-pr   fail when a PR is not linked to an issue its author claimed (issue #2370)

Settings live in .github/claims.yml. State lives on the issue itself, read as a ledger (issue #2532,
adopting GameRight's claims form): the binding comments — a comment opening `/claim` or `/release`
is the act and its record — the `claimed` label, the `desk:` label a claim moves and its release
returns, and the assignee. A release also takes off `active`, the claim's board companion, in that
same act (issue #2548), and a close frees the hold the same whole way (issue #2649); the claim path
still applies `claimed` alone. The bot's own success paths
post nothing, so nothing else needs storing.
Its sweep's two act comments (the warning, the idle release) carry a `dd-claims-sweep` mark and
stand outside the read, the way GameRight's claims sweep marks its own.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = REPO_ROOT / ".github" / "claims.yml"
TIME_FMT = "%Y-%m-%dT%H:%M:%SZ"
SWEEP_MARK = "dd-claims-sweep"
DEFAULTS = {
    "label": "claimed",
    "warn_minutes": 90,
    "release_minutes": 150,
    "max_active_claims": 10,
    "maintainer_associations": ["OWNER", "MEMBER", "COLLABORATOR"],
    "desks": [],
}
# The board companion of a claim. The claim path does not apply it;
# a release removes it with the claim label (issue #2548).
ACTIVE_LABEL = "active"
CLOSING = re.compile(r"\b(?:close[sd]?|fix(?:es|ed)?|resolve[sd]?)\s*:?\s+(?:[\w.-]+/[\w.-]+)?#(\d+)", re.I)
SWEEP_MARKER = re.compile(r"<!--\s*" + SWEEP_MARK + r":(\w+)((?:\s+\w+=\S+)*)\s*-->")
LEGACY_RELEASE = re.compile(r"<!--\s*dd-claims:release\b")


# ---------- small helpers ----------

def parse_time(text: str) -> datetime:
    return datetime.strptime(text.replace("+00:00", "Z"), TIME_FMT).replace(tzinfo=timezone.utc)


def fmt_time(when: datetime) -> str:
    return when.astimezone(timezone.utc).strftime(TIME_FMT)


def nice(when: datetime) -> str:
    return when.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def span(minutes: int) -> str:
    if minutes % 60 == 0:
        hours = minutes // 60
        return f"{hours} hour" + ("" if hours == 1 else "s")
    if minutes % 60 == 30 and minutes > 60:
        return f"{minutes // 60}½ hours"
    return f"{minutes} minutes"


def parse_config(text: str) -> dict:
    """The config is flat: `key: value`, numbers, or `[A, B]` lists. Comments start with #."""
    cfg = dict(DEFAULTS)
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        key, _, val = line.partition(":")
        key, val = key.strip(), val.strip()
        if key not in DEFAULTS:
            continue
        if val.startswith("["):
            cfg[key] = [v.strip().strip("'\"") for v in val.strip("[]").split(",") if v.strip()]
        elif isinstance(DEFAULTS[key], int):
            cfg[key] = int(val)
        else:
            cfg[key] = val.strip("'\"")
    if not 0 < cfg["warn_minutes"] < cfg["release_minutes"]:
        raise ValueError("claims.yml: warn_minutes must be above 0 and below release_minutes")
    if cfg["max_active_claims"] < 1:
        raise ValueError("claims.yml: max_active_claims must be at least 1")
    return cfg


def load_config(path: Path = CONFIG_PATH) -> dict:
    return parse_config(path.read_text(encoding="utf-8")) if path.is_file() else dict(DEFAULTS)


def sweep_mark(kind: str, **fields: str) -> str:
    body = "".join(f" {k}={v}" for k, v in fields.items())
    return f"<!-- {SWEEP_MARK}:{kind}{body} -->"


def read_sweep_mark(body: str) -> tuple[str, dict] | None:
    m = SWEEP_MARKER.search(body or "")
    if not m:
        return None
    return m.group(1), dict(pair.split("=", 1) for pair in m.group(2).split())


def command_of(body: str) -> str | None:
    """`/claim`, `/release` or `/checkin` as the first non-empty line of a comment (anything after it on that line is fine)."""
    for line in (body or "").splitlines():
        line = line.strip()
        if line:
            m = re.match(r"^/(claim|release|checkin)\b", line, re.I)
            return m.group(1).lower() if m else None
    return None


def latest_act(comments: list[dict], maintainer_associations=()) -> tuple[str | None, str | None, dict | None]:
    """The latest binding act in a comment stream, read as a ledger:
    (kind, holder, comment) with kind "claim" or "release", or
    (None, None, None) when no act stands.

    A `/claim` comment becomes the standing hold only when no other
    hold stands undisplaced — a different author's claim under a
    standing hold does not displace it (the bot refused that claim;
    the refusal is why no label moved), and the holder's own
    re-claim refreshes nothing, so claimed-at stays the first
    claim's. A `/release` comment ends the hold only when its author
    is the holder or carries a maintainer association, so a refused
    release cannot clear a hold in the read either. The sweep's own
    marked comments are its act records, not the holder's: a marked
    lapse ends the hold it names, and marked comments are never
    themselves claim or release acts. The pre-#2532 marker comments
    (the `dd-claims` family) open with their marker, not a command,
    so a legacy claim marker confers nothing here — every hold it
    recorded was preceded by the `/claim` comment that stands as
    its act. One bridge stands for the migration: a legacy release
    marker was only ever posted by the old bot in the act of freeing
    a hold, so as a historical fact it ends the hold that stood
    before it; without it, a hold the old sweep lapsed and a
    different person later re-claimed would read under its first
    holder forever."""
    act: tuple[str | None, str | None, dict | None] = (None, None, None)
    candidate: tuple[str, dict] | None = None
    for c in comments:
        mark = read_sweep_mark(c.get("body") or "")
        if mark:
            if mark[0] == "lapsed":
                act = ("release", mark[1].get("holder") or (candidate[0] if candidate else None), c)
                candidate = None
            continue
        if candidate is not None and LEGACY_RELEASE.search(c.get("body") or ""):
            act = ("release", candidate[0], c)
            candidate = None
            continue
        if is_bot(c.get("user")):
            continue
        cmd = command_of(c.get("body") or "")
        login = (c.get("user") or {}).get("login")
        if cmd == "claim":
            if candidate is None:
                candidate = (login, c)
                act = ("claim", login, c)
        elif cmd == "release":
            if candidate and (login == candidate[0] or c.get("author_association") in maintainer_associations):
                act = ("release", candidate[0], c)
                candidate = None
    return act


def desk_of(body: str) -> str | None:
    """The `desk:<name>` argument on a command's own line (`/claim desk:cutter`), if it carries one.

    The desk rides the command line, as the Author's ruling (2026-12-13, issue #1900) wrote it;
    a `desk:` word anywhere else in the comment is prose, not the argument."""
    for line in (body or "").splitlines():
        line = line.strip()
        if line:
            m = re.search(r"\bdesk:([A-Za-z0-9][\w-]*)", line)
            return m.group(1) if m else None
    return None


def desk_map(cfg: dict) -> dict:
    """claims.yml's login->desk fallbacks: `desks: [login=desk, ...]`, read when a /claim names no desk."""
    out = {}
    for entry in cfg.get("desks", []):
        login, sep, desk = entry.partition("=")
        if sep and login.strip() and desk.strip():
            out[login.strip()] = desk.strip()
    return out


def is_bot(user: dict | None) -> bool:
    user = user or {}
    return user.get("type") == "Bot" or str(user.get("login", "")).endswith("[bot]")


def linked_issues(pr_body: str) -> list[int]:
    return sorted({int(n) for n in CLOSING.findall(pr_body or "")})


# ---------- the claim logic (talks to GitHub only through `gh`, so tests can fake it) ----------

class Claims:
    def __init__(self, gh, cfg: dict, now: datetime | None = None):
        self.gh, self.cfg = gh, cfg
        self.now = now or datetime.now(timezone.utc)
        self.label = cfg["label"]
        self.desks = desk_map(cfg)
        self.warn = timedelta(minutes=cfg["warn_minutes"])
        self.release = timedelta(minutes=cfg["release_minutes"])

    # -- reading the state of one issue
    def _record(self, issue: dict, comments: list[dict]) -> tuple[str | None, datetime | None, bool, dict | None]:
        """(login, claimed_at, via_record, claim_comment) — the ledger read.

        A claim act stands as a hold while the `claimed` label stands
        (the bot applies the label in the same act it answers the
        comment, so the label is the act's cache and the comment its
        substance); claimed_at is the claim comment's own timestamp.
        With no claim act standing under the label — or no label at
        all — a person a maintainer assigned by hand counts as
        holding it (no expiry, claimed_at None, no claim comment)."""
        kind, holder, comment = latest_act(comments, self.cfg["maintainer_associations"])
        if kind == "claim" and self.label in issue["labels"]:
            return holder, parse_time(comment["created_at"]), True, comment
        if issue["assignees"]:
            return issue["assignees"][0], None, False, None
        return None, None, False, None

    def holder(self, issue: dict, comments: list[dict]) -> tuple[str | None, datetime | None, bool]:
        """(login, claimed_at, via_record): the ledger read without its claim comment."""
        login, since, via, _ = self._record(issue, comments)
        return login, since, via

    def last_activity(self, number: int, holder: str, claimed_at: datetime, comments: list[dict]) -> datetime:
        times = [claimed_at]
        times += [parse_time(c["created_at"]) for c in comments
                  if (c.get("user") or {}).get("login") == holder and not is_bot(c.get("user"))
                  and not read_sweep_mark(c["body"])]
        for pr in self.gh.linked_prs(number):
            if pr["author"] == holder:
                times.append(parse_time(pr["created_at"]))
                times += [parse_time(e["at"]) for e in self.gh.pr_events(pr["number"]) if e["kind"] == "commit" or e["who"] == holder]
        return max(times)

    def claims_of(self, login: str) -> list[int]:
        out = []
        for n in self.gh.claimed_issues():
            issue = self.gh.issue(n)
            who, _, _ = self.holder(issue, self.gh.comments(n))
            if who == login and issue["state"] == "open":
                out.append(n)
        return sorted(out)

    # -- text helpers
    def _pr_links(self, number: int, who: str | None = None, others: bool = False) -> list[dict]:
        out = []
        for pr in self.gh.linked_prs(number):
            if pr.get("state", "open") != "open":
                continue
            if (who is not None and pr["author"] == who) or (others and pr["author"] != who):
                out.append(pr)
        return out

    def _handoff(self, number: int, who: str) -> str:
        prs = self._pr_links(number, who)
        if not prs:
            return f"@{who} had not opened a pull request for it, so there is nothing to continue from yet."
        links = ", ".join(f"#{pr['number']}" for pr in prs)
        return (f"**Work so far:** {links} (by @{who}). To continue, run `gh pr checkout {prs[0]['number']}`, push it to your own branch or fork, "
                f"and open a new draft PR with `Closes #{number}` that mentions the earlier one (or ask a maintainer to let you push to it) instead of starting over.")

    # -- /claim
    def claim(self, number: int, user: str, desk: str | None = None) -> str:
        issue = self.gh.issue(number)
        if issue["state"] != "open":
            self.gh.comment(number, f"@{user} this issue is closed, so there is nothing to claim. Pick an open issue labeled `good first issue`, or one from the roadmap.")
            return "closed"
        # The claim convention's third act: the claim moves the board's `desk:` label to the
        # claiming desk. The desk is known the Author's two ways (ruling, 2026-12-13, #1900):
        # the /claim comment's `desk:` argument first, claims.yml's login mapping as fallback.
        desk = desk or self.desks.get(user)
        if desk:
            standing = sorted(l.removeprefix("desk:") for l in self.gh.repo_labels() if l.startswith("desk:"))
            if desk not in standing:
                self.gh.comment(number, f"@{user} `desk:{desk}` is not a desk this repository carries — its labels name "
                                        f"{', '.join('desk:' + d for d in standing)}. Claim again naming one of those, or no desk at all.")
                return "bad-desk"
        comments = self.gh.comments(number)
        who, since, via = self.holder(issue, comments)
        if who and who != user:
            if via:
                until = self._expiry(number, who, since, comments)
                self.gh.comment(number, f"Thanks for the interest, @{user}! @{who} claimed this on {nice(since)} and is working on it. "
                                        f"If nothing happens it frees up around {nice(until)}, and you can then continue from their draft PR. "
                                        f"You are welcome to comment here to coordinate, or pick another issue.")
            else:
                self.gh.comment(number, f"Thanks for the interest, @{user}! This is assigned to @{who} by a maintainer, so it is not up for claiming. Another open issue may suit you.")
            return "taken"
        if who and via:
            # The claim already stands in the record — label and claim
            # comment in place — so there is nothing to stand up; the
            # reply is a true no-op.
            until = self._expiry(number, who, since, comments)
            self.gh.comment(number, f"@{user} you already hold this one. It frees up around {nice(until)} unless something happens first.")
            return "already-yours"
        # The remaining case is who == user by the hand-assignment fallback
        # alone (via False): the poster holds the issue by a maintainer's hand,
        # but no claim stands in the record — no label, no claim act —
        # while the release of that same hold takes effect from its own
        # comment (issue #2455, probe P-01 at H1: the fixed form's claim half
        # stood nothing up, and a reader of the face read a stood claim as
        # unclaimed). Fall through and stand the claim up like any other: the
        # claim convention's moves are one act (design/issue-organization.md),
        # and the holder's own /claim is the act that makes them. A hand
        # assignment whose holder never posts /claim is untouched — it keeps
        # its no-expiry reading in holder() and in the sweep.
        mine = self.claims_of(user)
        limit = self.cfg["max_active_claims"]
        if len(mine) >= limit:
            listing = ", ".join(f"#{n}" for n in mine) if len(mine) <= 3 else f"#{mine[0]}, ..., #{mine[-1]}"
            self.gh.comment(number, f"@{user} you already hold {len(mine)} claims ({listing}), which is the limit of {limit}. Finish or `/release` one first and then claim this again.")
            return "limit"
        # One claimant at a time (the workflow also serializes per issue).
        # The acts are the writes themselves — the label, the desk move,
        # the assignment; the /claim comment already on the issue is the
        # claim's record, so the bot posts nothing here (issue #2532).
        self.gh.add_label(number, self.label)
        prior_desk = next((l.removeprefix("desk:") for l in issue["labels"] if l.startswith("desk:")), None)
        if desk and desk != prior_desk:
            if prior_desk:
                self.gh.remove_label(number, f"desk:{prior_desk}")
            self.gh.add_label(number, f"desk:{desk}")
        try:
            self.gh.add_assignees(number, [user])
        except RuntimeError:
            pass
        return "claimed"

    def _expiry(self, number: int, holder: str, since: datetime, comments: list[dict]) -> datetime:
        return self.last_activity(number, holder, since, comments) + self.release

    # -- /checkin
    def checkin(self, number: int, user: str) -> str:
        """The comment itself is the activity; a successful checkin is
        answered by silence — the record already stands (issue #2532)."""
        issue = self.gh.issue(number)
        comments = self.gh.comments(number)
        who, since, via = self.holder(issue, comments)
        if who != user:
            self.gh.comment(number, f"@{user} you do not hold this claim" + (f" (it is @{who}'s)." if who else " (nobody does; comment `/claim` to take it)."))
            return "not-holder"
        if not via:
            return "ok"
        return "checked-in"

    # -- /release
    def release_by(self, number: int, user: str, association: str) -> str:
        issue = self.gh.issue(number)
        comments = self.gh.comments(number)
        who, _, via, claim_comment = self._record(issue, comments)
        if not who:
            self.gh.comment(number, f"@{user} nobody holds this issue, so there is nothing to release.")
            return "nothing"
        maintainer = association in self.cfg["maintainer_associations"]
        if user != who and not maintainer:
            self.gh.comment(number, f"@{user} only @{who} or a maintainer can release this claim.")
            return "denied"
        self._free(number, issue, who, f"released by @{user}" if user != who else "released by the holder", claim_comment)
        return "released"

    def _free(self, number: int, issue: dict, who: str, why: str, claim_comment: dict | None = None) -> None:
        """Free the hold: the assignee, and the whole claim label set.

        The set is the configured claim label (`claimed`) and `active`,
        its board companion (issue #2548). The claim path applies
        `claimed` only and is unchanged; a release that left `active`
        standing kept the issue reading as held. Each label comes off
        only when it stands, so a claim wearing just `claimed` still
        releases."""
        self.gh.remove_assignees(number, [who])
        standing = set(issue["labels"])
        for label in (self.label, ACTIVE_LABEL):
            if label in standing:
                self.gh.remove_label(number, label)
                standing.remove(label)
        self._return_desk(number, issue, who, claim_comment)

    def _return_desk(self, number: int, issue: dict, who: str, claim_comment: dict | None) -> None:
        """Undo the claim's desk move, reversing the claim convention's third act.

        The return target is read from GitHub's own timeline, not from
        any comment: the `desk:` label in effect just before the bot
        applied the `claimed` label for this hold — the claim act's
        first write, so the desk events after it are the move itself.
        No desk standing before the claim returns the issue to
        `desk:pool` (the convention's usual case); a claim that named
        the desk it already stood at returns to that same desk, its
        own standing. A claim that moved no desk — none named or
        mapped, or no claim act to read — leaves the labels alone,
        and so does a hand assignment, which carries no claim act."""
        if claim_comment is None:
            return
        desk = desk_of(claim_comment["body"]) or self.desks.get(who)
        if not desk:
            return
        events = self.gh.label_events(number)
        anchor = None
        for i, e in enumerate(events):
            if e["event"] == "labeled" and e["label"] == self.label:
                anchor = i
        if anchor is None:
            return
        standing = None
        for e in events[:anchor]:
            if e["label"].startswith("desk:"):
                if e["event"] == "labeled":
                    standing = e["label"]
                elif standing == e["label"]:
                    standing = None
        target = standing or "desk:pool"
        current = [l for l in issue["labels"] if l.startswith("desk:")]
        for label in current:
            if label != target:
                self.gh.remove_label(number, label)
        if target not in current:
            self.gh.add_label(number, target)

    def on_closed(self, number: int) -> str:
        """The close frees the hold whole (issue #2649).

        This once removed the `claimed` label alone, so a closed card
        kept the assignee the claim had stood up — and `active`, where
        a seat had applied it — standing after the work was done: the
        closed lane cards (#2548, #1877, #1895) stood assigned with no
        act of the bot's that would ever take it off. The close now
        runs the same free a release runs, against the holder the
        ledger read shows, so a closed card carries no standing hold.
        A claim label standing with no holder behind it — the fossil
        of #2147 — comes off alone, with `active` beside it."""
        issue = self.gh.issue(number)
        who, _, _, claim_comment = self._record(issue, self.gh.comments(number))
        if who:
            self._free(number, issue, who, "closed", claim_comment)
            return "freed"
        standing = set(issue["labels"])
        freed = False
        for label in (self.label, ACTIVE_LABEL):
            if label in standing:
                self.gh.remove_label(number, label)
                freed = True
        return "freed" if freed else "nothing"

    # -- sweep (hourly)
    def closeout(self) -> list[str]:
        """Open issues a merged pull request is linked to (issue #1240).

        A link is GitHub's own cross-reference: the pull request names
        the issue. The lines are a worklist. Nothing is closed, labelled
        or commented on, so a pull request that deliberately left its
        issue open stays open until a person checks the evidence and
        closes it.
        """
        found = []
        for number in self.gh.open_issues():
            for pr in self.gh.linked_prs(number):
                merged = pr.get("merged_at")
                if not merged:
                    continue
                found.append((number, pr["number"], merged))
        found.sort()
        return [f"#{number} is still open; pull request #{pr} merged at {merged}"
                for number, pr, merged in found]

    def sweep(self, dry_run: bool = False) -> list[tuple[int, str]]:
        done = []
        for number in self.gh.claimed_issues():
            issue = self.gh.issue(number)
            if issue["state"] != "open":
                if not dry_run:
                    self.on_closed(number)
                done.append((number, "closed"))
                continue
            comments = self.gh.comments(number)
            who, since, via, claim_comment = self._record(issue, comments)
            if not who or not via:
                done.append((number, "skip"))
                continue
            last = self.last_activity(number, who, since, comments)
            idle = self.now - last
            if idle >= self.release:
                if not dry_run:
                    self._free(number, issue, who, "idle", claim_comment)
                    self.gh.comment(number, f"{sweep_mark('lapsed', holder=who, since=fmt_time(since))}\n"
                                            f"**Claim released (claims sweep).** Nothing has happened here since {nice(last)} (about {span(self.cfg['release_minutes'])}), so @{who}'s claim is released and this issue is free again. Comment `/claim` to take it. Thanks for looking at it, @{who}; you are welcome to claim it again.\n\n{self._handoff(number, who)}")
                done.append((number, "released"))
            elif idle >= self.warn:
                warned = any((read_sweep_mark(c["body"]) or ("",))[0] == "warned" and parse_time(c["created_at"]) > last for c in comments)
                if not warned:
                    if not dry_run:
                        has_pr = bool(self._pr_links(number, who))
                        nudge = "Push your work in progress to your draft PR (`Closes #%d`)" % number if has_pr else "Open a **draft pull request** with `Closes #%d` and push what you have" % number
                        self.gh.comment(number, f"{sweep_mark('warned', holder=who, since=fmt_time(last))}\n@{who} still on this? Nothing has happened since {nice(last)}. "
                                                f"{nudge}, or comment here or `/checkin`, to keep the claim. "
                                                f"Otherwise it is released around **{nice(last + self.release)}** and the next person continues from your PR. "
                                                f"If you are done or stuck, `/release` it.")
                    done.append((number, "warned"))
                else:
                    done.append((number, "already-warned"))
            else:
                done.append((number, "active"))
        return done

    # -- soft PR check
    def check_pr(self, pr: dict) -> list[str]:
        author = pr["author"]
        issues = linked_issues(pr["body"])
        if not issues:
            return [f"This pull request does not say which issue it closes. Claim an issue first (comment `/claim` on it), then put `Closes #N` in the description."]
        out = []
        for n in issues:
            issue = self.gh.issue(n)
            who, _, _ = self.holder(issue, self.gh.comments(n))
            if who is None:
                out.append(f"#{n} is not claimed. Comment `/claim` on it so nobody else starts the same work.")
            elif who != author:
                out.append(f"#{n} is claimed by @{who}, not by @{author}. Coordinate with them on the issue, or ask a maintainer.")
        return out


# ---------- the real GitHub client ----------

class Gh:
    def __init__(self, repo: str, token: str, api: str = "https://api.github.com"):
        self.repo, self.token, self.api = repo, token, api.rstrip("/")

    def _req(self, method: str, path: str, body: dict | None = None, params: dict | None = None):
        url = f"{self.api}{path}" + (("?" + urllib.parse.urlencode(params)) if params else "")
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28", "Content-Type": "application/json", "User-Agent": "depthdriver-claims"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read()
                return (json.loads(raw) if raw else None), resp.headers
        except urllib.error.HTTPError as exc:
            if method == "DELETE" and exc.code == 404:
                return None, {}
            raise RuntimeError(f"GitHub {method} {path} failed: HTTP {exc.code} {exc.read().decode()[:300]}") from exc

    def _pages(self, path: str, params: dict | None = None) -> list:
        out, page = [], 1
        while True:
            chunk, _ = self._req("GET", path, params={**(params or {}), "per_page": 100, "page": page})
            out += chunk
            if len(chunk) < 100:
                return out
            page += 1

    def issue(self, n: int) -> dict:
        d, _ = self._req("GET", f"/repos/{self.repo}/issues/{n}")
        return {"number": n, "state": d["state"], "labels": [l["name"] for l in d["labels"]],
                "assignees": [a["login"] for a in d["assignees"]], "is_pr": "pull_request" in d,
                "author": d["user"]["login"], "body": d.get("body") or ""}

    def comments(self, n: int) -> list[dict]:
        return [{"id": c["id"], "user": c["user"], "body": c.get("body") or "", "created_at": c["created_at"],
                 "author_association": c.get("author_association", "NONE")} for c in self._pages(f"/repos/{self.repo}/issues/{n}/comments")]

    def comment(self, n: int, body: str) -> None:
        self._req("POST", f"/repos/{self.repo}/issues/{n}/comments", {"body": body})

    def repo_labels(self) -> list[str]:
        return [l["name"] for l in self._pages(f"/repos/{self.repo}/labels")]

    def add_label(self, n: int, label: str) -> None:
        self._req("POST", f"/repos/{self.repo}/issues/{n}/labels", {"labels": [label]})

    def remove_label(self, n: int, label: str) -> None:
        self._req("DELETE", f"/repos/{self.repo}/issues/{n}/labels/{urllib.parse.quote(label)}")

    def add_assignees(self, n: int, logins: list[str]) -> list[str]:
        d, _ = self._req("POST", f"/repos/{self.repo}/issues/{n}/assignees", {"assignees": logins})
        return [a["login"] for a in d["assignees"]]

    def remove_assignees(self, n: int, logins: list[str]) -> None:
        self._req("DELETE", f"/repos/{self.repo}/issues/{n}/assignees", {"assignees": logins})

    def claimed_issues(self) -> list[int]:
        # state=all, not open: the sweep's backstop releases claims on
        # closed issues (on_closed), so the read must be able to see them —
        # an open-only read made that branch dead code and left `claimed`
        # fossils standing on closed issues (issue #2147). Callers that
        # want open claims only (claims_of) filter on state themselves.
        label = self._label
        return [i["number"] for i in self._pages(f"/repos/{self.repo}/issues", {"labels": label, "state": "all"}) if "pull_request" not in i]

    def open_issues(self) -> list[int]:
        return [i["number"] for i in self._pages(f"/repos/{self.repo}/issues", {"state": "open"}) if "pull_request" not in i]

    _label = "claimed"

    def label_events(self, n: int) -> list[dict]:
        """The issue's label events in timeline order — every labeled /
        unlabeled act with its label and time. The desk return reads
        the desk that stood before a claim from these: GitHub's own
        record of the label moves, not a comment."""
        out = []
        for ev in self._pages(f"/repos/{self.repo}/issues/{n}/timeline"):
            if ev.get("event") in ("labeled", "unlabeled") and ev.get("label"):
                out.append({"event": ev["event"], "label": ev["label"]["name"], "at": ev["created_at"]})
        return out

    def linked_prs(self, n: int) -> list[dict]:
        out = []
        for ev in self._pages(f"/repos/{self.repo}/issues/{n}/timeline"):
            src = (ev.get("source") or {}).get("issue") if ev.get("event") == "cross-referenced" else None
            if src and "pull_request" in src:
                out.append({"number": src["number"], "author": src["user"]["login"],
                            "created_at": src["created_at"], "state": src.get("state", "open"),
                            "merged_at": (src.get("pull_request") or {}).get("merged_at")})
        return out

    def pr_events(self, n: int) -> list[dict]:
        out = [{"at": max(c["commit"]["committer"]["date"], c["commit"]["author"]["date"]), "who": (c.get("author") or {}).get("login", ""), "kind": "commit"}
               for c in self._pages(f"/repos/{self.repo}/pulls/{n}/commits")]
        out += [{"at": c["created_at"], "who": c["user"]["login"], "kind": "comment"} for c in self._pages(f"/repos/{self.repo}/issues/{n}/comments")]
        out += [{"at": c["created_at"], "who": c["user"]["login"], "kind": "comment"} for c in self._pages(f"/repos/{self.repo}/pulls/{n}/comments")]
        return out


# ---------- entry points ----------

def run_event(claims: Claims, event_name: str, event: dict) -> str:
    issue = event.get("issue") or {}
    number = issue.get("number")
    if not number:
        return "ignored"
    if event_name == "issues":
        return claims.on_closed(number) if event.get("action") == "closed" and "pull_request" not in issue else "ignored"
    if event_name != "issue_comment" or event.get("action") != "created":
        return "ignored"
    comment = event["comment"]
    if is_bot(comment.get("user")):
        return "ignored (bot)"
    cmd = command_of(comment.get("body", ""))
    login = comment["user"]["login"]
    if "pull_request" in issue:
        # on a pull request only /checkin means something: it counts for each issue the PR closes that the commenter holds
        if cmd != "checkin":
            return "ignored (pull request)"
        results = []
        for n in linked_issues(issue.get("body") or ""):
            who, _, via = claims.holder(claims.gh.issue(n), claims.gh.comments(n))
            if who == login and via:
                results.append(claims.checkin(n, login))
        if not results:
            claims.gh.comment(number, f"@{login} I could not find an issue you hold that this pull request closes. Put `Closes #N` in its description, for an issue you claimed.")
            return "pr-checkin-unlinked"
        return ",".join(results)
    if cmd == "claim":
        return claims.claim(number, login, desk_of(comment.get("body", "")))
    if cmd == "release":
        return claims.release_by(number, login, comment.get("author_association", "NONE"))
    if cmd == "checkin":
        return claims.checkin(number, login)
    return "ignored"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["event", "sweep", "check-pr", "closeout"])
    ap.add_argument("--dry-run", action="store_true", help="sweep: print what would happen, change nothing")
    args = ap.parse_args(argv)
    cfg = load_config()
    gh = Gh(os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"], os.environ.get("GITHUB_API_URL", "https://api.github.com"))
    gh._label = cfg["label"]
    claims = Claims(gh, cfg)
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8")) if os.environ.get("GITHUB_EVENT_PATH") else {}
    if args.mode == "event":
        print(run_event(claims, os.environ.get("GITHUB_EVENT_NAME", ""), event))
    elif args.mode == "sweep":
        for number, what in claims.sweep(dry_run=args.dry_run or event.get("inputs", {}).get("dry_run") == "true"):
            print(f"#{number}: {what}")
    elif args.mode == "closeout":
        lines = claims.closeout()
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary:
            body = "\n".join(f"- {line}" for line in lines) if lines else "No open issue is linked to a merged pull request."
            with open(summary, "a", encoding="utf-8") as fh:
                fh.write("### Close-out worklist (surfaces only, never closes)\n\n" + body + "\n")
        if lines:
            for line in lines:
                print(line)
        else:
            print("closeout: none")
    else:
        pr = event["pull_request"]
        problems = claims.check_pr({"author": pr["user"]["login"], "body": pr.get("body") or ""})
        for p in problems:
            print(f"::error title=Claim check::{p}")
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary:
            with open(summary, "a", encoding="utf-8") as f:
                f.write("### Claim check\n" + ("\n".join(f"- {p}" for p in problems) if problems else "This pull request is linked to an issue its author claimed.") + "\n")
        print("claim check: " + ("; ".join(problems) if problems else "ok"))
        if problems:
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
