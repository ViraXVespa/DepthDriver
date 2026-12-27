"""Pose variants under a face reference: the face drawn fresh, and
proved drawn (issue #1106).

The audit's finding: production held a subject's face across pose
keys by copying the master key's face pixels into every key, so the
finished film evidenced nothing about the tool holding a face. This
driver is the generation path that replaces the paste:

- the subject's **face reference** is resolved — her filled
  detail/face ref when the pool has one, else the face zone cropped
  from her identity front, else the face zone cropped from the
  master key itself (`dd img face-crop` is the same crop by hand);
- each pose variant is an **edit run from the master key with the
  face reference riding as the second picture**, and the ask says
  what the pictures mean: draw that same face fresh in this pose —
  do not paste it. The face in a made key is the model's drawing,
  never this module's pixels: nothing here composites, warps or
  pastes a face into a result;
- every made key is **gated by the face-hold check**
  (`imaging.facereg`) against the master before it is accepted: a
  key whose face drifted is rejected with the check's own words, and
  a key whose face is the master's pixels — the old compensation,
  however it got there — is rejected as a copy, not a hold.

`generate` is a callable so the whole loop runs without a model in
tests; the default builds the real one from the catalog's edit
workflow, the way ref_fill's fills do. A live run needs the model
host; the gate and the path around it are exercised end to end here.
"""
from __future__ import annotations

import zlib
from pathlib import Path
from typing import Callable

from PIL import Image

from depthdriver import video_ingest
from depthdriver.comfy.client import ComfyCancelled
from depthdriver.data import refs as data_refs
from depthdriver.drivers import ref_fill
from depthdriver.imaging import facereg, imgio

FACE_FAMILY = "detail"
FACE_SLOT = "face"
POSE_FAMILY = "actions"

_ASK = ("The same subject, {words}. The second picture is the subject's "
        "face — draw that same face fresh in this pose; do not paste it.")


def planned_poses(store, type_id: str) -> list[dict]:
    """The poses the plan names for this type: the actions family's
    slots, each with its words, in declaration order. Empty when the
    type has no actions family — the caller names poses itself then."""
    families = data_refs.load_families(store.game)
    fam = data_refs.family_for(families, POSE_FAMILY)
    if fam is None or fam not in data_refs.families_for_type(families, type_id):
        return []
    return [{"slot": slot["id"], "words": slot.get("words") or slot["id"]}
            for slot in fam.get("slots") or []]


def face_reference(game, store, type_id: str, subject_id: str,
                   master: Path) -> dict:
    """The face a pose variant is drawn under: {path, origin}. The
    subject's own detail/face ref when she has one filled; else her
    face zone cropped from the identity front; else from the master
    key itself. A crop is a *reference* — it steers the drawing and
    is never pasted into a result."""
    for entry in data_refs.run_pool(store, type_id, subject_id,
                                    extract_frames=video_ingest.extract_frames,
                                    format_time=video_ingest.format_time):
        if (entry["family"] == FACE_FAMILY and entry["slot"] == FACE_SLOT
                and entry["exists"]):
            return {"path": entry["file"],
                    "origin": "the subject's filled detail/face ref"}
    for entry in data_refs.identity_entries(
            store, type_id, subject_id,
            extract_frames=video_ingest.extract_frames,
            format_time=video_ingest.format_time):
        if entry["slot"] == "front" and entry["exists"]:
            crop = facereg.face_crop(imgio.load(entry["file"]))
            if crop is not None:
                out = game.wip / "face-ref" / f"{subject_id}-face.png"
                imgio.save(crop, out)
                return {"path": out,
                        "origin": "the face zone cropped from the identity front"}
    crop = facereg.face_crop(imgio.load(master))
    if crop is None:
        raise ValueError("no face could be read in the master key, so there is "
                         "no face to hold — a pose variant needs a master whose "
                         "face reads (dd img faces names what a face read needs)")
    out = game.wip / "face-ref" / f"{subject_id}-face.png"
    imgio.save(crop, out)
    return {"path": out, "origin": "the face zone cropped from the master key"}


