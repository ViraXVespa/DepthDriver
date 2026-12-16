"""The GitHub issue-state read: the repo the documented issues
live in, and an issue's live state in it.

Split out of docissues.py under the file-cap cutback (#2023), at
zero behaviour change: the read is the documented-issue map's one
network surface, and docissues re-exports both names so its
readers (the watcher's deferral, the studio count) keep their one
import. The semantics are the map's own, stated in docissues'
head: a link defers only while its issue reads open; an
unreadable state is unknown, and unknown changes nothing.
"""
from __future__ import annotations

import json
import urllib.request
from urllib.error import URLError

from depthdriver.config.host import load_host

def github_repo(host: dict | None = None) -> str:
    """The GitHub repo documented issues live in — the host file's
    [github] repo, as owner/name (the studio's rule). Empty when
    unset or not in that shape: links still record, but no state
    can be read, so nothing defers or releases on its own."""
    host = host if host is not None else load_host()
    repo = str((host.get("github") or {}).get("repo") or "").strip()
    parts = repo.split("/")
    if len(parts) != 2 or not all(parts) or any(c.isspace() for c in repo):
        return ""
    return repo


def issue_state(number: int, *, repo: str | None = None) -> str | None:
    """An issue's live state — "open" or "closed" — read from
    GitHub's API, or None when no state can be read: no repo
    configured, an unreachable or refusing API, no such issue.
    None means *unknown*, and unknown changes nothing (see the
    module's head). The studio's known-issue read is this same
    read; the two surfaces cannot drift apart on what a state is."""
    repo = github_repo() if repo is None else repo
    if not repo:
        return None
    url = f"https://api.github.com/repos/{repo}/issues/{number}"
    req = urllib.request.Request(url, headers={
        "User-Agent": "DepthDriver", "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            doc = json.loads(resp.read().decode("utf-8"))
    except (OSError, URLError, ValueError):
        return None
    if not isinstance(doc, dict) or doc.get("state") not in ("open", "closed"):
        return None
    return doc["state"]
