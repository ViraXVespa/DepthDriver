#!/usr/bin/env python3
"""Route the board in one command: select a batch on the adopted organization's axes, route it to a desk.

    python tools/route.py --row smoke --state buildable --desk pool --to-desk hq
    python tools/route.py --row smoke --state buildable --desk pool --to-desk hq --execute

The organization (design/issue-organization.md) derives every issue's row from
its record — the Predicted row birth field in its body, measured later against
its pull request — and caches the derivation in the `row:` label for filtering.
This tool routes on that derivation, never on a hand-passed label it cannot
verify: an issue's row is read from its birth field first, then from its
board-finish denomination comment (the comment whose head line is the
`Board finish` marker, which denominates the exceptions the board finish
stamped — issue #2118), and only then from the `row:` label, which is
used only when it names a system design/code-map.md defines; a label that
disagrees with the derivation is named as a stale cache, with the derivation
winning. Issues whose record carries an exception instead of a row
(`programme`, `door:<name>`, or no derivable row at all) are excluded from a
row selection and named, never silently routed.

The routing act is the claims grammar's act (tools/claims.py): for each issue,
in the same breath, a comment whose first line is `/route`, naming the
destination desk and the selection it rode, carrying this tool's hidden
marker — and the `desk:` label moved to the destination.

A dry run is the default posture: the selection's membership is printed and
nothing is posted. `--execute` performs the route, and prints the same
membership before its first post. Standard library only, like claims.py;
GitHub is reached through the Gh client below so tests can fake it.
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
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CODE_MAP_PATH = REPO_ROOT / "design" / "code-map.md"
ROUTES_PATH = REPO_ROOT / "design" / "routes.yaml"
MARK = "dd-route"
MARKER = re.compile(r"<!--\s*" + MARK + r":(\w+)((?:\s+\w+=\S+)*)\s*-->")
DESKS = ("hq", "timelapse", "video-a", "video-b", "isekai", "cutter",
         "marketing", "hub", "pool")
STATES = ("blocked", "needs-design-decision", "awaiting-verdict",
          "waiting-external", "claimed", "buildable")


def derive_state(labels: list[str]) -> str:
    """An issue's state, derived from its labels (the Author's ruling,
    2026-12-16: the state axis speaks the cross-repo vocabulary).

    The state labels are the cross-repo spellings — `blocked`,
    `needs-design-decision`, `awaiting-verdict`, `waiting-external` —
    plus the claim's own `claimed`. An issue carrying none of them is
    buildable: a state this derivation answers by query, never a label
    anything writes. Where several state labels stand together, the
    first in STATES order is the operative state — a wait outranks a
    claim (claimed work can still be blocked), and the waits keep the
    vocabulary's own order. The retired `state:*` spellings are not
    read here; an issue still carrying one derives from its
    consolidated labels alone.
    """
    for state in STATES[:-1]:
        if state in labels:
            return state
    return "buildable"

# Words a birth field may use for a system that the code-map names in full.
ROW_ALIASES = {"tools": "repo-tooling"}

# Systems whose standing `row:` cache slug is shorter than the slugified name.
SLUG_OVERRIDES = {"Golden live runs": "golden", "Blender scripts": "blender"}


def slugify(system: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", system.lower()).strip("-")


def code_map_rows(path: Path = CODE_MAP_PATH) -> dict[str, str]:
    """{row slug: system name} parsed from design/code-map.md's table."""
    rows = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"\| ([^|]+) \|", line)
        if m:
            name = m.group(1).strip()
            if name and name != "System" and set(name) != {"-"}:
                rows[SLUG_OVERRIDES.get(name, slugify(name))] = name
    return rows


