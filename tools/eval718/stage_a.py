"""Issue #718 evaluation, stage A: build the test set on the laptop.

Reads the REAL smoke ledger read-only, picks the pinned case
(workflow:hunyuan-2.1, machine PASS), a machine-PASS sanity case
(workflow:hi3d-int8) and a machine-FAIL mesh case (preferring
action:body@boss/model), copies their kept GLBs and recorded input
pictures into the eval folder, and builds the two review sheets per
case with the production code:

- rep "old": exactly what review_entry shows today — the clay views
  from smoke/media.mesh_views composed by review.build_sheet at cell
  768, references appended, prompt from review.assemble_prompt.
- rep "sprite": a turntable sprite sheet — eight clay frames of the
  same body turning in place (front, front-right, right, back-right,
  back, back-left, left, front-left), composed at cell 512 with the
  same references appended, and the same prompt with the scenario's
  panel description swapped for sprite-sheet words.

Writes manifest.json beside the sheets. Run with the repo venv python
and PYTHONPATH at this repo clone; EVAL718_HOME overrides the output
folder (default C:\\Users\\Vira\\Muse\\eval-718).
"""
from __future__ import annotations

import copy
import json
import math
import os
import shutil
import sys
from pathlib import Path

import numpy as np

HOME = Path(os.environ.get("EVAL718_HOME", r"C:\Users\Vira\Muse\eval-718"))

SPRITE_DIRECTIONS = ("front", "front-right", "right", "back-right",
                     "back", "back-left", "left", "front-left")

SPRITE_SEGMENT = (
    "The attached results are that body drawn in plain grey clay as a "
    "turntable sprite sheet: eight frames in reading order (left to right, "
    "top to bottom) showing ONE single body turning in place — the front, "
    "the front-right, the right, the back-right, the back, the back-left, "
    "the left and the front-left — the way a game sprite sheet shows one "
    "character from every direction, with no colour or texture, because "
    "what is being judged is the body's shape. Judge the one body across "
    "the frames together, never frame by frame: a part that appears in "
    "several frames is one part seen from several sides, not a duplicate "
    "and not an inconsistency. How long a part looks changes with the "
    "angle: an arm held out to the side shows its full length in the side "
    "frames and lies foreshortened against the torso in the front and back "
    "frames, and a hanging arm reads narrower than an arm held out. Judge "
    "the body against the reference's pose, differences included: if the "
    "reference figure holds one arm out and the other down, the body is "
    "meant to do the same, and that difference is the pose done right, not "
    "a misalignment. The clay is shape only — it has no face, no features, "
    "no colour and no surface detail, and none of those are missing: they "
    "are not part of what is being judged.")


def turntable_panels(glb_path: Path, out_dir: Path) -> list[tuple[Path, str]]:
    """Eight clay frames of one body turning in place, sprite-sheet order."""
    from depthdriver.mesh import glb
    from depthdriver.smoke import media as media_mod

    points, faces = glb.load(Path(glb_path))
    if not len(points) or not len(faces):
        return []
    out_dir.mkdir(parents=True, exist_ok=True)
    elevation = math.radians(25.0)
    out: list[tuple[Path, str]] = []
    for i, words in enumerate(SPRITE_DIRECTIONS):
        theta = math.radians(45.0 * i)
        viewer = np.array([math.sin(theta) * math.cos(elevation),
                           math.sin(elevation),
                           math.cos(theta) * math.cos(elevation)])
        target = out_dir / f"frame-{i + 1}-{words}.png"
        media_mod._clay_render(points, faces, viewer, np.array([0.0, 1.0, 0.0])).save(target)
        out.append((target, f"frame {i + 1} of the turntable — the body from the {words}"))
    return out


def components(points: np.ndarray, faces: np.ndarray) -> int:
    """Connected components of the face graph (union-find over vertices)."""
    parent = list(range(len(points)))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    used = np.unique(faces)
    for a, b, c in faces:
        ra, rb, rc = find(int(a)), find(int(b)), find(int(c))
        if ra != rb:
            parent[ra] = rb
        if rb != rc:
            parent[rb] = rc
    return len({find(int(v)) for v in used})


