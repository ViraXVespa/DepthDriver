"""Shared test helpers: a fresh copy of the tiny fake game for each test."""
from __future__ import annotations

import atexit
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
MINIGAME = REPO / "tests" / "fixtures" / "minigame"
os.environ.setdefault("DD_SIM_DELAY", "0")
# Isolate tests from this machine's host file (marks record [me] name from it).
os.environ.setdefault("DD_HOST_FILE", str(REPO / ".depthdriver-no-host.toml"))


# Directories a repo-wide search never descends into: version control, virtual
# environments, caches, and generated output. A wheel build drops copies of the
# sources under build/, and they must never trip a grep test.
GENERATED_DIRS = frozenset({
    ".git", ".venv", "__pycache__", "e2e-shots", "node_modules",
    "build", "dist", ".pytest_cache", "htmlcov", ".mypy_cache", ".tox",
})


def mcp_route(name: str, args: dict | None = None) -> tuple[str, dict]:
    """The consolidated MCP call shape (issue #563) for a pre-consolidation
    tool name: (root tool, arguments with the name as its op). A name that
    is no operation of any family passes through unchanged, so a test of
    an unknown tool still tests an unknown tool. The map is composed from
    the server's own family lists, so it cannot drift from the surface."""
    from depthdriver.mcp.server import _family_ops

    args = dict(args or {})
    for family, _purpose, ops in _family_ops():
        if name in ops:
            return family, {"op": name, **args}
        if family == "img" and name.startswith("img_") and name[4:] in ops:
            return family, {"op": name[4:], **args}
    return name, args


_DERIVED_CASES: list | None = None


def derived_cases() -> list:
    """The smoke case definitions, derived once per process (issue #2853).

    Derivation re-reads the declarations, re-renders the fixture
    material and re-hashes every workflow file, and the suite's setUp
    methods paid it once per test — hundreds of times per run — for
    definitions that cannot change inside a process. The first caller
    derives through cases_mod.derive_cases() itself; every caller gets
    a fresh list of the same case objects, so a caller may sort or
    filter its own list without touching another's. The cases are
    inputs: no test assigns to a derived case's attributes. A test
    whose subject is derivation itself — a changed declaration, a
    patched catalog — keeps calling cases_mod.derive_cases() directly.
    """
    global _DERIVED_CASES
    if _DERIVED_CASES is None:
        from depthdriver.smoke import cases as cases_mod

        _DERIVED_CASES = cases_mod.derive_cases()
    return list(_DERIVED_CASES)


def repo_files(root: Path = REPO) -> list[Path]:
    """Every file under the repo root except generated dirs, sorted."""
    out = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if any(part in GENERATED_DIRS for part in path.relative_to(root).parts):
            continue
        out.append(path)
    return out


# Temp roots fresh_game() has created and not yet seen cleaned up. Every
# one is a throwaway copy of a fixture game: nothing needs it after the
# test process exits, so a root a caller forgets to cleanup() is removed
# at exit instead of leaking into /tmp (issue #1630: ~180 leaked dirs
# standing from suite runs). cleanup() stays the early-removal path and
# de-registers its root.
_LIVE_ROOTS: set[Path] = set()
_ATEXIT_HOOKED = False


def _remove_live_roots() -> None:
    for root in _LIVE_ROOTS:
        shutil.rmtree(root, ignore_errors=True)
    _LIVE_ROOTS.clear()


# The reaper (issue #2205): atexit fires only on a clean exit, so a run
# that is killed or times out leaves its roots standing forever — a
# build night of them filled /tmp (~40MB and ~5,000 files a root). So
# before a process creates its first root it reaps the corpses: a root
# whose newest content is older than REAP_AGE is a dead run's, because a
# live run keeps writing into its trees, and the age is read off the
# newest file, never the root's own stamp, so a neighbour's long-lived
# but active tree is never taken. The bound doubles as the diagnosis
# window: a failed run's trees stand until it passes, then the next run
# reclaims them. Reaping is best-effort throughout — a failure to reap
# never fails a test run.
REAP_AGE_SECONDS = 6 * 60 * 60
_REAPED = False


