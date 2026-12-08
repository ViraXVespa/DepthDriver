#!/usr/bin/env python3
"""Git merge driver for generated files: refuse, loudly, mid-merge.

Wired for the generated paths in .gitattributes (driver name `generated`);
tools/setup_merge_drivers.py points a clone's git config at this script.

A merge driver runs while the merge is still being computed — the working
tree still holds the pre-merge sources, so anything regenerated here would
bake in one side's sources and call it the merge. That is worse than a
conflict. So this driver never merges and never regenerates: it leaves the
file exactly as it was, exits non-zero so the merge stops with the file
still conflicted, and says on stderr what to run once the merge has
stopped and the merged sources are actually in the tree:

    python tools/resolve_generated.py

which regenerates every conflicted generated file from the merged sources
and stages the results. Git passes the driver's stderr through, so the
instruction lands where the person running the merge will see it.
"""
from __future__ import annotations

import sys


def main(argv: list[str]) -> int:
    # git substitutes %O %A %B %P: ancestor, ours, theirs, pathname.
    path = argv[4] if len(argv) > 4 else "this file"
    print(f"merge driver: {path} is a generated file and will not be "
          "merged as text.", file=sys.stderr)
    print("Regenerating it mid-merge is not safe: the tree still holds "
          "the pre-merge sources, so a regeneration now would bake in "
          "one side's sources.", file=sys.stderr)
    print("Let the merge stop, resolve any source conflicts by hand, then run:",
          file=sys.stderr)
    print("    python tools/resolve_generated.py", file=sys.stderr)
    print("which regenerates every conflicted generated file from the "
          "merged sources and stages it.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
