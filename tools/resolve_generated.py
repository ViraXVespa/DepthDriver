#!/usr/bin/env python3
"""Resolve merge conflicts in generated files by regenerating them.

    python tools/resolve_generated.py [--list]

Run this in a tree where a merge stopped on conflicts. Every conflicted file
that is generated (the registry below is the list) is resolved by re-running
its generator against the tree's current, merged sources, and the result is
staged. Nothing generated is ever merged as text here, and nothing is edited
by hand: a generated file this tool cannot regenerate is left conflicted,
with the reason said out loud.

The rules, per generated file:

- If one of its sources is itself conflicted, the file is refused: resolve
  the source by hand first, then run this again. (Regenerating from a
  half-merged source would bake the conflict markers into the output.)
- If one side of the merge deleted a file the other side changed, it
  is refused: whether the file should exist is a person's decision,
  not the generator's. (A file both sides deleted — or renamed away,
  like the studio bundle's hashed assets when both sides rebuilt — is
  not that case: the generator settles what exists.)
- Two files are generated only in part — the command table in docs/CLI.md
  and the tool inventory in design/mcp-server.md; the rest of each is
  hand-written prose. Those resolve only when every conflict hunk sits
  inside the generated table; the table is then spliced fresh from its
  source and the already-merged prose around it is kept. A hunk in the
  prose is a real conflict and is refused.

Files that are not generated are listed as yours to resolve by hand and are
never touched. `--list` prints the registry: every generated path and the
command that regenerates it.

The merge drivers in .gitattributes (wired per clone by
tools/setup_merge_drivers.py) stop a merge from text-merging these files in
the first place; this command is the resolution path they point at, and it
works the same in clones without the drivers installed.
"""
from __future__ import annotations

import argparse
import fnmatch
import importlib.util
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

# The registry. "patterns" are repo-relative paths: an exact path, a
# directory prefix ending in "/", or a glob. "sources" are the same shape:
# the inputs the generator reads, watched so a conflicted source refuses the
# file. "command" is run at the repo root with this interpreter; "display"
# is the same command as a person would type it.
#
# kind "whole": the generator rewrites the file (or the whole directory)
# outright, and "stage" is what gets staged afterwards.
# kind "table": only a table inside the file is generated, by the tools/
# module named in "tool" (its render_table/table_block do the work).
GENERATED = [
    {
        "name": "the minigame fixture's BUILD.md",
        "patterns": ["tests/fixtures/minigame/depthdriver/BUILD.md"],
        "command": ["dd.py", "build-list", "--game", "tests/fixtures/minigame"],
        "display": "python dd.py build-list --game tests/fixtures/minigame",
        "sources": ["tests/fixtures/minigame/", "workflows/catalog.yaml",
                    "depthdriver/catalog/", "depthdriver/core/buildlist.py"],
        "kind": "whole",
        "stage": ["tests/fixtures/minigame/depthdriver/BUILD.md"],
    },
    {
        "name": "the Pages demo (demo/)",
        "patterns": ["demo/"],
        "command": ["tools/build_pages_demo.py", "--out", "demo"],
        "display": "python tools/build_pages_demo.py --out demo",
        "sources": ["depthdriver/studio/", "depthdriver/core/",
                    "depthdriver/catalog/",
                    "tools/pages_demo/", "tools/build_pages_demo.py",
                    "tests/fixtures/minigame/"],
        "kind": "whole",
        "stage": ["demo"],
    },
    {
        "name": "the studio app bundle (depthdriver/studio/app/dist/)",
        "patterns": ["depthdriver/studio/app/dist/"],
        "command": ["tools/build_app.py"],
        "display": "python tools/build_app.py",
        "sources": ["depthdriver/studio/app/", "tools/build_app.py"],
        "kind": "whole",
        "stage": ["depthdriver/studio/app/dist"],
    },
    {
        "name": "the workflow API variants (workflows/api/)",
        "patterns": ["workflows/api/"],
        "command": ["-m", "depthdriver.comfy.variants"],
        "display": "python -m depthdriver.comfy.variants",
        "sources": ["workflows/", "depthdriver/comfy/"],
        "kind": "whole",
        "stage": ["workflows/api"],
    },
    {
        "name": "the command table in docs/CLI.md",
        "patterns": ["docs/CLI.md"],
        "tool": "cli_doc",
        "sources": ["depthdriver/cli/"],
        "kind": "table",
    },
    {
        "name": "the tool inventory in design/mcp-server.md",
        "patterns": ["design/mcp-server.md"],
        "tool": "mcp_doc",
        "sources": ["depthdriver/mcp/", "depthdriver/imaging/cli.py"],
        "kind": "table",
    },
]

