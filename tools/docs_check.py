#!/usr/bin/env python3
"""Fail when a copy of a fact drifts from the place that owns it.

The copies below are generated from their sources by tools/docs_gen.py
(issue #2109); a change regenerates them in its own commit (the
commit-time form, issue #2478 — the machine carry that once landed
them on main retired there), and this check adjudicates their
agreement on every pull request, and it
refuses a `docs-gen stub` — the placeholder row the generator writes
for a source entry whose prose nobody has written yet.

Nine copies are guarded here (the VRAM figures have their own guard,
tools/vram_check.py, and the CLI table its generator, tools/cli_doc.py):

- **Workflow notes.** The MarkdownNote inside a saved workflow cannot be kept
  current: runs are recorded in the catalog and the smoke ledger, not in
  ComfyUI. Notes once said "not run yet" for setups that had been run and
  measured, and one still called a finished confirmation pending. A note may
  carry intent, quirks and design reasons — never run status — so a note
  containing a status phrase fails here.
- **Model licenses.** docs/MODELS.md is where each model's license row lives.
  A model family can be added to workflows/catalog.yaml without a row there
  (the whole Stable Diffusion family and SCUNet were missing). Every family
  in the catalog must have a MODELS.md row; the alias table below is how a
  family is named in the table, and a family with no alias fails too, so a
  new family cannot slip in silently.
- **Starter types.** The count of starter types, and in how many of them the
  `pixel` action appears, lives in depthdriver/templates/project/. Prose said
  13 (and "12 of 13") while the templates ship 14 (pixel in 13). Any numbered
  claim in the docs must match the templates, and the template config's
  [types] order must name exactly the type files on disk.
- **Field-notes routes.** docs/field-notes/routes.yaml is the machine-readable
  index of the field notes, and docs/field-notes/README.md is the human one.
  A note file with no route is one a fresh worker never finds, and a route
  naming no file is a broken promise, so the routes, the index, and the
  folder must agree in every direction, and every note must carry the
  Status / Read-when header its route mirrors. (The routes pattern and this
  bidirectional check follow GameRight's load-graph check.)
- **Workflow titles.** docs/WORKFLOWS.md's title table is the contract a
  workflow author reads, but the titles a run can actually fill are the ones
  workflows/catalog.yaml declares as each workflow's inputs. The table is a
  hand copy of that set and drifted: the style lock's `DD:lora` and
  `DD:lora_strength` were declared and filled but had no row. Every declared
  title family needs a row, and every row must name a declared family
  (numbered picture slots are one family, as the table's own
  `DD:image`, `DD:image2`... notation says).
- **Telemetry events.** docs/TELEMETRY.md is the privacy record of what
  leaves the machine, and its What-is-sent list names the event kinds. The
  kinds themselves live at the `telemetry.report(...)` call sites. A kind
  added in code with no row in the doc is a report the privacy record never
  mentions, so the two lists must name exactly the same kinds.
- **Picture checklists.** The checklist a new game ships
  (`depthdriver/templates/project/depthdriver/style/checks.yaml`) is copied
  into the minigame fixture so tests judge against what ships. The two
  files are one fact. A fixture that drifts teaches the tests a checklist
  the template no longer ships, so the bytes must stay identical.
- **Relative links.** A Markdown link that points at another file in the
  repo is a promise GitHub keeps or 404s. One design doc linked
  `../EXPORT.md` for a file that lives at `docs/EXPORT.md`, and no guard
  resolved relative links, so nothing stopped the next one (issue
  #1865). Every relative `](...)` target in every tracked Markdown file
  must resolve to a tracked file (or a folder holding tracked files).
- **Environment overrides.** docs/CONFIG.md's environment-override list
  is the contract for the `DD_*` variables, and each variable stands in
  the code as a quoted literal (the host loader's ENV map, an
  environ.get, a program finder's argument). Four host overrides —
  `DD_GODOT` and the voice tools' `*_CMD` variables — were honoured
  for months with no doc naming them, so an env var set in the
  environment silently won over the host file and nobody could see
  why (issue #1929). Every variable the package reads must be named
  in the list, or in the one doc home the table below assigns it;
  the list may name only variables the code reads.
- **Clip tools.** docs/TOOLS.md's Clips section is the operator
  reference for `dd clip`, and its tool table and Python list are hand
  copies of the registry in depthdriver/clip/cli.py. The copies
  drifted: four tools (audiocheck, continuity, sigscan, seqextract)
  stood in `--help` with no row anywhere in the docs, and the section
  still said clips are written without sound, a claim #1083 reversed
  (issue #1927). Every registered tool needs a table row and its
  edit function a place in the Python list, neither list may name a
  tool that does not exist, and the section may not claim clips are
  written without sound.

Run by tools/check_pr.py; run it by hand with `python tools/docs_check.py`.
"""
from __future__ import annotations

