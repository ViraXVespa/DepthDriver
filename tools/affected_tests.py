#!/usr/bin/env python3
"""Pick the unit tests a change touches, so a PR runs only those.

    python tools/affected_tests.py [--base REF] [--list] [--run] [--e2e-needed] [--all]
                                   [--guard NAME | --guards] [--extra-needed SET]
                                   [--landing-head] [--head REF]

--base REF    diff base (default: the merge-base of HEAD with origin/main)
--list        print the selected test modules, one per line (default action)
--run         run the selected tests with unittest instead of listing them
--e2e-needed  print true when the change touches the studio or the e2e run itself
--all         select the whole unit suite
--pr          select what the PR path runs: the affected tests plus the
              always-run cross-cutting set (ALWAYS_RUN below)
--guard NAME  print true when the change touches guard NAME's inputs
              (the declaration's guards registry; the GameRight workflow
              gates its jobs on this, one surface per job)
--guards      print the guards the PR path runs for this change, one per line
--extra-needed SET
              print true when the change touches the named extras
              set's declared terrain (the declaration's extras
              section); a set with no declared terrain prints true
--landing-head
              print true when the head (--head, default HEAD) already
              contains the base tip: the landing head, which the PR
              path judges with the full suite and every guard instead
              of the selection (issue #2317; the statement below)
--head REF    the head the landing-head test judges (default: HEAD)

The registry this module answers from — the full triggers, the
always-run set, the guard registry, the e2e patterns, the extras
legs' terrains — lives in
design/affected.yaml (issue #2925), the coupled declaration
`gameright prove affected-tests` (GameRight issues #844/#1563)
judges this tree by. It stood hard-coded in this file until
that landing; the tables below are read from the declaration,
so the tree's answers and the coupled judge's cannot drift
apart on the registry they share. A declaration that cannot
be read refuses in plain words, like the coupled loader's
own rule — never a silent default.

One surface exception stands: the guard table below also
stands in this file, in literal form, because the workflow
generator reads the tree's guards from this file's text —
a mapping literal is the only form its reader takes. The
declaration and the literal are one registry on two
surfaces; the selector's tests pin their agreement, so a
drift between them fails on the change that makes it. The
generator learning to read the declaration retires the
exception (filed on the GameRight side from this landing).

The module's surfaces divide by consumer:

- The import surface (the PR runner and the pre-PR gate)
  reads the declaration in process — the always-run set, the
  guard registry, the full triggers as data — and answers
  the guard and e2e questions under the coupled grammar's
  own rules (a full trigger stales every declared guard;
  patterns match in the grammar's shapes — a directory
  prefix ending in "/", a glob, an exact path).
- The script surface's --guard / --guards / --e2e-needed
  answers are the coupled command's own, delegated to
  `gameright prove affected-tests` against the same
  declaration — the answers the generated workflow's jobs
  consume carry the judge itself, not a reading of it. Two
  exceptions stand: this module's own rule the judge does not
  carry — the release guard always runs (its scope is the PR's
  own files), so the script answers it here and unions it
  into --guards — and the --extra-needed answer (issue #3126),
  whose question the judge carries no mode for: which files
  can stale an extras leg derives from this tree's own load
  machinery, so the script answers it here from the
  declaration's extras section.
- The module selection stays this tree's own
  derivation. Its hand mappings are DepthDriver's data-edge
  knowledge — the tests that read the roadmap source, the
  catalog data, the profiles, a tool's own test — edges the
  coupled import graph cannot see (it reaches a data file
  only through its enclosing package, and a tool module its
  tests import by sys.path not at all; measured on DD #2853,
  comment 8106500255: those classes widen 7–29 modules to
  the whole suite under the graph alone). Its trigger class
  is the declaration's, read from the same home, and its
  default is the coupled derivation's: a change nothing
  mapped and no test reaches, standing outside the
  declaration's no-tests classes, selects the whole suite —
  the safe default, reached the same way the judge reaches
  it.

A change to CI, to this selector, to the entry point that runs
it, to the package list, or to shared test support selects the
whole suite: that is the safe default, and it is also what a
change with no tests of its own gets (a brand-new module with
no test yet must not pass by running nothing).

The paths every PR carries are mapped, though (issue #859, finding 3,
measured 2026-12-12 on twelve merged PRs): a changelog entry under
changelog/unreleased/, a fingerprint record under
tests/unit/smoke_fingerprints/, the generated demo and showcase
surfaces, and data files under depthdriver/ (a workflow's YAML, the
Godot testbed's project file) all used to fall into the unmapped
default, so every sampled PR — 12 of 12 — selected the whole suite
and affected mode saved nothing at all. They are mapped below to the
tests that actually read them (or, for words and generated surfaces,
to none: their freshness is the guards' and the always-run set's
business). With them mapped, the sampled PRs select 8–67 of the 144
modules; what still fans out is shared-core changes selecting their
importers, which is the import graph telling the truth.

The same diff answers a second question for the PR path: which of the
cross-cutting guards this change can possibly stale (the declaration's
guards registry, issue #894). The guards guard generated or restated
surfaces — the roadmap renders, the CLI/MCP doc tables, the showcase, the
committed SPA bundle, the file caps — and each surface's freshness
depends only on its inputs. Running every guard on every PR made any
merge to main stale every open branch's copies and reddened branches
for other branches' changes, so the PR path runs each guard exactly
when the change touches its inputs. One change class runs every
guard, in the coupled grammar's form: a full trigger (the
declaration's list — a change to what runs the selection proves
whole, guards included), where the hand-kept machinery table
used to stand. The workflows stood in that table until issue
#2925, and stand out of it now: a workflow change runs the guards
whose inputs it touches (contracts names gameright.yml), which
is the widening GR #2090 closed on its own tree, applied here.

The diff-based selection follows imports, so it structurally cannot pick a
test whose verdict depends on the tree as a whole rather than on the modules
it imports. Those tests are ALWAYS_RUN: the PR path (tools/check_pr.py)
unions them into every PR's selection, so a cross-cutting inconsistency is
caught on the PR instead of by the full suite on main after the merge.

The selection still cannot promise the whole verdict, and the union is a
hand-kept list: a whole-tree test nobody added to ALWAYS_RUN, a guard
whose declared inputs understate its subject, and two landings that break
only together all escape it (issue #2317, re-filing #358's general gap on
its specimens — #632, #907, #1751, #1762, #1937, #1969). The landing head
is the PR path's answer. A PR head that already contains the base tip —
the branch merged up, the head the exact tree that would land — is judged
as the landing it is: CI runs the push form on it, the whole unit suite
and every guard unscoped (check_pr --full), instead of the selection.
During iteration the selection stands, so the full price is paid on the
head that lands, not on every push. --landing-head names the shape: true
when the base ref is an ancestor of the head ref.

What the landing-head run catches is everything the full suite and the
full guard set can catch on the exact tree that lands, the three escaped
classes included. What it does not catch, stated for the next closure to
check against it:

- Content outside the tree. The roadmap render derives item states from
  the live board (issue #898); a closure or a filing after the last
  render stales it in a way no PR tree contains. Main's full run remains
  that class's catch, by design (issue #2527 is its specimen).
- A head verified as a landing head, then merged after main has moved
  again with no fresh run on the new head. Branch protection's strict
  up-to-date requirement is what forces the merge-up and the fresh run;
  without it this rule degrades to the selection it replaces.
- Verdicts that are not the unit suite's or the guards' to give: the
  Python version spread (the release pass, issue #2692), the e2e
  suites' own gating, and non-determinism — a flaky verdict passes and
  fails on the same tree, and no selection shape cures that.
"""
from __future__ import annotations

