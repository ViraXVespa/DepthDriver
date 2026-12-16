#!/usr/bin/env python3
"""The PR sweeper: a pull request that cannot verify itself names itself.

Run by .github/workflows/pr-sweep.yml with the built-in GITHUB_TOKEN only
(standard library, no other service). The workflow runs on a schedule and
on manual dispatch — triggers no commit message can suppress — because
the hazard it guards is a commit message switching CI off (issue #2133):
a suppression directive in a head commit's message suppresses every
workflow run for the push, and the suppressed pull request still reads
MERGEABLE/CLEAN while nothing verified it.

    python tools/pr_sweep.py sweep [--dry-run]

Two legs, per open pull request:

- PRIMARY — the head stands at zero check runs past the grace window
  (settings in .github/pr-sweep.yml; drafts excluded). This leg needs no
  knowledge of any directive: zero runs past grace blocks regardless of
  cause.
- SECONDARY — the head commit's message carries a CI-suppression
  directive. The scan matches structurally: the directive forms are
  assembled at runtime from fragments (below), so the literal directive
  appears nowhere in this file, its tests, or the repo (the amendment on
  #2133). This leg names why the runs are absent when the message is the
  cause.

A finding posts a named block comment on the PR and applies the
`ci-suppressed` label, which house merge discipline treats as a hard
stop. The block is lifted only when a later head reads clean and has
check runs. State lives on the PR itself: the label and small hidden
markers inside the sweeper's own comments, so nothing else needs
storing, and a repeat pass over an unchanged head changes nothing.

A second axis runs beside the block (issue #2213): HEAD MOVEMENT. A
blocked-or-conflicted pull request whose owner is visibly active can
still be going nowhere — the activity is a polling loop while the
branch itself never moves, and CI can never start on a conflicted
head. So a non-draft pull request that is conflicted (or at zero
check runs past the same grace) AND whose head commit is older than
the cure window (settings: `stale_minutes`) is named CURE-READY: a
comment puts the head's last movement time on its face and the
`cure-ready` label (settings: `cure_label`) marks the branch for a
cure worker under the standing claim machinery. The sweeper
denominates and dispatches nothing itself; dispatching the cure is
the desks' act. The cure naming lifts when the head moves or the
stall otherwise clears.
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
CONFIG_PATH = REPO_ROOT / ".github" / "pr-sweep.yml"
TIME_FMT = "%Y-%m-%dT%H:%M:%SZ"
MARK = "dd-pr-sweep"
DEFAULTS = {
    "label": "ci-suppressed",
    "grace_minutes": 10,
    "cure_label": "cure-ready",
    "stale_minutes": 30,
}
MARKER = re.compile(r"<!--\s*" + MARK + r":(\w+)((?:\s+\w+=\S+)*)\s*-->")


# ---------- small helpers ----------

def parse_time(text: str) -> datetime:
    return datetime.strptime(text.replace("+00:00", "Z"), TIME_FMT).replace(tzinfo=timezone.utc)


def fmt_time(when: datetime) -> str:
    return when.astimezone(timezone.utc).strftime(TIME_FMT)


def age_words(age: timedelta) -> str:
    minutes = int(age.total_seconds() // 60)
    if minutes >= 120:
        return f"about {minutes // 60} hours"
    if minutes >= 60:
        return "about an hour"
    return f"{minutes} minutes"


def parse_config(text: str) -> dict:
    """The config is flat: `key: value`. Comments start with #."""
    cfg = dict(DEFAULTS)
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        key, _, val = line.partition(":")
        key, val = key.strip(), val.strip()
        if key not in DEFAULTS:
            continue
        if isinstance(DEFAULTS[key], int):
            cfg[key] = int(val)
        else:
            cfg[key] = val.strip("'\"")
    if not cfg["label"]:
        raise ValueError("pr-sweep.yml: label must not be empty")
    if not cfg["cure_label"]:
        raise ValueError("pr-sweep.yml: cure_label must not be empty")
    if cfg["grace_minutes"] < 0:
        raise ValueError("pr-sweep.yml: grace_minutes must be 0 or more")
    if cfg["stale_minutes"] < 0:
        raise ValueError("pr-sweep.yml: stale_minutes must be 0 or more")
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


