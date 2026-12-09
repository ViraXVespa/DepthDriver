#!/usr/bin/env python3
"""Build the studio SPA, or check that its committed bundle is current.

    python tools/build_app.py           build dist/ in place
    python tools/build_app.py --check   rebuild into a temp dir and diff

The build story (SPA design §3, issue #714; step 0 is #757): Node.js and
npm run on the VM only — never on the laptop. A worker finishing an SPA
surface runs this, and the finished bundle (depthdriver/studio/app/dist/)
is committed to the repo alongside the source, so the laptop's ordinary
deploy pull carries it like any other file. The --check mode is the
freshness guard: it rebuilds from the committed source and fails, naming
the differing files, when the committed bundle is not what the source
produces. tools/check_pr.py runs it whenever a change touches the app.

The build is byte-deterministic (same source + locked dependencies in,
same bundle out — the app's theme.css keeps the bundle itself out of
Tailwind's content scan, which is what makes that true), so a diff is
always a stale bundle, never build weather.
"""
from __future__ import annotations

import argparse
import filecmp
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


def ensure_deps(npm: str) -> int:
    """Install the locked dependencies when node_modules is absent
    (npm ci installs exactly what package-lock.json pins)."""
    if (APP / "node_modules").is_dir():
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
        print("Rebuild with `python tools/build_app.py` and commit the result.",
              file=sys.stderr)
        return 1
    print("build_app: the committed studio app bundle is current")
    return 0


if __name__ == "__main__":
    sys.exit(main())