import argparse
import fnmatch
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
UNIT_DIR = REPO / "tests" / "unit"
DECLARATION = REPO / "design" / "affected.yaml"
sys.path.insert(0, str(REPO / "tools"))
from platform_tests import held_modules  # noqa: E402


# ---------------------------------------------------------------------------
# The declaration (design/affected.yaml, issue #2925): the registry's
# single home. The reader below takes exactly the routes-subset shape
# the coupled loader reads — top-level keys, "- item" lists, and the
# dict sections of name -> list (the guards registry, and the extras
# legs' terrains since issue #3126) — and refuses in plain words on
# any other shape, never silently defaulting past a file it cannot
# read.

def _declaration_scalar(raw: str) -> str:
    raw = raw.strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
        return raw[1:-1]
    return raw


def _load_declaration() -> dict:
    try:
        text = DECLARATION.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise RuntimeError(
            f"affected_tests: design/affected.yaml could not be read ({exc}); "
            "the prove registry has no other home since issue #2925"
        ) from exc
    data: dict = {}
    section: str | None = None
    entry: str | None = None
    for lineno, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        body = line.strip()
        if indent == 0:
            entry = None
            if body.startswith("- "):
                raise RuntimeError(
                    f"affected_tests: design/affected.yaml line {lineno}: "
                    "a list item stands outside any key")
            key, _, rest = body.partition(":")
            section = key.strip()
            rest = rest.strip()
            if rest.startswith("[") and rest.endswith("]"):
                inner = rest[1:-1].strip()
                data[section] = ([_declaration_scalar(x) for x in inner.split(",")]
                                 if inner else [])
            elif rest:
                data[section] = _declaration_scalar(rest)
            else:
                data[section] = {} if section in ("guards", "extras") else []
        elif body.startswith("- "):
            item = _declaration_scalar(body[2:])
            if entry is not None:
                data[section][entry].append(item)
            elif isinstance(data.get(section), list):
                data[section].append(item)
            else:
                raise RuntimeError(
                    f"affected_tests: design/affected.yaml line {lineno}: "
                    "a list item stands under no list")
        elif indent == 2 and section in ("guards", "extras") and body.endswith(":"):
            entry = body[:-1].strip()
            data[section][entry] = []
        else:
            raise RuntimeError(
                f"affected_tests: design/affected.yaml line {lineno}: "
                f"a shape this reader cannot read: {line!r}")
    return data


