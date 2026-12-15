"""The documented-issue link map: which standing failures are already
understood and filed, so the drain does not spend the card re-proving
them (issue #2043).

The Author's rule (2026-12-14 21:20 CST): "how about if we don't run
draining operations that will only confirm documented issues until
after those documented issues are fixed?" The type case was her catch
the same day — 94 of 101 churned cases owed purely because their
fingerprint moved, the watcher re-earning them ahead of their
prerequisite fixes, spending GPU seconds re-confirming documented
failures.

The map is a store of its own beside the ledger, in the notes store's
style: `documented-issues.json` next to smoke.json, one JSON document
with a schema id, written atomically. It holds *links*: a failure
signature — a case id plus the suspicion classes standing on the
case's ledger entry — tied to the GitHub issue that documents the
failure. A link is written at filing time, in the same act that files
the issue: filing without the link leaves the case draining, so the
link is part of what "documented" means. HQ owns the map's integrity;
any desk may add a link when it files.

A case's standing suspicion classes are read from the store's own
records, never invented: the `class` of every suspicion in the
entry's review corroboration block, and of every claim in its
arbitration block — the two courts that settle claims about a run.
A failure with no settled claims carries an empty class list; its
signature is its case id alone, and a link recorded against it is a
deliberate statement that the case's failure, whatever shape the
courts gave it, is the documented one.

The issue's *state* is not stored in the map. It is read live from
GitHub (issue_state below, the studio's known-issue read in another
dress): a link defers only while its issue reads open, and releases
when a read says closed — a close for any reason, the fix landing or
a not-planned verdict, because either way the documentation no
longer stands between the case and a fresh run. An unreadable state
is unknown, and unknown changes nothing: it neither defers a case
that was draining nor releases one that was deferred.
"""
from __future__ import annotations

import json
import urllib.request
from pathlib import Path
from urllib.error import URLError

from depthdriver.config.host import load_host

from . import ledger as ledger_mod

SCHEMA = "dd.smoke-documented/1"
MAP_NAME = "documented-issues.json"


def map_path(ledger_file: Path | None = None) -> Path:
    """The map's home: beside the ledger, wherever the ledger lives
    on this machine (the notes store's rule)."""
    base = ledger_file if ledger_file is not None else ledger_mod.ledger_path()
    return base.parent / MAP_NAME


def load(path: Path | None = None) -> dict:
    path = path or map_path()
    if not path.is_file():
        return {"schema": SCHEMA, "links": []}
    doc = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or not isinstance(doc.get("links"), list):
        raise ValueError(f"{path.name}: not a documented-issues map (schema {SCHEMA})")
    doc.setdefault("schema", SCHEMA)
    return doc


def save(doc: dict, path: Path | None = None) -> dict:
    path = path or map_path()
    out = {"schema": SCHEMA,
           "links": sorted(doc.get("links") or [],
                           key=lambda r: (str(r.get("case")), str(r.get("issue"))))}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)
    return out


def standing_classes(entry: dict | None) -> list[str]:
    """A case's standing suspicion classes, read from its ledger
    entry: the class of every suspicion the mesh corroboration court
    settled on the entry's review, and of every claim the arbitration
    court settled, sorted and deduplicated. Claims that raised no
    class (the arbitration court's unclassifiable sentence) and
    entries with no review on record contribute nothing — the list
    is what the courts actually said about the run, no more."""
    classes: set[str] = set()
    review = (entry or {}).get("review")
    if isinstance(review, dict):
        block = review.get("corroboration")
        if isinstance(block, dict):
            for suspicion in block.get("suspicions") or []:
                cls = suspicion.get("class")
                if isinstance(cls, str) and cls:
                    classes.add(cls)
        block = review.get("arbitration")
        if isinstance(block, dict):
            for claim in block.get("claims") or []:
                cls = claim.get("class")
                if isinstance(cls, str) and cls:
                    classes.add(cls)
    return sorted(classes)


def signature(case_id: str, entry: dict | None) -> dict:
    """A case's failure signature as the map records it: its id, and
    the suspicion classes standing on its entry."""
    return {"case": case_id, "classes": standing_classes(entry)}


def linked_issue(doc: dict, case_id: str, classes: list[str]) -> int | None:
    """The issue a failure signature is linked to, or None. The match
    is exact — same case, same class set: a failure that comes back
    with different classes is a different failure, and no link
    recorded against the old shape speaks for it."""
    wanted = set(classes)
    for record in doc.get("links") or []:
        if record.get("case") != case_id:
            continue
        if set(record.get("classes") or []) == wanted:
            issue = record.get("issue")
            if isinstance(issue, int):
                return issue
    return None


def record_link(doc: dict, case_id: str, classes: list[str], issue: int,
                *, by: str | None = None, at: str | None = None) -> dict:
    """Record (or replace) the link for one exact signature in a map
    document. Returns the record as stored. One link per signature:
    re-filing a failure under a new issue replaces the old link, so
    the map never carries two answers to the same signature."""
    record = {"case": case_id, "classes": sorted(set(classes)), "issue": int(issue),
              "by": by, "at": at or ledger_mod.now_iso()}
    links = [r for r in doc.get("links") or []
             if not (r.get("case") == case_id
                     and set(r.get("classes") or []) == set(classes))]
    links.append(record)
    doc["links"] = links
    return record


def add_link(case_id: str, classes: list[str], issue: int,
             *, by: str | None = None, path: Path | None = None) -> dict:
    """The filing desk's one call: load the map beside the ledger,
    record the link, save. Returns the record as stored."""
    doc = load(path)
    record = record_link(doc, case_id, classes, issue, by=by)
    save(doc, path)
    return record


def candidates(cases: list, ledger_doc: dict, map_doc: dict) -> dict[str, int]:
    """The cases the skip could take, before any state is read:
    {case id: issue} for every case whose standing verdict — the
    verdict on its ledger entry, the run on record whatever its
    fingerprint's currency — is FAIL and whose failure signature is
    linked. A PASS standing is never a candidate (a fingerprint move
    under a passing case is regression detection, not confirmation),
    and neither is a case that never ran."""
    entries = ledger_doc.get("cases") or {}
    out: dict[str, int] = {}
    for case in cases:
        entry = entries.get(case.id)
        if not entry or entry.get("verdict") != "fail":
            continue
        issue = linked_issue(map_doc, case.id, standing_classes(entry))
        if issue is not None:
            out[case.id] = issue
    return out


def deferred(cases: list, ledger_doc: dict, map_doc: dict, state_of) -> dict[str, int]:
    """The cases standing deferred under the skip right now:
    candidates whose linked issue reads open under `state_of` (a
    callable issue number -> "open" | "closed" | None). This pure
    form is the studio count's read; the watcher keeps its own
    stateful form (an unknown read never releases a case already
    deferred) over the same primitives."""
    return {case_id: issue for case_id, issue in candidates(cases, ledger_doc, map_doc).items()
            if state_of(issue) == "open"}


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
