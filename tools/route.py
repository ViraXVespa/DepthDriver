#!/usr/bin/env python3
"""Route the board in one command: select a batch on the adopted organization's axes, route it to a desk.

    python tools/route.py --door smoke --state buildable --desk pool --to-desk hq
    python tools/route.py --door studio-rebuild --job screens --state buildable --desk pool --to-desk hq --execute

The organization (design/issue-organization.md, the 2026-12-18 revision)
derives every issue's address from its record — its door, and the job
under it where the record names one; the issue's system is read as the
door's system from the filled map in design/routes.yaml. This tool
routes on that derivation, never on a hand-passed label it cannot
verify: an issue's address is read from its birth field first (the
Predicted address field; standing records name the Predicted row, and
the system they name is read under its door), then from its
board-finish derivation comment (the comment whose head line is the
`Board finish` marker, which records the exceptions the board finish
stamped — issue #2118), and only then from the `row:` label, which
caches the derivation's system and is used only when it names a system
the code map's rows define; a label that disagrees with the derivation
is named as a stale cache, with the derivation winning. Issues whose
record carries an exception instead of an address (`programme`, or no
derivable address at all) are excluded from a door selection and
named, never silently routed. Selection is by the address: `--door`
is the primary key, `--job` narrows it to the job under the door a
record names; `--row` as a primary key is retired — a system is
selected as its door's system, inside the address.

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
from typing import NamedTuple

REPO_ROOT = Path(__file__).resolve().parents[1]
# The code map's authored rows are the committed source since the
# publish form split the map (issue #2937); the map itself is the
# render, standing unversioned where a materialization stands. A
# tree carrying no rows file reads its map as it always has.
CODE_MAP_ROWS_PATH = REPO_ROOT / "design" / "code-map-rows.md"
CODE_MAP_PATH = (CODE_MAP_ROWS_PATH if CODE_MAP_ROWS_PATH.is_file()
                 else REPO_ROOT / "design" / "code-map.md")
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
    """{row slug: system name} parsed from the code map's table
    (its authored rows, design/code-map-rows.md, where they stand)."""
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


def door_jobs(path: Path = ROUTES_PATH) -> dict[str, list[str]]:
    """{door: [job names]} from design/routes.yaml's filled `jobs:` keys.

    Every door carries the key under the carried schema (step 27): a
    mapping of job names to the door's doc, or `{}` — stated empty,
    with its reason in the comment above it. A door the fill has not
    reached carries no key and reads as no jobs, never as an empty
    statement.
    """
    jobs: dict[str, list[str]] = {}
    current = None
    in_jobs = False
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^  ([a-z0-9-]+):\s*$", line)
        if m:
            current, in_jobs = m.group(1), False
            jobs.setdefault(current, [])
            continue
        if not current:
            continue
        if re.match(r"^    jobs:\s*\{\}\s*$", line):
            jobs[current] = []
            in_jobs = False
            continue
        if re.match(r"^    jobs:\s*$", line):
            in_jobs = True
            continue
        if in_jobs:
            m = re.match(r"^      ([a-z0-9-]+):", line)
            if m:
                jobs[current].append(m.group(1))
            else:
                in_jobs = False
    return jobs


class Derivation(NamedTuple):
    """An issue's address, derived from its own record.

    kind is "address" (door names the address's first half where the
    record names one; job the job under it where the record names
    one; system the row slug of the system the record names, read
    under its door), "programme" (the spine exception:
    citation-organized, no area key) or "underived". note names a
    stale cache or an underived record, in the standing words.
    """
    kind: str
    door: str | None
    job: str | None
    system: str | None
    note: str | None


PREDICTED_FIELD = re.compile(r"predicted (?:row|address):?\s*\*{0,2}\s*:?\s*\*{0,2}\s*([^\n]+)", re.I)


DERIVATION_HEAD = "board finish"


def derivation_comment(issue: dict) -> str | None:
    """The issue's board-finish derivation comment, if one stands.

    The board finish (DD #2116) records the exception items in a comment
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
        if head.startswith(DERIVATION_HEAD):
            return body
    return None


def _derive_from_field(text: str, rows: dict[str, str], label_row: str | None,
                       source: str, doors: dict[str, list[str]],
                       jobs: dict[str, list[str]]) -> Derivation:
    """Parse one Predicted address/row field's text (from `source`)."""
    text = text.strip().strip("*").strip()
    low = text.lower()
    if low.startswith("programme"):
        return Derivation("programme", None, None, None, None)
    dm = re.match(r"door:([a-z0-9-]+)(?:\.([a-z0-9-]+))?", low)
    if dm:
        return Derivation("address", dm.group(1), dm.group(2), None, None)
    if low.startswith("none"):
        if "programme" in low:
            return Derivation("programme", None, None, None, None)
        return Derivation("underived", None, None, None, f"{source} records no row")
    if low.startswith("underdetermined"):
        return Derivation("underived", None, None, None,
                          f"{source} records the row as underdetermined")
    # The address in its own form: a door the filled map names, with the
    # job under it where the record names one (`door.job`), or the door
    # alone. A word the map does not name settles nothing here and
    # falls through to the system read, exactly as an unknown word did.
    dm = re.match(r"([a-z0-9-]+)\.([a-z0-9-]+)\b", low)
    if dm and dm.group(1) in doors:
        if dm.group(2) in jobs.get(dm.group(1), []):
            return Derivation("address", dm.group(1), dm.group(2), None, None)
        return Derivation("underived", None, None, None,
                          f"{source} names no job under door {dm.group(1)}: "
                          f"{dm.group(2)!r}")
    # A door named exactly, as the field's first word: the address in
    # its door-only form. Read before the system match because that
    # match is a prefix match — `studio-rebuild` would otherwise read
    # as the Studio system with trailing text. A word that is itself
    # a system slug (game-data, mcp-server) is not read here: the
    # system match below takes it, as the standing records name it.
    first = low.split()[0].strip("`'\"()[],;:") if low.split() else ""
    if first in doors and first not in rows:
        return Derivation("address", first, None, None, None)
    for slug in sorted(rows, key=len, reverse=True):
        if low.startswith(slug) or low.startswith(rows[slug].lower()):
            note = None
            if label_row and label_row != slug:
                note = f"stale cache: label row:{label_row}, derivation row:{slug}"
            return Derivation("address", None, None, slug, note)
    for alias, slug in ROW_ALIASES.items():
        if low.startswith(alias):
            note = None
            if label_row and label_row != slug:
                note = f"stale cache: label row:{label_row}, derivation row:{slug}"
            return Derivation("address", None, None, slug, note)
    # The door alone, named as the address. Read last: a name that is
    # both a door and a system (game-data, mcp-server) reads as the
    # system the standing records name; the `door:` form above is the
    # disambiguation where a filer means the door itself.
    first = low.split()[0].strip("`'\"()[],;:") if low.split() else ""
    if first in doors:
        return Derivation("address", first, None, None, None)
    return Derivation("underived", None, None, None,
                      f"{source} names no code-map row: {text[:60]!r}")


def derive(issue: dict, rows: dict[str, str],
           doors: dict[str, list[str]] | None = None,
           jobs: dict[str, list[str]] | None = None) -> Derivation:
    """An issue's address, derived from its own record.

    The derivation is read wherever it stands, in order: the birth
    field in the body first, then the board-finish derivation
    comment, then the `row:` label — a cache of the derivation's
    system, used only when neither record stands. Where the cache
    disagrees with the derivation the derivation wins and the
    disagreement is returned as the note (a stale cache, fixed on
    sight). A recorded exception (a programme, a recorded no-row or
    underdetermined) is returned as that record, so a selection names
    it by its record rather than by the absence of a birth field.
    `doors` and `jobs` are the filled map's joins; a caller that
    passes neither derives the standing records' forms (a `door:`
    record, a system, the cache) and no door.job address.
    """
    doors = doors if doors is not None else {}
    jobs = jobs if jobs is not None else {}
    label_row = next((l[4:] for l in issue["labels"] if l.startswith("row:")), None)
    m = PREDICTED_FIELD.search(issue.get("body") or "")
    if m:
        return _derive_from_field(m.group(1), rows, label_row, "birth field",
                                  doors, jobs)
    comment = derivation_comment(issue)
    if comment:
        m = PREDICTED_FIELD.search(comment)
        if m:
            return _derive_from_field(m.group(1), rows, label_row,
                                      "derivation comment", doors, jobs)
    if label_row:
        if label_row in rows:
            return Derivation("address", None, None, label_row, None)
        return Derivation("underived", None, None, None,
                          f"cache label row:{label_row} names no code-map row")
    return Derivation("underived", None, None, None,
                      "no birth field, no derivation comment and no cache label")


def doors_of(derivation: Derivation, doors: dict[str, list[str]],
             rows: dict[str, str] | None = None) -> list[str]:
    """The doors an address stands under: its own door where the record
    names one, else every door the map joins to its system. A doorless
    system stands under no door."""
    if derivation.door:
        return [derivation.door]
    if derivation.system:
        system = (rows or {}).get(derivation.system, derivation.system)
        return sorted(d for d, systems in doors.items() if system in systems)
    return []


def address_text(derivation: Derivation, doors: dict[str, list[str]],
                 rows: dict[str, str] | None = None) -> str:
    """The address as a headline: `door` or `door.job`; for a record that
    names only its system, the doors the map names for that system."""
    if derivation.door:
        return derivation.door + (f".{derivation.job}" if derivation.job else "")
    named = doors_of(derivation, doors, rows)
    if named:
        return ", ".join(named)
    return derivation.system or derivation.kind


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
    if sel.get("door"):
        parts.append(f"door:{sel['door']}")
    if sel.get("job"):
        parts.append(f"job:{sel['job']}")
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
        f"{marker('route', desk=dest, via=via.replace(':', '-').replace('.', '-'), selection=selection_text(sel).replace(' ', ''))}"
    )


