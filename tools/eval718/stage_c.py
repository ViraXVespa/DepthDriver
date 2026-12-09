"""Issue #718, stage C: the constructed discrimination case.

Takes the pinned hunyuan mesh (machine PASS, one component, Vira:
'fantastic') and removes its head — every face whose vertices all
sit in the top band of the body — producing a mesh with a genuine,
unambiguous defect of exactly the class the VL reviewers keep
hallucinating (a missing part). Its true verdict is FAIL by
construction. Sheets (old + sprite) are built with the pinned case's
own scenario and prompt, so the only difference from the pinned rows
is the result itself. Rows are appended to manifest.json under the
case id 'constructed:hunyuan-headless'.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from stage_a import HOME, SPRITE_SEGMENT, turntable_panels  # noqa: E402


def main() -> int:
    from depthdriver.mesh import glb
    from depthdriver.smoke import cases as cases_mod
    from depthdriver.smoke import review as review_mod

    manifest_path = HOME / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    pinned = next(r for r in manifest if r["case"] == "workflow:hunyuan-2.1"
                  and r["rep"] == "old")
    src = (HOME.parent / "queue" / "proof-709" / "smoke-artifacts"
           / "workflow--hunyuan-2.1" / "latest" / "item-art_00311_.glb")
    points, faces = glb.load(src)
    y = points[:, 1]
    cut = y.min() + 0.80 * (y.max() - y.min())
    keep = ~(points[faces].max(axis=1)[:, 1] > cut)
    damaged_faces = faces[keep]
    out_dir = HOME / "assets" / "constructed--hunyuan-headless"
    out_dir.mkdir(parents=True, exist_ok=True)
    damaged = glb.write_glb(out_dir / "hunyuan-headless.glb", points, damaged_faces)
    p2, f2 = glb.load(damaged)
    print("damaged mesh:", len(p2), "verts", len(f2), "faces (was",
          len(faces), ") cut at y >", round(float(cut), 3), flush=True)

    from depthdriver.smoke import media as media_mod

    case = next(c for c in cases_mod.derive_cases() if c.id == "workflow:hunyuan-2.1")
    reference = src.parent.parent / "inputs" / "silhouette.png"
    refs = [(reference, "The picture it built from.")]
    for rep in ("old", "sprite"):
        sheet_dir = HOME / "sheets" / "constructed--hunyuan-headless" / rep
        sheet_dir.mkdir(parents=True, exist_ok=True)
        if rep == "old":
            views = media_mod.mesh_views(damaged, sheet_dir / "mesh")
            panels = [p for p, _c in views] + [reference]
            caps = ([f"RESULT — {c}" for _p, c in views]
                    + ["REFERENCE — the picture it built from"])
            picture = review_mod.build_sheet(panels, sheet_dir / "sheet.png",
                                             captions=caps, cell=768)
            # The pinned row's prompt verbatim: same scenario, same ask —
            # only the result changed.
            prompt = pinned["prompt"]
        else:
            frames = turntable_panels(damaged, sheet_dir / "frames")
            panels = [p for p, _c in frames] + [reference]
            caps = ([f"RESULT — {c}" for _p, c in frames]
                    + ["REFERENCE — the picture it built from"])
            picture = review_mod.build_sheet(panels, sheet_dir / "sheet.png",
                                             captions=caps, cell=512)
            prompt = next(r["prompt"] for r in manifest
                          if r["case"] == "workflow:hunyuan-2.1" and r["rep"] == "sprite")
        manifest.append({
            "case": "constructed:hunyuan-headless", "rep": rep,
            "sheet": str(picture), "prompt": prompt,
            "machine_verdict": "fail (constructed: head removed)",
            "fingerprint": None,
            "stats": {"vertices": int(len(p2)), "faces": int(len(f2))},
            "measures": None,
        })
        print("built constructed", rep, picture, flush=True)
    manifest_path.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print("manifest rows:", len(manifest), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