_DECL = _load_declaration()

# Anything here means "run everything": the selector's own files, the
# entry point that runs it, the package list, shared test support, and
# the declaration and the map it keys from. The workflows stood here
# until issue #2925 (see the header): a CI-only change now runs the
# guards whose inputs it touches, and its tests select whole by the
# tail rule below.
FULL_TRIGGERS = tuple(_DECL.get("full_triggers", ()))

# Tests whose verdict depends on the tree as a whole, not on the modules
# their own file imports: the roadmap source and the surfaces that read
# it, the golden archive the practice story is
# replayed against, the demo population built from the whole
# studio (test_demo), and this selector's expectations about the test
# tree itself (test_affected_tests). A change the diff-based selection maps
# elsewhere — or nowhere — can flip any of them: a test file gaining an
# import staled the selector's expectations in PR #378 and no PR ran the
# selector's tests, so the failure surfaced only in the full suite on the
# next PR. Membership is deliberate and small on purpose (the set runs on
# every PR): a module joins when its assertions range over the whole tree
# AND the selection cannot be trusted to pick it when it matters. The set
# is pinned by tests/unit/test_affected_tests.py.
ALWAYS_RUN = frozenset(_DECL.get("always_run", ()))

# The no-tests classes: words and generated surfaces, which no unit
# suite judges — the classes the coupled judge exempts from its
# whole-suite default. The module selection carries its own
# finer branches for part of the same ground (its design and
# docs mappings select the tests that read them); this set
# stands as the module's read of the declaration's classes.
NO_TESTS = tuple(_DECL.get("no_tests", ()))

# The e2e patterns: the change classes that put the e2e suites on
# the run — the studio, the e2e run itself, the templates a fresh
# game is stamped from, and the entry point.
E2E_PATTERNS = tuple(_DECL.get("e2e", ()))


def all_test_modules() -> set[str]:
    return {"tests.unit." + p.stem for p in sorted(UNIT_DIR.glob("test_*.py"))} - held_modules()


def pr_modules(files: list[str]) -> set[str]:
    """The unit tests the PR path runs for a change: the affected tests
    plus ALWAYS_RUN, the cross-cutting set that always runs."""
    return select_tests(files) | set(ALWAYS_RUN)


