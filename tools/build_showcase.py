#!/usr/bin/env python3
"""Build the feature showcase page (showcase/index.html) from the sources of truth.

The showroom is an alternative landing page: a visitor browses what
DepthDriver does, organised by the problem they bring — the six canonical
creator situations (Marketing, approved by Vira 2026-12-08; the canon lives
in the marketing workspace's problem-sets.md and is quoted verbatim in
FLOORPLAN below, proof tags included). Hand-maintained copy is what let
FEATURES.md overstate the style packs once (#531), so this page is
GENERATED, never edited by hand:

- the feature list, what each feature does and its state come from
  docs/FEATURES.md, parsed;
- the `dd` command count comes from the CLI parser (via tools/cli_doc.py)
  and the MCP tool count from the registry (via tools/mcp_doc.py) — the
  same sources the #562 index draws on;
- the shipping style packs are read from styles/ itself (id + label in
  each pack's style.yaml), never from prose;
- the failure-honesty spotlight card's words are pulled from README.md,
  where that lead line lives;
- a card's example is either a real artifact already in the tree (the
  maintained studio screenshots in docs/media/, captioned as what they
  are) or an honest awaiting-example panel. Generation-phase output
  examples do not exist yet (#523); no card may invent one.

FLOORPLAN below is the declared editorial structure — which problem each
FEATURES row answers, which real example (if any) it carries, its try-it
route. It holds no feature copy of its own. The build fails loudly when
the sources drift from it: a FEATURES row the floorplan does not place,
a floorplan entry that matches nothing, a missing example file, a style
pack the page fails to name.

- `python tools/build_showcase.py` checks the committed page against a
  fresh render and fails when they differ.
- `python tools/build_showcase.py --write` rewrites showcase/index.html.

Run by tools/check_pr.py (the check; never the write).
"""
from __future__ import annotations

import argparse
import html
import importlib.util
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

PAGE = REPO / "showcase" / "index.html"
FEATURES_MD = REPO / "docs" / "FEATURES.md"
README_MD = REPO / "README.md"
MEDIA = REPO / "docs" / "media"
STYLES = REPO / "styles"

REPO_URL = "https://github.com/ViraXVespa/DepthDriver"
DEMO_URL = "https://viraxvespa.github.io/DepthDriver/demo/"
DOC_URL = REPO_URL + "/blob/main/docs/"


def load_tool(name: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# --------------------------------------------------------------------------
# Sources of truth
# --------------------------------------------------------------------------

def features() -> list[dict]:
    """The FEATURES.md table, parsed: [{emoji, text, state}] in file order."""
    rows = []
    for line in FEATURES_MD.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) != 3 or cells[1] in ("Feature",) or set(cells[0]) <= set("-: "):
            continue
        # A row's claim marker (<!-- claim: <id> -->, the front-door
        # registry's mark, #1887) is registry metadata, not copy:
        # strip it so the card shows the feature wording only.
        text = re.sub(r"<!--\s*claim:[^>]*-->\s*", "", cells[1])
        rows.append({"emoji": cells[0], "text": text, "state": cells[2]})
    if not rows:
        raise RuntimeError("no feature rows parsed from docs/FEATURES.md")
    return rows


def style_packs() -> list[dict]:
    """The shipping style packs, read from styles/ itself: [{id, label}]."""
    packs = []
    for style_yaml in sorted(STYLES.glob("*/style.yaml")):
        text = style_yaml.read_text(encoding="utf-8")
        pack_id = re.search(r"^id:\s*(.+)$", text, re.M)
        label = re.search(r"^label:\s*(.+)$", text, re.M)
        if not (pack_id and label):
            raise RuntimeError(f"{style_yaml}: style.yaml lacks id/label")
        packs.append({"id": pack_id.group(1).strip(), "label": label.group(1).strip()})
    if not packs:
        raise RuntimeError("no style packs found under styles/")
    return packs


def failure_honesty_words() -> str:
    """The failure-honesty paragraph, pulled from README.md (its home)."""
    text = README_MD.read_text(encoding="utf-8")
    match = re.search(r"And it tells you what's broken\.\s*</b>(.*?)\n", text, re.S)
    if not match:
        raise RuntimeError("README.md: the failure-honesty lead paragraph was not found")
    words = re.sub(r"<[^>]+>", "", match.group(1))
    return " ".join(words.split())


def toolkit_counts() -> tuple[int, int]:
    """(dd command count, MCP tool count) from the parser and the registry."""
    cli_doc = load_tool("cli_doc")
    mcp_doc = load_tool("mcp_doc")
    return len(cli_doc.commands()), len(mcp_doc.registry_tools())


