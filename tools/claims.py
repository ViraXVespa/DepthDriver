#!/usr/bin/env python3
"""Claim before you start: one claimant per issue, claims that free themselves when work goes quiet.

Run by .github/workflows/claims.yml with the built-in GITHUB_TOKEN only (standard library, no other service).

    python tools/claims.py event      handle one comment (/claim, /release, /checkin) or issues(closed) event
    python tools/claims.py sweep      warn and release idle claims (hourly; --dry-run only prints)
    python tools/claims.py closeout   list open issues a merged pull request is linked to; change nothing
    python tools/claims.py check-pr   soft check: warn when a PR is not linked to an issue its author claimed

Settings live in .github/claims.yml. State lives on the issue itself: the `claimed` label, the `desk:` label
a claim moves and its release returns, the assignee and small hidden markers inside the bot's own comments,
so nothing else needs storing.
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
MARK = "dd-claims"
DEFAULTS = {
    "label": "claimed",
    "warn_minutes": 90,
    "release_minutes": 150,
    "max_active_claims": 10,
    "maintainer_associations": ["OWNER", "MEMBER", "COLLABORATOR"],
    "desks": [],
}
CLOSING = re.compile(r"\b(?:close[sd]?|fix(?:es|ed)?|resolve[sd]?)\s*:?\s+(?:[\w.-]+/[\w.-]+)?#(\d+)", re.I)
MARKER = re.compile(r"<!--\s*" + MARK + r":(\w+)((?:\s+\w+=\S+)*)\s*-->")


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


def marker(kind: str, **fields: str) -> str:
    body = "".join(f" {k}={v}" for k, v in fields.items())
    return f"<!-- {MARK}:{kind}{body} -->"


def read_marker(body: str) -> tuple[str, dict] | None:
    m = MARKER.search(body or "")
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
    def holder(self, issue: dict, comments: list[dict]) -> tuple[str | None, datetime | None, bool]:
        """(login, claimed_at, via_marker). A claimed label plus the latest claim marker wins; otherwise a person a
        maintainer assigned by hand counts as holding it (no expiry, claimed_at None)."""
        if self.label in issue["labels"]:
            holder = since = None
            for c in comments:
                kind = read_marker(c["body"])
                if not kind or not is_bot(c.get("user")):
                    continue
                if kind[0] == "claim":
                    holder, since = kind[1].get("holder"), parse_time(kind[1].get("claimed", c["created_at"]))
                elif kind[0] == "release":
                    holder = since = None
            if holder:
                return holder, since, True
        if issue["assignees"]:
            return issue["assignees"][0], None, False
        return None, None, False

    def last_activity(self, number: int, holder: str, claimed_at: datetime, comments: list[dict]) -> datetime:
        times = [claimed_at]
        times += [parse_time(c["created_at"]) for c in comments if (c.get("user") or {}).get("login") == holder and not is_bot(c.get("user"))]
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
            # The bot's own claim already stands — label and marker in place —
            # so there is nothing to stand up; the reply is a true no-op.
            until = self._expiry(number, who, since, comments)
            self.gh.comment(number, f"@{user} you already hold this one. It frees up around {nice(until)} unless something happens first.")
            return "already-yours"
        # The remaining case is who == user by the hand-assignment fallback
        # alone (via False): the poster holds the issue by a maintainer's hand,
        # but no claim stands in the bot's own record — no label, no marker —
        # while the release of that same hold writes its marker and clears it
        # (issue #2455, probe P-01 at H1: the fixed form's claim half stood
        # nothing up, and a reader of the face read a stood claim as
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
        # one claimant at a time (the workflow also serializes per issue)
        self.gh.add_label(number, self.label)
        prior_desk = next((l.removeprefix("desk:") for l in issue["labels"] if l.startswith("desk:")), None)
        if desk and desk != prior_desk:
            if prior_desk:
                self.gh.remove_label(number, f"desk:{prior_desk}")
            self.gh.add_label(number, f"desk:{desk}")
        try:
            assigned = self.gh.add_assignees(number, [user])
        except RuntimeError:
            assigned = []
        until = self.now + self.release
        note = "" if user in assigned else "\n\n(GitHub would not assign you, so this claim is tracked by the label and this comment.)"
        desk_note = ""
        if desk:
            if prior_desk and prior_desk != desk:
                desk_note = f" The claim moves the board's desk label from `desk:{prior_desk}` to `desk:{desk}`; releasing returns it."
            elif prior_desk == desk:
                desk_note = f" The board already reads `desk:{desk}`; the claim stands under it."
            else:
                desk_note = f" The claim puts the board's desk label at `desk:{desk}`; releasing returns it to `desk:pool`."
        fields = {"holder": user, "claimed": fmt_time(self.now), "expires": fmt_time(until)}
        if desk:
            fields["desk"] = desk
            if prior_desk and prior_desk != desk:
                fields["desk_was"] = prior_desk
        earlier = self._pr_links(number, user, others=True)
        before = ("\n\n**Earlier work to continue from:** " + ", ".join(f"#{pr['number']} (by @{pr['author']})" for pr in earlier)
                  + ". Run `gh pr checkout N`, push it to your branch or fork, and open your draft PR from there instead of starting over.") if earlier else ""
        self.gh.comment(number, (
            f"{marker('claim', **fields)}\n"
            f"@{user} is on it. Claimed {nice(self.now)}.{desk_note}\n\n"
            f"**Right now:** open a **draft pull request** with `Closes #{number}` in its description (from your branch or fork), and keep pushing your work in progress to it. "
            f"That PR is the handoff point if you have to stop.\n\n"
            f"- **Before the draft PR:** run the pre-PR landing gate — `python tools/pre_pr_gate.py` — and let it pass on the branch (protocol/worker-discipline.md). A `/checkin` comment here keeps the claim alive while you work.\n"
            f"- **Check in at least every {self.cfg['warn_minutes']} minutes.** A push to the PR, a comment from you here or on the PR, or a `/checkin` comment all count.\n"
            f"- With no activity you get a reminder at {self.cfg['warn_minutes']} minutes, and the claim is released at {span(self.cfg['release_minutes'])} "
            f"(about **{nice(until)}**; GitHub's scheduler can run a little late). The next person then continues from your draft PR.\n"
            f"- Finished? Mark the PR ready for review. Stopping? Comment `/release`.{before}{note}"))
        return "claimed"

    def _expiry(self, number: int, holder: str, since: datetime, comments: list[dict]) -> datetime:
        return self.last_activity(number, holder, since, comments) + self.release

    # -- /checkin
    def checkin(self, number: int, user: str) -> str:
        """The comment itself is the activity; this only answers it. `number` is the claimed issue."""
        issue = self.gh.issue(number)
        comments = self.gh.comments(number)
        who, since, via = self.holder(issue, comments)
        if who != user:
            self.gh.comment(number, f"@{user} you do not hold this claim" + (f" (it is @{who}'s)." if who else " (nobody does; comment `/claim` to take it)."))
            return "not-holder"
        if not via:
            return "ok"
        self.gh.comment(number, f"Checked in, thanks @{user}. The claim now frees up around **{nice(self.now + self.release)}** unless there is more activity.")
        return "checked-in"

    # -- /release
    def release_by(self, number: int, user: str, association: str) -> str:
        issue = self.gh.issue(number)
        comments = self.gh.comments(number)
        who, _, via = self.holder(issue, comments)
        if not who:
            self.gh.comment(number, f"@{user} nobody holds this issue, so there is nothing to release.")
            return "nothing"
        maintainer = association in self.cfg["maintainer_associations"]
        if user != who and not maintainer:
            self.gh.comment(number, f"@{user} only @{who} or a maintainer can release this claim.")
            return "denied"
        self._free(number, issue, who, f"released by @{user}" if user != who else "released by the holder")
        self.gh.comment(number, f"{marker('release', holder=who)}\n@{who}'s claim is released ({'by @' + user if user != who else 'by them'}). This issue is free again: comment `/claim` to take it.\n\n{self._handoff(number, who)}")
        return "released"

    def _free(self, number: int, issue: dict, who: str, why: str) -> None:
        self.gh.remove_assignees(number, [who])
        if self.label in issue["labels"]:
            self.gh.remove_label(number, self.label)
        self._return_desk(number, issue)

    def _return_desk(self, number: int, issue: dict) -> None:
        """Undo the claim's desk move, reversing the claim convention's third act.

        The claim marker is the record: it names the desk the claim took
        (`desk`) and the desk that stood before it (`desk_was`, defaulting
        to the pool a claim is normally taken from). A claim that moved no
        desk — none was named or mapped — leaves the labels alone, and so
        does a hand assignment, which carries no marker at all. The idle
        sweep frees through here too, so its releases return the desk by
        the same read."""
        fields: dict = {}
        for c in self.gh.comments(number):
            kind = read_marker(c["body"]) if is_bot(c.get("user")) else None
            if not kind:
                continue
            if kind[0] == "claim":
                fields = kind[1]
            elif kind[0] == "release":
                fields = {}
        if "desk" not in fields:
            return
        back = fields.get("desk_was", "pool")
        current = [l for l in issue["labels"] if l.startswith("desk:")]
        for label in current:
            if label != f"desk:{back}":
                self.gh.remove_label(number, label)
        if f"desk:{back}" not in current:
            self.gh.add_label(number, f"desk:{back}")

    def on_closed(self, number: int) -> str:
        issue = self.gh.issue(number)
        if self.label in issue["labels"]:
            self.gh.remove_label(number, self.label)
            return "label-removed"
        return "nothing"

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
            who, since, via = self.holder(issue, comments)
            if not who or not via:
                done.append((number, "skip"))
                continue
            last = self.last_activity(number, who, since, comments)
            idle = self.now - last
            if idle >= self.release:
                if not dry_run:
                    self._free(number, issue, who, "idle")
                    self.gh.comment(number, f"{marker('release', holder=who)}\nNothing has happened here since {nice(last)} (about {span(self.cfg['release_minutes'])}), so @{who}'s claim is released and this issue is free again. Comment `/claim` to take it. Thanks for looking at it, @{who}; you are welcome to claim it again.\n\n{self._handoff(number, who)}")
                done.append((number, "released"))
            elif idle >= self.warn:
                warned = any((read_marker(c["body"]) or ("",))[0] == "warned" and parse_time(c["created_at"]) > last for c in comments)
                if not warned:
                    if not dry_run:
                        has_pr = bool(self._pr_links(number, who))
                        nudge = "Push your work in progress to your draft PR (`Closes #%d`)" % number if has_pr else "Open a **draft pull request** with `Closes #%d` and push what you have" % number
                        self.gh.comment(number, f"{marker('warned', holder=who, since=fmt_time(last))}\n@{who} still on this? Nothing has happened since {nice(last)}. "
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
            print(f"::warning title=Claim check::{p}")
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary:
            with open(summary, "a", encoding="utf-8") as f:
                f.write("### Claim check (soft, never fails)\n" + ("\n".join(f"- {p}" for p in problems) if problems else "This pull request is linked to an issue its author claimed.") + "\n")
        print("claim check: " + ("; ".join(problems) if problems else "ok"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
