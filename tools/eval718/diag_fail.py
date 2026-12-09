"""Issue #718: why are the machine-FAIL action meshes not reviewable?

For each machine-fail mesh case in the real ledger: print the kept
mesh reference, whether artifacts.locate finds the file, and — when
it does — whether depthdriver.mesh.glb.load can read it (the review
step shows a mesh through exactly that loader).
"""
from __future__ import annotations

import sys
from pathlib import Path


def main() -> int:
    from depthdriver.smoke import artifacts as artifacts_mod
    from depthdriver.smoke import cases as cases_mod
    from depthdriver.smoke import ledger as ledger_mod

    real_ledger = ledger_mod.ledger_path()
    doc = ledger_mod.load(real_ledger)
    for case in cases_mod.derive_cases():
        if case.judge != "mesh":
            continue
        entry = (doc.get("cases") or {}).get(case.id)
        if not entry or entry.get("verdict") != "fail":
            continue
        print("CASE", case.id, flush=True)
        for ref in entry.get("artifacts") or []:
            if ref.get("kind") != "mesh":
                continue
            print("  ref:", ref, flush=True)
            path = artifacts_mod.locate(ref, real_ledger)
            print("  located:", path, flush=True)
            if path is not None:
                from depthdriver.mesh import glb

                try:
                    points, faces = glb.load(Path(path))
                    print("  loads:", len(points), "verts", len(faces), "faces", flush=True)
                except Exception as exc:
                    print("  LOAD FAILS:", type(exc).__name__, exc, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
