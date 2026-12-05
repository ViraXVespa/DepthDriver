#!/usr/bin/env python3
"""Claim before you start: one claimant per issue, claims that expire when nothing happens.

Run by .github/workflows/claims.yml with the built-in GITHUB_TOKEN only (standard library, no other service).

    python tools/claims.py event      handle one issue_comment (/claim, /release) or issues(closed) event
    python tools/claims.py sweep      warn and release idle claims (daily; add --dry-run to only print)
    python tools/claims.py check-pr   soft check: warn when a PR is not linked to an issue its author claimed

Settings live in .github/claims.yml. State lives on the issue itself: the `claimed` label, the assignee and
small hidden markers inside the bot's own comments, so nothing else needs storing.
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
    "warn_days": 5,
    "release_days": 7,
    "max_active_claims": 3,
    "maintainer_associations": ["OWNER", "MEMBER", "COLLABORATOR"],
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
    if not 0 < cfg["warn_days"] < cfg["release_days"]:
        raise ValueError("claims.yml: warn_days must be above 0 and below release_days")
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
    """`/claim` or `/release` as the first non-empty line of a comment (anything after it on that line is fine)."""
    for line in (body or "").splitlines():
        line = line.strip()
        if line:
            m = re.match(r"^/(claim|release)\b", line, re.I)
            return m.group(1).lower() if m else None
    return None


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
        self.warn = timedelta(days=cfg["warn_days"])
        self.release = timedelta(days=cfg["release_days"])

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

    # -- /claim
    def claim(self, number: int, user: str) -> str:
        issue = self.gh.issue(number)
        if issue["state"] != "open":
            return self.gh.comment(number, f"@{user} this issue is closed, so there is nothing to claim. Pick an open issue labeled `good first issue`, or one from the roadmap.") or "closed"
        comments = self.gh.comments(number)
        who, since, via = self.holder(issue, comments)
        if who:
            if who == user:
                until = (self._expiry(number, who, since, comments) if via else None)
                tail = f" It is free again on {nice(until)} unless something happens first." if until else ""
                self.gh.comment(number, f"@{user} you already hold this one.{tail}")
                return "already-yours"
            if via:
                until = self._expiry(number, who, since, comments)
                self.gh.comment(number, f"Thanks for the interest, @{user}! @{who} claimed this on {nice(since)} and is working on it. "
                                        f"If nothing happens it is free again on {nice(until)}; you are welcome to comment here to coordinate, or pick another issue.")
            else:
                self.gh.comment(number, f"Thanks for the interest, @{user}! This is assigned to @{who} by a maintainer, so it is not up for claiming. Another open issue may suit you.")
            return "taken"
        mine = self.claims_of(user)
        limit = self.cfg["max_active_claims"]
        if len(mine) >= limit:
            listing = ", ".join(f"#{n}" for n in mine)
            self.gh.comment(number, f"@{user} you already hold {len(mine)} claims ({listing}), which is the limit of {limit}. Finish or `/release` one first and then claim this again.")
            return "limit"
        # one claimant at a time: re-read right before writing (the workflow also serializes per issue)
        self.gh.add_label(number, self.label)
        try:
            assigned = self.gh.add_assignees(number, [user])
        except RuntimeError:
            assigned = []
        until = self.now + self.release
        note = "" if user in assigned else "\n\n(GitHub would not assign you, so this claim is tracked by the label and this comment.)"
        self.gh.comment(number, (
            f"{marker('claim', holder=user, claimed=fmt_time(self.now), expires=fmt_time(until))}\n"
            f"@{user} is on it. Claimed {nice(self.now)}.\n\n"
            f"- It is free again on **{nice(until)}** if nothing happens: any comment from you, or a pull request or commits that mention this issue, reset the clock.\n"
            f"- Open your PR with `Closes #{number}` in the description.\n"
            f"- Changed your mind? Comment `/release`.{note}"))
        return "claimed"

    def _expiry(self, number: int, holder: str, since: datetime, comments: list[dict]) -> datetime:
        return self.last_activity(number, holder, since, comments) + self.release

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
        self.gh.comment(number, f"{marker('release', holder=who)}\n@{who}'s claim is released ({'by @' + user if user != who else 'by them'}). This issue is free again: comment `/claim` to take it.")
        return "released"

    def _free(self, number: int, issue: dict, who: str, why: str) -> None:
        self.gh.remove_assignees(number, [who])
        if self.label in issue["labels"]:
            self.gh.remove_label(number, self.label)

    def on_closed(self, number: int) -> str:
        issue = self.gh.issue(number)
        if self.label in issue["labels"]:
            self.gh.remove_label(number, self.label)
            return "label-removed"
        return "nothing"

    # -- daily sweep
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
                    self.gh.comment(number, f"{marker('release', holder=who)}\nNothing has happened here since {nice(last)}, so @{who}'s claim has expired and this issue is free again. Comment `/claim` to take it. Thanks for looking at it, @{who}; you are welcome to claim it again.")
                done.append((number, "released"))
            elif idle >= self.warn:
                warned = any((read_marker(c["body"]) or ("",))[0] == "warned" and parse_time(c["created_at"]) > last for c in comments)
                if not warned:
                    if not dry_run:
                        self.gh.comment(number, f"{marker('warned', holder=who, since=fmt_time(last))}\n@{who} still on this? Nothing has happened since {nice(last)}. "
                                                f"The claim is released on **{nice(last + self.release)}** unless there is activity: comment here, or push commits to a PR that mentions this issue. "
                                                f"If you are done or stuck, `/release` it so someone else can take over.")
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
        label = self._label
        return [i["number"] for i in self._pages(f"/repos/{self.repo}/issues", {"labels": label, "state": "open"}) if "pull_request" not in i]

    _label = "claimed"

    def linked_prs(self, n: int) -> list[dict]:
        out = []
        for ev in self._pages(f"/repos/{self.repo}/issues/{n}/timeline"):
            src = (ev.get("source") or {}).get("issue") if ev.get("event") == "cross-referenced" else None
            if src and "pull_request" in src:
                out.append({"number": src["number"], "author": src["user"]["login"], "created_at": src["created_at"]})
        return out

    def pr_events(self, n: int) -> list[dict]:
        out = [{"at": c["commit"]["committer"]["date"], "who": (c.get("author") or {}).get("login", ""), "kind": "commit"}
               for c in self._pages(f"/repos/{self.repo}/pulls/{n}/commits")]
        out += [{"at": c["created_at"], "who": c["user"]["login"], "kind": "comment"} for c in self._pages(f"/repos/{self.repo}/issues/{n}/comments")]
        return out


# ---------- entry points ----------

def run_event(claims: Claims, event_name: str, event: dict) -> str:
    issue = event.get("issue") or {}
    number = issue.get("number")
    if not number or "pull_request" in issue:
        return "ignored (pull request)"
    if event_name == "issues":
        return claims.on_closed(number) if event.get("action") == "closed" else "ignored"
    if event_name != "issue_comment" or event.get("action") != "created":
        return "ignored"
    comment = event["comment"]
    if is_bot(comment.get("user")):
        return "ignored (bot)"
    cmd = command_of(comment.get("body", ""))
    if cmd == "claim":
        return claims.claim(number, comment["user"]["login"])
    if cmd == "release":
        return claims.release_by(number, comment["user"]["login"], comment.get("author_association", "NONE"))
    return "ignored"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["event", "sweep", "check-pr"])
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
