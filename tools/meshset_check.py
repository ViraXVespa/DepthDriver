#!/usr/bin/env python3
"""Fail when the mesh set's committed manifest breaks its own contract.

The known-verdict mesh set (tools/meshset/, #801) is the court every
mesh-reviewer configuration faces before adoption: real kept and
machine-failed meshes, plus constructed defects, each enrolled with a
known verdict. Its contract is the committed manifest
(tools/meshset/manifest.yaml), and the set's own library
(tools/meshset/setlib.py) already knows how to judge it —
validate_manifest names, in plain words, a wrong schema, an entry
whose kind disagrees with its expected verdict, an expected claim
class no corroborate check exists for, a declared part the
corroborate geometry does not know, an enrolment missing one of its
measurements. Until this guard landed (issue #944) nothing ran that
judgement over the real manifest: the unit tests exercise the
machinery on synthetic manifests, so a broken contract in the
committed set — the set reviewers are scored against — passed every
check in the repo.

This guard is deliberately only the contract half. The set home —
the enrolled GLBs and their reference pictures, verified by
setlib.verify_entry (file present, sha256 still the enrolled one,
measurements still reading as enrolled) — lives beside the smoke
ledger on the machine that runs reviews, never in the repo, so no CI
run can hold it; that half stays a laptop-side check by construction,
and the live harness (tools/meshset/run.py --live) still runs where
a ComfyUI serves.

Run by tools/check_pr.py; run it by hand with
`python tools/meshset_check.py` (an alternate manifest can be named
with --manifest).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tools.meshset import setlib  # noqa: E402

DEFAULT_MANIFEST = REPO / "tools" / "meshset" / "manifest.yaml"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST,
                        help="the manifest to judge (default: the committed set's)")
    args = parser.parse_args(argv)
    try:
        doc = setlib.load_manifest(args.manifest)
    except (OSError, ValueError) as exc:
        print(f"meshset check: cannot load {args.manifest}: {exc}")
        return 1
    problems = setlib.validate_manifest(doc)
    if problems:
        print(f"meshset check: {args.manifest} breaks the mesh set's contract:")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print(f"meshset check: {args.manifest} holds "
          f"({len(doc['entries'])} entries, schema {doc['schema']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