# ---------------------------------------------------------------------------
# Guard scoping (issue #894)
#
# Every cross-cutting guard, and the files that can stale what it guards:
# the surface's inputs (the sources its verdict is computed from), its
# generated outputs (editing one by hand is exactly what the guard exists
# to catch), and the guard's own implementation. Patterns are repo-relative
# paths in the resolve_generated.py shapes: an exact path, a directory
# prefix ending in "/", or a glob ("*" crosses "/").
#
# Two guards are deliberately not in the registry:
# - "release" (tools/release_check.py, run by check_pr) scans the PR's own
#   files for secrets, machine paths, game words and oversize files — any
#   file a PR touches is in its scope by construction, so it always runs.
#   Its generated-surface sub-checks (the fixture BUILD.md, the Pages demo)
#   read the same inputs as the game_list guard and the Pages workflow.
# - The trigger evals are a unit test (tests/unit/test_trigger_evals.py),
#   selected by the module mapping above when the MCP package changes;
#   the index they score against is their subject, not a freshness guard.
#
# The registry's agreement with the suite record (design/suite-map.md,
# issue #2367) is pinned by tests/unit/test_affected_tests.py's
# SuiteMapAgreement (issue #2368): the record's guards section names
# this registry minus the prove umbrella's own checks, plus release,
# and every pattern below names a path that stands in the tree.
GUARD_INPUTS: dict[str, tuple[str, ...]] = {
    # design/roadmap.yaml and its renders, judged by GameRight.
    # README.md is not an input:
    # its progress block is one render among three, and the block's own
    # staleness is caught by the full run on main; scoping it in would put
    # the roadmap guard on every README-currency change for no verdict the
    # PR path can act on.
    "roadmap": ("design/roadmap.yaml",
                "tools/roadmap_check.py", "tools/roadmap_board.py", "tools/coupling.py",
                "coupling.toml", ".githooks/"),
    # VRAM figures restated in the profiles and docs/VRAM.md, against
    # workflows/catalog.yaml.
    "vram": ("workflows/catalog.yaml", "profiles/", "docs/VRAM.md",
             "tools/vram_check.py", "depthdriver/yamlio.py"),
    # The MCP tool inventory in design/mcp-server.md, from the registry
    # (the server's tool groups plus the dd img tool list).
    "mcp_doc": ("depthdriver/mcp/", "depthdriver/imaging/cli.py",
                "design/mcp-server.md", "tools/mcp_doc.py",
                "tools/mcp_prose.py", "tools/mcp_registry.py"),
    # The CLI command table in docs/CLI.md, from the parser.
    "cli_doc": ("depthdriver/cli/", "docs/CLI.md", "tools/cli_doc.py"),
    # The what-it-does index (docs/INDEX.md), from the parser, the feature
    # tour, and the MCP registry (issue #562).
    "index_doc": ("docs/INDEX.md", "docs/FEATURES.md", "tools/index_doc.py",
                  "tools/cli_doc.py", "tools/mcp_doc.py", "tools/mcp_prose.py",
                  "tools/mcp_registry.py", "tools/build_showcase.py",
                  "depthdriver/cli/", "depthdriver/mcp/",
                  "depthdriver/imaging/cli.py"),
    # The showcase page, from FEATURES.md, README's failure-honesty words,
    # the style packs, the example pictures, and the CLI/MCP counts.
    "showcase": ("docs/FEATURES.md", "README.md", "styles/", "docs/media/",
                 "tools/build_showcase.py",
                 "tools/cli_doc.py", "tools/mcp_doc.py", "tools/mcp_prose.py",
                 "tools/mcp_registry.py",
                 "depthdriver/cli/", "depthdriver/mcp/",
                 "depthdriver/imaging/cli.py"),
    # The docs copies (tools/docs_check.py): workflow notes and the
    # catalog's families/titles, the starter-type counts in the docs, the
    # field-notes routes, and the telemetry kinds the code sends.
    "docs": ("workflows/", "docs/", "README.md", "CONTRIBUTING.md",
             "depthdriver/templates/", "depthdriver/", "tools/docs_check.py",
             "tools/docs_gen.py"),
    # The hardware profiles' validity against the catalog.
    "profiles": ("profiles/", "workflows/catalog.yaml", "depthdriver/catalog/",
                 "depthdriver/hwprofiles/__init__.py", "depthdriver/shipcatalog/__init__.py",
                 "depthdriver/cli/", "dd.py"),
    # The fixture game's BUILD.md (dd build-list --check): the fixture,
    # the catalog, and the loaders the list is built through.
    "game_list": ("tests/fixtures/minigame/", "workflows/catalog.yaml",
                  "depthdriver/catalog/", "depthdriver/buildlist/__init__.py",
                  "depthdriver/status/__init__.py", "depthdriver/core/store.py",
                  "depthdriver/config/", "dd.py"),
    # dd check on the fixture game validates the game against the whole
    # data ecosystem; its inputs are broad by nature.
    "dd_check": ("depthdriver/", "tests/fixtures/minigame/", "workflows/",
                 "schemas/", "bricks/", "profiles/", "styles/",
                 "glyphs/", "dd.py"),
    # The mesh set's manifest contract (tools/meshset_check.py over
    # setlib.validate_manifest): the committed manifest itself, the
    # library that judges it, and the corroborate module the judgement
    # reads its claim classes and parts from. (The set home the entries
    # enrol — the GLBs and their measurements — is not in the repo and
    # no PR can stale it; verify_entry stays a laptop-side check.)
    "meshset": ("tools/meshset/manifest.yaml", "tools/meshset/setlib.py",
                "tools/meshset_check.py", "depthdriver/mesh/corroborate.py"),
    # The front-door claims guard (tools/front_door_check.py, issue
    # #1207): the claims registry and the surfaces it judges (README.md,
    # the feature tour; the showcase renders the tour). The smoke
    # figures in the copy derive from the case derivation, so the
    # derivation's own inputs are inputs too — the smoke package (the
    # declarations) and the workflow files and catalog a case is
    # derived from: a change that moves the case count can stale the
    # numbers the front door states.
    "front_door": ("README.md", "docs/FEATURES.md",
                   "design/front-door-claims.yaml",
                   "tools/front_door_check.py",
                   "depthdriver/smoke/", "workflows/"),
    # The verb-registration guard (tools/verb_registration.py, issue
    # #922): the three registrations it diffs (the data CLI tree, the
    # MCP _data_tools list, the studio /data routes), the parser that
    # mounts the data tree, the backend two /data routes delegate
    # through, the data layer the studio decode reads its function
    # names from, and the fixture game the live Api is built over.
    "verb_registration": ("depthdriver/data/", "depthdriver/cli/main.py",
                          "depthdriver/mcp/server.py",
                          "depthdriver/studio/api.py",
                          "depthdriver/studio/backend.py",
                          "tools/verb_registration.py",
                          "tests/fixtures/minigame/"),
    # The Python-floor scan (tools/floor_check.py, issue #1687): its
    # subject is every .py file in the tree (each is parsed against
    # the floor's grammar and the gated-call table), and the floor it
    # judges against is declared in pyproject.toml.
    "floor": ("*.py", "pyproject.toml", "tools/floor_check.py"),
    # The import-direction guard (the layer check, issue
    # #1795): its subject is the package's whole import graph, the
    # layer table in the code map, and its shrink-only baseline —
    # any package change can move an edge.
    "layers": ("depthdriver/", "design/code-map-rows.md",
               "design/layer-baseline.json", "tools/layer_check.py"),
    # The declared-deps completeness guard (tools/declared_extras.py,
    # issue #2946): its subject is the declaration in pyproject.toml
    # (and its requirements.txt mirror) and every import the product
    # carries — a change to either side can stale the verdict.
    "declared_deps": ("pyproject.toml", "requirements.txt", "depthdriver/",
                      "dd.py", "tools/declared_extras.py",
                      "tools/declared_loads.py"),
    # The baseline pawl (tools/baseline_pawl.py, issues
    # #1730/#2179/#2935): the moves it judges are written in
    # exactly these files — the two size baselines, their
    # records under state/baseline-records/, the growth
    # ledger, its growth records, and the guard and its
    # renderer.
    "baseline_pawl": ("design/file-cap-baseline.json",
                      "design/docs-baseline.json",
                      "state/baseline-records/",
                      "design/baseline-growth.json",
                      "design/baseline-growth.d/",
                      "tools/baseline_pawl.py",
                      "tools/baseline_growth.py"),
    # GameRight's baseline adjudication (tools/baseline_gr_check.py,
    # issues #1939/#2241): it judges the same moves the pawl judges,
    # in GameRight's record form — the raise record standing on the
    # entry — so it is scoped to exactly the pawl's inputs, plus its
    # own tool. The pair run together until the equivalence #1939
    # demands for the pawl's retirement stands across live landings.
    "baselines_gr": ("design/file-cap-baseline.json",
                     "design/docs-baseline.json",
                     "state/baseline-records/",
                     "design/baseline-growth.json",
                     "design/baseline-growth.d/",
                     "tools/baseline_pawl.py",
                     "tools/baseline_growth.py",
                     "tools/baseline_gr_check.py"),
    # The fingerprint-records check (tools/fingerprint_records.py,
    # issue #2212): the change it judges is written in exactly these
    # files — the records themselves, and the check that names a
    # standing number carried in flight.
    "fingerprint_records": ("tests/unit/smoke_fingerprints/",
                            "tools/fingerprint_records.py"),
    # A fresh dd init, checked and build-listed: the templates and the
    # code that stamps, checks and lists a new game.
    "fresh_init": ("depthdriver/", "schemas/", "workflows/catalog.yaml", "dd.py"),
    # The committed SPA bundle, from the app source (the rule check_pr
    # has always applied to this one guard).
    "app_bundle": ("depthdriver/studio/app/", "tools/build_app.py"),
    # The wheel build + install smoke: the package and its data files.
    "wheel": ("depthdriver/", "pyproject.toml", "dd.py", "schemas/",
              "workflows/", "profiles/"),
    # The GameRight workflow's own surfaces (gated per job there):
    # the code map over the code roots declared in design/routes.yaml;
    "code_map": ("depthdriver/", "tools/", "design/code-map-rows.md",
                 "design/routes.yaml"),
    # the routing doors and the docs they name;
    "load_graph": ("design/", "docs/field-notes/"),
    # the file caps, which cap .py/.gd files under the code roots at the
    # limits design/routes.yaml declares — only a change to a capped file
    # (or to the limits) can newly break them;
    "file_cap": ("*.py", "*.gd", "design/routes.yaml"),
    # and the contracts proof, whose subject is the installed GameRight
    # registry itself — the only repo input is the wiring that installs it.
    "contracts": (".github/workflows/gameright.yml",),
}