# --------------------------------------------------------------------------
# The floorplan: declared structure, no feature copy.
#
# `match` is a substring of the FEATURES row's text; every FEATURES row
# must be placed exactly once and every entry must match exactly one row
# (checked in build()). `example` is one of:
#   {"img": "home.png", "caption": "..."}  a real artifact in docs/media/
#   "demo"                                 the live demo is the example
#   "awaiting"                             no public example exists yet
# Problem quotes, answers and proof status are the canonical problem
# sets verbatim (Marketing, approved 2026-12-08), tags rendered in plain
# words. Public copy may claim a problem only at its tagged status.
# --------------------------------------------------------------------------

PRACTICE_CAPTION = ("The studio in practice mode, on a made-up game — "
                    "placeholder pictures, the real surface.")

FLOORPLAN = [
    {
        "problem": "My AI characters won't stay the same character.",
        "answer": ("Subjects with depth: one record per character carrying "
                   "features, style lock, and linked assets; consistency is structural."),
        "status": ("The mechanism is proved. A public demonstration is still owed, "
                   "so some cards below are waiting for their example."),
        "route": ("See subjects in the live demo", DEMO_URL),
        "cards": [
            {"match": "Your own subject types",
             "example": "awaiting"},
            {"match": "Style lock composed into every run",
             "example": "awaiting"},
            {"match": "Art style packs",
             "example": "awaiting", "packs_fact": True},
        ],
    },
    {
        "problem": "Iteration volume eats my budget in paid generation quotas.",
        "answer": ("Whole pipeline on your own GPU through saved local workflows; "
                   "no paid APIs, no cloud."),
        "status": "Proved on a 16 GB graphics card — the only proved baseline.",
        "route": ("Set up your own machine", DOC_URL + "SETUP.md"),
        "cards": [
            {"match": "Ops: the tools as named pipeline steps",
             "example": "awaiting"},
            {"match": "Hardware profiles",
             "example": {"img": "this-pc.png",
                         "caption": "This PC: the hardware profile and how each "
                                    "model setup fits. " + PRACTICE_CAPTION}},
            {"match": "Scenario routing",
             "example": "awaiting"},
        ],
    },
    {
        "problem": "What my characters are keeps getting lost between sessions and tools.",
        "answer": ("One source of truth per subject: design, art, and lore in a "
                   "single record that travels with the game repo."),
        "status": "Proved.",
        "route": ("See the store in the live demo", DEMO_URL),
        "cards": [
            {"match": "Subject store in your repo",
             "example": "awaiting"},
            {"match": "Protect list",
             "example": "awaiting"},
            {"match": "One source of truth: lore, dialog",
             "example": "awaiting"},
        ],
    },
    {
        "problem": "I never know which models and workflows actually work until one wastes my evening.",
        "answer": ("Working / Broken / Untested marks, the studio asks "
                   "\"Did that work?\" after each run, the Build list keeps the answer."),
        "status": "Proved.",
        "route": ("See the Build list in the live demo", DEMO_URL),
        "cards": [
            {"match": "Working / Broken marks",
             "example": {"img": "did-that-work.png",
                         "caption": "After a run the studio asks: Did that work? "
                                    + PRACTICE_CAPTION},
             "spotlight": True},
            {"match": "Build list in the game repo",
             "example": {"img": "build-list.png",
                         "caption": "The Build list: Broken first, with the note "
                                    "left on the phone. " + PRACTICE_CAPTION}},
            {"match": "Picture checks and auto-tune",
             "example": "awaiting"},
            {"match": "Benchmarks: scored model setups",
             "example": "awaiting",
             "route": ("How benchmarks work", DOC_URL + "BENCHMARKS.md")},
        ],
    },
    {
        "problem": "Reviewing generations means nodes, terminals, and filenames.",
        "answer": ("A phone studio in plain words: describe it, approve it from "
                   "your phone, ship it to your game."),
        "status": "Proved — and the live demo is public, below.",
        "route": ("Open the live demo", DEMO_URL),
        "cards": [
            {"match": "Live demo on GitHub Pages",
             "example": "demo"},
            {"match": "Phone-first studio",
             "example": {"img": "home.png",
                         "caption": "The studio home on a phone: what needs your "
                                    "OK, and every subject type. " + PRACTICE_CAPTION}},
            {"match": "Practice mode",
             "example": {"img": "pictures.png",
                         "caption": "A step with four pictures waiting for your "
                                    "OK — practice mode's placeholder figures. "
                                    + PRACTICE_CAPTION}},
            {"match": "Approvals with gates",
             "example": {"img": "steps.png",
                         "caption": "A subject's steps: done, needs your OK, "
                                    "locked. " + PRACTICE_CAPTION}},
        ],
    },
    {
        "problem": "I get pictures, not game-ready content.",
        "answer": ("Steps carry a subject from concept through pictures, models, "
                   "clips, and sound to export into the game."),
        "status": ("Proved for Godot — the proved engine. Other engines import "
                   "the exported files."),
        "route": ("Try DepthDriver in your own Godot project", DOC_URL + "TRIAL.md"),
        "cards": [
            {"match": "Built-in image tools",
             "example": "awaiting",
             "route": ("The image tools, in full", DOC_URL + "TOOLS.md")},
            {"match": "Clip tools",
             "example": "awaiting"},
            {"match": "3D from pictures",
             "example": "awaiting"},
            {"match": "Seamless tiles and Wang tilesets",
             "example": "awaiting"},
            {"match": "Rigging, animation, 2D frames",
             "example": "awaiting"},
            {"match": "Bring in art you already have",
             "example": "awaiting"},
            {"match": "Sound, Godot export, Preview",
             "example": "awaiting",
             "route": ("Try DepthDriver in your own Godot project", DOC_URL + "TRIAL.md")},
        ],
    },
]

