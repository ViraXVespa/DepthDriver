"""Batch the roadmap check's fallback reads of single GitHub issues.

When GameRight's one whole-board query cannot serve, its fallback reads
every remaining cited issue twice, once for its state and once for its
body and comments. While tools/roadmap_check.py runs, this stand-in for
`gh` answers those reads from a few live batched queries. Anything it
cannot answer whole goes to the real `gh`, as does every other call.
The answers live only for the one check.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

STATE = "number,state,labels,title,milestone"
EVIDENCE = "body,comments"
BATCH = 50

FIELDS = (
    "number state title labels(first: 20) { pageInfo { hasNextPage } "
    "nodes { name } } milestone { title } body "
    "comments(first: 50) { pageInfo { hasNextPage } nodes { body } }"
)


def check(tmp: str, args: list[str]) -> subprocess.CompletedProcess:
    exe = shutil.which("gh")
    if not exe or os.name != "posix":
        return subprocess.run(args, capture_output=True, text=True)
    wrapper = Path(tmp) / "gh"
    command = shlex.join([sys.executable, str(Path(__file__).resolve())])
    wrapper.write_text("#!/bin/sh\nexec " + command + ' "$@"' + "\n",
                       encoding="utf-8")
    wrapper.chmod(0o755)
    env = dict(os.environ)
    env["DD_ROADMAP_REAL_GH"] = os.path.abspath(exe)
    env["DD_ROADMAP_CACHE"] = tmp
    env["PATH"] = tmp + os.pathsep + env.get("PATH", "")
    return subprocess.run(args, capture_output=True, text=True, env=env)


@contextmanager
def locked(cache: Path):
    import fcntl
    with open(cache / "lock", "a+b") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        yield


def whole(conn: object) -> list | None:
    if not isinstance(conn, dict):
        return None
    page = conn.get("pageInfo")
    nodes = conn.get("nodes")
    if not isinstance(page, dict) or page.get("hasNextPage") is not False:
        return None
    if not isinstance(nodes, list) or not all(isinstance(n, dict) for n in nodes):
        return None
    return nodes


def convert(node: object, num: int) -> dict:
    """The two `gh issue view` answers for one GraphQL issue; a part
    that is incomplete is left out, so that read goes to the real `gh`."""
    if not isinstance(node, dict) or node.get("number") != num:
        return {}
    out: dict = {}
    labels = whole(node.get("labels"))
    if labels is not None:
        out[STATE] = {
            "number": num,
            "state": node.get("state"),
            "labels": labels,
            "title": node.get("title"),
            "milestone": node.get("milestone"),
        }
    comments = whole(node.get("comments"))
    if comments is not None and "body" in node:
        out[EVIDENCE] = {"body": node.get("body") or "", "comments": comments}
    return out


def fetch(exe: str, repo: str, nums: list[int]) -> dict[str, dict]:
    owner, _, name = repo.partition("/")

    def batch(part: list[int]) -> dict[str, dict]:
        fields = " ".join(
            f"i{n}: issue(number: {n}) {{ {FIELDS} }}" for n in part)
        query = (f"query {{ repository(owner: {json.dumps(owner)}, "
                 f"name: {json.dumps(name)}) {{ {fields} }} }}")
        try:
            run = subprocess.run(
                [exe, "api", "graphql", "-f", "query=" + query],
                capture_output=True, text=True, errors="replace", timeout=25)
            data = json.loads(run.stdout)
        except (OSError, subprocess.SubprocessError, ValueError):
            return {}
        body = data.get("data") if isinstance(data, dict) else None
        repository = body.get("repository") if isinstance(body, dict) else None
        if not isinstance(repository, dict):
            return {}
        # A deleted issue fails the batch with partial data; the issues
        # GitHub did return are still whole, and the rest fall back.
        return {str(n): convert(repository.get(f"i{n}"), n) for n in part}

    parts = [nums[i:i + BATCH] for i in range(0, len(nums), BATCH)]
    out: dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=3) as pool:
        for got in pool.map(batch, parts):
            out.update(got)
    return out


def forward(exe: str, args: list[str]) -> int:
    os.execv(exe, [exe, *args])
    return 127  # execv does not return


def main(args: list[str]) -> int:
    exe = os.environ.get("DD_ROADMAP_REAL_GH", "")
    cache_dir = os.environ.get("DD_ROADMAP_CACHE", "")
    if not exe or not cache_dir:
        print("roadmap_board: run through tools/roadmap_check.py", file=sys.stderr)
        return 127
    cache = Path(cache_dir)
    targets = cache / "targets.json"

    if (len(args) == 4 and args[:3] == ["api", "graphql", "-f"]
            and args[3].startswith("query=query { repository(")):
        nums = [int(n) for n in re.findall(r"\bi\d+: issue\(number: (\d+)\)", args[3])]
        if nums:
            with locked(cache):
                if not targets.exists():
                    targets.write_text(json.dumps(sorted(set(nums))), encoding="utf-8")
        return forward(exe, args)

    if (len(args) == 7 and args[:2] == ["issue", "view"]
            and args[2].isdigit() and args[3] == "--repo"
            and args[5] == "--json" and args[6] in (STATE, EVIDENCE)
            and targets.is_file()):
        num, repo, kind = args[2], args[4], args[6]
        issues = cache / "issues.json"
        with locked(cache):
            if not issues.exists():
                nums = json.loads(targets.read_text(encoding="utf-8"))
                got = {"repo": repo, "issues": fetch(exe, repo, nums)}
                issues.write_text(json.dumps(got), encoding="utf-8")
            got = json.loads(issues.read_text(encoding="utf-8"))
        answer = (got["issues"].get(num, {}).get(kind)
                  if got.get("repo") == repo else None)
        if answer is not None:
            sys.stdout.write(json.dumps(answer))
            return 0
    return forward(exe, args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