def _touched_since(root: Path, cutoff: float) -> bool:
    """True when anything in the tree was modified at or after cutoff."""
    try:
        if root.stat().st_mtime >= cutoff:
            return True
        for dirpath, _dirs, files in os.walk(root):
            if os.stat(dirpath).st_mtime >= cutoff:
                return True
            for name in files:
                try:
                    if os.stat(os.path.join(dirpath, name)).st_mtime >= cutoff:
                        return True
                except OSError:
                    continue
    except OSError:
        # A root that cannot be read is not this run's to judge; treat it
        # as live and leave it standing.
        return True
    return False


def reap_stale_roots(now: float | None = None,
                     base: Path | None = None) -> list[Path]:
    """Remove dd-test-* roots under the temp dir whose newest content is
    older than REAP_AGE_SECONDS. Roots this process holds live are never
    touched. Returns the roots actually removed."""
    now = time.time() if now is None else now
    base = Path(tempfile.gettempdir()) if base is None else base
    cutoff = now - REAP_AGE_SECONDS
    removed: list[Path] = []
    try:
        candidates = sorted(base.glob("dd-test-*"))
    except OSError:
        return removed
    for root in candidates:
        if root in _LIVE_ROOTS or root.is_symlink() or not root.is_dir():
            continue
        if _touched_since(root, cutoff):
            continue
        shutil.rmtree(root, ignore_errors=True)
        if not root.exists():
            removed.append(root)
    return removed


def fresh_game(src: Path = MINIGAME) -> Path:
    global _ATEXIT_HOOKED, _REAPED
    if not _REAPED:
        _REAPED = True
        reap_stale_roots()
    tmp = Path(tempfile.mkdtemp(prefix="dd-test-"))
    if not _ATEXIT_HOOKED:
        atexit.register(_remove_live_roots)
        _ATEXIT_HOOKED = True
    _LIVE_ROOTS.add(tmp)
    dest = tmp / src.name
    shutil.copytree(src, dest, ignore=shutil.ignore_patterns("wip"))
    return dest


def cleanup(path: Path) -> None:
    _LIVE_ROOTS.discard(path.parent)
    shutil.rmtree(path.parent, ignore_errors=True)


TEMPLATE = REPO / "depthdriver" / "templates" / "project"


def template_game(name: str, backend: str = "sqlite") -> Path:
    """A fresh copy of the shipped template game, stamped with `name`
    and, when a backend other than the template's own is named,
    switched to that storage backend."""
    root = fresh_game(TEMPLATE)
    cfg = root / "depthdriver.toml"
    text = cfg.read_text(encoding="utf-8").replace("{name}", name)
    if backend != "sqlite":
        text = text.replace('backend = "sqlite"', f'backend = "{backend}"')
    cfg.write_text(text, encoding="utf-8")
    return root


# Shared setUp/tearDown shapes (issue #932): the classes below are the
# one home for setup truth that used to be copied into hundreds of
# test classes, so a fix to the shape lands in one place. A class with
# extra setup of its own inherits the base and calls super().setUp().

class RootCase(unittest.TestCase):
    """A test case rooted at self.root: the temp dir the root sits in
    is removed on tearDown, whichever helper built the root."""

    def tearDown(self) -> None:
        cleanup(self.root)


class GameCase(RootCase):
    """A fresh copy of the fake game at self.root for each test."""

    def setUp(self) -> None:
        self.root = fresh_game()


class LoadedGameCase(GameCase):
    """GameCase with the game loaded too: self.game."""

    def setUp(self) -> None:
        super().setUp()
        from depthdriver.config.load import load_game

        self.game = load_game(self.root)


class TempDirCase(unittest.TestCase):
    """A TemporaryDirectory at self.td for each test, cleaned up on
    tearDown."""

    def setUp(self) -> None:
        self.td = tempfile.TemporaryDirectory()

    def tearDown(self) -> None:
        self.td.cleanup()