AWAITING_WORDS = ("Example still to come. Real output from the generation "
                  "phase will stand here when it exists — until then this "
                  "card claims the mechanism, not a demonstration.")


# --------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------

def md_lite(text: str) -> str:
    """The small markdown FEATURES.md uses — `code` and [links](url) — as HTML.

    Relative doc links resolve against docs/ on GitHub, where they are read
    as documents; the Pages site serves this repo's files raw.
    """
    out = html.escape(text)
    out = re.sub(r"`([^`]+)`", r"<code>\1</code>", out)

    def link(m: re.Match) -> str:
        label, url = m.group(1), m.group(2)
        if url.startswith(("http://", "https://", "#")):
            href = url
        else:
            href = DOC_URL + url
        return f'<a href="{html.escape(href, quote=True)}">{label}</a>'

    return re.sub(r"\[([^\]]+)\]\(([^)]+)\)", link, out)


def proof(state: str) -> tuple[str, str, str]:
    """A FEATURES state as (chip, css class, detail line) in plain words."""
    if state == "works":
        return "Proved", "proved", ""
    if state.startswith("works (") and state.endswith(")"):
        return "Proved, with limits", "proved", "Proved — " + state[len("works ("):-1] + "."
    if state.startswith("works:"):
        return "Proved", "proved", state[len("works:"):].strip()
    if state.startswith("planned"):
        return "Planned", "planned", state
    return state, "stated", ""


def place_cards(rows: list[dict]) -> list[list[dict]]:
    """FLOORPLAN problems with their FEATURES rows attached; fails on drift."""
    placed: list[list[dict]] = []
    used: set[int] = set()
    for problem in FLOORPLAN:
        cards = []
        for entry in problem["cards"]:
            hits = [i for i, r in enumerate(rows) if entry["match"] in r["text"]]
            if len(hits) != 1:
                raise RuntimeError(
                    f"floorplan entry {entry['match']!r} matches {len(hits)} "
                    "FEATURES rows (want exactly 1)")
            if hits[0] in used:
                raise RuntimeError(f"FEATURES row placed twice: {rows[hits[0]]['text']!r}")
            used.add(hits[0])
            cards.append({**entry, "row": rows[hits[0]]})
        placed.append(cards)
    missing = [r["text"] for i, r in enumerate(rows) if i not in used]
    if missing:
        raise RuntimeError(
            "FEATURES rows the floorplan does not place (add them to "
            "tools/build_showcase.py's FLOORPLAN): " + "; ".join(missing))
    return placed


def example_html(entry: dict) -> str:
    example = entry["example"]
    if example == "awaiting":
        return f'<div class="awaiting"><p>{AWAITING_WORDS}</p></div>'
    if example == "demo":
        return (f'<div class="demo-example"><p>This one is live: '
                f'<a href="{DEMO_URL}">open the studio demo</a> and look around — '
                f"practice mode, made-up data, nothing to install.</p></div>")
    img = MEDIA / example["img"]
    if not img.is_file():
        raise RuntimeError(f"example image missing from docs/media/: {example['img']}")
    caption = html.escape(example["caption"])
    return (f'<figure><img src="../docs/media/{example["img"]}" '
            f'alt="{caption}" loading="lazy"><figcaption>{caption}</figcaption></figure>')


