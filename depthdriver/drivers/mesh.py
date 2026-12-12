"""Mesh and refine runs with the one-body check, proportion measures, a smaller retry and the keep-file rule.

`plate()` frames a keyed subject on a black square (the long side fills canvas/1.1, the largest mass only) the way
the image-to-3D models expect: a picture carrying no real transparency is first cut off its flat background (the
cutout driver's keying), because a generated still arrives opaque on its coloured plate and the mesh step fed the
whole frame bakes that background into the mesh as a solid panel (#641). `run_mesh()` runs the catalog's `mesh`
workflow through ``stages`` (each a set of titled-widget overrides, tried in order; an out-of-memory error moves
to the next, smaller one), checks the .glb is one body (depthdriver.mesh.glb), refuses a mesh carrying a
background panel under the panel's own name (drivers/proportion.py) and, when the asset lists measures, checks its
front/side proportions. `run_refine()` does the same for a `refine` workflow (a mesh plus a picture; Hi3D passes
can be cut). A passing mesh is copied to ``<wip>/gen/<subject>-<step>.glb``; when that file exists the new one is
``-next.glb``, and a waiting ``-next.glb`` is never replaced. Every try is kept with a report.json.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image

from depthdriver.comfy.client import ComfyCancelled
from depthdriver.drivers import proportion
from depthdriver.imaging import _mask, crop
from depthdriver.mesh import glb

PLATE = 1024
SPAN = 1.1
# Hunyuan 3D 2.1 blueprint settings, then a smaller row for a fit failure.
HUNYUAN_STAGES = (
    {"Latent": {"resolution": 4096}, "Decode": {"octree_resolution": 256}},
    {"Latent": {"resolution": 3072}, "Decode": {"octree_resolution": 128}},
)
_OOM = ("out of memory", "outofmemory", "failed to allocate", "not enough memory", "cuda oom")


def fits_failure(message: str) -> bool:
    text = str(message).lower()
    return any(n in text for n in _OOM)


def largest_mass(im: Image.Image, alpha_min: int = 128) -> Image.Image:
    """Keep the largest 8-connected opaque mass; a speck must not shrink the figure."""
    rgba = im.convert("RGBA")
    arr = np.array(rgba)
    count, labels, areas, _border = _mask.components(arr[:, :, 3] >= alpha_min)
    if count < 2:
        return rgba
    best = int(np.argmax(areas[1:])) + 1
    arr[labels != best] = (0, 0, 0, 0)
    return Image.fromarray(arr, "RGBA")


def plate(im: Image.Image, *, canvas: int = PLATE, span: float = SPAN) -> tuple[Image.Image, int]:
    """A transparent subject on a black square, long side canvas/span. Returns (RGB plate, subject height px).

    A picture with no real transparency is cut off its flat background
    first (the cutout driver's keying, the house key): the body path's
    stills arrive opaque on their coloured plate, and plating the whole
    frame would hand the mesh step the background along with the figure —
    the step then bakes the background into the mesh as a solid panel
    (#641). A picture that already carries transparency is plated as it
    stands."""
    if span <= 1:
        raise ValueError("span must be greater than 1")
    from depthdriver.drivers.cutout import keyed

    solid = keyed(im)
    solid.putalpha(solid.getchannel("A").point(lambda v: 255 if v >= 128 else 0))
    solid = largest_mass(solid)
    box = crop.bbox(solid, 24)
    if not box:
        raise ValueError("plate has no subject")
    margin = round(canvas * (1 - 1 / span) / 2)
    fitted = crop.fit(solid, (canvas, canvas), margin=margin)
    found = crop.bbox(fitted, 24)
    base = Image.new("RGB", fitted.size, (0, 0, 0))
    base.paste(fitted, mask=fitted.getchannel("A"))
    return base, 0 if not found else found[3] - found[1]


def keep_path(wip: Path, subject: str, step: str) -> Path:
    """Where a passing mesh goes. The kept file stays until a person picks the new one."""
    gen = Path(wip) / "gen"
    kept = gen / f"{subject}-{step}.glb"
    if not kept.is_file():
        return kept
    nxt = gen / f"{subject}-{step}-next.glb"
    if nxt.is_file():
        raise ValueError(f"{nxt.name} is already on disk. Leave it until it wins.")
    return nxt


def judge(path: Path, gates: dict | None = None, **glb_kw) -> dict:
    """One-body check, then a background panel, then the asset's proportion measures when it lists any.

    The panel check (drivers/proportion.py) runs whether or not the asset
    lists measures: a mesh carrying its background as a plaque (#641) is
    not a body, and its verdict names the panel instead of reading the
    plaque's shape as proportion failures. The appendage check runs
    either way too (#1007): a sheet or train fused to the body is one
    piece with it, so it passed every gate that ran — and when the
    asset lists no measures, no silhouette read of any kind stood
    between it and a keep."""
    rep = glb.check(path, **glb_kw)
    out = {"ok": bool(rep["ok"]), "mesh": str(path), "verts": rep.get("verts"), "share": rep.get("share"),
           "pieces": rep.get("pieces"), "reason": rep.get("reason", "")}
    if out["ok"] and gates:
        sized = proportion.check_glb(Path(path), gates)
        out["proportion"] = sized["reason"]
        if not sized["ok"]:
            out["ok"], out["reason"] = False, sized["reason"]
    elif out["ok"]:
        panel = proportion.panel_verdict(Path(path))
        if panel:
            out["ok"], out["reason"] = False, panel["reason"]
            out["panel"] = panel
    if out["ok"]:
        appendage = proportion.appendage_verdict(Path(path))
        if appendage:
            out["ok"], out["reason"] = False, appendage["reason"]
            out["appendage"] = appendage
    return out


def _write_report(dest: Path, report: dict) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


def _tries(game, kind: str, dest: Path, stages, run_one, *, subject: str, step: str, gates: dict | None) -> dict:
    steps: list[dict] = []
    status, kept = "fail", ""
    stages = list(stages) or [{}]
    for index, widgets in enumerate(stages):
        row: dict = {"turn": index, "action": "stop", "set": widgets}
        try:
            got = Path(run_one(index, widgets))
            target = dest / f"turn-{index}.glb"
            if got.resolve() != target.resolve():
                target.write_bytes(got.read_bytes())
            row.update(judge(target, gates))
            if row["ok"]:
                gen = keep_path(game.wip, subject, step)
                gen.parent.mkdir(parents=True, exist_ok=True)
                gen.write_bytes(target.read_bytes())
                row["action"], status, kept = "kept", "pass", str(gen)
                steps.append(row)
                break
            row["error"] = row["reason"]
        except ComfyCancelled:
            raise  # a cancel is not a failed try: the wait already interrupted the run
        except ValueError as exc:
            row["error"] = str(exc)
            if fits_failure(row["error"]) and index + 1 < len(stages):
                row["action"] = "smaller"
        steps.append(row)
        if row["action"] == "stop":
            break
    report = {"kind": kind, "status": status, "turns": len(steps), "limit": len(stages), "steps": steps, "glb": kept}
    _write_report(dest, report)
    return report


def run_mesh(game, *, subject: str, image: Path | None = None, type_id: str, step: str, gates: dict | None = None,
             stages=None, seed: int = 3, workflow: str | None = None, client=None, dest: Path | None = None,
             cancelled=None, images: list[Path] | None = None) -> dict:
    """Picture to mesh through the stages until one passes; see the module docstring.

    One picture (`image`) is the standard route; `images` sends several instead — the
    multi-view layouts read front, left, back and right in workflow slot order.

    `cancelled` is a no-arg callable the run's wait polls: when it turns true the wait
    interrupts the run and raises `ComfyCancelled`, so a cancelled try keeps nothing."""
    from depthdriver.drivers import run as runner

    plates = [Path(p) for p in images] if images else ([Path(image)] if image is not None else [])
    if not plates:
        raise ValueError("run_mesh needs a picture")
    dest = Path(dest or Path(game.wip) / "review" / f"{subject}-{step}")
    dest.mkdir(parents=True, exist_ok=True)
    if stages is None:
        w = runner.choose(game, "mesh", workflow=workflow)
        stages = HUNYUAN_STAGES if w["id"].startswith("hunyuan-2.1") else [{}]

    def one(index, widgets):
        p = runner.run(game, "mesh", client=client, dest=dest / f"turn-{index}-out", type_id=type_id, step=step,
                       subject=subject, images=plates, seed=seed + index, workflow=workflow, set_widgets=widgets,
                       cancelled=cancelled)
        return p.dest

    return _tries(game, "mesh", dest, stages, one, subject=subject, step=step, gates=gates)


def run_refine(game, *, subject: str, mesh: Path, image: Path, type_id: str, step: str, gates: dict | None = None,
               passes: tuple[str, ...] | None = None, seed: int = 1, workflow: str | None = None, client=None,
               dest: Path | None = None, cancelled=None) -> dict:
    """Mesh + picture to a refined mesh; Hi3D can keep fewer passes (e.g. ("512", "1024")).

    `cancelled` rides into the run's wait like in `run_mesh`."""
    from depthdriver.drivers import run as runner

    dest = Path(dest or Path(game.wip) / "review" / f"{subject}-{step}")
    dest.mkdir(parents=True, exist_ok=True)

    def one(index, widgets):
        p = runner.run(game, "refine", client=client, dest=dest / f"turn-{index}-out", type_id=type_id, step=step,
                       subject=subject, images=[Path(image)], mesh=Path(mesh), seed=seed + index, workflow=workflow,
                       passes=passes, set_widgets=widgets, cancelled=cancelled)
        return p.dest

    return _tries(game, "refine", dest, [{}], one, subject=subject, step=step, gates=gates)