def is_bot(user: dict | None) -> bool:
    user = user or {}
    return user.get("type") == "Bot" or str(user.get("login", "")).endswith("[bot]")


# ---------- the directive scan (structural: fragments, never the literal) ----------

def _join(*parts: str) -> str:
    return "".join(parts)


def directive_forms() -> tuple[list[str], str]:
    """The suppression directives GitHub honours in a commit message,
    assembled from fragments so the literal strings appear nowhere in
    this repo (issue #2133's amendment). Returns the bracketed forms and
    the trailer prefix; matching is case-insensitive."""
    verb = _join("sk", "ip")
    acts = _join("act", "ions")
    ci = _join("c", "i")
    neg = _join("n", "o")
    bracketed = [f"[{a} {b}]" for a, b in
                 ((verb, ci), (ci, verb), (neg, ci), (verb, acts), (acts, verb))]
    trailer = verb + _join("-", "checks", ":")
    return bracketed, trailer


def carries_directive(message: str) -> bool:
    """True when the message carries a suppression directive, in any of
    its bracketed forms or as a checks trailer set to true."""
    text = (message or "").lower()
    bracketed, trailer = directive_forms()
    if any(form in text for form in bracketed):
        return True
    return re.search(re.escape(trailer) + r"\s*true\b", text) is not None


# ---------- the sweep logic (talks to GitHub only through `gh`, so tests can fake it) ----------