def split_title(text: str) -> tuple[str, str]:
    """A FEATURES row as (title, rest): split at the first ':' or ';' when
    the head is short enough to be a name; otherwise the row is its own title."""
    for i, ch in enumerate(text):
        if ch in ":;" and 0 < i <= 60:
            return text[:i], text[i + 1:].strip()
    return text, ""


def card_html(entry: dict, problem: dict, packs: list[dict]) -> str:
    row = entry["row"]
    chip, css, detail = proof(row["state"])
    route_label, route_url = entry.get("route", problem["route"])
    title, rest = split_title(row["text"])
    parts = ['<article class="card">']
    parts.append(f'<h3><span class="emoji" aria-hidden="true">{html.escape(row["emoji"])}</span> '
                 f'{md_lite(title)}</h3>')
    if rest:
        parts.append(f'<p class="what">{md_lite(rest)}</p>')
    parts.append(f'<p class="proof {css}">{html.escape(chip)}</p>')
    if detail:
        parts.append(f'<p class="detail">{md_lite(detail)}</p>')
    parts.append(example_html(entry))
    if entry.get("packs_fact"):
        names = ", ".join(f"{p['label']} (<code>{p['id']}</code>)" for p in packs)
        parts.append(f'<p class="fact">Shipping today, read from the packs '
                     f'themselves: {names}. Other styles are contributable '
                     f'presets, not shipped packs.</p>')
    parts.append(f'<p class="try"><a href="{html.escape(route_url, quote=True)}">'
                 f'{html.escape(route_label)} →</a></p>')
    parts.append("</article>")
    return "\n".join(parts)


def spotlight_html(rows: list[dict]) -> str:
    """The failure-honesty card (ruling R6): its own card, words from README."""
    for needle in ("Working / Broken marks", "Build list in the game repo"):
        row = next(r for r in rows if needle in r["text"])
        if not row["state"].startswith("works"):
            raise RuntimeError(
                f"failure-honesty spotlight: FEATURES row {needle!r} is not "
                f"in a proved state ({row['state']!r}); the card may not claim proved")
    words = failure_honesty_words()
    return "\n".join([
        '<article class="card spotlight">',
        "<h3>It tells you what's broken</h3>",
        '<p class="proof proved">Proved</p>',
        f"<p>{html.escape(words)}</p>",
        f'<p class="try"><a href="{DEMO_URL}">See the marks in the live demo →</a></p>',
        "</article>",
    ])


CSS = """
:root { color-scheme: dark; --bg:#171219; --panel:#241a2e; --panel2:#2d2138;
  --ink:#f3e9dc; --dim:#c9b8a6; --line:#4a3858; --accent:#ffb347; --good:#7fd08c;
  --warn:#ffc46b; --plan:#b8a6e8; }
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--ink);
  font:16px/1.55 system-ui, -apple-system, "Segoe UI", sans-serif; }
header, main, footer { max-width:1080px; margin:0 auto; padding:0 20px; }
header { padding-top:44px; }
h1 { font-size:2.3rem; margin:0 0 6px; }
.lede { color:var(--dim); font-size:1.1rem; max-width:44em; }
nav.problems { display:flex; flex-wrap:wrap; gap:8px; margin:22px 0 4px; }
nav.problems a { color:var(--ink); background:var(--panel); border:1px solid var(--line);
  border-radius:999px; padding:6px 14px; text-decoration:none; font-size:.92rem; }
nav.problems a:hover { border-color:var(--accent); }
section.problem { margin-top:44px; }
section.problem > h2 { font-size:1.5rem; margin:0 0 4px; }
.answer { margin:0 0 2px; }
.status { color:var(--warn); margin:0 0 16px; }
.cards { display:grid; grid-template-columns:repeat(auto-fill,minmax(300px,1fr)); gap:16px; }
.card { background:var(--panel); border:1px solid var(--line); border-radius:14px;
  padding:18px; display:flex; flex-direction:column; gap:10px; }
.card.spotlight { background:var(--panel2); border-color:var(--accent); }
.card h3 { margin:0; font-size:1.05rem; line-height:1.35; }
.card p { margin:0; }
.proof { align-self:flex-start; font-size:.8rem; font-weight:700; letter-spacing:.04em;
  text-transform:uppercase; padding:3px 10px; border-radius:999px; border:1px solid var(--line); }
.proof.proved { color:var(--good); border-color:var(--good); }
.proof.planned { color:var(--plan); border-color:var(--plan); }
.detail, .fact { color:var(--dim); font-size:.94rem; }
figure { margin:0; }
figure img { width:100%; border-radius:10px; border:1px solid var(--line); }
figcaption { color:var(--dim); font-size:.85rem; margin-top:6px; }
.awaiting, .demo-example { border:1px dashed var(--line); border-radius:10px;
  padding:12px 14px; color:var(--dim); font-size:.94rem; }
.try { margin-top:auto; }
.try a, .demo-example a { color:var(--accent); }
.toolkit { margin-top:52px; background:var(--panel); border:1px solid var(--line);
  border-radius:14px; padding:20px; }
footer { color:var(--dim); font-size:.88rem; padding-top:36px; padding-bottom:44px; }
a { color:var(--accent); }
"""