def _seed_for(subject_id: str, slot: str) -> int:
    return 7000 + zlib.crc32(f"{subject_id}/pose/{slot}".encode()) % 9000


def _default_generate(game, store, doc: dict, step: str, fields: dict, *,
                      client, cancelled):
    def generate(*, images, prompt, adjust, dest, seed, step):
        from depthdriver.drivers import run as runner
        plan = runner.run(game, "edit", client=client, dest=dest,
                          type_id=doc["type"], step=step, subject=doc["id"],
                          fields=fields, images=list(images), prompt=prompt,
                          adjust=adjust, seed=seed, store=store,
                          cancelled=cancelled)
        return Path(plan.dest)
    return generate


def run_pose_variants(game, store, type_id: str, subject_id: str, master, poses, *,
                      generate: Callable | None = None, client=None, seed: int | None = None,
                      log: Callable[[str], None] = print,
                      cancelled: Callable[[], bool] | None = None) -> dict:
    """Make pose variants of an established subject, each face drawn
    fresh under her face reference, each gated by the face-hold check.

    `master` is the established key whose face is held; `poses` is a
    list of {"slot", "words"} (see `planned_poses` for the plan's
    own). Returns a report: {"subject", "master", "face_reference",
    "accepted", "rejected", "errors", "set"} — accepted keys carry
    the check's measurements, rejected keys carry its problems
    verbatim, and "set" is the hold check over the master plus every
    accepted key. One pose's failure never burns the rest of the run;
    a cancel stops it whole."""
    doc = ref_fill._load(store, type_id, subject_id)
    master = Path(master)
    if not master.is_file():
        raise ValueError(f"the master key {master} is not there — a pose variant "
                         f"is a variant of an established key")
    master_im = imgio.load(master)
    if facereg.face_read(master_im) is None:
        raise ValueError("no face could be read in the master key, so there is "
                         "no face to hold — a pose variant needs a master whose "
                         "face reads (dd img faces names what a face read needs)")
    ref = face_reference(game, store, type_id, subject_id, master)
    step = ref_fill.fill_step(game, type_id, POSE_FAMILY)
    fields = ((doc.get("sections") or {}).get(step) or {}).get("data") or {}
    if generate is None:
        generate = _default_generate(game, store, doc, step, fields,
                                     client=client, cancelled=cancelled)
    report: dict = {"subject": subject_id, "master": str(master),
                    "face_reference": {"path": str(ref["path"]), "origin": ref["origin"]},
                    "accepted": [], "rejected": [], "errors": []}
    accepted_ims: list[Image.Image] = []
    for pose in poses:
        if cancelled and cancelled():
            raise ComfyCancelled("Cancelled")
        slot, words = pose["slot"], pose.get("words") or pose["slot"]
        ask = _ASK.format(words=words)
        dest = game.wip / "gen" / f"{subject_id}-pose-{slot}"
        try:
            made = Path(generate(images=[master, ref["path"]], prompt=None,
                                 adjust=ask, dest=dest,
                                 seed=seed if seed is not None
                                 else _seed_for(subject_id, slot),
                                 step=step))
        except ComfyCancelled:
            raise
        except Exception as exc:  # one pose's failure never burns the run
            report["errors"].append({"slot": slot, "why": str(exc)})
            continue
        try:
            made_im = imgio.load(made)
            verdict = facereg.check_faces([master_im, made_im])
        except ValueError as exc:
            report["rejected"].append({"slot": slot, "path": str(made),
                                       "problems": [str(exc)]})
            continue
        if verdict["ok"]:
            log(f"pose {slot}: the face holds ({ref['origin']})")
            report["accepted"].append(
                {"slot": slot, "path": str(made),
                 "measurements": verdict["measurements"]["comparisons"][1]})
            accepted_ims.append(made_im)
        else:
            log(f"pose {slot}: rejected — {'; '.join(verdict['problems'])}")
            report["rejected"].append({"slot": slot, "path": str(made),
                                       "problems": verdict["problems"]})
    report["set"] = facereg.faces_report([master_im, *accepted_ims])
    return report