ALL_GUARDS = frozenset(GUARD_INPUTS) | {"release"}


def _guard_match(path: str, pattern: str) -> bool:
    if pattern.endswith("/"):
        return path.startswith(pattern)
    if "*" in pattern:
        return fnmatch.fnmatch(path, pattern)
    return path == pattern


def _full_trigger_touched(files: list[str]) -> bool:
    return any(_guard_match(f, t) or f == t for f in files for t in FULL_TRIGGERS)


def guard_needed(guard: str, files: list[str]) -> bool:
    """True when a change can stale what `guard` guards (see GUARD_INPUTS).

    The release check always runs (its scope is the PR's own files).
    Any other guard runs when the change touches its inputs — or a
    full trigger, which stales every declared guard in the coupled
    grammar's form."""
    if guard == "release":
        return True
    patterns = GUARD_INPUTS[guard]
    if _full_trigger_touched(files):
        return True
    return any(any(_guard_match(f, p) for p in patterns) for f in files)


def needed_guards(files: list[str]) -> set[str]:
    """The guards the PR path runs for a change: release, plus every
    guard whose inputs the change touches."""
    return {g for g in ALL_GUARDS if guard_needed(g, files)}


# ---------------------------------------------------------------------------
# Extras scoping (issue #3126)
#
# The CI extras legs' terrains, declared in the registry beside the
# guards: the files that can stale each set leg's verdict. A leg runs
# whole when the change touches its terrain and stands down otherwise.
# The terrains stand at product grain because the legs' suite
# selection is a whole-product derivation (the declared-extras
# derivation joins a suite to a set by the product's imports of
# the set's components, wherever they stand), so a narrower list
# would carry
# the silent-miss class the broad-subject guards refuse by naming
# depthdriver/ whole. A set with no declared terrain answers true:
# an undeclared leg never stands down. The coupled judge carries no
# extras mode — the question derives from this tree's own load
# machinery, the module selection's species — so this answer is
# computed here, in process, like the import surface's guard answers.