MARKERS = ("<<<<<<<", "=======", ">>>>>>>", "|||||||")


def matches(path: str, pattern: str) -> bool:
    """Does a repo-relative path fall under a registry pattern?"""
    if pattern.endswith("/"):
        return path.startswith(pattern)
    if "*" in pattern:
        return fnmatch.fnmatch(path, pattern)
    return path == pattern


def entry_for(path: str) -> dict | None:
    """The registry entry that generates this path, or None."""
    for entry in GENERATED:
        if any(matches(path, p) for p in entry["patterns"]):
            return entry
    return None


def blocked_by(entry: dict, unmerged: list[str]) -> list[str]:
    """Unmerged paths that are sources of this entry (its own generated
    outputs do not count: they are what is being resolved)."""
    out = []
    for path in unmerged:
        if any(matches(path, p) for p in entry["patterns"]):
            continue
        if any(matches(path, s) for s in entry["sources"]):
            out.append(path)
    return out


def conflict_hunks(lines: list[str]) -> list[tuple[int, int]]:
    """(start, end) line ranges of the conflict hunks in a text file."""
    hunks = []
    start = None
    for i, line in enumerate(lines):
        if line.startswith("<<<<<<<"):
            start = i
        elif line.startswith(">>>>>>>") and start is not None:
            hunks.append((start, i + 1))
            start = None
    if start is not None:
        hunks.append((start, len(lines)))
    return hunks


def table_region(lines: list[str], block: tuple[int, int],
                 hunks: list[tuple[int, int]]) -> tuple[int, int]:
    """The generated table's full extent in a conflicted file: the block the
    doc tool finds, extended over table rows and conflict hunks that belong
    to the table (a hunk interrupts the run of "|" lines the tool scans)."""
    start, end = block
    inside = {i for h0, h1 in hunks for i in range(h0, h1)}
    while end < len(lines) and (lines[end].startswith("|") or end in inside):
        end += 1
    return start, end


def splice_table(lines: list[str], tool) -> list[str] | str:
    """The file's lines with the generated table spliced fresh, or a string
    saying why that is not safe for this file."""
    text = "\n".join(lines)
    block = tool.table_block(text)
    if block is None:
        return "the generated table's header row is not findable in the conflicted file"
    hunks = conflict_hunks(lines)
    if not hunks:
        return "the file has no conflict markers to resolve"
    start, end = table_region(lines, block, hunks)
    stray = [(a, b) for a, b in hunks if a < start or b > end]
    if stray:
        return ("a conflict hunk sits outside the generated table, in the "
                "hand-written prose — that part is a real conflict")
    return lines[:start] + tool.render_table() + lines[end:]


def load_tool(name: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), *args],
                          capture_output=True, text=True)


def unmerged(root: Path) -> dict[str, set[int]]:
    """Conflicted paths and the index stages each one has (1 base, 2 ours,
    3 theirs), from `git ls-files -u`."""
    run = git(root, "ls-files", "-u", "-z")
    out: dict[str, set[int]] = {}
    for record in run.stdout.split("\0"):
        if not record:
            continue
        meta, path = record.split("\t", 1)
        out.setdefault(path, set()).add(int(meta.split()[2]))
    return out


def command_argv(entry: dict) -> list[str]:
    """The entry's generator command as an argv for this interpreter, run at
    the repo root (script arguments become absolute paths)."""
    return [sys.executable] + [str(REPO / a) if a.endswith(".py") else a
                               for a in entry["command"]]


def deleted_by_one_side(stages: set[int]) -> bool:
    """True when exactly one side of the merge deleted a file the other
    side changed — index stages {1, 2} or {1, 3} (the base plus one
    side). The other shapes are the generator's to settle: {1} alone
    is a file both sides deleted, or renamed away (the studio bundle's
    hashed assets, when both sides rebuilt); {2} or {3} alone is one
    side's new output under a name the other side never had."""
    return stages in ({1, 2}, {1, 3})