def main() -> int:
    from depthdriver.smoke import artifacts as artifacts_mod
    from depthdriver.smoke import cases as cases_mod
    from depthdriver.smoke import ledger as ledger_mod
    from depthdriver.smoke import media as media_mod
    from depthdriver.smoke import review as review_mod

    real_ledger = ledger_mod.ledger_path()
    print("real ledger:", real_ledger, flush=True)
    doc = ledger_mod.load(real_ledger)
    all_cases = {c.id: c for c in cases_mod.derive_cases()}

    wanted = ["workflow:hunyuan-2.1", "workflow:hi3d-int8"]
    fail_candidates = []
    for cid, case in all_cases.items():
        if case.judge != "mesh":
            continue
        entry = (doc.get("cases") or {}).get(cid)
        if entry and entry.get("verdict") == "fail":
            fail_candidates.append(cid)
    fail_candidates.sort(key=lambda c: (c != "action:body@boss/model", c))
    print("machine-fail mesh cases:", fail_candidates, flush=True)
    wanted += fail_candidates
    print("test set:", wanted, flush=True)

    out_root = HOME / "assets"
    sheets_root = HOME / "sheets"
    manifest: list[dict] = []
    fail_built = False
    for cid in wanted:
        if cid in fail_candidates and fail_built:
            continue
        case = all_cases[cid]
        entry = (doc.get("cases") or {}).get(cid)
        if entry is None:
            print("NO ENTRY", cid, flush=True)
            continue
        key = artifacts_mod.case_key(cid)
        case_dir = out_root / key
        case_dir.mkdir(parents=True, exist_ok=True)
        # Copy the kept mesh and recorded input pictures locally.
        shown = review_mod.result_panels(case, entry, sheet_dir=case_dir / "old-panels",
                                         ledger_file=real_ledger)
        if shown is None:
            print("NOT REVIEWABLE", cid, flush=True)
            continue
        references = review_mod.reference_images(case, entry, ledger_file=real_ledger)
        mesh_path = None
        for ref in entry.get("artifacts") or []:
            if ref.get("kind") == "mesh":
                mesh_path = artifacts_mod.locate(ref, real_ledger)
        stats = {}
        if mesh_path is not None:
            from depthdriver.mesh import glb

            points, faces = glb.load(mesh_path)
            stats = {"vertices": int(len(points)), "faces": int(len(faces)),
                     "components": components(points, faces)}
        print(cid, "verdict:", entry.get("verdict"), "stats:", stats, flush=True)

        for rep in ("old", "sprite"):
            sheet_dir = sheets_root / key / rep
            sheet_dir.mkdir(parents=True, exist_ok=True)
            if rep == "old":
                images, captions = shown
                panels = images + [p for p, _d in references]
                caps = captions + [f"REFERENCE — {d.rstrip('.')}" for _p, d in references]
                picture = review_mod.build_sheet(
                    panels, sheet_dir / "sheet.png", captions=caps, cell=768)
                prompt = review_mod.assemble_prompt(case, entry, references,
                                                    result_count=len(images))
            else:
                frames = turntable_panels(mesh_path, sheet_dir / "frames")
                panels = [p for p, _c in frames] + [p for p, _d in references]
                caps = ([f"RESULT — {c}" for _p, c in frames]
                        + [f"REFERENCE — {d.rstrip('.')}" for _p, d in references])
                picture = review_mod.build_sheet(
                    panels, sheet_dir / "sheet.png", captions=caps, cell=512)
                sprite_case = copy.copy(case)
                scenario = case.scenario or cases_mod.GENERIC_SCENARIO
                note = cases_mod._CLAY_VIEWS_NOTE
                assert note in scenario, f"clay note missing from scenario of {cid}"
                head, _sep, tail = scenario.partition(note)
                head = head.split("The attached results are")[0]
                sprite_case.scenario = head + SPRITE_SEGMENT + tail
                prompt = review_mod.assemble_prompt(sprite_case, entry, references,
                                                    result_count=len(frames))
            manifest.append({
                "case": cid, "rep": rep, "sheet": str(picture),
                "prompt": prompt, "machine_verdict": entry.get("verdict"),
                "fingerprint": entry.get("fingerprint"), "stats": stats,
                "measures": entry.get("measures"),
            })
            print("built", cid, rep, picture, flush=True)
            if cid in fail_candidates:
                fail_built = True
    (HOME / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print("manifest rows:", len(manifest), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
