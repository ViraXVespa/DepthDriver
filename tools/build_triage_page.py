#!/usr/bin/env python3
"""Build the board's triage dashboard: one generated HTML page.

    python tools/build_triage_page.py [--out DIR] [--root DIR]
        [--repo OWNER/NAME] [--gameright PATH]

The page is a window on the board, not a second source of truth. Every
grouping, state, gate and marker on it comes from the GameRight roadmap
machinery's own derivation — ``gameright doc roadmap list --triage``
over the row, state and desk axes (GameRight #465/#469) — and this tool
only formats that output into HTML. It derives nothing itself: a line
it does not recognise is rendered verbatim rather than dropped, and the
derivation's own provenance lines (including the UNMEASURED notes a
degraded read produces) are lifted onto the page's face unchanged.

The triage surface exists on GameRight's main line; the latest release
does not carry it yet. When the installed ``gameright`` lacks the
surface this build fails loud with the reason, rather than rendering a
substitute from stored state. The publishing workflow
(.github/workflows/triage.yml) installs the machinery from the named
source and runs this tool on the board's cadence; the generated tree
under triage/ is committed by that workflow and never edited by hand.

The CLI budgets its stdout (the tool contract's Reporter): when a view
overflows the budget the full body lands in the overflow file the
contract names on stdout, and this tool reads the body from there.

The residual discipline (issue #2233): this tool is only the local
HTML render. The derivation, the repo it reads and the machinery's
identity are the machinery's own — the listing resolves its repo
from the root (an explicit --repo overrides it), and the page names
the machinery in the executable's own words (its ``--version``),
never from a scan of this builder's environment, whose packages are
not necessarily the ones that ran. The one local read left is the
checkout's origin, and it feeds only the render's link targets.
"""
from __future__ import annotations

import argparse
import html
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

AXES = ("row", "state", "desk")

# The derivation appends its provenance at the end of a listing: the
# state line, then one note per area axis. A degraded read names itself
# in these lines; they are lifted verbatim, never paraphrased.
PROVENANCE_PREFIXES = (
    "state derived live from GitHub issues:",
    "state NOT derived:",
    "area axis UNMEASURED:",
    "door axis UNMEASURED:",
    "row measurement UNMEASURED:",
    "door measurement UNMEASURED:",
)

TITLE_RE = re.compile(r"^# roadmap triage by (\w+) under .* \((\d+) items, (\d+) done\)$")
GROUP_RE = re.compile(r"^(\w+): (.*) \((\d+)\)(.*)$")
DISPUTED_RE = re.compile(r"^disputed (\w+) \((\d+)\)(.*)$")
ITEM_RE = re.compile(r"^(\S+) — (.*)$")
ISSUE_TOKEN_RE = re.compile(r"#(\d+)")
DETAIL_RE = re.compile(r"detail=(\S+)")
RESULT_RE = re.compile(r"^RESULT ")


class TriageError(Exception):
    """A plain-words build failure: the page is not written."""


class MissingSurface(TriageError):
    """The installed gameright predates the triage surface."""


def split_result(lines: list[str]) -> tuple[list[str], str | None]:
    """Separate the contract's trailing RESULT line from the body."""
    result = None
    body = []
    for line in lines:
        if RESULT_RE.match(line):
            result = line
        else:
            body.append(line)
    return body, result


def run_triage(gameright: str, axis: str, root: Path, repo: str | None,
               scratch: Path) -> tuple[list[str], str | None]:
    """Run one triage view and return (body lines, RESULT line).

    The command runs with its working directory in scratch so the
    contract's overflow files land there, never in the tree.
    """
    cmd = [gameright, "doc", "roadmap", "list", "--triage", axis,
           "--root", str(root)]
    if repo:
        cmd += ["--repo", repo]
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=scratch)
    combined_err = (proc.stderr or "") + (proc.stdout or "")
    if proc.returncode == 2 or "unrecognized arguments" in combined_err:
        raise MissingSurface(
            "the installed gameright has no `doc roadmap list --triage` "
            "surface (GameRight #465/#469): the triage listing exists on "
            "GameRight's main line and is not in the installed release. "
            "Refusing to render a substitute — install the machinery "
            "from the source the publishing workflow names, or wait for "
            "a release that carries the surface."
        )
    if proc.returncode != 0:
        tail = "\n".join(combined_err.strip().splitlines()[-8:])
        raise TriageError(
            f"`gameright doc roadmap list --triage {axis}` failed "
            f"(exit {proc.returncode}):\n{tail}"
        )
    lines = proc.stdout.splitlines()
    detail = None
    kept = []
    for line in lines:
        if "line(s) omitted (stdout budget)" in line:
            match = DETAIL_RE.search(line)
            if match:
                detail = Path(match.group(1))
            continue  # the budget note is the contract's, not the body's
        kept.append(line)
    body, result = split_result(kept)
    if detail is not None:
        # The overflow file carries the full body; the RESULT line
        # stays on stdout, so the two are read from their own places.
        if not detail.is_absolute():
            detail = scratch / detail
        if not detail.exists():
            raise TriageError(
                f"the triage listing overflowed its stdout budget and "
                f"named detail file {detail}, which does not exist"
            )
        body = detail.read_text(encoding="utf-8").splitlines()
    return body, result


