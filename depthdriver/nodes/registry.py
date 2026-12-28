"""The shared node-pack registry: packs.yaml, read and judged.

The registry ships inside this package (depthdriver/nodes/packs.yaml)
rather than at the repo root: an installed dd reads the same one file
a checkout does, so `dd check`'s judgment of it holds in both.

Each pack is listed once — repo, license as a recorded field, pinned
rev, the workflows that use it — so two workflows cannot pin the same
pack differently without a visible decision. `registry_problems` is
the machine-independent judgment: the registry's own shape (through
schemas/node-packs.schema.json) and its agreement with the catalog's
`nodes:` declarations. `dd check` runs it too; what a machine has
installed is a different question, answered by the status read.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

from depthdriver import yamlio
from depthdriver import shipcatalog as catalog


class NodesError(Exception):
    """A plain-words refusal: the registry cannot be read, or the
    install cannot be planned as asked."""


def run_command(cmd: list[str]) -> tuple[int, str]:
    """The one subprocess seam: (exit code, combined output). Tests
    pass their own runner, so no test clones or checks out for real."""
    done = subprocess.run(cmd, capture_output=True, text=True)
    return done.returncode, (done.stdout + done.stderr).strip()


def registry_path() -> Path:
    return Path(__file__).resolve().parent / "packs.yaml"


def load_registry(path: Path | None = None) -> dict[str, dict]:
    """The registry as {pack name: entry}, entries normalized to the
    full field set (pack, repo, license, rev, path, platform, note,
    workflows). Raises NodesError when the file cannot be read or an
    entry names no pack — a registry that cannot be read is not a
    registry a report can be built on."""
    path = registry_path() if path is None else path
    try:
        doc = yamlio.load(path)
    except (OSError, ValueError) as exc:
        raise NodesError(f"the node pack registry cannot be read: {path}: {exc}") from None
    if not isinstance(doc, dict) or not isinstance(doc.get("packs"), list):
        raise NodesError(f"the node pack registry {path} has no packs list — "
                         "it does not read as a dd.node-packs/1 file")
    out: dict[str, dict] = {}
    for entry in doc["packs"]:
        if not isinstance(entry, dict) or not entry.get("pack"):
            raise NodesError(f"the node pack registry {path} has an entry with no pack name")
        name = str(entry["pack"])
        if name in out:
            raise NodesError(f"the node pack registry {path} lists {name} twice — "
                             "each pack is listed once")
        out[name] = {
            "pack": name,
            "repo": entry.get("repo"),
            "license": entry.get("license"),
            "rev": entry.get("rev"),
            "path": entry.get("path"),
            "platform": entry.get("platform"),
            "note": entry.get("note"),
            "workflows": [str(w) for w in entry.get("workflows") or []],
        }
    return out


def declared_packs() -> dict[str, dict]:
    """The catalog's declarations merged per pack: {pack name: entry}
    with the workflows that declare it. Two workflows pinning one pack
    differently is recorded on the entry (`pin_conflict`) rather than
    silently merged — the registry exists to make that a decision."""
    out: dict[str, dict] = {}
    for w in catalog.workflows():
        for pack in catalog.node_packs(w):
            name = pack.get("pack")
            if not name:
                continue  # a bare class entry declares a class, not a pack
            row = out.setdefault(str(name), {
                "pack": str(name), "repo": None, "license": None, "rev": None,
                "path": None, "platform": None, "workflows": [], "pin_conflict": None})
            row["workflows"].append(w["id"])
            for key in ("repo", "license", "rev", "path", "platform"):
                value = pack.get(key)
                if value is None:
                    continue
                if row[key] is not None and row[key] != value and row["pin_conflict"] is None:
                    row["pin_conflict"] = (key, row[key], value, w["id"])
                row[key] = value if row[key] is None else row[key]
    return out


def registry_problems(path: Path | None = None) -> list[str]:
    """The registry judged on its own and against the catalog — the
    machine-independent half of the status read, shared with
    `dd check`. Install state is not judged here: what a machine has
    installed is its own business, named by `dd nodes status`."""
    path = registry_path() if path is None else path
    try:
        doc = yamlio.load(path)
    except (OSError, ValueError) as exc:
        return [f"node pack registry: cannot be read: {exc}"]
    from depthdriver.config.schema import validate

    problems = [f"node pack registry: {p}"
                for p in validate(doc, "node-packs", "node pack registry")]
    if problems:
        return problems
    try:
        registry = load_registry(path)
    except NodesError as exc:
        return [f"node pack registry: {exc}"]
    declared = declared_packs()
    for name, entry in sorted(registry.items()):
        if name not in declared:
            problems.append(f"node pack {name}: pinned in nodes/packs.yaml "
                            f"(used by {', '.join(entry['workflows']) or 'no workflow'}) "
                            "but no workflow's catalog entry declares it — declare it "
                            "where it is used, or take it out of the registry")
            continue
        want = declared[name]
        if want["pin_conflict"] is not None:
            key, first, second, wid = want["pin_conflict"]
            problems.append(f"node pack {name}: the catalog pins it two ways — {key} "
                            f"{first!r} and {second!r} (workflow {wid}) — one pin must win")
        for key, words in (("repo", "repo"), ("license", "license"), ("rev", "pinned rev")):
            if want[key] is not None and entry[key] != want[key]:
                problems.append(f"node pack {name}: the catalog's {words} is {want[key]!r} "
                                f"but the registry's is {entry[key]!r} — the registry is "
                                "the shared pin; make them agree")
        if sorted(entry["workflows"]) != sorted(want["workflows"]):
            problems.append(f"node pack {name}: the registry says it is used by "
                            f"{', '.join(sorted(entry['workflows'])) or 'no workflow'} but the "
                            f"catalog declares it for {', '.join(sorted(want['workflows']))}")
    for name, want in sorted(declared.items()):
        if name not in registry:
            problems.append(f"node pack {name}: declared by workflow(s) "
                            f"{', '.join(want['workflows'])} in the catalog but missing "
                            "from nodes/packs.yaml — the registry is the shared pin; add it there")
    return problems