def door_systems(path: Path = ROUTES_PATH) -> dict[str, list[str]]:
    """{door: [system names]} from design/routes.yaml's door->systems join."""
    doors: dict[str, list[str]] = {}
    current = None
    in_systems = False
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^  ([a-z0-9-]+):\s*$", line)
        if m:
            current, in_systems = m.group(1), False
            doors.setdefault(current, [])
            continue
        if current:
            m = re.match(r"^    systems:\s*\[(.*)\]\s*$", line)
            if m:
                doors[current] = [s.strip() for s in m.group(1).split(",") if s.strip()]
                in_systems = False
                continue
            if re.match(r"^    systems:", line):
                in_systems = True
                continue
        if in_systems:
            m = re.match(r"^      - (.+)$", line)
            if m:
                doors[current].append(m.group(1).strip())
            else:
                in_systems = False
    return doors


PREDICTED_ROW = re.compile(r"predicted row:?\s*\*{0,2}\s*:?\s*\*{0,2}\s*([^\n]+)", re.I)


DENOMINATION_HEAD = "board finish"


def denomination_comment(issue: dict) -> str | None:
    """The issue's board-finish denomination comment, if one stands.

    The board finish (DD #2116) denominates the exception items in a comment
    whose head line is its marker — `Board finish (DD #2116) — derivation
    under the adopted organization: **Predicted row: programme.** …` — not in
    the issue body. Comments may arrive as plain bodies or as dicts carrying
    a `body`; the first comment whose first line carries the marker wins.
    """
    for comment in issue.get("comments") or []:
        body = comment.get("body") if isinstance(comment, dict) else comment
        if not body:
            continue
        head = body.lstrip().splitlines()[0].strip().lower() if body.strip() else ""
        if head.startswith(DENOMINATION_HEAD):
            return body
    return None


def _derive_from_field(text: str, rows: dict[str, str], label_row: str | None,
                       source: str) -> tuple[str, str | None, str | None]:
    """Parse one Predicted row field's text (from `source`) into a derivation."""
    text = text.strip().strip("*").strip()
    low = text.lower()
    if low.startswith("programme"):
        return "programme", None, None
    dm = re.match(r"door:([a-z0-9-]+)", low)
    if dm:
        return "door", dm.group(1), None
    if low.startswith("none"):
        if "programme" in low:
            return "programme", None, None
        return "underived", None, f"{source} records no row"
    if low.startswith("underdetermined"):
        return "underived", None, f"{source} records the row as underdetermined"
    for slug in sorted(rows, key=len, reverse=True):
        if low.startswith(slug) or low.startswith(rows[slug].lower()):
            note = None
            if label_row and label_row != slug:
                note = f"stale cache: label row:{label_row}, derivation row:{slug}"
            return "row", slug, note
    for alias, slug in ROW_ALIASES.items():
        if low.startswith(alias):
            note = None
            if label_row and label_row != slug:
                note = f"stale cache: label row:{label_row}, derivation row:{slug}"
            return "row", slug, note
    return "underived", None, f"{source} names no code-map row: {text[:60]!r}"


def derive(issue: dict, rows: dict[str, str]) -> tuple[str, str | None, str | None]:
    """(kind, value, note): an issue's derivation from its own record.

    kind is "row" (value = row slug), "programme", "door" (value = door name)
    or "underived". The denomination is read wherever it stands, in order:
    the birth field in the body first, then the board-finish denomination
    comment, then the `row:` label — a cache of the derivation, used only
    when neither record stands. Where the cache disagrees with the
    derivation the derivation wins and the disagreement is returned as the
    note (a stale cache, fixed on sight). A denominated exception (a
    programme, a door, a recorded no-row or underdetermined) is returned as
    that denomination, so a selection names it by its denomination rather
    than by the absence of a birth field.
    """
    label_row = next((l[4:] for l in issue["labels"] if l.startswith("row:")), None)
    m = PREDICTED_ROW.search(issue.get("body") or "")
    if m:
        return _derive_from_field(m.group(1), rows, label_row, "birth field")
    comment = denomination_comment(issue)
    if comment:
        m = PREDICTED_ROW.search(comment)
        if m:
            return _derive_from_field(m.group(1), rows, label_row,
                                      "denomination comment")
    if label_row:
        if label_row in rows:
            return "row", label_row, None
        return "underived", None, f"cache label row:{label_row} names no code-map row"
    return "underived", None, "no birth field, no denomination comment and no cache label"


