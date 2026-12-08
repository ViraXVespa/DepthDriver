#!/usr/bin/env python3
"""Wire this clone's git to the generated-file merge driver (once per clone).

    python tools/setup_merge_drivers.py

.gitattributes can name a merge driver (`merge=generated`) but cannot say
what command it runs — that lives in the clone's own git config, which is
not committed. This script writes it:

    merge.generated.name    "generated files: refuse mid-merge, regenerate after"
    merge.generated.driver  "<python> <this repo>/tools/merge_driver_generated.py %O %A %B %P"

The driver itself only refuses (loudly) and points at
tools/resolve_generated.py, which does the actual regeneration once the
merge has stopped. Running this script again just rewrites the same
values. To unwire the clone:

    git config --unset merge.generated.driver
    git config --unset merge.generated.name
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve()
NAME = "generated files: refuse mid-merge, regenerate after"


def main() -> int:
    top = subprocess.run(["git", "rev-parse", "--show-toplevel"],
                         capture_output=True, text=True)
    if top.returncode != 0:
        print("setup_merge_drivers: run this inside a clone of the repo")
        return 1
    root = top.stdout.strip()
    driver = f'"{sys.executable}" "{SCRIPT.parent / "merge_driver_generated.py"}" %O %A %B %P'
    for key, value in [("merge.generated.name", NAME),
                       ("merge.generated.driver", driver)]:
        run = subprocess.run(["git", "-C", root, "config", key, value],
                             capture_output=True, text=True)
        if run.returncode != 0:
            print(f"setup_merge_drivers: git config {key} failed: {run.stderr.strip()}")
            return 1
    print(f"setup_merge_drivers: this clone ({root}) now routes generated "
          "files to the merge driver:")
    print(f"  merge.generated.driver = {driver}")
    print("Merges that touch a generated file will stop with instructions; "
          "python tools/resolve_generated.py finishes them by regeneration.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