def render() -> str:
    rows = features()
    packs = style_packs()
    placed = place_cards(rows)
    commands, tools = toolkit_counts()

    out = ["<!DOCTYPE html>", '<html lang="en">', "<head>", '<meta charset="utf-8">',
           '<meta name="viewport" content="width=device-width, initial-scale=1">',
           "<title>DepthDriver showroom — what it does, by the problem it solves</title>",
           f"<style>{CSS}</style>", "</head>", "<body>", "<header>",
           "<h1>The DepthDriver showroom</h1>",
           '<p class="lede">What DepthDriver does, organised by the problem you '
           "bring to it — not by its insides. Every card states its proof status "
           "in plain words, and where a real example does not exist yet, the card "
           "says so instead of dressing up. The only proved hardware baseline is "
           "a 16 GB graphics card; the proved engine is Godot.</p>",
           '<nav class="problems">']
    for i, problem in enumerate(FLOORPLAN, 1):
        out.append(f'<a href="#problem-{i}">{html.escape(problem["problem"])}</a>')
    out += ["</nav>", "</header>", "<main>"]

    for i, (problem, cards) in enumerate(zip(FLOORPLAN, placed), 1):
        out.append(f'<section class="problem" id="problem-{i}">')
        out.append(f'<h2>“{html.escape(problem["problem"])}”</h2>')
        out.append(f'<p class="answer">{html.escape(problem["answer"])}</p>')
        out.append(f'<p class="status">{html.escape(problem["status"])}</p>')
        out.append('<div class="cards">')
        for entry in cards:
            out.append(card_html(entry, problem, packs))
            if entry.get("spotlight"):
                out.append(spotlight_html(rows))
        out += ["</div>", "</section>"]

    out += ['<section class="toolkit">', "<h2>Under the hood, for agents and scripts</h2>",
            f"<p>The same pipeline is a command line and an agent surface: "
            f"<strong>{commands} <code>dd</code> commands</strong> "
            f'(<a href="{DOC_URL}CLI.md">the CLI reference</a>) and '
            f"<strong>{tools} MCP tools</strong> "
            f'(<a href="{REPO_URL}/blob/main/design/mcp-server.md">the MCP inventory</a>) — '
            f"both counts generated from the parser and the registry, like the "
            f"rest of this page.</p>", "</section>", "</main>", "<footer>",
            "<p>Generated by <code>tools/build_showcase.py</code> from "
            "docs/FEATURES.md, the CLI parser, the MCP registry, README.md and "
            "styles/ — never edited by hand. Screenshots are the studio in "
            "practice mode on a made-up game; no model made those pictures. "
            f'<a href="{REPO_URL}">DepthDriver on GitHub</a> · '
            f'<a href="{DEMO_URL}">live studio demo</a></p>',
            "</footer>", "</body>", "</html>", ""]
    return "\n".join(out)


def check() -> int:
    if not PAGE.is_file():
        print(f"showcase check: {PAGE.relative_to(REPO)} does not exist; "
              "run: python tools/build_showcase.py --write")
        return 1
    if PAGE.read_text(encoding="utf-8") != render():
        print("showcase check: showcase/index.html is stale against its "
              "sources (docs/FEATURES.md, the CLI parser, the MCP registry, "
              "README.md, styles/, the floorplan); run: "
              "python tools/build_showcase.py --write")
        return 1
    print("showcase check: showcase/index.html is current")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--write", action="store_true",
                    help="rewrite showcase/index.html from its sources")
    args = ap.parse_args(argv)
    if args.write:
        PAGE.parent.mkdir(parents=True, exist_ok=True)
        PAGE.write_text(render(), encoding="utf-8")
        print(f"showcase: wrote {PAGE.relative_to(REPO)}")
        return 0
    return check()


if __name__ == "__main__":
    raise SystemExit(main())