def marker(kind: str, **fields: str) -> str:
    body = "".join(f" {k}={v}" for k, v in fields.items())
    return f"<!-- {MARK}:{kind}{body} -->"


def read_marker(body: str) -> tuple[str, dict] | None:
    m = MARKER.search(body or "")
    if not m:
        return None
    return m.group(1), dict(pair.split("=", 1) for pair in m.group(2).split())


def selection_text(sel: dict) -> str:
    parts = []
    if sel.get("row"):
        parts.append(f"row:{sel['row']}")
    if sel.get("door"):
        parts.append(f"door:{sel['door']}")
    if sel.get("state"):
        parts.append(f"state:{sel['state']}")
    if sel.get("desk"):
        parts.append(f"desk:{sel['desk']}")
    if sel.get("needs"):
        parts.append(f"needs:{sel['needs']}")
    return " + ".join(parts)


def route_comment(number: int, dest: str, via: str, sel: dict) -> str:
    """The routing statement, in the claims grammar's form."""
    return (
        f"/route\n"
        f"Routed to desk:{dest} as part of the {via} batch — selection: "
        f"{selection_text(sel)}. The `desk:` label moves to desk:{dest} in "
        f"the same act (tools/route.py).\n"
        f"{marker('route', desk=dest, via=via.replace(':', '-'), selection=selection_text(sel).replace(' ', ''))}"
    )


class Router:
    """Talks to GitHub only through `gh` (the claims.py client shape), so tests can fake it."""

    def __init__(self, gh, rows: dict[str, str], doors: dict[str, list[str]], emit=print):
        self.gh, self.rows, self.doors, self.emit = gh, rows, doors, emit

    def select(self, sel: dict) -> tuple[list[dict], list[str]]:
        """(members, named): the selection's membership, derived per issue.

        Every open issue is derived from its record; a member matches on
        every dimension the selection names. Non-members whose derivation
        the selection had to pass over — exceptions under a row selection,
        stale caches, underived records — are named, not dropped silently.
        """
        members, named = [], []
        for n in self.gh.open_issues():
            issue = self.gh.issue(n)
            kind, value, note = derive(issue, self.rows)
            if note:
                named.append(f"#{n}: {note}")
            labels = issue["labels"]
            state = derive_state(labels)
            desk = next((l[5:] for l in labels if l.startswith("desk:")), None)
            if sel.get("row"):
                if kind == "programme":
                    named.append(f"#{n}: programme exception — no row to select on")
                    continue
                if kind == "door":
                    named.append(f"#{n}: door:{value} exception — routes by its door, not a row")
                    continue
                if kind == "underived":
                    continue  # already named by its note, or carries no derivation at all
                if value != sel["row"]:
                    continue
            if sel.get("door"):
                door_rows = {slugify(s) for s in self.doors.get(sel["door"], [])}
                if not ((kind == "door" and value == sel["door"]) or (kind == "row" and value in door_rows)):
                    continue
            if sel.get("state") and state != sel["state"]:
                continue
            if sel.get("desk") and desk != sel["desk"]:
                continue
            if sel.get("needs") and f"needs:{sel['needs']}" not in labels:
                continue
            via = f"row:{value}" if kind == "row" else (f"door:{value}" if kind == "door" else kind)
            members.append({"number": n, "title": issue.get("title", ""), "kind": kind,
                            "value": value, "via": via, "state": state, "desk": desk})
        members.sort(key=lambda m: m["number"])
        return members, named

    def route(self, sel: dict, dest: str, execute: bool) -> list[str]:
        """Print the membership first; post only under `execute`, after the print."""
        members, named = self.select(sel)
        lines = [f"selection: {selection_text(sel)} -> desk:{dest} "
                 f"({'execute' if execute else 'dry run — nothing is posted'})"]
        for m in members:
            lines.append(f"#{m['number']} via={m['via']} state={m['state']} desk={m['desk']} — {m['title']}")
        lines.append(f"membership: {len(members)} issue(s)")
        for line in named:
            lines.append(f"named: {line}")
        for line in lines:
            self.emit(line)
        if not execute:
            return lines
        for m in members:
            self.gh.comment(m["number"], route_comment(m["number"], dest, m["via"], sel))
            if m["desk"]:
                self.gh.remove_label(m["number"], f"desk:{m['desk']}")
            self.gh.add_label(m["number"], f"desk:{dest}")
            self.emit(f"routed #{m['number']} to desk:{dest}")
        return lines