import ast
import json
import re
import sys
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from depthdriver import yamlio  # noqa: E402

# Phrases that make a workflow note a status claim. A note is edited in
# ComfyUI; run status is recorded in the catalog and the smoke ledger.
NOTE_STATUS_PHRASES = ("not run yet", "confirmation pending", "untested", "run it once")

# How docs/MODELS.md names each catalog family (matched case-insensitively).
# A family missing from this table fails the check: add the MODELS.md row and
# the alias together.
MODEL_ROWS: dict[str, str] = {
    "qwen": "Qwen-Image",
    "qwen-bf16": "Qwen-Image",
    "klein": "klein",
    "flux3-klein": "Flux 3 Image Klein",
    "zimage": "Z-Image",
    "krea": "Krea 2",
    "sdxl": "Stable Diffusion XL",
    "sdxl-turbo": "Stable Diffusion XL Turbo",
    "sd15": "Stable Diffusion 1.5",
    "ssd-1b": "SSD-1B",
    "sd3": "Stable Diffusion 3.5",
    "vision": "Qwen3-VL",
    "hunyuan": "Hunyuan3D 2.1",
    "hunyuan-mv": "Hunyuan3D 2.0",
    "pixal": "Pixal3D",
    "hi3d": "Hi3D",
    "direct3d": "Direct3D",
    "image": "SCUNet",
    "wan": "Wan 2.2",
    "audio": "Stable Audio 3",
    "sam3": "SAM 3.1",
    "birefnet": "BiRefNet v2",
    "moge": "MoGe-2",
    "sdpose": "SDPose",
    "pose-draw": "pose-draw",
}

COUNT_RE = re.compile(r"(\d+)\s+(?:\*\*)?starter types")
PAIR_RE = re.compile(r"(\d+)\s+of the\s+(\d+)\s+(?:\*\*)?starter types")


