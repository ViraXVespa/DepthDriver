"""The roadmap check batches its fallback reads of live GitHub issues."""
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.helpers import REPO

spec = importlib.util.spec_from_file_location("roadmap_board", REPO / "tools" / "roadmap_board.py")
board = importlib.util.module_from_spec(spec)
spec.loader.exec_module(board)

FAKE_GH = r"""
import json, os, re, sys
args = sys.argv[1:]
with open(os.environ["FAKE_GH_LOG"], "a") as f:
    f.write(json.dumps(args) + "\n")

def conn(nodes, more=False):
    return {"pageInfo": {"hasNextPage": more}, "nodes": nodes}

if args[:2] == ["api", "graphql"]:
    q = args[3]
    if "g0: issues" in q or os.environ.get("FAKE_GH_FAIL"):
        sys.exit(1)
    repo = {}
    for n in map(int, re.findall(r"i(\d+): issue\(number:", q)):
        repo["i%d" % n] = None if n == 3 else {
            "number": n, "state": "CLOSED", "title": "Issue %d" % n,
            "labels": conn([{"name": "row:core"}]), "milestone": None,
            "body": "body", "comments": conn([{"body": "comment"}], more=(n == 2)),
        }
    print(json.dumps({"data": {"repository": repo}}))
    sys.exit(1 if "i3: issue" in q else 0)
if args[:2] == ["issue", "view"]:
    print(json.dumps({"fallback": args[2]}))
    sys.exit(1 if args[2] == "3" else 0)
print(json.dumps({"forwarded": args}))
"""

RUNNER = r"""
import json, subprocess, sys
out = []
for args in json.loads(sys.argv[1]):
    r = subprocess.run(["gh", *args], capture_output=True, text=True)
    out.append([r.returncode, json.loads(r.stdout) if r.stdout.strip() else None])
print(json.dumps(out))
"""


@unittest.skipUnless(os.name == "posix", "the batched reader wraps gh on POSIX")
class RoadmapBoard(unittest.TestCase):
    def run_calls(self, fail=False):
        query = ('query=query { repository(owner: "o", name: "r") { g0: issues(first: 100) '
                 '{ nodes { number } } i1: issue(number: 1) { number } '
                 'i2: issue(number: 2) { number } i3: issue(number: 3) { number } } }')
        calls = [["api", "graphql", "-f", query]]
        for kind in (board.STATE, board.EVIDENCE):
            for n in (1, 2, 3):
                calls.append(["issue", "view", str(n), "--repo", "o/r", "--json", kind])
        calls.append(["pr", "list"])
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            bindir, cache = base / "bin", base / "cache"
            bindir.mkdir()
            cache.mkdir()
            gh = bindir / "gh"
            gh.write_text("#!" + sys.executable + "\n" + FAKE_GH)
            gh.chmod(0o755)
            log = base / "log"
            env = {"PATH": str(bindir) + os.pathsep + os.environ.get("PATH", ""),
                   "FAKE_GH_LOG": str(log), "FAKE_GH_FAIL": "1" if fail else ""}
            with mock.patch.dict(os.environ, env):
                run = board.check(str(cache), [sys.executable, "-c", RUNNER, json.dumps(calls)])
            self.assertEqual(run.returncode, 0, run.stderr)
            rows = [json.loads(line) for line in log.read_text().splitlines()]
            return json.loads(run.stdout), rows

    def test_issue_reads_share_one_batch_and_incomplete_reads_fall_back(self):
        out, log = self.run_calls()
        self.assertEqual(out[1], [0, {"number": 1, "state": "CLOSED", "title": "Issue 1",
                                      "labels": [{"name": "row:core"}], "milestone": None}])
        self.assertEqual(out[4], [0, {"body": "body", "comments": [{"body": "comment"}]}])
        # Issue 2 has more comments than the batch read; issue 3 is missing.
        self.assertEqual(out[5], [0, {"fallback": "2"}])
        self.assertEqual(out[3], [1, {"fallback": "3"}])
        self.assertEqual(out[6], [1, {"fallback": "3"}])
        self.assertEqual(out[7], [0, {"forwarded": ["pr", "list"]}])
        self.assertEqual(sum(1 for a in log if a[:2] == ["api", "graphql"]), 2)
        self.assertEqual(sum(1 for a in log if a[:2] == ["issue", "view"]), 3)

    def test_a_failed_batch_falls_back_to_the_original_reads(self):
        out, log = self.run_calls(fail=True)
        self.assertEqual(out[1], [0, {"fallback": "1"}])
        self.assertEqual(out[3][0], 1)
        self.assertEqual(sum(1 for a in log if a[:2] == ["api", "graphql"]), 2)
        self.assertEqual(sum(1 for a in log if a[:2] == ["issue", "view"]), 6)


if __name__ == "__main__":
    unittest.main()
