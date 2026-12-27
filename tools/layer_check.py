#!/usr/bin/env python3
"""Fail when a package import faces the wrong way (issue #1795).

The layering the Author ruled on 2026-12-26 (issue #1786): the
store is just a database; the Studio is the product layer; every
consumer reaches the store only through the Studio; the machinery
is what the Studio drives. The layer table stands in the code
map's Layers section — in the map's authored source,
design/code-map-rows.md, since the publish form split the map
(issue #2937): the rows are the committed source and the map
itself (design/code-map.md) is the render, standing unversioned
where a materialization stands. This check reads the source;
a tree carrying no rows file reads its map as it always has.
The Layers section maps each system to a
layer, the two straddling systems placed module by module in
its named-assignment list, the handler modules named. This
check walks every import in depthdriver/ (module- and
function-level, via ast) and judges the pairs in five classes:
consumer->store (a consumer surface importing the store
directly), machinery->store (machinery importing the store
directly, where the route is the Studio's operations — #2874's
ruled exceptions stand named in the baseline), store->studio
(the store importing the Studio; its baseline is empty — the
direction stands at zero), store->machinery (the store reaching
into the machinery; baselined, shrink-only — #1794's debt), and
machinery->handler (machinery importing a consumer surface's
handler module: cli.main, mcp.server, data.cli). The foundation
row (issue #1794) is judged the other way: any layer may import
a foundation module — the record grammar both sides speak — and
a foundation module importing a layered module (store, machinery,
studio or consumer) is a violation in its own classes
(foundation->store and its siblings); the baseline carries none.

Known pairs stand in design/layer-baseline.json, which may only
shrink (the file-cap pattern): a standing pair outside it fails,
an entry with no standing pair fails, and against the merge base
a gained entry fails — a new pair is landed by routing it, never
by baselining it; an exception is a ruling on its issue first.

Run by tools/check_pr.py's guards; by hand:
`python tools/layer_check.py [--base REF] [--root DIR]`.
"""
from __future__ import annotations

import argparse
import ast
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BASELINE = "design/layer-baseline.json"
CODE_MAP = "design/code-map.md"
CODE_MAP_ROWS = "design/code-map-rows.md"
CLASSES = {("consumer", "store"): "consumer->store",
           ("machinery", "store"): "machinery->store",
           ("store", "studio"): "store->studio",
           ("store", "machinery"): "store->machinery",
           ("foundation", "store"): "foundation->store",
           ("foundation", "machinery"): "foundation->machinery",
           ("foundation", "studio"): "foundation->studio",
           ("foundation", "consumer"): "foundation->consumer"}


