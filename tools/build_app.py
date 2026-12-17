#!/usr/bin/env python3
"""Build the studio SPA, or check that its committed bundle is current.

    python tools/build_app.py           build dist/ in place
    python tools/build_app.py --check   rebuild into a temp dir and diff

The build story (SPA design §3, issue #714; step 0 is #757): Node.js and
npm run on the VM only — never on the laptop. A worker finishing an SPA
surface commits the source only: the finished bundle
(depthdriver/studio/app/dist/) is machine-carried (issue #2107), so the
laptop's ordinary deploy pull still carries it like any other file, but
no app change carries it by hand. After a source change lands, the
landing worker runs this on the landed main and lands the rebuilt bundle
as its own carry pull request; tools/app_bundle_check.py judges the pull
requests (a change mixing bundle and other content is refused, a carry
is judged byte-exact against the build, a sources-only change passes
with the owed carry printed). The --check mode is the freshness read:
it rebuilds from the committed source and fails, naming the differing
files, when the committed bundle is not what the source produces — the
read the landed tree gets from .github/workflows/app-bundle.yml, and
the build the carry judgement runs.

The build is byte-deterministic (same source + locked dependencies in,
same bundle out — the app's theme.css keeps the bundle itself out of
Tailwind's content scan, which is what makes that true), so a diff is
always a stale bundle, never build weather.

The committed bundle stays (issue #1209: the laptop deploy pull and
the wheel carry it, and Node never runs on the laptop), but it is a
generated file under the repo's merge-driver regime (.gitattributes,
tools/resolve_generated.py): merges never text-merge it, and a merge
that stops on it is finished by regenerating the bundle from the
merged sources — the same treatment the Pages demo already had.
"""
from __future__ import annotations

import argparse
import filecmp
import json
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
APP = REPO / "depthdriver" / "studio" / "app"
DIST = APP / "dist"


def run(cmd: list[str], cwd: Path) -> int:
    print("+ " + " ".join(cmd), flush=True)
    return subprocess.run(cmd, cwd=cwd).returncode


def need_node() -> str | None:
    """The npm executable, or None when this machine has no Node — with
    the plain-words reason the caller prints. Node is a build-time tool
    that lives on the VM; the laptop never runs it (SPA design §3.4)."""
    npm = shutil.which("npm")
    if npm is None:
        print("build_app: Node.js and npm are needed to build the studio app; "
              "they run on the VM, never on the laptop.", file=sys.stderr)
    return npm


def _machine() -> tuple[str, str]:
    """This machine's (os, cpu) in npm's lockfile vocabulary."""
    os_name = sys.platform
    if os_name.startswith("freebsd"):
        os_name = "freebsd"
    elif os_name in ("win32", "cygwin"):
        os_name = "win32"
    cpu = platform.machine().lower()
    cpu = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64"}.get(cpu, cpu)
    return os_name, cpu


def _allowed(values: list[str] | None, mine: str) -> bool:
    """npm's os/cpu rule for one lockfile entry: a !-value bars its own
    value, and when positive values are listed, only they are allowed."""
    if not values:
        return True
    barred = {v[1:] for v in values if v.startswith("!")}
    allowed = {v for v in values if not v.startswith("!")}
    return mine not in barred and (not allowed or mine in allowed)


def _for_this_machine(entry: dict, machine: tuple[str, str]) -> bool:
    os_name, cpu = machine
    return _allowed(entry.get("os"), os_name) and _allowed(entry.get("cpu"), cpu)


def deps_current(app: Path, machine: tuple[str, str] | None = None) -> bool:
    """True when node_modules is the install package-lock.json describes.

    npm records what it actually installed in
    node_modules/.package-lock.json. The record proves the install when
    every recorded package matches the committed lockfile's entry for it
    exactly, and every package the lockfile holds for this machine is
    recorded — an install made from an older lockfile fails one side or
    the other (a drifted version, a package since added or removed).
    Packages the lockfile holds only for other machines (the platform
    bindings) are never installed here, so they are not owed. A missing
    or unreadable record proves nothing and reads as stale: the failure
    direction is a reinstall, never a trusted stale tree.
    """
    try:
        lock = json.loads((app / "package-lock.json").read_text(encoding="utf-8"))
        record = json.loads(
            (app / "node_modules" / ".package-lock.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    locked: dict = lock.get("packages", {})
    installed: dict = record.get("packages", {})
    for path, entry in installed.items():
        if locked.get(path) != entry:
            return False
    machine = machine or _machine()
    for path, entry in locked.items():
        if path and path not in installed and _for_this_machine(entry, machine):
            return False
    return True


def ensure_deps(npm: str) -> int:
    """Install the locked dependencies unless node_modules already is
    that install (npm ci installs exactly what package-lock.json pins;
    deps_current is the cheap proof, so a current tree is not
    reinstalled on every run)."""
    if deps_current(APP):
        return 0
    return run([npm, "ci", "--no-audit", "--no-fund"], APP)


def diff_trees(built: Path, committed: Path) -> list[str]:
    """Names of files that differ, are missing, or are extra — the
    bundle's whole story in one list, paths relative to dist/."""
    def files(root: Path) -> dict[str, Path]:
        return {str(p.relative_to(root)): p for p in sorted(root.rglob("*")) if p.is_file()}
    a, b = files(built), files(committed)
    out = []
    for name in sorted(a.keys() | b.keys()):
        if name not in a:
            out.append(f"{name} (committed but the build does not produce it)")
        elif name not in b:
            out.append(f"{name} (built but not committed)")
        elif not filecmp.cmp(a[name], b[name], shallow=False):
            out.append(f"{name} (differs)")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build the studio SPA / check its bundle is current.")
    ap.add_argument("--check", action="store_true",
                    help="rebuild into a temp dir and fail if the committed dist/ differs")
    args = ap.parse_args(argv)
    npm = need_node()
    if npm is None:
        return 2
    if ensure_deps(npm):
        print("build_app: npm ci failed", file=sys.stderr)
        return 1
    if not args.check:
        return run([npm, "run", "build"], APP)
    if run([npm, "exec", "--", "tsc", "--noEmit"], APP):
        print("build_app: the app source does not type-check", file=sys.stderr)
        return 1
    with tempfile.TemporaryDirectory(prefix="dd-app-check-") as tmp:
        out = Path(tmp) / "dist"
        if run([npm, "exec", "--", "vite", "build", "--outDir", str(out)], APP):
            print("build_app: the app build failed", file=sys.stderr)
            return 1
        stale = diff_trees(out, DIST)
    if stale:
        print("build_app: the committed studio app bundle is stale — "
              "the build from the committed source differs:", file=sys.stderr)
        for name in stale:
            print(f"  {name}", file=sys.stderr)
        print("Rebuild with `python tools/build_app.py` and land the result "
              "as its own bundle-carry pull request.",
              file=sys.stderr)
        return 1
    print("build_app: the committed studio app bundle is current")
    return 0


if __name__ == "__main__":
    sys.exit(main())
