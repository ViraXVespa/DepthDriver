"""The pre-flight card's reference assembly (issue #766).

`run_refs` computes what a run of a chosen workflow would be fed from a
subject's pool and the style lock, and who chose each ref — by the same
`assemble_refs` the driver's plan() runs, over the pick and drop the card
sends, so the card cannot promise what the run will not do. It lives
outside backend.py because the backend is at its file cap; the read is a
pure function of the backend's game, store and path shortening.
"""
from pathlib import Path


def run_refs(backend, doc: dict, step: str, w: dict,
             pick: list[str], drop: list[str], working: int) -> dict | None:
    """The assembly for one run-plan read: the fed refs with who chose
    each, the refs selected but not fed, and the subject's pool (so the
    card can offer the rest for this run). None when the workflow takes
    no reference pictures at all. A workflow whose file cannot be read
    is NOT that: it returns the `error` shape, in the loader's own plain
    words, so the card can warn instead of showing nothing wrong. The
    style layer is composed the way plan() composes it; a composition
    that refuses (a tag name with no pool behind it) lends no style refs
    here — the run itself will say so in its own words when it is
    planned. A pick the assembly refuses is carried as the result's
    `error`, in the assembly's own plain words, for the card to show.
    `working` is how many of the workflow's picture slots the run's own
    pictures take; the assembly's room is what is left."""
    from depthdriver import shared, video_ingest
    from depthdriver.comfy import workflows as W
    from depthdriver.data.refs import assemble_refs, associations_for_run, run_pool
    from depthdriver.style import compose as compose_mod
    from depthdriver.style.compose import PICTURE_KINDS

    if w["kind"] not in PICTURE_KINDS:
        return None
    try:
        pool = run_pool(backend.store, doc["type"], doc["id"],
                        extract_frames=video_ingest.extract_frames,
                        format_time=video_ingest.format_time)
    except ValueError:
        pool = []
    shown_pool = [{"path": e["path"], "name": e["name"], "family": e["family"],
                   "slot": e["slot"], "source": e["source"], "exists": e["exists"],
                   "file": backend.rel(e["file"]) if e["exists"] else None}
                  for e in pool]
    if not w.get("file"):
        return {"error": "What this run would be shown cannot be worked out — "
                         "the workflow has no file saved yet.", "pool": shown_pool}
    try:
        ui = W.load(shared("workflows") / w["file"])
        slots = len(W.picture_slots(ui))
    except Exception as exc:
        return {"error": f"What this run would be shown cannot be worked out — {exc}.",
                "pool": shown_pool}
    fields = ((doc.get("sections") or {}).get(step) or {}).get("data") or {}
    try:
        style_paths = [Path(r) for r in compose_mod.compose(
            backend.game, doc["type"], step, kind=w["kind"], fields=fields)["refs"]
            if Path(r).is_file()]
    except Exception:
        style_paths = []
    try:
        assembly = assemble_refs(backend.store, doc["type"], doc["id"], style_paths,
                                 pick=pick, drop=drop,
                                 room=max(0, slots - working),
                                 refuse_overflow=not working,
                                 situation={"step": step, "kind": w["kind"],
                                            "workflow": w["id"]},
                                 associations=associations_for_run(
                                     backend.game, doc["type"], step, w),
                                 extract_frames=video_ingest.extract_frames,
                                 format_time=video_ingest.format_time)
    except ValueError as exc:
        return {"error": str(exc), "pool": shown_pool, "slots": slots}

    def shown(entry: dict) -> dict:
        try:
            file = backend.rel(entry["file"])
        except ValueError:
            file = None  # outside the project's own folders: named, not thumbnailed
        out = {"path": entry["path"], "name": entry["name"], "chose": entry["chose"],
               "family": entry["family"], "slot": entry["slot"], "file": file}
        if entry.get("via"):
            out["via"] = entry["via"]
        return out

    return {"fed": [shown(e) for e in assembly["fed"]],
            "dropped": [shown(e) for e in assembly["dropped"]],
            "warnings": assembly["warnings"],
            "pool": shown_pool, "slots": slots}
