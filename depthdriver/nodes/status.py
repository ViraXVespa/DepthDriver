"""The three-way status read behind `dd nodes status`: what each
workflow declares, what the registry pins, what is installed under
the host's ComfyUI `custom_nodes/` — and where the three disagree,
each disagreement a named problem on the report's face.
"""
from __future__ import annotations

from pathlib import Path

from depthdriver.nodes.registry import run_command


def _git_rev(folder: Path, runner) -> str | None:
    code, out = runner(["git", "-C", str(folder), "rev-parse", "HEAD"])
    return out.splitlines()[0].strip() if code == 0 and out.strip() else None


def _git_remote(folder: Path, runner) -> str | None:
    code, out = runner(["git", "-C", str(folder), "remote", "get-url", "origin"])
    return out.splitlines()[0].strip() if code == 0 and out.strip() else None


def installed_packs(custom_nodes: Path, runner=run_command) -> dict[str, dict]:
    """The folders under custom_nodes/: {folder name: {rev, remote}}.
    rev is None when the folder is not a git checkout — installed, but
    its rev cannot be read, which the report names rather than guesses."""
    out: dict[str, dict] = {}
    if not custom_nodes.is_dir():
        return out
    for folder in sorted(custom_nodes.iterdir(), key=lambda p: p.name):
        if folder.is_dir() and not folder.name.startswith("."):
            out[folder.name] = {"rev": _git_rev(folder, runner),
                                "remote": _git_remote(folder, runner)}
    return out


def status_rows(registry: dict[str, dict], declared: dict[str, dict],
                installed: dict[str, dict] | None) -> list[dict]:
    """One row per pack any source names, with its problems in plain
    words. `installed` is None when no ComfyUI root is named on this
    machine: the installed column then reads as not read, which is a
    note, not a disagreement — the declared/pinned half still reports."""
    rows: list[dict] = []
    names = sorted(set(registry) | set(declared) | set(installed or {}))
    for name in names:
        reg = registry.get(name)
        dec = declared.get(name)
        got = (installed or {}).get(name)
        row: dict = {"pack": name, "registry": reg, "declared": dec,
                     "installed": got, "installed_read": installed is not None,
                     "problems": [], "notes": []}
        pin = reg["rev"] if reg else None
        if reg is None and dec is not None:
            row["problems"].append(
                f"declared by workflow(s) {', '.join(dec['workflows'])} in the catalog "
                "but missing from nodes/packs.yaml — the registry is the shared pin; add it there")
        if dec is None and reg is not None:
            row["problems"].append(
                "pinned in the registry but no workflow's catalog entry declares it — "
                "declare it where it is used, or take it out of the registry")
        if reg is not None and dec is not None:
            if dec["pin_conflict"] is not None:
                key, first, second, wid = dec["pin_conflict"]
                row["problems"].append(
                    f"the catalog pins it two ways — {key} {first!r} and {second!r} "
                    f"(workflow {wid}) — one pin must win")
            for key, words in (("repo", "repo"), ("license", "license"), ("rev", "pinned rev")):
                if dec[key] is not None and reg[key] != dec[key]:
                    row["problems"].append(
                        f"the catalog's {words} is {dec[key]!r} but the registry's is "
                        f"{reg[key]!r} — the registry is the shared pin; make them agree")
            if sorted(reg["workflows"]) != sorted(dec["workflows"]):
                row["problems"].append(
                    f"the registry says it is used by {', '.join(sorted(reg['workflows'])) or 'no workflow'} "
                    f"but the catalog declares it for {', '.join(sorted(dec['workflows']))}")
        if reg is not None and reg["rev"] is None and not reg["path"]:
            row["problems"].append(
                "the registry records no pinned rev for it and it does not ship with "
                "DepthDriver — it cannot be installed until a rev is pinned")
        if installed is None:
            row["notes"].append("installed state not read — the host file names no ComfyUI root")
        elif reg is not None and reg["path"]:
            if got is None:
                row["problems"].append(
                    f"not installed — it ships with DepthDriver in {reg['path']}; "
                    "`dd nodes install` copies it into custom_nodes/")
            else:
                row["notes"].append(
                    f"ships with DepthDriver ({reg['path']}); the copy in custom_nodes/ is the install")
        elif got is None:
            if reg is not None or dec is not None:
                row["problems"].append("not installed in custom_nodes/")
        elif reg is None and dec is None:
            row["problems"].append(
                "installed in custom_nodes/ but neither declared in the catalog nor "
                "pinned in the registry — DepthDriver does not know this pack")
        elif pin is not None:
            if got["rev"] is None:
                row["problems"].append(
                    "installed, but its rev cannot be read — the folder in custom_nodes/ "
                    "is not a git checkout, so it cannot be compared with the pin")
            elif got["rev"] != pin:
                row["problems"].append(
                    f"installed at rev {got['rev']} but the pin is {pin} — "
                    "`dd nodes install` moves the checkout to the pinned rev")
        rows.append(row)
    return rows


def render_status(rows: list[dict], custom_nodes: Path | None) -> str:
    """The status report as printed: one block per pack, disagreements
    on the report's face, and the tally at the end."""
    lines = ["Node packs — declared (the workflows catalog) vs pinned "
             "(nodes/packs.yaml) vs installed (custom_nodes/)"]
    if custom_nodes is None:
        lines.append("Installed state: not read — the host file names no ComfyUI root "
                     "(set [comfy] root in the host file, or run `dd setup`).")
    else:
        lines.append(f"Installed state: read from {custom_nodes}")
    disagreements = 0
    for row in rows:
        reg, dec = row["registry"], row["declared"]
        source = reg or dec or {}
        used_by = (reg or dec)["workflows"] if (reg or dec) else []
        lines.append("")
        lines.append(f"{row['pack']}" + (f" — used by {', '.join(used_by)}" if used_by else ""))
        if source.get("repo"):
            lines.append(f"  repo: {source['repo']}")
        if source.get("license"):
            lines.append(f"  license: {source['license']}")
        if source.get("platform"):
            lines.append(f"  platform: {source['platform']} only")
        if reg is not None:
            lines.append(f"  pinned: {reg['rev'] or 'no rev pinned'}"
                         + (f" (ships in {reg['path']})" if reg["path"] else ""))
        if row["installed"] is not None:
            lines.append(f"  installed: rev {row['installed']['rev'] or 'not readable (not a git checkout)'}")
        elif row["installed_read"]:
            lines.append("  installed: no")
        for note in row["notes"]:
            lines.append(f"  note: {note}")
        for problem in row["problems"]:
            disagreements += 1
            lines.append(f"  DISAGREE: {problem}")
    lines.append("")
    lines.append("Everything agrees" if not disagreements else
                 f"{disagreements} disagreement(s) — each is named above")
    return "\n".join(lines)