def split_provenance(lines: list[str]) -> tuple[list[str], list[str]]:
    """Lift the trailing provenance lines off a view's body."""
    provenance: list[str] = []
    rest = list(lines)
    while rest and rest[-1].startswith(PROVENANCE_PREFIXES):
        provenance.insert(0, rest.pop())
    return rest, provenance


class Group:
    def __init__(self, axis: str, key: str, count: int, extra: str,
                 disputed: bool = False) -> None:
        self.axis = axis
        self.key = key
        self.count = count
        self.extra = extra
        self.disputed = disputed
        self.items: list[str] = []
        self.notes: list[str] = []


class View:
    def __init__(self, axis: str, items: int, done: int) -> None:
        self.axis = axis
        self.items = items
        self.done = done
        self.groups: list[Group] = []


def parse_view(lines: list[str], axis: str) -> View:
    """Parse one triage body into groups of raw item lines.

    Item lines are kept raw: the machinery's wording (gate, row kind,
    door, markers) is the record, and the renderer only linkifies issue
    references inside it. A line with no recognised shape is kept as a
    note on the current group rather than dropped.
    """
    if not lines:
        raise TriageError(f"the {axis} triage view came back empty")
    match = TITLE_RE.match(lines[0])
    if not match:
        raise TriageError(
            f"the {axis} triage view does not open with the expected "
            f"title line; got: {lines[0]!r}"
        )
    view = View(axis, int(match.group(2)), int(match.group(3)))
    current: Group | None = None
    for line in lines[1:]:
        if not line.strip():
            continue
        disputed = DISPUTED_RE.match(line)
        grouped = GROUP_RE.match(line) if not line.startswith(" ") else None
        if disputed:
            current = Group(axis, disputed.group(1), int(disputed.group(2)),
                            disputed.group(3), disputed=True)
            view.groups.append(current)
        elif grouped:
            current = Group(axis, grouped.group(2), int(grouped.group(3)),
                            grouped.group(4))
            view.groups.append(current)
        elif line.startswith("  ") and current is not None:
            current.items.append(line[2:])
        elif current is not None:
            current.notes.append(line)
        else:
            raise TriageError(
                f"unplaced line in the {axis} triage view: {line!r}"
            )
    return view


def linkify(text: str, repo: str | None) -> str:
    """Escape text, linking bare #N issue references when repo is known."""
    escaped = html.escape(text)
    if not repo:
        return escaped
    return ISSUE_TOKEN_RE.sub(
        lambda m: f'<a href="https://github.com/{repo}/issues/'
                  f'{m.group(1)}">#{m.group(1)}</a>',
        escaped,
    )


def render_item(raw: str, repo: str | None) -> str:
    match = ITEM_RE.match(raw)
    if not match:
        return f"<li>{linkify(raw, repo)}</li>"
    item_id, rest = match.group(1), match.group(2)
    return (f'<li><span class="id">{html.escape(item_id)}</span> — '
            f"{linkify(rest, repo)}</li>")


def render_view(view: View, repo: str | None) -> str:
    parts = [
        f'<section id="by-{view.axis}">',
        f"<h2>By {html.escape(view.axis)}</h2>",
        f'<p class="counts">{view.items} items, {view.done} done</p>',
    ]
    for group in view.groups:
        if group.disputed:
            heading = f"disputed {group.axis}"
        else:
            heading = group.key
        extra = html.escape(group.extra.strip(" —"))
        parts.append('<div class="group">')
        parts.append(
            f"<h3>{html.escape(heading)} "
            f'<span class="n">({group.count})</span>'
            + (f' <span class="extra">{extra}</span>' if extra else "")
            + "</h3>"
        )
        if group.items:
            parts.append("<ul>")
            parts.extend(render_item(raw, repo) for raw in group.items)
            parts.append("</ul>")
        for note in group.notes:
            parts.append(f'<p class="note">{linkify(note, repo)}</p>')
        parts.append("</div>")
    parts.append("</section>")
    return "\n".join(parts)


CSS = """
:root { color-scheme: light dark; }
body { font-family: system-ui, sans-serif; margin: 2rem auto;
  max-width: 72rem; padding: 0 1rem; line-height: 1.45; }
h1 { font-size: 1.5rem; margin-bottom: 0.25rem; }
h2 { font-size: 1.2rem; margin-top: 2.5rem; border-bottom: 1px solid;
  padding-bottom: 0.2rem; }
h3 { font-size: 1rem; margin: 1.2rem 0 0.3rem; }
h3 .n { font-weight: normal; opacity: 0.7; }
h3 .extra { font-weight: normal; font-size: 0.85em; opacity: 0.75; }
ul { margin: 0.2rem 0 0.8rem; padding-left: 1.2rem; }
li { margin: 0.15rem 0; }
.id { font-family: ui-monospace, monospace; font-size: 0.92em; }
.counts, .note { opacity: 0.8; }
.provenance { font-family: ui-monospace, monospace; font-size: 0.85em;
  white-space: pre-wrap; border: 1px solid; padding: 0.6rem 0.8rem; }
nav a { margin-right: 1rem; }
footer { margin-top: 3rem; font-size: 0.85em; opacity: 0.8; }
""".strip()


