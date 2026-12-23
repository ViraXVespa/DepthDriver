#!/usr/bin/env python3
"""The unit selection's partition, named shard by shard (issue #2478).

    python tools/ci_shard_verdict.py --base REF [--full]

ci.yml splits the unit phase across a four-way shard matrix (issue #860),
and the matrix's bare contexts could each read green on a shard that held
none of the selection — a context named for the tests, certifying a run
that never happened (issue #2371). The required context is therefore the
aggregate: ci.yml's test-verdict job needs the whole matrix and prints
this derivation in its summary, so the one green the merge reads names
what every shard executed.

The derivation re-runs the unit phase's own selection and partition
functions — imported below, not copied — so the naming cannot disagree
with the run it names: the change's files against the base, the
selection (or the whole suite under --full), and the deterministic
partition, the always-run set pinned whole to shard 0.
On a PR's landing head (issue #2317) the run it names is the full
suite, and ci.yml passes --full here under the same shape test, so
the naming covers that shape too.
A shard holding no modules is printed as holding none — the partition is
the verdict's evidence, stated whole, never rounded up to a pass.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import affected_tests  # noqa: E402
import check_pr  # noqa: E402

SHARDS = 4  # ci.yml's test matrix width; the two must move together.


def partition_lines(modules: set[str], count: int = SHARDS) -> list[str]:
    """One line per shard: its size and its modules, in partition order."""
    shards = check_pr.shard_partition(modules, affected_tests.ALWAYS_RUN, count)
    lines = []
    for index, shard in enumerate(shards):
        names = ", ".join(sorted(shard)) if shard else "(none)"
        lines.append(f"shard {index}/{count}: {len(shard)} modules — {names}")
    return lines


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base", default=None,
                    help="diff base (default: merge-base with origin/main)")
    ap.add_argument("--full", action="store_true",
                    help="the whole unit suite (the push-to-main form)")
    args = ap.parse_args(argv)
    try:
        files = affected_tests.changed_files(args.base)
    except RuntimeError as exc:
        print(f"ci_shard_verdict: {exc}", file=sys.stderr)
        return 2
    modules = (affected_tests.all_test_modules() if args.full
               else affected_tests.pr_modules(files))
    label = "full suite" if args.full else "affected + always-run cross-cutting"
    print(f"unit selection: {len(modules)} modules ({label}), "
          f"partitioned over {SHARDS} shards")
    for line in partition_lines(modules):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