EXTRA_TERRAINS: dict[str, tuple[str, ...]] = {
    name: tuple(patterns)
    for name, patterns in _DECL.get("extras", {}).items()
}


def extra_needed(extra: str, files: list[str]) -> bool:
    """True when a change can stale the extras leg for `extra`'s verdict.

    A full trigger stales every leg, in the coupled grammar's form;
    a set with no declared terrain always runs; otherwise the leg
    runs exactly when the change touches its declared terrain."""
    patterns = EXTRA_TERRAINS.get(extra)
    if patterns is None:
        return True
    if _full_trigger_touched(files):
        return True
    return any(any(_guard_match(f, p) for p in patterns) for f in files)


def _importers(module: str) -> set[str]:
    """Unit test files whose source imports the given module, in any form:
    `import a.b.c`, `from a.b.c import x`, or `from a.b import c` — and,
    for a package, an import of any of its submodules (`from a.b.c
    import x` is an import of a.b's code too: the package's __init__
    runs and the submodule is part of its surface). The submodule forms
    were invisible until issue #859's measurement: test_trigger_evals
    imports depthdriver.mcp.evals, so no MCP change ever selected it,
    despite the guard registry's comment claiming the mapping picked
    it up."""
    out = set()
    parent, _, last = module.rpartition(".")
    patterns = [
        re.compile(rf"^\s*import\s+{re.escape(module)}\b", re.M),
        re.compile(rf"^\s*from\s+{re.escape(module)}\s+import\b", re.M),
        re.compile(rf"^\s*import\s+{re.escape(module)}\.", re.M),
        re.compile(rf"^\s*from\s+{re.escape(module)}\.[\w.]+\s+import\b", re.M),
    ]
    stmt_rx = None
    if parent:
        # The name must stand in the one import statement: a bare
        # [^#]* reaches across lines and reads a later statement's
        # names as this one's (a `from depthdriver import flow` line
        # followed anywhere below by the word studio selected the
        # studio importers for test_config, issue #1794). The
        # statement is one line, or its parenthesised span.
        stmt_rx = re.compile(
            rf"^\s*from\s+{re.escape(parent)}\s+import\s+(\([^)]*\)|[^\n#]*)", re.M)
        name_rx = re.compile(rf"\b{re.escape(last)}\b")
    for path in UNIT_DIR.glob("test_*.py"):
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if any(rx.search(text) for rx in patterns) or (
                stmt_rx is not None
                and any(name_rx.search(m.group(1)) for m in stmt_rx.finditer(text))):
            out.add("tests.unit." + path.stem)
    return out - held_modules()