class Router:
    """Talks to GitHub only through `gh` (the claims.py client shape), so tests can fake it."""

    def __init__(self, gh, rows: dict[str, str], doors: dict[str, list[str]],
                 jobs: dict[str, list[str]] | None = None, emit=print):
        self.gh, self.rows, self.doors = gh, rows, doors
        self.jobs = jobs if jobs is not None else {}
        self.emit = emit

    def select(self, sel: dict) -> tuple[list[dict], list[str]]:
        """(members, named): the selection's membership, derived per issue.

        Every open issue is derived from its record; a member matches on
        every dimension the selection names. Non-members whose derivation
        the selection had to pass over — exceptions under a door
        selection, stale caches, underived records — are named, not
        dropped silently.
        """
        members, named = [], []
        for n in self.gh.open_issues():
            issue = self.gh.issue(n)
            d = derive(issue, self.rows, self.doors, self.jobs)
            if d.note:
                named.append(f"#{n}: {d.note}")
            labels = issue["labels"]
            state = derive_state(labels)
            desk = next((l[5:] for l in labels if l.startswith("desk:")), None)
            if sel.get("door"):
                if d.kind == "programme":
                    named.append(f"#{n}: programme exception — no address to select on")
                    continue
                if d.kind == "underived":
                    continue  # already named by its note, or carries no derivation at all
                if sel["door"] not in doors_of(d, self.doors, self.rows):
                    continue
                if sel.get("job") and d.job != sel["job"]:
                    named.append(f"#{n}: at door:{sel['door']} with "
                                 f"{('job ' + d.job) if d.job else 'no job named'} — "
                                 f"not selected on job:{sel['job']}")
                    continue
            if sel.get("state") and state != sel["state"]:
                continue
            if sel.get("desk") and desk != sel["desk"]:
                continue
            if sel.get("needs") and f"needs:{sel['needs']}" not in labels:
                continue
            via = ("door:" + d.door + (f".{d.job}" if d.job else "")) if d.door else \
                (f"door:{sel['door']}" if sel.get("door") else d.kind)
            members.append({"number": n, "title": issue.get("title", ""), "kind": d.kind,
                            "door": d.door, "job": d.job, "system": d.system,
                            "via": via, "state": state, "desk": desk})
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
        # The derivation comment is read only when the body carries no
        # birth field (derive's precedence), so fetch comments only then.
        comments = [] if PREDICTED_FIELD.search(d.get("body") or "") else \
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
    ap.add_argument("--door", help="select on a door (design/routes.yaml's filled map), the primary key")
    ap.add_argument("--job", help="narrow the door selection to the job under it a record names")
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
    sel = {"door": args.door, "job": args.job, "state": args.state,
           "desk": args.desk, "needs": args.needs}
    if args.job and not args.door:
        ap.error("--job narrows a door selection: name --door with it")
    if not any(sel.values()):
        ap.error("name at least one selection dimension (--door, --state, --desk, --needs)")
    doors = door_systems()
    jobs = door_jobs()
    if args.door and args.door not in doors:
        ap.error(f"--door {args.door} names no door in design/routes.yaml")
    if args.job and args.job not in jobs.get(args.door, []):
        ap.error(f"--job {args.job} names no job under door {args.door} in design/routes.yaml")
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        print("route: no GH_TOKEN/GITHUB_TOKEN in the environment", file=sys.stderr)
        return 2
    gh = Gh(args.repo, token, os.environ.get("GITHUB_API_URL", "https://api.github.com"))
    Router(gh, code_map_rows(), doors, jobs).route(sel, args.to_desk, execute=args.execute)
    return 0


if __name__ == "__main__":
    sys.exit(main())
