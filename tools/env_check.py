#!/usr/bin/env python3
"""Is this machine ready for DepthDriver work? One command, plain words.

    python tools/env_check.py

Agent briefs used to teach the same setup facts by hand — run Python through
the repo venv (the system Python has no Playwright), work in your own git
worktree and never in the shared checkout, where Godot lives for game-side
tools, whether gh is signed in — and when one was wrong the failure surfaced
late and sideways: a missing Playwright import, a commit in the wrong tree.
This check reports each fact as found or missing, with the fix for every
failure. It only reports; it never installs, creates or repairs anything.

Two groups of facts:

- Required — the run stops being green while any of these fails: the repo
  venv and its Python, this interpreter being that venv Python, Playwright
  and its downloaded Chromium in the venv, git, gh signed in, the current
  directory being a linked worktree of this repo (not the shared checkout),
  and the shared checkout carrying no uncommitted changes.
- Optional — reported, never counted against the verdict: Godot (only the
  game-side tools need it, and only on a machine that does that work) and
  the live-proof queue tool (only needed to run proof jobs on the
  reference PC).

The script is stdlib-only and runs under any Python new enough to start it,
so it can still name the problem when the interpreter itself is the problem.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
MIN_PYTHON = (3, 11)

sys.path.insert(0, str(Path(__file__).resolve().parent))

import venv_paths  # noqa: E402


@dataclass
class Item:
    """One fact: what it is, how it stands, what was found, how to fix it."""
    name: str
    status: str  # "ok" | "fail" | "note"
    detail: str
    fix: str = ""
    required: bool = True


def run(cmd: list[str], timeout: int = 20) -> tuple[int | None, str]:
    """Run a probe command; (None, why) when it cannot even start or finish."""
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        return None, f"{cmd[0]} is not on PATH"
    except subprocess.TimeoutExpired:
        return None, f"{cmd[0]} did not answer within {timeout}s"
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def _git(runner, repo: Path, *args: str) -> str | None:
    rc, out = runner(["git", "-C", str(repo), *args])
    return out if rc == 0 else None


def main_worktree_root(repo: Path, runner) -> Path | None:
    """The shared checkout's root: the parent of the common git dir, which is
    the same for every worktree of this repo. None when git cannot say."""
    out = _git(runner, repo, "rev-parse", "--git-common-dir")
    if out is None:
        return None
    common = Path(out.strip())
    if not common.is_absolute():
        common = repo / common
    return common.resolve().parent


def parse_worktrees(text: str) -> list[tuple[Path, str | None]]:
    """`git worktree list --porcelain` -> [(path, branch or None)], in git's
    order (the shared checkout first)."""
    out: list[tuple[Path, str | None]] = []
    path: Path | None = None
    branch: str | None = None
    for line in text.splitlines() + [""]:
        if line.startswith("worktree "):
            if path is not None:
                out.append((path, branch))
            path, branch = Path(line[len("worktree "):]), None
        elif line.startswith("branch refs/heads/"):
            branch = line[len("branch refs/heads/"):]
        elif line == "" and path is not None:
            out.append((path, branch))
            path, branch = None, None
    return out


def _venv_python(venv: Path) -> Path | None:
    for rel in (("bin", "python"), ("Scripts", "python.exe")):
        candidate = venv.joinpath(*rel)
        if candidate.exists():
            return candidate
    return None


def find_venv(repo: Path, main_root: Path | None) -> tuple[Path | None, list[Path]]:
    """The repo venv: this checkout's own `.venv` if it has one, else the
    shared checkout's (a fresh worktree has none of its own, and that is
    normal — every worktree shares the one venv). Also returns the places
    looked, for the failure message."""
    places: list[Path] = []
    for root in dict.fromkeys(p for p in (repo, main_root) if p is not None):
        candidate = root / ".venv"
        places.append(candidate)
        if _venv_python(candidate) is not None:
            return candidate, places
    return None, places


def check_venv(repo: Path, main_root: Path | None, runner) -> tuple[Item, Path | None]:
    # The remedy names this platform's venv python (issue #1851): the
    # check already detects both layouts, and a fix line that does not
    # run on the reader's platform is a second failure stacked on the
    # first.
    venv_python = venv_paths.venv_bin(Path(".venv"), "python")
    venv, places = find_venv(repo, main_root)
    if venv is None:
        looked = " or ".join(str(p) for p in places)
        return Item("Repo venv", "fail", f"no venv found (looked for {looked})",
                    fix="create it in the shared checkout: python -m venv .venv, then "
                        f"{venv_python} -m pip install -e \".[e2e]\" "
                        "(CONTRIBUTING's Dev setup)"), None
    python = _venv_python(venv)
    rc, out = runner([str(python), "-c",
                      "import sys; print('.'.join(map(str, sys.version_info[:3])))"])
    if rc != 0:
        return Item("Repo venv", "fail", f"the venv Python at {python} does not run",
                    fix="recreate the venv: python -m venv .venv, then "
                        f"{venv_python} -m pip install -e \".[e2e]\""), venv
    version = out.strip().splitlines()[-1] if out.strip() else "?"
    try:
        parsed = tuple(int(p) for p in version.split(".")[:2])
    except ValueError:
        parsed = ()
    if parsed and parsed < MIN_PYTHON:
        return Item("Repo venv", "fail",
                    f"the venv Python is {version}; DepthDriver needs "
                    f"{MIN_PYTHON[0]}.{MIN_PYTHON[1]} or newer",
                    fix="recreate the venv with a newer Python: python -m venv .venv, "
                        f"then {venv_python} -m pip install -e \".[e2e]\""), venv
    where = "this checkout's own venv" if venv.parent == repo else "the shared checkout's venv"
    return Item("Repo venv", "ok", f"Python {version} at {python} ({where})"), venv


def check_interpreter(venv: Path | None, prefix: str | None = None) -> Item:
    """Repo commands must run under the venv Python; the system Python is the
    classic trap (it has no Playwright). Compares the running interpreter's
    prefix with the venv, so any Python can run this check and be named."""
    if venv is None:
        return Item("This interpreter", "note", "skipped — there is no venv to compare with")
    mine = Path(prefix if prefix is not None else sys.prefix).resolve()
    if mine == venv.resolve():
        return Item("This interpreter", "ok", "you ran this with the venv Python")
    return Item("This interpreter", "fail",
                f"you ran this with {sys.executable}, not the repo venv",
                fix=f"run repo commands through the venv Python, e.g. "
                    f"{_venv_python(venv)} tools/env_check.py — the system Python "
                    "has no Playwright and is the wrong interpreter for this repo")


def browser_cache_roots(env: dict[str, str], home: Path) -> list[Path]:
    override = env.get("PLAYWRIGHT_BROWSERS_PATH")
    if override:
        return [Path(override)]
    return [home / ".cache" / "ms-playwright", home / "AppData" / "Local" / "ms-playwright"]


def check_playwright(venv: Path | None, env: dict[str, str], home: Path, runner) -> Item:
    if venv is None:
        return Item("Playwright", "note", "skipped — no venv to import it in")
    python = _venv_python(venv)
    rc, _ = runner([str(python), "-c", "import playwright"])
    if rc != 0:
        return Item("Playwright", "fail", "Playwright is not importable in the venv Python",
                    fix=f"install the dev extras in the venv: {python} -m pip "
                        "install -e \".[e2e]\"")
    roots = browser_cache_roots(env, home)
    for root in roots:
        if root.is_dir():
            chromium = sorted(p.name for p in root.iterdir()
                              if p.is_dir() and p.name.startswith("chromium"))
            if chromium:
                return Item("Playwright", "ok",
                            f"importable in the venv; {chromium[0]} downloaded in {root}")
    looked = " or ".join(str(r) for r in roots)
    return Item("Playwright", "fail",
                f"Playwright is installed but no Chromium browser is downloaded "
                f"(looked in {looked})",
                fix=f"download it once: {python} -m playwright install chromium")


def check_git(runner) -> Item:
    rc, out = runner(["git", "--version"])
    if rc != 0:
        return Item("git", "fail", "git is not available on PATH",
                    fix="install git, then run this check again")
    return Item("git", "ok", out.strip().splitlines()[0] if out.strip() else "git is available")


def check_gh(runner) -> Item:
    rc, out = runner(["gh", "auth", "status"])
    if rc is None:
        return Item("GitHub CLI (gh)", "fail", "gh is not on PATH",
                    fix="install the GitHub CLI, then run: gh auth login")
    if rc != 0:
        return Item("GitHub CLI (gh)", "fail", "gh is installed but not signed in",
                    fix="run: gh auth login")
    match = re.search(r"account (\S+)", out) or re.search(r"\bas (\S+)", out)
    who = f" as {match.group(1)}" if match else ""
    return Item("GitHub CLI (gh)", "ok", f"signed in to github.com{who}")


def _inside(path: Path, root: Path) -> bool:
    path, root = path.resolve(), root.resolve()
    return path == root or root in path.parents


def check_worktree(repo: Path, main_root: Path | None, cwd: Path, runner) -> Item:
    out = _git(runner, repo, "worktree", "list", "--porcelain")
    if out is None or main_root is None:
        return Item("Worktree", "fail", "git cannot list this repo's worktrees",
                    fix="run this from inside a checkout of the DepthDriver repo")
    home_tree = next((wt for wt in parse_worktrees(out) if _inside(cwd, wt[0])), None)
    if home_tree is None:
        return Item("Worktree", "fail", f"you are not inside this repo (you are in {cwd})",
                    fix="run this from your own worktree of the DepthDriver repo")
    path, branch = home_tree
    if path.resolve() == main_root.resolve():
        return Item("Worktree", "fail",
                    f"you are in the shared checkout ({path}) — the checkout every "
                    "agent shares, not a workspace",
                    fix="work in your own worktree: git worktree add ../DD-<name> "
                        "-b <branch> origin/main, then run commands there")
    status = _git(runner, cwd, "status", "--porcelain") or ""
    changes = len([ln for ln in status.splitlines() if ln.strip()])
    state = f"{changes} uncommitted change(s) — normal mid-task" if changes else "clean"
    return Item("Worktree", "ok",
                f"linked worktree {path} on branch {branch or '(detached HEAD)'}, {state}")


def check_shared_checkout(main_root: Path | None, runner) -> Item:
    if main_root is None:
        return Item("Shared checkout", "note", "skipped — git could not locate it")
    status = _git(runner, main_root, "status", "--porcelain")
    if status is None:
        return Item("Shared checkout", "note", f"skipped — git cannot read {main_root}")
    lines = [ln for ln in status.splitlines() if ln.strip()]
    branch = (_git(runner, main_root, "branch", "--show-current") or "").strip()
    if lines:
        names = ", ".join(ln[3:] for ln in lines[:3])
        more = f", and {len(lines) - 3} more" if len(lines) > 3 else ""
        return Item("Shared checkout", "fail",
                    f"the shared checkout at {main_root} has {len(lines)} uncommitted "
                    f"change(s): {names}{more}",
                    fix="the shared checkout is a reference, not a workspace — move "
                        "the work into a worktree and leave this checkout clean")
    on = f" on branch {branch}" if branch else ""
    return Item("Shared checkout", "ok",
                f"{main_root}{on} has no uncommitted changes")


def check_godot(env: dict[str, str], home: Path, runner, which=shutil.which) -> Item:
    """Optional: only the game-side tools need Godot, and only on a machine
    that runs them. Looks where those tools look: GODOT_BIN, PATH, and the
    per-user install the game repo's notes describe."""
    name, detail = "Godot (optional)", "only needed for game-side tools"
    pointed = env.get("GODOT_BIN")
    if pointed:
        if Path(pointed).exists():
            return _godot_found(name, Path(pointed), "via GODOT_BIN", runner)
        return Item(name, "note",
                    f"GODOT_BIN is set but points at a missing file: {pointed} ({detail})",
                    required=False)
    on_path = which("godot")
    if on_path:
        return _godot_found(name, Path(on_path), "on PATH", runner)
    local_bin = home / ".local" / "bin" / "godot"
    if local_bin.exists():
        return _godot_found(name, local_bin, "the per-user install", runner)
    share = home / ".local" / "share" / "godot"
    if share.is_dir():
        binaries = sorted(p for p in share.glob("Godot_v*")
                          if p.is_file() and p.suffix not in (".zip", ".txt"))
        if binaries:
            return _godot_found(name, binaries[0], "the per-user install", runner)
    return Item(name, "note",
                f"no Godot found (looked at GODOT_BIN, PATH and the per-user "
                f"install) — {detail}; set GODOT_BIN to the binary on a machine "
                "that does that work", required=False)