class PrSweep:
    def __init__(self, gh, cfg: dict, now: datetime | None = None):
        self.gh, self.cfg = gh, cfg
        self.now = now or datetime.now(timezone.utc)
        self.label = cfg["label"]
        self.grace = timedelta(minutes=cfg["grace_minutes"])
        self.cure_label = cfg.get("cure_label", DEFAULTS["cure_label"])
        self.stale = timedelta(minutes=cfg.get("stale_minutes", DEFAULTS["stale_minutes"]))

    # -- the standing block, read back from the sweeper's own comments
    def _block_state(self, comments: list[dict]) -> tuple[str | None, bool]:
        """(head of the latest block, whether a lift already answered it).
        Only the sweeper's own (bot) comments count: a quoted marker in a
        person's comment is prose, not state."""
        blocked_head, lifted = None, False
        for c in comments:
            kind = read_marker(c["body"])
            if not kind or not is_bot(c.get("user")):
                continue
            if kind[0] == "block":
                blocked_head, lifted = kind[1].get("head"), False
            elif kind[0] == "lift":
                lifted = True
        return blocked_head, lifted

    def _block_text(self, pr: dict, runs: int, age: timedelta,
                    directive: bool, zero_past_grace: bool) -> str:
        head = pr["head_sha"]
        reasons = []
        if zero_past_grace:
            reasons.append(
                f"- Its head commit (`{head[:7]}`) stands at **zero check runs**, "
                f"{age_words(age)} after the head's last activity — CI has had its "
                f"grace window ({self.cfg['grace_minutes']} minutes) and produced "
                f"nothing. Merging from this state lands the change unverified "
                f"while the pull request reads as clean.")
        if directive:
            reasons.append(
                "- Its head commit's message carries a **CI-suppression directive** "
                "(referred to by description, never quoted — issue #2133), so CI "
                "was switched off by the message itself.")
        return (f"{marker('block', head=head)}\n"
                f"**Blocked by the PR sweeper: this pull request cannot verify itself.**\n\n"
                + "\n".join(reasons) +
                f"\n\nThe `{self.label}` label is a hard stop for merging. Push a head "
                f"whose message carries no suppression directive and that runs CI, and "
                f"the sweeper lifts this block on its next pass. The design is issue "
                f"#2133; this guard is issue #2163.")

    def _lift_text(self, pr: dict) -> str:
        head = pr["head_sha"]
        return (f"{marker('lift', head=head)}\n"
                f"**Block lifted by the PR sweeper.** The head (`{head[:7]}`) now "
                f"reads clean and has check runs, so the `{self.label}` label comes off.")

    # -- the cure naming, read back from the sweeper's own comments
    def _cure_state(self, comments: list[dict]) -> tuple[str | None, bool]:
        """(head of the latest cure naming, whether a lift answered it).
        Only the sweeper's own (bot) comments count, as for the block."""
        cured_head, lifted = None, False
        for c in comments:
            kind = read_marker(c["body"])
            if not kind or not is_bot(c.get("user")):
                continue
            if kind[0] == "cure":
                cured_head, lifted = kind[1].get("head"), False
            elif kind[0] == "curelift":
                lifted = True
        return cured_head, lifted

    def _cure_text(self, pr: dict, moved: datetime, idle: timedelta,
                   conflicted: bool, zero_past_grace: bool) -> str:
        head = pr["head_sha"]
        reasons = []
        if conflicted:
            reasons.append(
                "- It stands **in conflict with its base** (mergeable state: "
                "dirty), so no CI can start on it at all.")
        if zero_past_grace:
            reasons.append(
                f"- Its head stands at **zero check runs** past the grace "
                f"window ({self.cfg['grace_minutes']} minutes), so nothing is "
                f"verifying it.")
        return (f"{marker('cure', head=head, moved=fmt_time(moved))}\n"
                f"**Cure-ready (PR sweeper): this branch has stopped moving "
                f"and cannot land itself.**\n\n"
                f"- Its head commit (`{head[:7]}`) is dated "
                f"**{fmt_time(moved)}** — {age_words(idle)} ago. The head has "
                f"not moved within the cure window "
                f"({self.cfg['stale_minutes']} minutes); comments and other "
                f"activity on the pull request are not branch movement.\n"
                + "\n".join(reasons) +
                f"\n\nThe `{self.cure_label}` label names this branch for a "
                f"cure worker under the standing claim machinery — the owner's "
                f"activity does not hold it. The sweeper denominates and "
                f"dispatches nothing itself; dispatching the cure is the "
                f"desks' act. Push a head that clears the stall and the "
                f"sweeper lifts this naming on its next pass. The design is "
                f"issue #2213; the sweeper's block is issue #2163's guard.")

    def _cure_lift_text(self, pr: dict) -> str:
        head = pr["head_sha"]
        return (f"{marker('curelift', head=head)}\n"
                f"**Cure-ready lifted by the PR sweeper.** The head "
                f"(`{head[:7]}`) has moved or the stall has otherwise "
                f"cleared, so the `{self.cure_label}` label comes off.")

    def evaluate(self, pr: dict, dry_run: bool = False) -> str:
        number, head = pr["number"], pr["head_sha"]
        commit = self.gh.head_commit(head)
        runs = self.gh.check_run_count(head)
        directive = carries_directive(commit["message"])
        stamps = [parse_time(pr["updated_at"])]
        if commit.get("date"):
            stamps.append(parse_time(commit["date"]))
        age = self.now - max(stamps)
        zero_past_grace = runs == 0 and not pr["draft"] and age >= self.grace
        comments = self.gh.pr_comments(number)

        # Head movement is the head commit's own date: a push that moves
        # the branch replaces the head, while comments, labels and polls
        # — the owner's activity — never do.
        moved = parse_time(commit["date"]) if commit.get("date") else None
        idle = (self.now - moved) if moved is not None else None
        conflicted = pr.get("mergeable_state") == "dirty"
        cure_ready = (not pr["draft"] and (conflicted or zero_past_grace)
                      and idle is not None and idle >= self.stale)

        block = self._block_leg(pr, comments, runs, directive,
                                zero_past_grace, age, dry_run)
        cure = self._cure_leg(pr, comments, cure_ready, moved, idle,
                              conflicted, zero_past_grace, dry_run)
        parts = [p for p in (block, cure) if p and p != "clean"]
        return "+".join(parts) if parts else "clean"

    def _block_leg(self, pr: dict, comments: list[dict], runs: int,
                   directive: bool, zero_past_grace: bool, age: timedelta,
                   dry_run: bool) -> str:
        number, head = pr["number"], pr["head_sha"]
        finding = directive or zero_past_grace
        blocked_head, lifted = self._block_state(comments)
        standing = blocked_head is not None and not lifted

        if finding:
            if standing and blocked_head == head:
                return "already-blocked"
            if not dry_run:
                self.gh.comment(number, self._block_text(pr, runs, age, directive, zero_past_grace))
                if self.label not in pr["labels"]:
                    self.gh.add_label(number, self.label)
            return "blocked"
        if standing:
            if not dry_run:
                self.gh.comment(number, self._lift_text(pr))
                if self.label in pr["labels"]:
                    self.gh.remove_label(number, self.label)
            return "lifted"
        if self.label in pr["labels"]:
            # The label without the sweeper's block under it is a person's
            # act, not the sweeper's to lift.
            return "label-not-ours"
        return "clean"

    def _cure_leg(self, pr: dict, comments: list[dict], cure_ready: bool,
                  moved: datetime | None, idle: timedelta | None,
                  conflicted: bool, zero_past_grace: bool,
                  dry_run: bool) -> str | None:
        number, head = pr["number"], pr["head_sha"]
        cured_head, lifted = self._cure_state(comments)
        standing = cured_head is not None and not lifted

        if cure_ready:
            if standing and cured_head == head:
                return "already-cure-ready"
            if not dry_run:
                self.gh.comment(number, self._cure_text(pr, moved, idle,
                                                        conflicted,
                                                        zero_past_grace))
                if self.cure_label not in pr["labels"]:
                    self.gh.add_label(number, self.cure_label)
            return "cure-ready"
        if standing:
            if not dry_run:
                self.gh.comment(number, self._cure_lift_text(pr))
                if self.cure_label in pr["labels"]:
                    self.gh.remove_label(number, self.cure_label)
            return "cure-lifted"
        if self.cure_label in pr["labels"]:
            # The label without the sweeper's naming under it is a
            # person's act, not the sweeper's to lift.
            return "cure-label-not-ours"
        return None

    def sweep(self, dry_run: bool = False) -> list[tuple[int, str]]:
        return [(pr["number"], self.evaluate(pr, dry_run)) for pr in self.gh.open_prs()]