def check_notes() -> list[str]:
    problems: list[str] = []
    for path in sorted((REPO / "workflows").glob("*/*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        for node in doc.get("nodes", []):
            if node.get("type") != "MarkdownNote":
                continue
            text = (node.get("widgets_values") or [""])[0].lower()
            for phrase in NOTE_STATUS_PHRASES:
                if phrase in text:
                    problems.append(
                        f"{path.relative_to(REPO)}: the workflow note says {phrase!r}; "
                        "run status lives in the catalog and the smoke ledger, not in the note")
    return problems


def check_models() -> list[str]:
    problems: list[str] = []
    catalog = yamlio.load(REPO / "workflows" / "catalog.yaml")
    families = sorted({row.get("family") for row in catalog["workflows"] if row.get("family")})  # type: ignore[index]
    models_md = (REPO / "docs" / "MODELS.md").read_text(encoding="utf-8").lower()
    for family in families:
        alias = MODEL_ROWS.get(family)
        if alias is None:
            problems.append(
                f"workflows/catalog.yaml: family {family!r} has no alias in tools/docs_check.py; "
                "add its license row to docs/MODELS.md and the alias together")
        elif alias.lower() not in models_md:
            problems.append(
                f"workflows/catalog.yaml: family {family!r} is in the catalog but docs/MODELS.md "
                f"has no row naming {alias!r}; license rows live in docs/MODELS.md")
    return problems


def starter_facts() -> tuple[int, int]:
    """(how many starter types, in how many the pixel action appears)."""
    types_dir = REPO / "depthdriver" / "templates" / "project" / "depthdriver" / "types"
    files = sorted(types_dir.glob("*.yaml"))
    with_pixel = 0
    for path in files:
        doc = yamlio.load(path)
        actions = [a for step in doc.get("steps", []) for a in (step.get("actions") or [])]
        if "pixel" in actions:
            with_pixel += 1
    return len(files), with_pixel


def check_starters() -> list[str]:
    problems: list[str] = []
    types_dir = REPO / "depthdriver" / "templates" / "project" / "depthdriver" / "types"
    total, with_pixel = starter_facts()
    template = tomllib.loads(
        (REPO / "depthdriver" / "templates" / "project" / "depthdriver.toml").read_text(encoding="utf-8"))
    order = template["types"]["order"]
    on_disk = sorted(p.stem for p in types_dir.glob("*.yaml"))
    if sorted(order) != on_disk:
        problems.append(
            "depthdriver/templates/project/depthdriver.toml: the [types] order names "
            f"{sorted(order)}, but the type files on disk are {on_disk}")
    docs = [REPO / "README.md", REPO / "CONTRIBUTING.md", *sorted((REPO / "docs").rglob("*.md"))]
    for path in docs:
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for m in PAIR_RE.finditer(line):
                if (int(m.group(1)), int(m.group(2))) != (with_pixel, total):
                    problems.append(
                        f"{path.relative_to(REPO)}:{lineno}: {m.group(0)!r} — the templates ship "
                        f"{total} starter types and the pixel action is in {with_pixel} of them")
            for m in COUNT_RE.finditer(line):
                if int(m.group(1)) != total:
                    problems.append(
                        f"{path.relative_to(REPO)}:{lineno}: {m.group(0)!r} — the templates ship "
                        f"{total} starter types")
    return problems


def check_field_notes() -> list[str]:
    """The field-notes load graph: docs/field-notes/routes.yaml is the
    machine-readable index of the field notes and the folder's README.md is
    the human index, so the three must agree in every direction — every
    note file (in its area subfolder) is routed, every route names a note
    that exists, the index's tables list exactly the routed notes, and
    every note opens with the Status / Read-when header its routes entry
    mirrors. An unrouted note is one a fresh worker never finds; a route
    to nothing is a broken promise."""
    problems: list[str] = []
    notes_dir = REPO / "docs" / "field-notes"
    routes_path = notes_dir / "routes.yaml"
    if not routes_path.is_file():
        return [f"{routes_path.relative_to(REPO)}: the field-notes routes are missing"]
    index_path = notes_dir / "README.md"
    if not index_path.is_file():
        return [f"{index_path.relative_to(REPO)}: the field-notes index is missing"]
    routes = yamlio.load(routes_path)
    entries = routes.get("notes") or []
    routed = {entry.get("file") for entry in entries if isinstance(entry, dict)}
    on_disk = {
        p.relative_to(notes_dir).as_posix()
        for p in notes_dir.rglob("*.md")
    } - {"README.md"}
    for name in sorted(on_disk - routed):
        problems.append(f"docs/field-notes/{name}: no entry in routes.yaml")
    for name in sorted(routed - on_disk):
        problems.append(f"docs/field-notes/routes.yaml: routes {name}, which is not in the folder")
    # The index names each note as a backticked area path in its tables;
    # the set it names must be the routed set, so the human index and the
    # machine index cannot drift apart.
    indexed = set(re.findall(r"`([\w.-]+/[\w./-]+\.md)`", index_path.read_text(encoding="utf-8")))
    for name in sorted(routed - indexed):
        problems.append(f"docs/field-notes/README.md: the index does not list {name}")
    for name in sorted(indexed - routed):
        problems.append(f"docs/field-notes/README.md: the index lists {name}, which has no route")
    for name in sorted(on_disk & routed):
        head = (notes_dir / name).read_text(encoding="utf-8").splitlines()[:6]
        if not any(line.startswith("Status:") for line in head):
            problems.append(f"docs/field-notes/{name}: no Status: line in its header")
        if not any(line.startswith("Read when:") for line in head):
            problems.append(f"docs/field-notes/{name}: no Read when: line in its header")
    return problems


def _title_family(title: str) -> str:
    """`DD:image2` -> `image`: numbered slots are one family, as the
    WORKFLOWS.md table's own `DD:image`, `DD:image2`... notation says."""
    return re.sub(r"\d+$", "", title.removeprefix("DD:"))


def check_workflow_titles() -> list[str]:
    problems: list[str] = []
    catalog = yamlio.load(REPO / "workflows" / "catalog.yaml")
    declared = {_title_family(t) for row in catalog["workflows"]  # type: ignore[index]
                for t in (row.get("inputs") or []) if isinstance(t, str) and t.startswith("DD:")}
    lines = (REPO / "docs" / "WORKFLOWS.md").read_text(encoding="utf-8").splitlines()
    documented: set[str] = set()
    in_table = False
    for line in lines:
        if line.strip() == "| Title | Filled with |":
            in_table = True
            continue
        if in_table:
            if not line.lstrip().startswith("|"):
                break
            documented |= {_title_family(t) for t in re.findall(r"DD:[a-z0-9_]+", line)}
    if not in_table:
        return ["docs/WORKFLOWS.md: the DD:* title table (a line reading "
                "'| Title | Filled with |') is missing"]
    for family in sorted(declared - documented):
        problems.append(
            f"docs/WORKFLOWS.md: the title table has no row for DD:{family}, but workflows "
            "in workflows/catalog.yaml declare it and runs fill it; add the row")
    for family in sorted(documented - declared):
        problems.append(
            f"docs/WORKFLOWS.md: the title table names DD:{family}, but no workflow in "
            "workflows/catalog.yaml declares it; remove the row or declare the input")
    return problems


def check_telemetry() -> list[str]:
    problems: list[str] = []
    sent: set[str] = set()
    for path in sorted((REPO / "depthdriver").rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        sent |= set(re.findall(r'telemetry\.report\(\s*"([a-z_]+)"', text))
        if path.name == "telemetry.py":
            sent |= set(re.findall(r'report\(\s*"([a-z_]+)"', text))
    doc = (REPO / "docs" / "TELEMETRY.md").read_text(encoding="utf-8")
    if "## What is sent" not in doc:
        return ["docs/TELEMETRY.md: the '## What is sent' section is missing"]
    section = doc.split("## What is sent", 1)[1].split("\n## ", 1)[0]
    listed = set(re.findall(r"^- `([a-z_]+)`", section, flags=re.M))
    for name in sorted(sent - listed):
        problems.append(
            f"docs/TELEMETRY.md: the code sends a {name!r} report but the What-is-sent "
            "list never names it; the doc is the privacy record of what leaves the "
            "machine, so add the kind")
    for name in sorted(listed - sent):
        problems.append(
            f"docs/TELEMETRY.md: the What-is-sent list names {name!r}, but no code "
            "sends it; remove the row or send the report")
    return problems


# The checklist a new game ships, and the minigame fixture's copy of it.
# The fixture is how tests judge the shipped checklist, so the two files
# are one fact and must stay byte-identical (issue #976).
CHECKS_TEMPLATE = "depthdriver/templates/project/depthdriver/style/checks.yaml"
CHECKS_FIXTURE = "tests/fixtures/minigame/depthdriver/style/checks.yaml"


def check_checks_copy() -> list[str]:
    """The shipped checklist and the minigame fixture's copy, as bytes."""
    template = REPO / CHECKS_TEMPLATE
    fixture = REPO / CHECKS_FIXTURE
    if not template.is_file():
        return [f"{CHECKS_TEMPLATE}: the shipped checklist is missing"]
    if not fixture.is_file():
        return [f"{CHECKS_FIXTURE}: the fixture copy of the shipped checklist is missing"]
    if template.read_bytes() != fixture.read_bytes():
        return [
            f"{CHECKS_FIXTURE} has drifted from {CHECKS_TEMPLATE}; the fixture is a "
            "copy of the checklist a new game ships, so the two files must stay "
            "byte-identical — regenerate it with `python tools/docs_gen.py --write`"]
    return []


# The generator (tools/docs_gen.py) writes a stub row for a source entry
# whose prose nobody has written yet — a title family the catalog gained,
# an event kind the code gained, a model family, a field note. A stub
# standing in a landed copy is the silent lag the generator exists to
# end, so it fails here, in the open, until a person writes the prose.
STUB_MARK = "docs-gen stub"
STUB_FILES = ("docs/WORKFLOWS.md", "docs/TELEMETRY.md", "docs/MODELS.md",
              "docs/field-notes/README.md")


def stub_problems(rel: str, text: str) -> list[str]:
    """The stub lines in one guarded copy, as problems."""
    return [
        f"{rel}:{lineno}: a docs-gen stub stands where prose belongs — the "
        "generator added this row because its source gained the entry and "
        "no prose was written for it; write the prose in a pull request"
        for lineno, line in enumerate(text.splitlines(), 1)
        if STUB_MARK in line
    ]


def check_stubs() -> list[str]:
    problems: list[str] = []
    for rel in STUB_FILES:
        path = REPO / rel
        if path.is_file():
            problems.extend(stub_problems(rel, path.read_text(encoding="utf-8")))
    return problems


LINK_RE = re.compile(r"\]\(([^)]+)\)")
_SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.-]*:", re.IGNORECASE)


def _tracked_files() -> set[str]:
    """Every tracked path, repo-relative and posix — the set a link on
    GitHub can actually land on. Falls back to the files on disk when
    git cannot answer (an exported tree still gets guarded)."""
    import subprocess

    try:
        out = subprocess.run(["git", "ls-files"], cwd=REPO, capture_output=True,
                             text=True, timeout=30)
        if out.returncode == 0:
            return {line.strip() for line in out.stdout.splitlines() if line.strip()}
    except (OSError, subprocess.SubprocessError):
        pass
    return {p.relative_to(REPO).as_posix() for p in REPO.rglob("*") if p.is_file()}


def _link_problems(source: str, text: str, tracked: set[str]) -> list[str]:
    """The relative links in one Markdown file that resolve to nothing
    tracked. Absolute URLs, anchors and mail links are not this guard's
    business; a target naming a folder is kept when tracked files live
    under it, as GitHub renders folder links."""
    import posixpath
    from urllib.parse import unquote

    problems = []
    for raw in LINK_RE.findall(text):
        target = raw.strip().strip("<>").split(" ")[0].split("\t")[0]
        target = target.split("#")[0].split("?")[0]
        if not target or _SCHEME_RE.match(target) or target.startswith("//"):
            continue
        resolved = posixpath.normpath(posixpath.join(posixpath.dirname(source), unquote(target)))
        if resolved in tracked or any(t.startswith(resolved + "/") for t in tracked):
            continue
        problems.append(f"{source}: link ({raw.strip()}) resolves to {resolved}, "
                        "which is not a tracked file")
    return problems


def check_links() -> list[str]:
    tracked = _tracked_files()
    problems: list[str] = []
    for rel in sorted(t for t in tracked if t.endswith(".md")):
        path = REPO / rel
        if path.is_file():
            problems.extend(_link_problems(rel, path.read_text(encoding="utf-8"), tracked))
    return problems


# Where a DD_* variable the code reads is documented, when its home is
# not docs/CONFIG.md's environment-override list itself: the locators
# are named in CONFIG.md's own prose, and each store-path override in
# its subsystem's doc. A variable read in code with no place in the
# list and no entry here fails check_env_overrides, so a new variable
# cannot slip in undocumented (issue #1929).
ENV_DOC_HOMES: dict[str, str] = {
    "DD_HOST_FILE": "docs/CONFIG.md",
    "DD_GAME": "docs/CONFIG.md",
    "DD_BENCH_FILE": "docs/BENCHMARKS.md",
    "DD_SIZES_FILE": "docs/SIZES.md",
    "DD_GOLDEN_FILE": "docs/GOLDEN.md",
    "DD_SMOKE_FILE": "docs/SMOKE.md",
}

_ENV_VAR_RE = re.compile(r"""["'](DD_[A-Z0-9_]+)["']""")


def _code_env_vars() -> set[str]:
    """Every DD_* name the package reads from the environment. Each one
    stands in the code as a quoted literal: a key of the host loader's
    ENV map, an environ.get argument, or the variable name a program
    finder is handed."""
    found: set[str] = set()
    for path in sorted((REPO / "depthdriver").rglob("*.py")):
        found |= set(_ENV_VAR_RE.findall(path.read_text(encoding="utf-8")))
    return found


def _config_env_list(doc: str) -> set[str]:
    """The DD_* names in docs/CONFIG.md's environment-override paragraph."""
    for paragraph in doc.split("\n\n"):
        if paragraph.lstrip().startswith("Environment overrides:"):
            return set(re.findall(r"DD_[A-Z0-9_]+", paragraph))
    return set()


def check_env_overrides() -> list[str]:
    problems: list[str] = []
    config = REPO / "docs" / "CONFIG.md"
    if not config.is_file():
        return ["docs/CONFIG.md: the config contract is missing"]
    listed = _config_env_list(config.read_text(encoding="utf-8"))
    if not listed:
        problems.append("docs/CONFIG.md: the 'Environment overrides:' paragraph is missing")
    homes: dict[str, str] = {}
    for var, rel in ENV_DOC_HOMES.items():
        home = REPO / rel
        homes[var] = home.read_text(encoding="utf-8") if home.is_file() else ""
    for var in sorted(_code_env_vars() - listed):
        if var not in ENV_DOC_HOMES:
            problems.append(
                f"depthdriver: the code reads {var} from the environment but "
                "docs/CONFIG.md's environment-override list never names it and "
                "tools/docs_check.py holds no other doc home for it; name it in "
                "the list or give it a home in ENV_DOC_HOMES")
        elif var not in homes[var]:
            problems.append(
                f"depthdriver: the code reads {var} from the environment but "
                f"{ENV_DOC_HOMES[var]}, its documented home, never names it")
    for var in sorted(listed - _code_env_vars()):
        problems.append(
            f"docs/CONFIG.md: the environment-override list names {var}, but "
            "no code in depthdriver/ reads it; remove it from the list or "
            "restore the read")
    return problems


# How docs/TOOLS.md's Python list names a dd clip tool's function in
# depthdriver.clip.edit, when the function's name differs from the
# tool's: a tool whose function is missing from this table is expected
# in the list under its own name. A tool with a differently-named
# function and no entry here fails check_clip_tools, so it cannot
# slip in silently (issue #1927).
CLIP_EDIT_FUNCTIONS: dict[str, str] = {
    "verify": "verify_join",
}

# The stale sound claim the Clips section may not make: since #1083 a
# source's audio is carried through every clip tool, never silently
# dropped.
CLIP_SOUND_CLAIM = "without sound"


def _clip_tool_names() -> list[str]:
    """The dd clip tool names, from the registry that owns them: the
    TOOLS list in depthdriver/clip/cli.py. The registry is a list
    literal, so the parse below reads the registry itself."""
    tree = ast.parse((REPO / "depthdriver" / "clip" / "cli.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "TOOLS" for t in node.targets):
            return [elt.elts[0].value for elt in node.value.elts
                    if isinstance(elt, ast.Tuple) and elt.elts
                    and isinstance(elt.elts[0], ast.Constant)
                    and isinstance(elt.elts[0].value, str)]
    return []


def _clip_section(doc: str) -> str:
    """docs/TOOLS.md's Clips section, from its heading to the next."""
    parts = doc.split("## Clips: `dd clip`", 1)
    if len(parts) < 2:
        return ""
    return parts[1].split("\n## ", 1)[0]


def _clip_table_names(section: str) -> set[str]:
    """The tool names in the first cells of the section's tool table
    (one row may name several tools, as the crop/zoom/fit row does)."""
    names: set[str] = set()
    for line in section.splitlines():
        if line.startswith("| `"):
            names |= set(re.findall(r"`([^`]+)`", line.split("|")[1]))
    return names


def _clip_python_names(section: str) -> list[str] | None:
    """The edit functions the section's 'From Python' list names, or
    None when the list is not there."""
    match = re.search(r"from depthdriver\.clip import edit` \(([^)]*)\)", section)
    if not match:
        return None
    return re.findall(r"`([^`]+)`", match.group(1))


def check_clip_tools() -> list[str]:
    problems: list[str] = []
    path = REPO / "docs" / "TOOLS.md"
    if not path.is_file():
        return ["docs/TOOLS.md: the operator reference is missing"]
    section = _clip_section(path.read_text(encoding="utf-8"))
    if not section:
        return ["docs/TOOLS.md: the '## Clips: `dd clip`' section is missing"]
    tools = _clip_tool_names()
    if not tools:
        return ["depthdriver/clip/cli.py: the TOOLS registry could not be read"]
    table = _clip_table_names(section)
    for name in tools:
        if name not in table:
            problems.append(
                f"docs/TOOLS.md: `dd clip {name}` is a clip tool but has no row "
                "in the Clips section's tool table")
    for name in sorted(table - set(tools)):
        problems.append(
            f"docs/TOOLS.md: the Clips section's tool table names `{name}`, "
            "which is not a dd clip tool; remove the row or restore the tool")
    listed = _clip_python_names(section)
    if listed is None:
        problems.append("docs/TOOLS.md: the Clips section's 'From Python' list is missing")
    else:
        wanted = [CLIP_EDIT_FUNCTIONS.get(name, name) for name in tools]
        for fn in wanted:
            if fn not in listed:
                problems.append(
                    f"docs/TOOLS.md: the Clips section's Python list never names "
                    f"`{fn}`, the edit function of a clip tool")
        for fn in listed:
            if fn not in wanted:
                problems.append(
                    f"docs/TOOLS.md: the Clips section's Python list names `{fn}`, "
                    "which is no clip tool's edit function")
    if CLIP_SOUND_CLAIM in section:
        problems.append(
            "docs/TOOLS.md: the Clips section says clips are written "
            f"'{CLIP_SOUND_CLAIM}'; since #1083 a source's audio is carried "
            "through every clip tool — say what happens to the soundtrack instead")
    return problems


def main() -> int:
    problems = (check_notes() + check_models() + check_starters() + check_field_notes()
                + check_workflow_titles() + check_telemetry() + check_checks_copy()
                + check_stubs() + check_links() + check_env_overrides()
                + check_clip_tools())
    for problem in problems:
        print(f"docs_check: {problem}")
    if problems:
        print(f"docs_check: {len(problems)} drifted copy(ies) found")
        return 1
    total, with_pixel = starter_facts()
    print(f"docs_check: workflow notes carry no run status, every catalog model family has a "
          f"license row, the starter-type counts agree with the templates "
          f"({total} types, pixel in {with_pixel}), the field-notes routes, index, "
          f"and folder agree, the WORKFLOWS.md title table matches the catalog's "
          f"declared inputs, the TELEMETRY.md event list matches the code, "
          f"the shipped checks.yaml matches the minigame fixture's copy, "
          f"no docs-gen stub stands in for unwritten prose, "
          f"every relative Markdown link resolves to a tracked file, "
          f"the CONFIG.md environment-override list matches the DD_* "
          f"variables the code reads, and the TOOLS.md Clips table and "
          f"Python list match the clip tool registry, with no stale "
          f"sound claim")
    return 0


if __name__ == "__main__":
    sys.exit(main())
