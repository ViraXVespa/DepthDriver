#!/usr/bin/env python3
"""The PR-path checks, exactly as CI runs them on a pull request.

    python tools/check_pr.py [--base REF] [--full] [--e2e]

--base REF  diff base for the affected tests (default: merge-base with origin/main)
--full      run the whole unit suite instead of the affected tests (what CI
            runs on a push to main)
--e2e       also run the two e2e suites locally, when this change needs them

Runs the affected unit tests plus the always-run cross-cutting set
(tools/affected_tests.py ALWAYS_RUN: the tests whose verdict depends on the
tree as a whole, which the import-based selection cannot be trusted to
pick), or the full suite with --full, plus the fast
cross-cutting guards that are never skipped: release check, generated lists,
hardware profiles, the VRAM-figure guard, the docs guards (workflow notes,
model license rows, starter-type counts, the workflow title table, the
telemetry event list), the generated CLI table and the
generated MCP tool inventory, the studio app bundle's freshness when the
change touches the app (tools/build_app.py --check), dd check on the
fake game and a fresh dd
init, and the wheel build + install smoke. Stops at the first failing step.

The e2e suites are opt-in locally: they run here only with --e2e, as the
last steps, and only when the change needs them (the studio or the e2e run
itself changed). Without --e2e they never run locally; when the change
needs them the script says so in plain words at the end instead of staying
silent. CI's own gate is unchanged (tools/affected_tests.py --e2e-needed
is the same gate CI uses): CI runs the e2e jobs on a PR exactly when this
script says they are needed.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import affected_tests  # noqa: E402

VENV = sys.executable


def run(cmd: list[str], *, env: dict[str, str] | None = None) -> int:
    print("+ " + " ".join(str(c) for c in cmd), flush=True)
    full_env = dict(os.environ)
    if env:
        full_env.update(env)
    return subprocess.run(cmd, cwd=REPO, env=full_env).returncode


def wheel_smoke(tmp: Path) -> int:
    """Build the wheel, install it in a fresh venv, and run the same smoke
    commands CI runs. A package the wheel does not ship fails here, not in CI."""
    if run([VENV, "-m", "pip", "install", "-q", "build"]):
        return 1
    wheel = tmp / "wheel"
    if run([VENV, "-m", "build", "--wheel", "--outdir", str(wheel)]):
        return 1
    venv = tmp / "venv"
    if run([VENV, "-m", "venv", str(venv)]):
        return 1
    pip = str(venv / "bin" / "pip")
    dd = str(venv / "bin" / "dd")
    whl = next(wheel.glob("*.whl"))
    if run([pip, "install", str(whl)]):
        return 1
    for cmd in ([dd, "check", "--game", "tests/fixtures/minigame"],
                [dd, "img", "--help"], [dd, "img", "find", "--help"],
                [dd, "clip", "--help"], [dd, "mesh", "--help"], [dd, "ops", "--help"],
                [dd, "ops", "list"], [dd, "ops", "presets"],
                [dd, "run", "still", "--game", "tests/fixtures/minigame", "--type", "coin",
                 "--step", "art", "--workflow", "qwen-int8", "--dry-run"]):
        if run(cmd):
            return 1
    return 0


E2E_NOTICE = ("check_pr: e2e: needed for this change but not run — "
              "pass --e2e to run it locally, or CI will run it")


def plan_e2e(files: list[str], want_e2e: bool, starter: Path, host: Path
             ) -> tuple[list[tuple[str, list[str], dict[str, str] | None]], str | None]:
    """The local e2e steps for this change, and a notice to print instead.

    E2e runs locally only when it is both needed (the studio or the e2e run
    itself changed) and asked for (--e2e). Needed but not asked for is never
    a silent skip: the caller prints the returned notice. Not needed means
    no steps and no notice, whatever was asked for."""
    if not affected_tests.e2e_needed(files):
        return [], None
    if not want_e2e:
        return [], E2E_NOTICE
    steps: list[tuple[str, list[str], dict[str, str] | None]] = [
        ("e2e, practice mode, fake game",
         [VENV, "tests/e2e/e2e.py", "--shots", "e2e-shots/minigame"], None),
        ("e2e starter game, from a fresh dd init",
         [VENV, "dd.py", "init", str(starter), "--name", "Starter"],
         {"DD_HOST_FILE": str(host)}),
        ("e2e, practice mode, starter types",
         [VENV, "tests/e2e/e2e.py", "--game", str(starter), "--shots", "e2e-shots/starter"], None),
    ]
    return steps, None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="PR-path checks, as CI runs them.")
    ap.add_argument("--base", default=None, help="diff base (default: merge-base with origin/main)")
    ap.add_argument("--full", action="store_true", help="run the whole unit suite, not the affected tests")
    ap.add_argument("--e2e", action="store_true",
                    help="also run the e2e suites locally, when this change needs them")
    args = ap.parse_args(argv)
    try:
        files = affected_tests.changed_files(args.base)
    except RuntimeError as exc:
        print(f"check_pr: {exc}", file=sys.stderr)
        return 2
    modules = affected_tests.all_test_modules() if args.full else affected_tests.pr_modules(files)
    steps: list[tuple[str, list[str], dict[str, str] | None]] = []
    if modules:
        steps.append((f"unit tests ({'full suite' if args.full else 'affected + always-run cross-cutting'})",
                      [VENV, "-m", "unittest", *(["discover", "-s", "tests/unit", "-t", "."]
                                                 if args.full else sorted(modules)), "-v"], None))
    else:
        print("check_pr: no unit tests touch this change; skipping the unit step")
    steps.append(("release check", [VENV, "tools/release_check.py"], None))
    steps.append(("roadmap is current (GameRight check on design/roadmap.yaml)",
                  [VENV, "tools/roadmap_check.py"], None))
    steps.append(("generated game list is current",
                  [VENV, "dd.py", "build-list", "--game", "tests/fixtures/minigame", "--check"], None))
    steps.append(("hardware profiles are valid", [VENV, "dd.py", "profiles", "--check"], None))
    steps.append(("VRAM figures agree with the catalog", [VENV, "tools/vram_check.py"], None))
    steps.append(("docs copies agree with their sources", [VENV, "tools/docs_check.py"], None))
    steps.append(("CLI reference matches the parser", [VENV, "tools/cli_doc.py"], None))
    steps.append(("MCP doc inventory matches the registry", [VENV, "tools/mcp_doc.py"], None))
    steps.append(("showcase page is current", [VENV, "tools/build_showcase.py"], None))
    if any(f.startswith("depthdriver/studio/app/") or f == "tools/build_app.py" for f in files):
        # The SPA freshness guard (SPA design §3.2): the committed bundle
        # must be what the committed source builds. Only for changes that
        # touch the app — Node is a VM-side build tool, and unrelated PRs
        # never pay for it.
        steps.append(("studio app bundle is current", [VENV, "tools/build_app.py", "--check"], None))
    steps.append(("dd check on the fake game", [VENV, "dd.py", "check", "--game", "tests/fixtures/minigame"], None))
    with tempfile.TemporaryDirectory(prefix="dd-check-pr-") as tmp:
        tmp_path = Path(tmp)
        host = tmp_path / "host.toml"
        newgame = tmp_path / "newgame"
        steps.append(("dd check on a fresh dd init",
                      [VENV, "dd.py", "init", str(newgame), "--name", "CI Game"],
                      {"DD_HOST_FILE": str(host)}))
        steps.append(("dd check on the fresh game",
                      [VENV, "dd.py", "check", "--game", str(newgame)], None))
        steps.append(("build-list on the fresh game",
                      [VENV, "dd.py", "build-list", "--game", str(newgame), "--check"], None))
        for name, cmd, env in steps:
            print(f"== {name}", flush=True)
            if run(cmd, env=env):
                print(f"check_pr: FAILED at: {name}")
                return 1
        print("== wheel build + install smoke", flush=True)
        if wheel_smoke(tmp_path):
            print("check_pr: FAILED at: wheel build + install smoke")
            return 1
        e2e_steps, e2e_notice = plan_e2e(files, args.e2e,
                                         tmp_path / "starter", tmp_path / "starter-host.toml")
        for name, cmd, env in e2e_steps:
            print(f"== {name}", flush=True)
            if run(cmd, env=env):
                print(f"check_pr: FAILED at: {name}")
                return 1
    needed = affected_tests.e2e_needed(files)
    print(f"check_pr: OK — e2e needed on this change: {'yes' if needed else 'no'}")
    if e2e_notice:
        print(e2e_notice)
    return 0


if __name__ == "__main__":
    sys.exit(main())