def module_name(root: Path, path: Path) -> str:
    parts = list(path.relative_to(root).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def read_tables(root: Path):
    """(file->system, system->layer, module->layer, handlers,
    named systems) from the code map's authored rows
    (design/code-map-rows.md where it stands, else the map)."""
    systems, sys_layer, named = {}, {}, {}
    handlers, named_systems = set(), set()
    section = table = None
    source = root / CODE_MAP_ROWS
    if not source.is_file():
        source = root / CODE_MAP
    for line in source.read_text("utf-8").splitlines():
        if line.startswith("## "):
            section, table = line[3:].strip(), None
            continue
        if not line.startswith("|"):
            if section == "Layers" and line.startswith("- "):
                # list form, not tables: the roadmap judge's scan
                # takes any table in this file for system rows
                kind, _, rest = line[2:].partition(": ")
                name, _, tail = rest.partition(" — Layer: ")
                if kind == "System":
                    sys_layer[name] = tail
                    if "named" in tail:
                        named_systems.add(name)
                elif kind == "Module":
                    named[name] = tail.split()[0]
                elif kind == "Handler":
                    handlers.add(name)
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells[0] in ("System", "Module", "Handler module"):
            table = cells[0]
            continue
        if set(cells[0]) <= {"-", " "}:
            continue
        if table == "System":
            here = ""
            for tok in cells[1].replace("`", " ").split():
                if not tok.endswith((".py", ".gd")):
                    continue
                if "/" in tok:
                    here = tok.rpartition("/")[0]
                elif here:
                    tok = f"{here}/{tok}"
                if tok.endswith(".py"):
                    systems[tok] = cells[0]
    return systems, sys_layer, named, handlers, named_systems


def layers(root: Path, modules: dict[str, Path]):
    systems, sys_layer, named, handlers, named_systems = read_tables(root)
    out, problems = {}, []
    for mod, path in modules.items():
        rel = path.relative_to(root).as_posix()
        system = systems.get(rel)
        if system is None:
            problems.append(f"{mod}: no code-map system covers {rel}")
        elif mod in named:
            out[mod] = named[mod]
        elif system in named_systems:
            problems.append(f"{mod}: {system} places its modules by "
                            f"named assignment and does not name this one")
        elif system in sys_layer:
            out[mod] = sys_layer[system].split()[0]
        else:
            problems.append(f"{mod}: no layer for system {system}")
    return out, handlers, problems


def imports_of(path: Path, mod: str):
    """Import groups (target, names): a from-import's names are
    its submodule candidates; a plain import's group is bare."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    pkg = mod.split(".") if path.name == "__init__.py" \
        else mod.split(".")[:-1]
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out += [(a.name, ()) for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = pkg[: len(pkg) - node.level + 1]
                target = ".".join(base + (node.module.split(".")
                                          if node.module else []))
            else:
                target = node.module or ""
            if target:
                out.append((target, tuple(a.name for a in node.names)))
    return out


def scan(root: Path):
    modules = {module_name(root, p): p
               for p in sorted((root / "depthdriver").rglob("*.py"))}
    layer, handlers, problems = layers(root, modules)

    def longest(cand: str) -> str:
        t = cand
        while t not in modules and t not in ("", "depthdriver"):
            t = t.rpartition(".")[0]
        return t

    edges = set()
    for mod, path in modules.items():
        targets = set()
        for target, names in imports_of(path, mod):
            # a from-import edges to the submodules its names
            # resolve to, not to the bare package they came from
            subs = {t for n in names
                    if (t := longest(f"{target}.{n}")) in modules
                    and t != target}
            t = longest(target)
            targets |= subs if subs else ({t} if t in modules else set())
        for t in targets:
            if t == mod or t == "depthdriver":
                continue
            la, lb = layer.get(mod), layer.get(t)
            if la is None or lb is None:
                continue
            cls = CLASSES.get((la, lb))
            if (la, lb) == ("machinery", "consumer") and t in handlers:
                cls = "machinery->handler"
            if cls:
                edges.add((mod, t, cls))
    return edges, problems


def read_baseline(text: str) -> set[tuple[str, str, str]]:
    return {(e["from"], e["to"], e["class"])
            for e in json.loads(text)["entries"]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=None,
                    help="diff base (default: merge-base, origin/main)")
    ap.add_argument("--root", type=Path, default=REPO)
    args = ap.parse_args(argv)
    root = args.root
    edges, fails = scan(root)
    standing = root / BASELINE
    if not standing.exists():
        print(f"layer_check: {BASELINE} does not stand — the baseline "
              f"is part of the guard (#1795)", file=sys.stderr)
        return 1
    baseline = read_baseline(standing.read_text("utf-8"))
    for pairs, words in (
            (edges - baseline, "stands outside the baseline — route it "
             "the design's way (the store is reached through the Studio), "
             "or carry its exception's ruling on its issue first"),
            (baseline - edges, "is a baseline entry with no standing "
             "import — remove it in the change that removed the edge")):
        for a, b, c in sorted(pairs):
            fails.append(f"{c}: {a} -> {b} {words}")
    base = args.base
    if base is None:
        r = subprocess.run(["git", "merge-base", "origin/main", "HEAD"],
                           cwd=root, capture_output=True, text=True)
        base = r.stdout.strip() if r.returncode == 0 else None
        if not base:
            print("layer_check: no merge-base with origin/main (fetch "
                  "it, or pass --base REF)", file=sys.stderr)
            return 2
    r = subprocess.run(["git", "show", f"{base}:{BASELINE}"],
                       cwd=root, capture_output=True, text=True)
    if r.returncode == 0:
        for a, b, c in sorted(baseline - read_baseline(r.stdout)):
            fails.append(f"{c}: {a} -> {b} is a new baseline entry — the "
                         f"baseline only shrinks; land the pair by routing "
                         f"it, not by baselining it")
    if fails:
        print(f"layer_check: FAIL ({len(fails)})")
        for f in fails:
            print(f"  {f}")
        return 1
    print(f"layer_check: PASS — {len(edges)} baselined pairs, no gain "
          f"against {base[:9]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
