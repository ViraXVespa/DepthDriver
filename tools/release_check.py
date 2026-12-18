#!/usr/bin/env python3
"""Run before every push (CI runs it too). Fails on anything that must not be public in DepthDriver.

Checks every file git would publish (tracked plus untracked-but-not-ignored):
  secrets         tokens and private keys
  paths           absolute machine paths (home folders, drive letters, box paths)
  game words      words from game projects that must stay out of a generic tool. Two lists:
                  tools/denylist.sha256 (committed, hashed so the words themselves are not published)
                  and .depthdriver-denylist (untracked, plain words, one per line; optional).
                  One file stands exempt from this scan, by ruling: the root NOTICE, whose
                  uniform donations text names the three projects (GAME_WORD_EXEMPT_FILES
                  below); every other check still reads it.
  project names   the names of the other projects this tool is used on (tools/project-names.sha256,
                  hashed the same way), enforced over the public-copy scope only — README.md,
                  ROADMAP.md, docs/ and design/ — the surface issue #1743 scrubbed. A name that
                  must stand in that scope (a decision record's attribution, a live desk or
                  scheduled-task name) is confessed in tools/project-names-allowlist.txt, one
                  entry per file + name with its reason; the inline marker below does NOT
                  rescue a project name, and an entry whose name no longer stands in its file
                  is stale and fails. Outside that scope the names live in history and
                  provenance (changelog entries, code and test comments, protocol prose),
                  inventoried on #1743 and awaiting a ruling; the game-word lists above stay
                  global either way
  workflows       saved ComfyUI workflows are UI format and carry no absolute paths
  big files       model weights and anything over 1 MB
  pictures        only README screenshots in docs/media/ and the published demo's fixture pictures in demo/files/,
                  each under 400 KB; README pictures together under 4 MB (demo pictures do not count toward that total)
                  (pictures are not text, so nothing can scan them for game words: shoot them on a made-up game)
  scratch         nothing from a wip/ folder or the practice store (_sim) is published
  generated       the fixture game's BUILD.md matches `dd build-list`,
                  and demo/ matches a fresh `tools/build_pages_demo.py` build
                  (the roadmap's generated surfaces are guarded by the GameRight
                  roadmap check, tools/roadmap_check.py — the tooling renders them,
                  so no in-repo generator exists for this check to compare against)
  dependencies    requirements.txt names the same packages, in the same
                  order, as pyproject.toml [project].dependencies (the
                  optional groups stay in pyproject only)

A line that must keep a hit (for example a temporary alias) carries `release-check: allow` and is listed in the output.
A reason stated in parentheses after the marker is printed with the allowed line: an allowed line with
no reason stated is a smell, not a pass.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
HASHES = REPO / "tools" / "denylist.sha256"
NAMES = REPO / "tools" / "project-names.sha256"
NAMES_ALLOW = REPO / "tools" / "project-names-allowlist.txt"
PLAIN = REPO / ".depthdriver-denylist"
ALLOW = "release-check: allow"
# The one file exempt from the game-word scan, by exact repo-relative path.
# The root NOTICE carries the uniform donations text naming all three
# projects, and the Author's ruling of 2026-12-17 (issue #2429) exempted
# NOTICE in the guard rather than reword the text — her template against
# her guard, uniformity chosen. The exemption is the game-word scan only:
# every other guard (secrets, paths, sizes) still reads the file, and a
# game word in any other file still fails.
GAME_WORD_EXEMPT_FILES = {"NOTICE"}
NAME_SCOPE_FILES = {"README.md", "ROADMAP.md"}
NAME_SCOPE_DIRS = ("docs/", "design/")
MAX_BYTES = 1024 * 1024
IMAGES = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
MEDIA_DIR = "docs/media/"
DEMO_DIR = "demo/files/"  # the published Pages demo's fixture pictures (practice mode, not game art)
MEDIA_MAX = 400 * 1024       # one picture (README or demo)
MEDIA_TOTAL = 4 * 1024 * 1024  # every README picture together
WEIGHTS = {".safetensors", ".ckpt", ".pt", ".pth", ".bin", ".gguf", ".onnx"}
SECRETS = [
    ("GitHub token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}|\bgithub_pat_[A-Za-z0-9_]{40,}")),
    ("private key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
    ("AWS key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Slack token", re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}")),
    ("API key", re.compile(r"\b(?:sk|rk)-[A-Za-z0-9_-]{32,}")),
    ("Hugging Face token", re.compile(r"\bhf_[A-Za-z0-9]{30,}")),
    ("xAI key", re.compile(r"\bxai-[A-Za-z0-9]{20,}")),
    ("assigned secret", re.compile(r"(?i)\b(?:api[_-]?key|secret|password|token)\s*[:=]\s*['\"][^'\"\s]{12,}['\"]")),
]
PATHS = re.compile(r"(?<![\w.])(?:/home/[a-z][\w.-]*/|/Users/[A-Za-z][\w.-]*/|[A-Za-z]:[\\/]+Users[\\/]|AppData[\\/]|[A-Za-z]:/[A-Za-z]|/workspace/|/cursor/|/root/)")
TOKEN = re.compile(r"[a-z0-9]+")
PLACEHOLDERS = {"", "dd-input.png", "dd-input.glb"}


def files() -> list[Path]:
    out = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "-z"], cwd=REPO, capture_output=True, check=True).stdout
    return sorted(REPO / p for p in out.decode().split("\0") if p and (REPO / p).is_file())


def _h(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def load_words() -> tuple[set[str], set[str], int]:
    hashed = {l.split()[0] for l in HASHES.read_text().splitlines() if l.strip() and not l.startswith("#")} if HASHES.is_file() else set()
    plain = set()
    if PLAIN.is_file():
        plain = {" ".join(TOKEN.findall(l.lower())) for l in PLAIN.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")}
        plain.discard("")
    return hashed, plain, len(hashed) + len(plain)


def load_project_names() -> set[str]:
    if not NAMES.is_file():
        return set()
    return {l.split()[0] for l in NAMES.read_text().splitlines() if l.strip() and not l.startswith("#")}


def load_name_allowlist(path: Path | None = None) -> tuple[dict[tuple[str, str], str], list[str]]:
    """The project-name allowances: {(file, name hash8): reason}, plus any problems.

    One entry per line of tools/project-names-allowlist.txt —
    `<path> | #<hash8> | <reason>` — the confession ledger for names that must
    stand in the public-copy scope (issue #1743). A line that does not parse,
    or an entry with no reason, is a problem the run reports: an allowance
    nobody can read the reason for is not an allowance.
    """
    path = NAMES_ALLOW if path is None else path
    entries: dict[tuple[str, str], str] = {}
    problems: list[str] = []
    if not path.is_file():
        return entries, problems
    for n, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        fields = [f.strip() for f in line.split("|")]
        if len(fields) != 3 or not re.fullmatch(r"#[0-9a-f]{8}", fields[1] or " ") or not fields[0] or not fields[2]:
            problems.append(f"{path.name}: line {n} does not parse as '<path> | #<hash8> | <reason>': {line[:80]}")
            continue
        entries[(fields[0], fields[1][1:])] = fields[2]
    return entries, problems


def in_name_scope(rel: str) -> bool:
    """The public-copy scope the project-names list is enforced over (issue #1743)."""
    return rel in NAME_SCOPE_FILES or rel.startswith(NAME_SCOPE_DIRS)


def project_name_hits(rel: str, line: str, project_names: set[str]) -> list[str]:
    if not in_name_scope(rel):
        return []
    return word_hits(line, project_names, set())


def allow_reason(line: str) -> str:
    """The reason stated after a line's `release-check: allow` marker, if it states one.

    A reason is stated in parentheses right after the marker — every keeper in the
    tree states it that way. Anything else after the marker (JSON syntax around a
    note field, say) is not a reason and reads as none stated.
    """
    if ALLOW not in line:
        return ""
    tail = line.split(ALLOW, 1)[1]
    for closer in ("-->", "*/"):
        if closer in tail:
            tail = tail.split(closer, 1)[0]
    tail = tail.strip()
    return tail if tail.startswith("(") else ""


def word_hits(line: str, hashed: set[str], plain: set[str]) -> list[str]:
    # camelCase words count both joined and split: "MyGame" is checked as "mygame" and "my game".
    split = re.sub(r"([a-z])([A-Z])", r"\1 \2", line).lower()
    hits = []
    for text in {line.lower(), split}:
        toks = TOKEN.findall(text)
        for n in (1, 2, 3):
            for i in range(len(toks) - n + 1):
                gram = " ".join(toks[i:i + n])
                if gram in plain or _h(gram) in hashed:
                    hits.append(gram if gram in plain else f"<hashed word #{_h(gram)[:8]}>")
    return sorted(set(hits))


def check_workflow(path: Path, rel: str, bad: list[str]) -> None:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        bad.append(f"{rel}: not JSON ({exc})")
        return
    if rel.startswith("workflows/api/"):
        # A generated API-format variant (depthdriver.comfy.variants): a graph of
        # class_type/inputs nodes, not a saved UI workflow. Staleness and the
        # DD:-inputs-reach-a-node guard are dd check's job, not this check's.
        if not isinstance(doc, dict) or not doc or not all(
                isinstance(n, dict) and isinstance(n.get("class_type"), str) and isinstance(n.get("inputs"), dict)
                for n in doc.values()):
            bad.append(f"{rel}: not a ComfyUI API-format workflow (a graph of class_type/inputs nodes); "
                       f"regenerate it with python -m depthdriver.comfy.variants")
        return
    if not isinstance(doc, dict) or not isinstance(doc.get("nodes"), list):
        bad.append(f"{rel}: not a ComfyUI UI-format workflow (no nodes list); save it from the ComfyUI menu, not the API export")
        return
    for node in doc["nodes"]:
        kind = str(node.get("type") or "")
        values = node.get("widgets_values") or []
        if kind in ("LoadImage", "Load3D", "LoadImageMask") and values and values[0] not in PLACEHOLDERS:
            bad.append(f"{rel}: node {node.get('id')} ({kind}) loads {values[0]!r}; save it with a placeholder ({', '.join(sorted(p for p in PLACEHOLDERS if p))})")
        if "TextEncode" in kind:
            # The words a text encoder performs — its text, tags or
            # lyrics — are saved empty (prompts come from recipes).
            # Settings saved on the same node are not words: ACE-Step
            # 1.5's encoder carries its time signature, language and
            # key as selections, the way a sampler carries its name.
            names = [i["widget"]["name"] for i in node.get("inputs") or []
                     if isinstance(i, dict) and isinstance(i.get("widget"), dict)]
            if len(names) != len(values):
                names = ["text"] * len(values)  # unnamed widgets: every string counts as words
            if any(name in ("text", "tags", "lyrics") and isinstance(v, str) and v.strip()
                   for name, v in zip(names, values)):
                bad.append(f"{rel}: node {node.get('id')} ({kind}) has prompt text; prompt nodes are saved empty (prompts come from recipes)")
        for value in values:
            if isinstance(value, str) and (PATHS.search(value) or re.match(r"^[A-Za-z]:\\", value)):
                bad.append(f"{rel}: node {node.get('id')} ({node.get('title') or node.get('type')}) has an absolute path: {value}")


def stale_generated() -> list[str]:
    sys.path.insert(0, str(REPO))
    from depthdriver.config.load import load_game
    from depthdriver.core import buildlist
    from depthdriver.core.status import Status
    from depthdriver.core.store import Layout, Store

    out = []
    game = load_game(REPO / "tests" / "fixtures" / "minigame")
    lay = Layout.real(game)
    if not lay.build.is_file() or lay.build.read_text(encoding="utf-8") != buildlist.game_markdown(game, Status(game, Store(game, lay)).load()):
        out.append("tests/fixtures/minigame/depthdriver/BUILD.md is stale: run `python dd.py build-list --game tests/fixtures/minigame`")
    return out


def stale_demo() -> list[str]:
    """The published Pages demo (demo/) is generated by tools/build_pages_demo.py.

    The demo snapshots the studio's answers over the minigame fixture — the
    registry's setups from the workflow catalog, the hardware profiles' fit,
    the build list, smoke coverage, the shipped scenarios — so a change to any
    of those inputs makes the committed copy stale even when no studio file
    changed, and the public demo silently shows the old answers. Rebuild into
    a temp dir and compare byte for byte (the build is deterministic:
    tests/unit/test_pages_demo.py proves two builds identical).

    The comparison build runs against a nameless host file (DD_HOST_FILE
    pinned to an empty file in the temp dir) — the condition the committed
    snapshot is made under, and CI's. Without the pin the build inherits the
    machine's own host.toml, and a machine whose [me] name is set writes that
    name into the snapshot's note records (updated_by), so the check reports
    a fresh demo as stale on exactly the machines people develop on (#666;
    the build-side scrub of the same leak is #670).
    """
    import os
    import tempfile

    demo = REPO / "demo"
    if not demo.is_dir():
        return ["demo/ is missing: run `python tools/build_pages_demo.py --out demo`"]
    with tempfile.TemporaryDirectory(prefix="dd-demo-check-") as tmp:
        out = Path(tmp) / "demo"
        host = Path(tmp) / "host.toml"
        host.write_text("", encoding="utf-8")
        env = {**os.environ, "DD_HOST_FILE": str(host)}
        run = subprocess.run([sys.executable, str(REPO / "tools" / "build_pages_demo.py"),
                              "--out", str(out)], cwd=REPO, capture_output=True, text=True,
                             env=env)
        if run.returncode:
            tail = (run.stderr or run.stdout).strip().splitlines()
            return [f"the Pages demo build failed: {tail[-1] if tail else 'no output'}"]
        built = {p.relative_to(out).as_posix(): p.read_bytes()
                 for p in sorted(out.rglob("*")) if p.is_file()}
    current = {p.relative_to(demo).as_posix(): p.read_bytes()
               for p in sorted(demo.rglob("*")) if p.is_file()}
    if built == current:
        return []
    changed = sorted(k for k in built.keys() & current.keys() if built[k] != current[k])
    parts = []
    if changed:
        parts.append("changed: " + ", ".join(changed[:5]) + ("…" if len(changed) > 5 else ""))
    if missing := sorted(built.keys() - current.keys()):
        parts.append("not committed: " + ", ".join(missing[:5]) + ("…" if len(missing) > 5 else ""))
    if extra := sorted(current.keys() - built.keys()):
        parts.append("no longer built: " + ", ".join(extra[:5]) + ("…" if len(extra) > 5 else ""))
    return ["demo/ is stale (" + "; ".join(parts) + "): run `python tools/build_pages_demo.py --out demo`"]


def stale_packages() -> list[str]:
    """Every importable subpackage must be listed in pyproject.toml, or the wheel ships without it.

    A directory counts as a package when it holds .py files, with or without an
    __init__.py: a namespace folder (depthdriver/catalog/ before PR #32 gave it one)
    still imports locally, so the guard must see it even though the old
    __init__.py-only check did not.
    """
    import tomllib

    doc = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    listed = set(doc["tool"]["setuptools"]["packages"])
    have = {p.parent.relative_to(REPO).as_posix().replace("/", ".")
            for p in (REPO / "depthdriver").rglob("*.py")
            if "__pycache__" not in p.parts}
    # packages mapped from elsewhere (schemas/, workflows/, profiles/)
    have |= {"depthdriver.schemas", "depthdriver.workflows", "depthdriver.profiles"}
    out = []
    if missing := sorted(have - listed):
        out.append("pyproject.toml [tool.setuptools] packages is missing: " + ", ".join(missing)
                   + " (the wheel would ship without them)")
    if extra := sorted(listed - have):
        out.append("pyproject.toml [tool.setuptools] packages lists packages that are not here: " + ", ".join(extra))
    return out


def dependency_lists() -> list[str]:
    """requirements.txt and pyproject.toml's install surface are one list.

    A fresh environment installs from requirements.txt: it is the repo's
    own environment list, so it carries [project].dependencies plus the
    [studio] extra — the environment runs the studio (the CI test shards,
    the Pages demo build, the repo venv), while a package install takes
    the extra only on request (issue #1782). The other optional groups
    (cv, e2e) stay in pyproject only. A pin that moves in one list and
    not the other installs a different DepthDriver than the package
    declares (issue #933).
    """
    import tomllib

    req = REPO / "requirements.txt"
    proj = REPO / "pyproject.toml"
    if not req.is_file() or not proj.is_file():
        return ["requirements.txt and pyproject.toml must both exist"]
    listed = []
    for line in req.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            listed.append(line)
    project = tomllib.loads(proj.read_text(encoding="utf-8"))["project"]
    declared = [str(item).strip() for item in project["dependencies"]]
    declared += [str(item).strip() for item in
                 (project.get("optional-dependencies") or {}).get("studio") or []]
    if listed != declared:
        return [
            "requirements.txt and pyproject.toml's dependencies disagree: "
            f"requirements.txt has {listed}; pyproject.toml declares {declared} "
            "(the core list plus the [studio] extra). "
            "They are one install list — change both."]
    return []


def media_problem(rel: str, size: int) -> list[str]:
    """Pictures go only in docs/media/ (README screenshots) or demo/files/ (the published demo's fixture pictures), each one small. Game art never goes in this repo.

    demo/ is a published artifact, so its pictures are allowed: they are practice-mode fixture pictures,
    not game art and not README screenshots. They share the per-file cap but do not count toward the
    docs/media/ total (main() only adds docs/media/ pictures to the total).
    """
    if not rel.startswith(MEDIA_DIR) and not rel.startswith(DEMO_DIR):
        return [f"{rel}: pictures belong in {MEDIA_DIR} (README screenshots) or {DEMO_DIR} (demo fixture pictures); game art stays in the game repo"]
    if size > MEDIA_MAX:
        return [f"{rel}: {size // 1024} KB is over the {MEDIA_MAX // 1024} KB limit for one picture (optimize it)"]
    return []


def main(name_allow: dict[tuple[str, str], str] | None = None) -> int:
    hashed, plain, nwords = load_words()
    project_names = load_project_names()
    if name_allow is None:
        name_allow, allow_problems = load_name_allowlist()
    else:
        allow_problems = []
    bad: list[str] = []
    bad.extend(allow_problems)
    used_allow: set[tuple[str, str]] = set()
    allowed: list[str] = []
    paths = files()
    media_total = 0
    for path in paths:
        rel = path.relative_to(REPO).as_posix()
        if rel in ("tools/denylist.sha256", "tools/project-names.sha256", "tools/project-names-allowlist.txt"):
            continue
        size = path.stat().st_size
        if path.name == ".env" or path.name.startswith(".env."):
            bad.append(f"{rel}: environment files never go in the repo")
            continue
        if path.suffix.lower() in WEIGHTS:
            bad.append(f"{rel}: model weights never go in the repo")
            continue
        parts = Path(rel).parts
        if "wip" in parts or "_sim" in parts:
            bad.append(f"{rel}: scratch and practice-store output never goes in the repo")
            continue
        if path.suffix.lower() in IMAGES:
            bad.extend(media_problem(rel, size))
            media_total += size if rel.startswith(MEDIA_DIR) else 0
            continue
        if size > MAX_BYTES:
            bad.append(f"{rel}: {size // 1024} KB is over the 1 MB limit")
        if rel.startswith("workflows/") and path.suffix == ".json":
            check_workflow(path, rel, bad)
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for n, line in enumerate(text.splitlines(), 1):
            found = [name for name, rx in SECRETS if rx.search(line)]
            if PATHS.search(line) and rel != "tools/release_check.py":
                found.append("absolute path")
            words = [] if rel in GAME_WORD_EXEMPT_FILES else word_hits(line, hashed, plain)
            if words:
                found.append("game word: " + ", ".join(words))
            names = project_name_hits(rel, line, project_names)
            if names:
                hashes = [h.split("#", 1)[1].rstrip(">") for h in names]
                if all((rel, h) in name_allow for h in hashes):
                    used_allow.update((rel, h) for h in hashes)
                    reasons = "; ".join(sorted({name_allow[(rel, h)] for h in hashes}))
                    allowed.append(f"{rel}:{n}: project name: {', '.join(names)} — allowed, reason: {reasons}")
                else:
                    bad.append(f"{rel}:{n}: project name: {', '.join(names)}")
            if not found:
                continue
            where = f"{rel}:{n}: " + "; ".join(found)
            if ALLOW in line and not any(f in ("private key", "GitHub token", "AWS key") for f in found):
                reason = allow_reason(line)
                allowed.append(where + (f" — allowed, reason: {reason}" if reason else " — allowed, no reason stated"))
            else:
                bad.append(where)
    if media_total > MEDIA_TOTAL:
        bad.append(f"{MEDIA_DIR}: {media_total // 1024} KB of pictures is over the {MEDIA_TOTAL // 1024 // 1024} MB total")
    for (rel, h) in sorted(name_allow):
        if (rel, h) not in used_allow:
            bad.append(f"{NAMES_ALLOW.name}: stale entry {rel} #{h} — the name no longer stands in that file; retire the entry or restore the text")
    bad.extend(stale_generated())
    bad.extend(stale_demo())
    bad.extend(stale_packages())
    bad.extend(dependency_lists())
    print(f"release_check: {len(paths)} files, {nwords} game words ({len(hashed)} hashed, {len(plain)} from {PLAIN.name if PLAIN.is_file() else 'no local list'}), {len(project_names)} project names (public-copy scope)")
    for a in allowed:
        print("  allowed  ", a)
    for b in bad:
        print("  FAIL     ", b)
    if any("<hashed word" in b for b in bad):
        print("  hint      a hashed game word names no phrase here (the list stays hashed); run "
              "`python tools/find_flagged.py <file>` on the file to see the exact words in your own text that trip it")
    print("release_check: " + ("OK" if not bad else f"{len(bad)} problem(s)"))
    return 1 if bad else 0


def add_words(words: list[str]) -> None:
    """tools/release_check.py --add WORD ...: append hashed words without writing them anywhere."""
    lines = HASHES.read_text().splitlines() if HASHES.is_file() else ["# sha256 of lowercase game words (tokens joined by one space). Add with: python tools/release_check.py --add WORD"]
    have = {l.split()[0] for l in lines if l and not l.startswith("#")}
    for w in words:
        gram = " ".join(TOKEN.findall(w.lower()))
        if gram and _h(gram) not in have:
            lines.append(_h(gram))
            have.add(_h(gram))
    HASHES.write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--add"]:
        add_words(sys.argv[2:])
        sys.exit(0)
    sys.exit(main())
