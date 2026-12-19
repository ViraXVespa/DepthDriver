#!/usr/bin/env python3
"""The issue sorter: the birth rule's mechanical half, applied after filing.

    python tools/issue_sort.py sort-one [--dry-run]
    python tools/issue_sort.py sweep [--dry-run]

design/issue-organization.md's birth rule asks every issue to be born
organized — six fields filled, the matching labels on. Nothing held
an issue to that (issue #1901): the form's dropdowns are body text,
so no label ever followed from them; blank issues skipped the form;
and `gh issue create` / the API skip forms entirely, which is how
most of this board is filed.

The Author's rulings on that issue (2026-12-13) settle the enforcement
as a sorting step after filing, split in two. The judgment half —
confirming rows, spotting exceptions, naming gates — runs when she
asks an agent. This tool is the mechanical half, and it runs on its
own: on each new issue (the workflow's `issues` leg) and in a periodic
sweep for misses (the workflow's schedule leg). Per issue it:

- copies the form's Owner desk answer into the matching `desk:`
  label, and the form's GPU tick into `needs:gpu` — filling only an
  axis no label stands on yet, so a claim's own label moves (the
  `claimed` label, the claiming desk) are never fought;
- carries the form's State at birth answer onto the state axis in
  the consolidated vocabulary (the Author's ruling, 2026-12-16):
  the state labels are the cross-repo spellings — `blocked`,
  `needs-design-decision`, `awaiting-verdict`, `waiting-external`,
  plus the claim's `claimed` — and buildable is a derivation, never
  a label. Of the form's three answers, only `gated` names a state
  label: approval-gated work waits on the Author's verdict, so it
  takes `awaiting-verdict`. `buildable` writes nothing (the state
  is derived by query, tools/route.py's derive_state) and
  `standing` writes nothing (a standing tracker's nature stands on
  its face, not in a label);
- where no form supplied the desk axis, applies the standing
  default (settings: .github/issue-sort.yml) and names it as a
  default in its comment, so a default is never mistaken for a
  filer's answer. The state axis has no default: an issue with no
  state label derives buildable;
- posts the suggested address as a comment — a suggestion, never
  the record (her ruling: a machine-guessed address is posted as a
  suggestion until someone confirms it). The address comes from the
  issue's own record first (its Predicted address birth field —
  standing records name the Predicted row, and the system they name
  is read under its door — or its board-finish derivation comment,
  read by tools/route.py's derivation), then from a community
  template's standing per-template default (benchmark -> Bench,
  style pack -> Style, ...), then from the files the body names,
  owned through GameRight's exact code-map parser
  (gameright.doc.codemap) — never a parser of this tool's own. The
  system a suggestion names is read as its door's system from the
  filled map in design/routes.yaml, and the suggestion headlines
  the address.

The comment also names, in plain words, what only a person can cure:
an issue standing `awaiting-verdict` with no gate named in the body
is an unexamined issue, not a gated one, and the sorter says so on
the issue. A roadmap citation is not chased here: her ruling puts
it at plan intake, not at filing.

State lives on the issue itself: the consolidated labels, read back
through the derivation, and a hidden marker in the sorter's own
comment carrying the derived state — so a repeat pass over an
unchanged issue changes nothing. The tool talks to GitHub only
through the Gh client below (the workflow's built-in token), so
tests can fake it; the code-map and routes tables are loaded in
main() and handed in, so the sorting logic itself is stdlib-only.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = REPO_ROOT / ".github" / "issue-sort.yml"
CODE_MAP_PATH = REPO_ROOT / "design" / "code-map.md"
ROUTES_PATH = REPO_ROOT / "design" / "routes.yaml"
MARK = "dd-issue-sort"
MARKER = re.compile(r"<!--\s*" + MARK + r":(\w+)((?:\s+\w+=\S+)*)\s*-->")
DESKS = ("hq", "timelapse", "video-a", "video-b", "isekai", "cutter",
         "marketing", "hub", "pool")
DEFAULT_TEMPLATE_ROWS = {
    "benchmark": "Bench",
    "brick": "Catalog",
    "hardware-profile": "Setup",
    "style-pack": "Style",
    "workflow": "ComfyUI client",
}
PATH_TOKEN = re.compile(r"[A-Za-z0-9_./-]+\.(?:py|gd)\b")


# ---------- settings (.github/issue-sort.yml) ----------

def parse_config(text: str) -> dict:
    """Flat keys plus the one nested block, `template_rows:`.

    A template row's value is a code-map system name, spaces and all
    (`workflow: ComfyUI client`). Comments start with #.
    """
    cfg = {"default_desk": "pool",
           "template_rows": dict(DEFAULT_TEMPLATE_ROWS)}
    section = None
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        if line[0] not in " \t":
            key, _, val = line.partition(":")
            key, val = key.strip(), val.strip().strip("'\"")
            section = key if key == "template_rows" else None
            if key == "default_desk" and val:
                cfg[key] = val
        elif section == "template_rows":
            key, _, val = line.strip().partition(":")
            if key.strip() and val.strip():
                cfg["template_rows"][key.strip()] = val.strip().strip("'\"")
    if cfg["default_desk"] not in DESKS:
        raise ValueError(f"issue-sort.yml: default_desk must be one of {DESKS}")
    return cfg


def load_config(path: Path = CONFIG_PATH) -> dict:
    return parse_config(path.read_text(encoding="utf-8")) if path.is_file() else parse_config("")


# ---------- the form's rendering in an issue body ----------

def form_fields(body: str | None) -> dict[str, str]:
    """{heading: answer} from a form-filed body.

    GitHub renders each form field as a `### Heading` section with the
    answer under it; an unanswered optional field renders as
    `_No response_`, which reads here as no answer.
    """
    fields: dict[str, str] = {}
    current, buf = None, []
    for line in (body or "").splitlines():
        m = re.match(r"^###\s+(.*?)\s*$", line)
        if m:
            if current is not None:
                fields[current] = "\n".join(buf).strip()
            current, buf = m.group(1), []
        elif current is not None:
            buf.append(line)
    if current is not None:
        fields[current] = "\n".join(buf).strip()
    return {k: ("" if v == "_No response_" else v) for k, v in fields.items()}


def gpu_ticked(fields: dict[str, str]) -> bool:
    return any(re.match(r"-\s*\[[xX]\]", line.strip())
               for line in fields.get("GPU", "").splitlines())


def named_paths(body: str | None) -> list[str]:
    """Slash-carrying code paths the body names, in first-seen order.

    A bare file name settles nothing (basenames repeat by design in
    this tree), so only tokens carrying a folder are candidates for
    the code-map ownership read.
    """
    out = []
    for tok in PATH_TOKEN.findall(body or ""):
        tok = tok.strip("`'\"()[],;:").removeprefix("./")
        if "/" in tok and tok not in out:
            out.append(tok)
    return out


# ---------- markers (the sorter's state, in its own comments) ----------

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


# ---------- the house tables (loaded in main, faked in tests) ----------

def doorless_systems(path: Path = ROUTES_PATH) -> set[str]:
    """The doorless list in design/routes.yaml: rows no door governs."""
    out, in_block = set(), False
    for line in path.read_text(encoding="utf-8").splitlines():
        if re.match(r"^doorless_systems:\s*$", line):
            in_block = True
            continue
        if in_block:
            m = re.match(r"^  - (.+)$", line)
            if m:
                out.add(m.group(1).strip())
            elif line and not line.startswith((" ", "#")):
                break
    return out


class Tables:
    """The derivation tables: the record reader (tools/route.py), the
    filled map's joins (design/routes.yaml: door->systems and
    door->jobs) and the code-map ownership read (GameRight's parser
    over design/code-map.md). The ownership read arrives as a
    callable so tests can fake it without the coupled install."""

    def __init__(self, route_mod, rows: dict, door_systems: dict,
                 doorless: set, owners_of, door_jobs: dict | None = None):
        self.rt = route_mod
        self.rows = rows                    # {row slug: system name}
        self.door_systems = door_systems    # {door: [system names]}
        self.doorless = doorless            # {system names}
        self.door_jobs = door_jobs or {}    # {door: [job names]}
        self._owners_of = owners_of         # path -> [system names]

    def derive(self, issue: dict):
        return self.rt.derive(issue, self.rows, self.door_systems,
                              self.door_jobs)

    def derive_state(self, labels: list) -> str:
        return self.rt.derive_state(labels)

    def slug_of(self, system: str) -> str:
        return self.rt.SLUG_OVERRIDES.get(system, self.rt.slugify(system))

    def doors_for(self, system: str) -> list[str]:
        return sorted(d for d, systems in self.door_systems.items()
                      if system in systems)

    def owners_of(self, path: str) -> list[str]:
        return self._owners_of(path)


def load_tables() -> Tables:
    spec = importlib.util.spec_from_file_location(
        "route", REPO_ROOT / "tools" / "route.py")
    rt = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rt)
    from gameright.doc import codemap
    codemap_rows = codemap.parse_rows(CODE_MAP_PATH.read_text(encoding="utf-8"))
    return Tables(rt, rt.code_map_rows(), rt.door_systems(),
                  doorless_systems(),
                  lambda path: codemap.row_owners(path, codemap_rows),
                  rt.door_jobs())


# ---------- the sorter ----------

class Suggestion:
    def __init__(self, text: str, mark: str):
        self.text, self.mark = text, mark


class Sorter:
    def __init__(self, gh, cfg: dict, tables: Tables, emit=print):
        self.gh, self.cfg, self.tables, self.emit = gh, cfg, tables, emit

    # -- the address suggestion
    def _address_clause(self, system: str) -> str:
        doors = self.tables.doors_for(system)
        if doors:
            return (f"its address: {', '.join(doors)} (the doors the "
                    f"filled map in design/routes.yaml joins to it)")
        if system in self.tables.doorless:
            return ("it has no door — the system stands in routes.yaml's "
                    "doorless list, a deliberate no-door decision, so "
                    "there is no address to suggest")
        return "no door is recorded for it in design/routes.yaml"

    def _address_short(self, system: str) -> str:
        doors = self.tables.doors_for(system)
        if doors:
            return "door: " + ", ".join(doors)
        if system in self.tables.doorless:
            return "doorless"
        return "no door recorded"

    def _system_suggestion(self, system: str, source: str) -> Suggestion:
        slug = self.tables.slug_of(system)
        doors = self.tables.doors_for(system)
        if doors:
            headline = (f"**Suggested address: {', '.join(doors)}** — "
                        f"the system is {system} (`row:{slug}`), read as "
                        f"the door's system from the filled map")
            mark = doors[0] if len(doors) == 1 else "multi-door"
            return Suggestion(f"{headline}, from {source}.", mark)
        return Suggestion(
            f"**Suggested system: {system}** (`row:{slug}`), from "
            f"{source}; {self._address_clause(system)}.", slug)

    def _suggestion(self, issue: dict, labels: list[str]) -> Suggestion:
        d = self.tables.derive(issue)
        if d.kind == "address" and d.system:
            return self._system_suggestion(
                self.tables.rows[d.system],
                "the issue's own Predicted address record")
        if d.kind == "programme":
            return Suggestion(
                "This issue's record carries the **programme** exception: "
                "it is organized by its roadmap citation, so it has no "
                "address to suggest.", "programme")
        if d.kind == "address" and d.door:
            address = d.door + (f".{d.job}" if d.job else "")
            return Suggestion(
                f"**Suggested address: {address}** — the issue's own "
                f"record names its door, and work names its door (and "
                f"its job under it) like any other work.",
                f"door-{d.door}")
        for label, system in self.cfg["template_rows"].items():
            if label in labels and system in self.tables.rows.values():
                return self._system_suggestion(
                    system, f"the `{label}` template's standing default")
        owners: dict[str, list[str]] = {}
        for path in named_paths(issue.get("body")):
            for system in self.tables.owners_of(path):
                owners.setdefault(system, []).append(path)
        if len(owners) == 1:
            system, paths = next(iter(owners.items()))
            named = ", ".join(f"`{p}`" for p in paths)
            return self._system_suggestion(
                system, f"the files the body names ({named})")
        if len(owners) > 1:
            named = "; ".join(
                f"{s} ({self._address_short(s)})" for s in sorted(owners))
            return Suggestion(
                f"**Suggested address: one of {named}** — the files the "
                f"body names live in more than one system, so a person "
                f"confirms which address this work belongs to.", "multi")
        return Suggestion(
            "No address could be suggested: the record names no "
            "Predicted address, no template default applies, and the "
            "files the body names settle no system. The address "
            "awaits the judgment pass.", "none")

    # -- the standing sort, read back from the sorter's own comments
    def _prior_sort(self, comments: list) -> dict | None:
        prior = None
        for c in comments:
            body = c.get("body") if isinstance(c, dict) else c
            user = c.get("user") if isinstance(c, dict) else None
            found = read_marker(body or "")
            if found and is_bot(user):
                prior = found[1]
        return prior

    def _comment_text(self, kind: str, applied: list, sugg: Suggestion,
                      warns: list, state: str, desk: str) -> str:
        lines = [marker(kind, state=state, desk=desk, address=sugg.mark),
                 "**Sorted by the issue sorter** — the birth rule's "
                 "mechanical half (design/issue-organization.md, issue "
                 "#1901)."]
        if applied:
            lines += ["", "Labels applied:"]
            lines += [f"- `{label}` — from {src}." for label, src in applied]
        lines += ["", sugg.text]
        for w in warns:
            lines += ["", w]
        lines += ["", "A suggested address is a suggestion, not the "
                      "record: it stands until a person confirms it. "
                      "Confirming addresses, spotting exceptions and "
                      "naming gates are the judgment half of sorting, "
                      "which runs when the Author asks an agent."]
        return "\n".join(lines)

    def sort_issue(self, issue: dict, dry_run: bool = False) -> str:
        n = issue["number"]
        labels = list(issue["labels"])
        fields = form_fields(issue.get("body"))
        applied: list[tuple[str, str]] = []

        # The state axis (the Author's consolidation, 2026-12-16): the
        # derived state is read off the consolidated labels, and the
        # only state label the sorter ever writes is `awaiting-verdict`
        # for the form's `gated` answer, on an issue no state label
        # stands on yet. `buildable` and `standing` answers write
        # nothing — buildable is the derivation's answer when no state
        # label stands, and a standing tracker's nature is its face.
        state = self.tables.derive_state(labels)
        form_state = (fields.get("State at birth") or "").strip().lower()
        if form_state == "gated" and state == "buildable":
            applied.append(("awaiting-verdict",
                            "the form's State at birth answer — gated at "
                            "birth: approval-gated work waits on the "
                            "Author's verdict"))
            state = "awaiting-verdict"
        desk = next((l[5:] for l in labels if l.startswith("desk:")), None)
        if desk is None:
            form_desk = (fields.get("Owner desk") or "").strip().lower()
            if form_desk in DESKS:
                desk, src = form_desk, "the form's Owner desk answer"
            else:
                desk, src = self.cfg["default_desk"], \
                    "the standing default — no form supplied a desk"
            applied.append((f"desk:{desk}", src))
        if "needs:gpu" not in labels and gpu_ticked(fields):
            applied.append(("needs:gpu", "the form's GPU tick"))

        warns = []
        if state == "awaiting-verdict":
            gate = (fields.get("Gate") or "").strip()
            if not gate or gate.lower() == "none":
                warns.append(
                    "**Named for a person:** this issue stands "
                    "`awaiting-verdict`, but its body names no gate. An "
                    "approval wait without the gate named in the body "
                    "is an unexamined issue, not a gated one — name "
                    "the gate, its expiry condition and its watcher "
                    "in the body.")

        sugg = self._suggestion(issue, labels)
        prior = self._prior_sort(issue.get("comments") or [])
        if not applied and prior is not None:
            return "sorted"
        kind = "sorted" if prior is None else "refill"
        if not dry_run:
            for label, _src in applied:
                self.gh.add_label(n, label)
            self.gh.comment(n, self._comment_text(
                kind, applied, sugg, warns, state, desk))
        return kind

    def sweep(self, dry_run: bool = False) -> list[tuple[int, str]]:
        out = []
        for n in self.gh.open_issues():
            out.append((n, self.sort_issue(self.gh.issue(n), dry_run)))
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
            "X-GitHub-Api-Version": "2022-11-28", "Content-Type": "application/json", "User-Agent": "depthdriver-issue-sort"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read()
                return (json.loads(raw) if raw else None), resp.headers
        except urllib.error.HTTPError as exc:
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
        return [i["number"] for i in self._pages(f"/repos/{self.repo}/issues", {"state": "open"})
                if "pull_request" not in i]

    def issue(self, n: int) -> dict:
        d, _ = self._req("GET", f"/repos/{self.repo}/issues/{n}")
        comments = [{"body": c.get("body") or "", "user": c.get("user")}
                    for c in self._pages(f"/repos/{self.repo}/issues/{n}/comments")]
        return {"number": d["number"], "title": d.get("title") or "",
                "labels": [l["name"] for l in d["labels"]],
                "body": d.get("body") or "", "comments": comments}

    def comment(self, n: int, body: str) -> None:
        self._req("POST", f"/repos/{self.repo}/issues/{n}/comments", {"body": body})

    def add_label(self, n: int, label: str) -> None:
        self._req("POST", f"/repos/{self.repo}/issues/{n}/labels", {"labels": [label]})


# ---------- entry point ----------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["sort-one", "sweep"])
    ap.add_argument("--dry-run", action="store_true", help="print what would happen, change nothing")
    args = ap.parse_args(argv)
    cfg = load_config()
    gh = Gh(os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"],
            os.environ.get("GITHUB_API_URL", "https://api.github.com"))
    sorter = Sorter(gh, cfg, load_tables())
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8")) if os.environ.get("GITHUB_EVENT_PATH") else {}
    dry = args.dry_run or (event.get("inputs", {}).get("dry_run") == "true")
    if args.mode == "sort-one":
        number = (event.get("issue") or {}).get("number")
        if not number:
            print("sort-one needs an issue event payload (GITHUB_EVENT_PATH)", file=sys.stderr)
            return 2
        print(f"#{number}: {sorter.sort_issue(gh.issue(number), dry_run=dry)}")
        return 0
    for number, what in sorter.sweep(dry_run=dry):
        print(f"#{number}: {what}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