def machinery_note(gameright: str, source_note: str | None) -> str:
    """Name the machinery that produced the derivation, in its own words.

    The executable that ran the listing is asked what it is
    (``--version``); this builder's own environment is never scanned
    for the answer — the packages visible here are not necessarily
    the ones that ran. When the executable will not say, the note
    says that instead. The source note (where the publishing
    workflow installed the machinery from) rides along verbatim.
    """
    parts = []
    try:
        proc = subprocess.run([gameright, "--version"],
                              capture_output=True, text=True, timeout=30)
        said = (proc.stdout or "").strip().splitlines()
        if proc.returncode == 0 and said:
            parts.append(said[0].strip())
    except (OSError, subprocess.SubprocessError):
        pass
    if not parts:
        parts.append("gameright (version not reported by the install)")
    if source_note:
        parts.append(source_note)
    return "; ".join(parts)


def render_page(views: list[View], provenance: list[str],
                results: list[str], repo: str | None,
                machinery: str, generated_at: str) -> str:
    prov = "\n".join(html.escape(line) for line in provenance)
    result_lines = "\n".join(html.escape(line) for line in results if line)
    sections = "\n".join(render_view(view, repo) for view in views)
    nav = " ".join(
        f'<a href="#by-{view.axis}">by {view.axis}</a>' for view in views
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Board triage</title>
<style>
{CSS}
</style>
</head>
<body>
<h1>Board triage</h1>
<p>Every roadmap item on the board, grouped by the roadmap machinery's
own derivation — its area row, its derived state, and the desk that
holds it — with gates and markers as the derivation reports them.
Issues and labels are the source of truth; this page is a window onto
them, regenerated on the board's cadence and never edited by hand.</p>
<p id="generated-at">Generated {html.escape(generated_at)} by
tools/build_triage_page.py from <code>gameright doc roadmap list
--triage</code> ({html.escape(machinery)}).</p>
<div class="provenance">{prov}</div>
<nav>{nav}</nav>
{sections}
<footer>
<p>The derivation as the tool reported it:</p>
<div class="provenance">{result_lines}</div>
</footer>
</body>
</html>
"""


def default_repo(root: Path) -> str | None:
    """The OWNER/NAME slug of the tree's origin remote, when readable.

    The render's link target only: the derivation resolves its own
    repo from the root (the machinery's own read of this same
    origin), and this slug never feeds it — it only says where the
    page's issue links point."""
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), "remote", "get-url", "origin"],
            capture_output=True, text=True,
        )
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    url = proc.stdout.strip()
    match = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?$", url)
    return match.group(1) if match else None


def build(out_dir: Path, root: Path, gameright: str,
          source_note: str | None, repo: str | None = None,
          link_repo: str | None = None) -> Path:
    """Render the page. ``repo`` is the derivation's explicit
    override (None: the machinery resolves the repo from the root
    itself); ``link_repo`` is where the page's issue links point
    (defaulting to ``repo``)."""
    views: list[View] = []
    provenance: list[str] = []
    results: list[str] = []
    with tempfile.TemporaryDirectory(prefix="triage-") as scratch:
        for axis in AXES:
            body, result = run_triage(
                gameright, axis, root, repo, Path(scratch))
            body, prov = split_provenance(body)
            views.append(parse_view(body, axis))
            for line in prov:
                if line not in provenance:
                    provenance.append(line)
            if result:
                results.append(f"{axis}: {result}")
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    page = render_page(views, provenance, results,
                       link_repo if link_repo is not None else repo,
                       machinery_note(gameright, source_note),
                       generated_at)
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / "index.html"
    target.write_text(page, encoding="utf-8")
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    here = Path(__file__).resolve()
    parser.add_argument("--out", type=Path, default=here.parents[1] / "triage",
                        help="output directory (default: <repo>/triage)")
    parser.add_argument("--root", type=Path, default=here.parents[1],
                        help="project root the derivation reads")
    parser.add_argument("--repo", default=None,
                        help="OWNER/NAME the derivation reads issues from "
                             "(default: the machinery resolves it from the "
                             "root's origin remote; the page's issue links "
                             "point at the root's origin remote either way)")
    parser.add_argument("--gameright", default=os.environ.get("GAMERIGHT", "gameright"),
                        help="the gameright executable to run")
    parser.add_argument("--source-note", default=os.environ.get("TRIAGE_GAMERIGHT_SOURCE"),
                        help="where the machinery was installed from, "
                             "named on the page")
    args = parser.parse_args(argv)
    try:
        target = build(args.out, args.root, args.gameright,
                       args.source_note, repo=args.repo,
                       link_repo=args.repo or default_repo(args.root))
    except TriageError as exc:
        print(f"RESULT FAIL error={exc}", file=sys.stderr)
        return 1
    print(f"RESULT PASS page={target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