# ---------- the real GitHub client (the claims.py shape) ----------

class Gh:
    def __init__(self, repo: str, token: str, api: str = "https://api.github.com"):
        self.repo, self.token, self.api = repo, token, api.rstrip("/")

    def _req(self, method: str, path: str, body: dict | None = None, params: dict | None = None):
        url = f"{self.api}{path}" + (("?" + urllib.parse.urlencode(params)) if params else "")
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28", "Content-Type": "application/json", "User-Agent": "depthdriver-route"})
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

    def open_issues(self) -> list[int]:
        return [i["number"] for i in self._pages(f"/repos/{self.repo}/issues", {"state": "open"}) if "pull_request" not in i]

    def issue(self, n: int) -> dict:
        d, _ = self._req("GET", f"/repos/{self.repo}/issues/{n}")
        # The denomination comment is read only when the body carries no
        # birth field (derive's precedence), so fetch comments only then.
        comments = [] if PREDICTED_ROW.search(d.get("body") or "") else \
            self._pages(f"/repos/{self.repo}/issues/{n}/comments")
        return {"number": n, "state": d["state"], "title": d.get("title", ""),
                "labels": [l["name"] for l in d["labels"]],
                "assignees": [a["login"] for a in d["assignees"]],
                "body": d.get("body") or "",
                "comments": [c.get("body") or "" for c in comments]}

    def comment(self, n: int, body: str) -> None:
        self._req("POST", f"/repos/{self.repo}/issues/{n}/comments", {"body": body})

    def add_label(self, n: int, label: str) -> None:
        self._req("POST", f"/repos/{self.repo}/issues/{n}/labels", {"labels": [label]})

    def remove_label(self, n: int, label: str) -> None:
        self._req("DELETE", f"/repos/{self.repo}/issues/{n}/labels/{urllib.parse.quote(label)}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--row", help="select on the derived row (a code-map system slug, e.g. smoke)")
    ap.add_argument("--door", help="select on a door (design/routes.yaml), by its exception or its systems join")
    ap.add_argument("--state", choices=STATES,
                    help="select on the derived state (the consolidated vocabulary; "
                         "buildable is derived from the labels, never a label itself)")
    ap.add_argument("--desk", choices=DESKS, help="select on the current desk: label")
    ap.add_argument("--needs", help="select on a needs: label (e.g. gpu)")
    ap.add_argument("--to-desk", required=True, choices=DESKS, help="the destination desk the batch is routed to")
    ap.add_argument("--execute", action="store_true",
                    help="perform the route (default: dry run — membership printed, nothing posted)")
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", "ViraXVespa/DepthDriver"))
    args = ap.parse_args(argv)
    sel = {"row": args.row, "door": args.door, "state": args.state,
           "desk": args.desk, "needs": args.needs}
    if not any(sel.values()):
        ap.error("name at least one selection dimension (--row, --door, --state, --desk, --needs)")
    rows = code_map_rows()
    if args.row and args.row not in rows:
        ap.error(f"--row {args.row} names no system in design/code-map.md")
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        print("route: no GH_TOKEN/GITHUB_TOKEN in the environment", file=sys.stderr)
        return 2
    gh = Gh(args.repo, token, os.environ.get("GITHUB_API_URL", "https://api.github.com"))
    Router(gh, rows, door_systems()).route(sel, args.to_desk, execute=args.execute)
    return 0


if __name__ == "__main__":
    sys.exit(main())