def select_tests(files: list[str]) -> set[str]:
    """Unit test modules the changed files touch; the whole suite when the
    change is unmapped, cross-cutting, or has no tests of its own."""
    if not files:
        return all_test_modules()
    selected: set[str] = set()
    mapped_deletion = False
    for f in files:
        if any(f == t or f.startswith(t) for t in FULL_TRIGGERS + ("tests/fixtures/",)):
            # The fixtures prefix rides the local trigger class only:
            # the declaration's full_triggers carry the coupled
            # meaning (whole corpus, every guard), and a fixture
            # change stales only the guards that name it — see
            # design/affected.yaml's full_triggers comment.
            return all_test_modules()
        if f.startswith("tests/unit/test_") and f.endswith(".py"):
            # A deleted test file stands in the diff but not in the tree:
            # its module cannot run, so it selects nothing — and the
            # deletion itself is a mapped change, so the tail rule below
            # must not read a tests-only deletion as unmapped and answer
            # with the whole suite (issue #2312, whose whole-file cuts
            # were the first deletions to meet this).
            if (UNIT_DIR / Path(f).name).is_file():
                selected.add("tests.unit." + Path(f).stem)
            else:
                mapped_deletion = True
        elif f.startswith("tests/unit/smoke_fingerprints/"):
            # A fingerprint record: the smoke suite folds and pins them.
            selected.add("tests.unit.test_smoke")
        elif f.startswith("tests/unit/"):
            return all_test_modules()
        elif f.startswith("tests/e2e/"):
            pass  # the e2e run itself; no unit tests
        elif f == "dd.py":
            selected.add("tests.unit.test_cli")
        elif f.startswith("depthdriver/studio/") or f.startswith("depthdriver/templates/"):
            selected |= _importers("depthdriver.studio")
            selected.add("tests.unit.test_studio")
        elif f.startswith("depthdriver/") and f.endswith(".py"):
            # Top-level package of the changed module, e.g. depthdriver/core.
            rel = Path(f).relative_to("depthdriver")
            pkg = "depthdriver" + ("." + ".".join(rel.parts[:-1]) if len(rel.parts) > 1 else "")
            selected |= _importers(pkg)
        elif (f.startswith("depthdriver/catalog/") or f.startswith("workflows/")
              or f.startswith("schemas/")):
            # Catalog data: every test that loads the catalog or the Build list.
            selected |= _importers("depthdriver.shipcatalog")
            selected |= _importers("depthdriver.buildlist")
        elif f == "design/roadmap.yaml":
            # The roadmap source: every test that reads it through the reader.
            selected |= _importers("depthdriver.core.roadmap")
        elif f.startswith("profiles/"):
            selected |= _importers("depthdriver.shipcatalog")
            selected.add("tests.unit.test_profiles")
        elif f.startswith(("docs/design/", "design/")):
            selected.add("tests.unit.test_bricks")  # the grep test reads the design docs
        elif f.startswith("depthdriver/"):
            # A data file under the package that no branch above claimed
            # (a workflow YAML, the Godot testbed's project file): the
            # tests that import its package are the tests that read it.
            # The package is the nearest enclosing directory that is one
            # (holds __init__.py) — the testbed directory itself is a
            # Godot project, not a Python package, and its tests import
            # depthdriver.godot. An unimported package selects nothing
            # here and the tail rule below keeps the safe default.
            parts = Path(f).relative_to("depthdriver").parts[:-1]
            pkg = "depthdriver"
            for i in range(len(parts), 0, -1):
                if (REPO / "depthdriver" / Path(*parts[:i]) / "__init__.py").is_file():
                    pkg = "depthdriver." + ".".join(parts[:i])
                    break
            selected |= _importers(pkg)
        elif f.startswith("tools/"):
            candidate = UNIT_DIR / f"test_{Path(f).stem}.py"
            if candidate.is_file():
                selected.add(f"tests.unit.test_{Path(f).stem}")
            else:
                return all_test_modules()
        elif f.startswith(("docs/", "README.md", "CONTRIBUTING.md", "AGENTS.md",
                            "changelog/", "demo/", "showcase/", ".gitignore")):
            # Words and generated surfaces only; the guards still run.
            # The changelog entries are judged by the changelog check,
            # the demo by the always-run pages-demo test and its guard,
            # the showcase by its guard — no unit test reads them.
            # Workflow files stood in this tuple until issue #2925;
            # a workflow change is mapped by no branch now and
            # answers whole at the chain's end below.
            pass
        else:
            return all_test_modules()
    if (not selected and not mapped_deletion
            and any(f.startswith(("depthdriver/", "tools/", "tests/unit/")) for f in files)):
        return all_test_modules()
    return selected - held_modules()


def e2e_needed(files: list[str]) -> bool:
    """True when the change touches the studio or the e2e run itself."""
    return any(f.startswith("depthdriver/studio/") or f.startswith("tests/e2e/")
               or f.startswith("depthdriver/templates/") or f == "dd.py" for f in files)


def changed_files(base: str | None = None) -> list[str]:
    """Changed files: the branch diff against base, plus uncommitted and
    untracked files, so the same command works before a push."""
    if base is None:
        r = subprocess.run(["git", "merge-base", "origin/main", "HEAD"],
                           cwd=REPO, capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError("no merge-base with origin/main (fetch it, or pass --base REF)")
        base = r.stdout.strip()
    out: set[str] = set()
    for args in (["diff", "--name-only", f"{base}...HEAD"],
                 ["diff", "--name-only"],
                 ["diff", "--cached", "--name-only"],
                 ["ls-files", "--others", "--exclude-standard"]):
        r = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"git {' '.join(args)} failed: {r.stderr.strip()}")
        out.update(r.stdout.split())
    return sorted(out)


def is_ancestor(ancestor: str, descendant: str) -> bool:
    """True when `ancestor` is an ancestor of `descendant`, or the same
    commit: the descendant already contains everything the ancestor
    names. The landing-head test (issue #2317): a PR head is the landing
    head when the base tip it would land on is an ancestor of it."""
    r = subprocess.run(["git", "merge-base", "--is-ancestor", ancestor, descendant],
                       cwd=REPO, capture_output=True, text=True)
    if r.returncode == 0:
        return True
    if r.returncode == 1:
        return False
    raise RuntimeError(
        f"git merge-base --is-ancestor {ancestor} {descendant} failed: {r.stderr.strip()}")


# ---------------------------------------------------------------------------
# The coupled answers (issue #2925): the script surface's guard and
# e2e answers are `gameright prove affected-tests`' own, run against
# this tree's declaration, so the surface the generated workflow's
# jobs consume is judged by the judge, not by a reading of it. The
# executable is located the house way — the same finder the
# roadmap check uses: $GAMERIGHT_BIN, then gameright on PATH,
# then the prescribed per-user venv. No executable standing, or a judge that
# fails, refuses in plain words — the answers never fall back to a
# local reading, which is the two-generations defect the adoption
# exists to close. The release guard is the one exception: the
# judge's registry does not carry it (its scope is the PR's own
# files), so the script answers it here and unions it into --guards.