# ---------- the real GitHub client ----------

class Gh:
    def __init__(self, repo: str, token: str, api: str = "https://api.github.com"):
        self.repo, self.token, self.api = repo, token, api.rstrip("/")

    def _req(self, method: str, path: str, body: dict | None = None, params: dict | None = None):
        url = f"{self.api}{path}" + (("?" + urllib.parse.urlencode(params)) if params else "")
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28", "Content-Type": "application/json", "User-Agent": "depthdriver-pr-sweep"})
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

    def open_prs(self) -> list[dict]:
        return [{"number": p["number"], "draft": bool(p.get("draft")),
                 "head_sha": p["head"]["sha"],
                 "mergeable_state": p.get("mergeable_state"),
                 "labels": [l["name"] for l in p["labels"]],
                 "updated_at": p["updated_at"],
                 "author": p["user"]["login"]}
                for p in self._pages(f"/repos/{self.repo}/pulls", {"state": "open"})]

    def pr_comments(self, n: int) -> list[dict]:
        return [{"id": c["id"], "user": c["user"], "body": c.get("body") or "", "created_at": c["created_at"]}
                for c in self._pages(f"/repos/{self.repo}/issues/{n}/comments")]

    def comment(self, n: int, body: str) -> None:
        self._req("POST", f"/repos/{self.repo}/issues/{n}/comments", {"body": body})

    def add_label(self, n: int, label: str) -> None:
        self._req("POST", f"/repos/{self.repo}/issues/{n}/labels", {"labels": [label]})

    def remove_label(self, n: int, label: str) -> None:
        self._req("DELETE", f"/repos/{self.repo}/issues/{n}/labels/{urllib.parse.quote(label)}")

    def head_commit(self, sha: str) -> dict:
        d, _ = self._req("GET", f"/repos/{self.repo}/commits/{sha}")
        commit = d["commit"]
        return {"message": commit.get("message") or "",
                "date": (commit.get("committer") or {}).get("date")}

    def check_run_count(self, sha: str) -> int:
        d, _ = self._req("GET", f"/repos/{self.repo}/commits/{sha}/check-runs", params={"per_page": 1})
        return int(d["total_count"])


# ---------- entry point ----------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["sweep"])
    ap.add_argument("--dry-run", action="store_true", help="print what would happen, change nothing")
    args = ap.parse_args(argv)
    cfg = load_config()
    gh = Gh(os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"],
            os.environ.get("GITHUB_API_URL", "https://api.github.com"))
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8")) if os.environ.get("GITHUB_EVENT_PATH") else {}
    dry = args.dry_run or (event.get("inputs", {}).get("dry_run") == "true")
    for number, what in PrSweep(gh, cfg).sweep(dry_run=dry):
        print(f"#{number}: {what}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