def _godot_found(name: str, path: Path, how: str, runner) -> Item:
    rc, out = runner([str(path), "--version"], timeout=10)
    version = out.strip().splitlines()[0] if rc == 0 and out.strip() else "present"
    return Item(name, "ok", f"{version} at {path} ({how})", required=False)


def check_queue(env: dict[str, str], home: Path) -> Item:
    """Optional: the queue tool is how live-proof jobs reach the reference
    PC. Only a machine that runs live proof needs it."""
    pointed = env.get("DD_LAPTOP_QUEUE")
    candidate = Path(pointed) if pointed else home / "workspace" / "laptop-queue.py"
    if candidate.exists():
        return Item("Live-proof queue (optional)", "ok",
                    f"queue tool at {candidate} — live proof is submitted through it",
                    required=False)
    return Item("Live-proof queue (optional)", "note",
                "no queue tool found — only needed for live proof on the "
                "reference PC", required=False)


def collect(repo: Path = REPO, cwd: Path | None = None, env: dict[str, str] | None = None,
            home: Path | None = None, runner=run, prefix: str | None = None) -> list[Item]:
    cwd = (cwd or Path.cwd()).resolve()
    env = dict(os.environ) if env is None else env
    home = home or Path.home()
    main_root = main_worktree_root(repo, runner)
    venv_item, venv = check_venv(repo, main_root, runner)
    return [
        venv_item,
        check_interpreter(venv, prefix),
        check_playwright(venv, env, home, runner),
        check_git(runner),
        check_gh(runner),
        check_worktree(repo, main_root, cwd, runner),
        check_shared_checkout(main_root, runner),
        check_godot(env, home, runner),
        check_queue(env, home),
    ]


def ready(items: list[Item]) -> bool:
    return not any(i.required and i.status == "fail" for i in items)


def report(items: list[Item], repo: Path, cwd: Path) -> str:
    marks = {"ok": "ok  ", "fail": "FAIL", "note": "note"}
    lines = [f"DepthDriver environment check — repo at {repo}, you are in {cwd}", ""]
    for item in items:
        lines.append(f"  {marks[item.status]}  {item.name} — {item.detail}")
        if item.fix:
            lines.append(f"        Fix: {item.fix}")
    lines.append("")
    failures = [i.name for i in items if i.required and i.status == "fail"]
    if failures:
        lines.append(f"env_check: NOT READY — {len(failures)} thing(s) to fix: "
                     + ", ".join(failures))
    else:
        lines.append("env_check: READY — this machine is set up for DepthDriver work")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    items = collect()
    print(report(items, REPO, Path.cwd()))
    return 0 if ready(items) else 1


if __name__ == "__main__":
    sys.exit(main())