def _coupled(mode: str, files: list[str], guard: str | None = None) -> str:
    from roadmap_check import find_gameright
    exe = find_gameright()
    if exe is None:
        print("affected_tests: no gameright executable stands "
              "($GAMERIGHT_BIN, PATH, ~/.venvs/gameright); the coupled "
              "prove answers have no other judge since issue #2925",
              file=sys.stderr)
        raise SystemExit(2)
    cmd = [exe, "prove", "affected-tests", "--root", str(REPO),
           "--files", ",".join(files), mode]
    if guard is not None:
        cmd.append(guard)
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"affected_tests: the coupled prove judge did not answer ({exc})",
              file=sys.stderr)
        raise SystemExit(2) from exc
    if proc.returncode != 0:
        print(f"affected_tests: the coupled prove judge refused:\n"
              f"{proc.stdout}{proc.stderr}", file=sys.stderr)
        raise SystemExit(2)
    return proc.stdout


def _coupled_verdict(mode: str, files: list[str],
                     guard: str | None = None) -> bool:
    out = _coupled(mode, files, guard)
    for line in out.splitlines():
        if line.strip() in ("true", "false"):
            return line.strip() == "true"
    print("affected_tests: the coupled prove judge's answer carried no "
          "true/false line", file=sys.stderr)
    raise SystemExit(2)


def _coupled_guards(files: list[str]) -> set[str]:
    out = _coupled("--guards", files)
    match = re.search(r"guards=\"?(\[[^\]]*\])\"?", out)
    if not match:
        print("affected_tests: the coupled prove judge's answer carried no "
              "guards list", file=sys.stderr)
        raise SystemExit(2)
    import ast
    return set(ast.literal_eval(match.group(1)))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", default=None, help="diff base (default: merge-base with origin/main)")
    ap.add_argument("--landing-head", action="store_true",
                    help="print true when the head already contains the base tip")
    ap.add_argument("--head", default="HEAD",
                    help="the head the landing-head test judges (default: HEAD)")
    ap.add_argument("--list", action="store_true", help="print the selected test modules (default)")
    ap.add_argument("--run", action="store_true", help="run the selected tests instead of listing them")
    ap.add_argument("--e2e-needed", action="store_true", help="print true/false for the e2e gate")
    ap.add_argument("--all", action="store_true", help="select the whole unit suite")
    ap.add_argument("--pr", action="store_true",
                    help="select what the PR path runs: the affected tests plus the always-run cross-cutting set")
    ap.add_argument("--guard", metavar="NAME", default=None,
                    help="print true/false: does the change touch this guard's inputs?")
    ap.add_argument("--guards", action="store_true",
                    help="print the guards the PR path runs for this change, one per line")
    ap.add_argument("--extra-needed", metavar="SET", default=None,
                    help="print true/false: does the change touch this extras set's declared terrain?")
    args = ap.parse_args(argv)
    if args.landing_head:
        base = args.base
        if base is None:
            r = subprocess.run(["git", "rev-parse", "origin/main"],
                               cwd=REPO, capture_output=True, text=True)
            if r.returncode != 0:
                print(f"affected_tests: no origin/main to judge the head against "
                      f"(fetch it, or pass --base REF): {r.stderr.strip()}",
                      file=sys.stderr)
                return 2
            base = r.stdout.strip()
        try:
            print("true" if is_ancestor(base, args.head) else "false")
        except RuntimeError as exc:
            print(f"affected_tests: {exc}", file=sys.stderr)
            return 2
        return 0
    try:
        files = changed_files(args.base)
    except RuntimeError as exc:
        print(f"affected_tests: {exc}", file=sys.stderr)
        return 2
    if args.guard is not None:
        if args.guard not in ALL_GUARDS:
            print(f"affected_tests: unknown guard {args.guard!r} "
                  f"(known: {', '.join(sorted(ALL_GUARDS))})", file=sys.stderr)
            return 2
        if args.guard == "release" or not files:
            print("true" if guard_needed(args.guard, files) else "false")
        else:
            print("true" if _coupled_verdict("--guard", files, args.guard) else "false")
        return 0
    if args.guards:
        if not files:
            for guard in sorted(needed_guards(files)):
                print(guard)
        else:
            for guard in sorted(_coupled_guards(files) | {"release"}):
                print(guard)
        return 0
    if args.e2e_needed:
        if not files:
            print("true" if e2e_needed(files) else "false")
        else:
            print("true" if _coupled_verdict("--e2e-needed", files) else "false")
        return 0
    if args.extra_needed is not None:
        print("true" if extra_needed(args.extra_needed, files) else "false")
        return 0
    if args.all:
        modules = all_test_modules()
    elif args.pr:
        modules = pr_modules(files)
    else:
        modules = select_tests(files)
    if args.run:
        if not modules:
            print("affected_tests: no unit tests touch this change")
            return 0
        print("affected_tests: " + " ".join(sorted(modules)))
        return subprocess.run([sys.executable, "-m", "unittest", *sorted(modules), "-v"],
                              cwd=REPO).returncode
    for module in sorted(modules):
        print(module)
    return 0


if __name__ == "__main__":
    sys.exit(main())

# DD #3110: the specimen's growth, made real.
# ---------------------------------