def resolve_whole(root: Path, entry: dict, files: list[str],
                  stages: dict[str, set[int]]) -> list[str]:
    """Regenerate a whole-file entry and stage it. Returns problem lines
    (empty when resolved)."""
    for path in files:
        if deleted_by_one_side(stages[path]):
            return [f"{path}: one side of the merge deleted it — whether it "
                    "should exist is a person's call, not the generator's"]
    run = subprocess.run(command_argv(entry),
                         cwd=root, capture_output=True, text=True)
    if run.returncode != 0:
        tail = (run.stderr or run.stdout).strip().splitlines()[-3:]
        return [f"{entry['name']}: the generator failed "
                f"({entry['display']}):", *("    " + line for line in tail)]
    git(root, "add", "-A", "--", *entry["stage"])
    left = [p for p in files if p in unmerged(root)]
    if left:
        return [f"{entry['name']}: still conflicted after regenerating: "
                + ", ".join(left)]
    return []


def resolve_table(root: Path, entry: dict, path: str,
                  stages: set[int]) -> list[str]:
    """Splice a fresh table into a part-generated file and stage it."""
    if stages != {1, 2, 3}:
        return [f"{path}: not a plain both-sides-changed conflict "
                f"(stages {sorted(stages)}) — resolve it by hand"]
    file = root / path
    lines = file.read_text(encoding="utf-8").splitlines()
    result = splice_table(lines, load_tool(entry["tool"]))
    if isinstance(result, str):
        return [f"{path}: {result}"]
    file.write_text("\n".join(result) + "\n", encoding="utf-8")
    git(root, "add", "--", path)
    if path in unmerged(root):
        return [f"{path}: still conflicted after splicing the table"]
    return []


def resolve(root: Path) -> int:
    if not unmerged(root):
        print("resolve_generated: no merge conflicts in this tree — nothing to do")
        return 0

    problems: list[str] = []
    resolved: list[str] = []
    # Registry order is resolution order: an entry whose source is another
    # entry's generated file (the demo snapshots the fixture's BUILD.md)
    # sees that file already resolved when its turn comes, because the
    # conflict state is re-read for every entry.
    for entry in GENERATED:
        stages = unmerged(root)
        files = [p for p in sorted(stages) if entry_for(p) is entry]
        if not files:
            continue
        blockers = blocked_by(entry, sorted(stages))
        if blockers:
            problems.append(
                f"{entry['name']}: NOT resolved — its sources are themselves "
                "conflicted: " + ", ".join(blockers) +
                ". Resolve those by hand, then run this again.")
            continue
        if entry["kind"] == "whole":
            bad = resolve_whole(root, entry, files, stages)
        else:
            bad = [line for path in files
                   for line in resolve_table(root, entry, path, stages[path])]
        if bad:
            problems.extend(bad)
        else:
            resolved.extend(files)

    by_hand = [p for p in sorted(unmerged(root)) if entry_for(p) is None]
    for path in resolved:
        print(f"resolved by regenerating: {path}")
    for line in problems:
        print(f"resolve_generated: {line}")
    for path in by_hand:
        print(f"not generated, yours to resolve by hand: {path}")
    if problems:
        print(f"resolve_generated: {len(problems)} generated conflict(s) "
              "left unresolved — see above")
        return 1
    if resolved:
        print(f"resolve_generated: every generated conflict resolved "
              f"({len(resolved)} file(s)); no generated file was edited by hand")
    return 0


def show_list() -> int:
    print("Generated files and the command that regenerates each:")
    for entry in GENERATED:
        for pattern in entry["patterns"]:
            print(f"  {pattern}  <-  {entry.get('display') or 'the table in tools/' + entry['tool'] + '.py --write'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Resolve merge conflicts in generated files by regenerating them.")
    ap.add_argument("--list", action="store_true",
                    help="print the generated-file registry instead of resolving")
    args = ap.parse_args(argv)
    if args.list:
        return show_list()
    top = git(REPO, "rev-parse", "--show-toplevel")
    if top.returncode != 0:
        print("resolve_generated: not inside a git working tree")
        return 1
    return resolve(Path(top.stdout.strip()))


if __name__ == "__main__":
    sys.exit(main())
