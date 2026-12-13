"""The body step's two routes: mesh and sprite (issue #1218).

A step that needs a mesh asks for an approved 3D model before it can
finish. A type can declare a `route` field on such a step instead, and
then the subject's own record says which route its body takes:

- mesh (the default, and the only route a step without the field has):
  the step finishes on an approved mesh, exactly as it always has.
- sprite: the step finishes on the subject's 2D material — its approved
  body pictures, measured where they stand. The measurement is stored
  on the record as the step's *read* (the section's `read`, beside its
  `data`): every measure the subject lists either carries the value the
  silhouette reader took from a named picture, with that provenance
  written beside it, or stands UNMEASURED with the reason. Nothing is
  invented to fill the space a mesh would have filled.

A read stands only while it is current: it is keyed by a fingerprint of
what it was taken from — the route, the measure list and bands it
answered, and the approved pictures themselves — so approving a
different picture, changing the list, or switching the route makes the
step ask for a fresh read instead of standing on a stale one. The
fingerprint and the picture list are read off the record itself (its
own stills and approvals), so every surface that can see the record
judges the read's currency the same way.

This module is the pure record half: no files are opened here. Taking
the read — opening the pictures and measuring them — is the data
layer's work (depthdriver.data.bodyroute).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROUTES = ("mesh", "sprite")
READ_KIND = "sprite-measures"
PICTURE_EXT = {".png", ".jpg", ".jpeg", ".webp"}


def route_field(spec: dict) -> bool:
    """Whether a step's spec declares the route option at all."""
    return any(fd.get("key") == "route" for fd in spec.get("fields") or [])


def route_of(data: dict | None) -> str:
    """The route a subject's step data names; mesh when it names none
    (a record written before the option existed is on the mesh route)."""
    route = (data or {}).get("route")
    return route if route in ROUTES else "mesh"


def recorded_pictures(doc: dict, step: str) -> list[dict]:
    """The step's approved pictures as the record itself names them, in
    the order the record took them: each still the record holds whose
    approval stands, as the file the approval kept and the view the
    approval or the still's own row tags (None when neither tags one —
    the silhouette reader's own classification is the read's to use).
    Meshes, clips and sounds are not pictures, and a still whose kept
    file the approval does not name was never committed anywhere the
    record can stand on."""
    ui = doc.get("studio") or {}
    approvals = ui.get("approvals") or {}
    out: list[dict] = []
    for row in ui.get("stills") or []:
        if not isinstance(row, dict):
            continue
        appr = approvals.get(row.get("path") or "") or {}
        if appr.get("state") != "approved":
            continue
        if (appr.get("step") or row.get("step")) != step:
            continue
        kept = appr.get("kept")
        if not kept or Path(str(kept)).suffix.lower() not in PICTURE_EXT:
            continue
        out.append({"path": str(kept), "view": appr.get("view") or row.get("view")})
    return out


def fingerprint(doc: dict, step: str, data: dict | None) -> str:
    """What a sprite read of this step stands on, as one digest: the
    route, the measure list and bands it answered, and the approved
    pictures it was taken from."""
    pictures = sorted(({"path": p["path"], "view": p["view"]} for p in recorded_pictures(doc, step)),
                      key=lambda p: (p["path"], p["view"] or ""))
    basis = {"route": route_of(data), "measures": (data or {}).get("measures") or [],
             "bands": (data or {}).get("bands") or {}, "pictures": pictures}
    return hashlib.sha256(json.dumps(basis, sort_keys=True).encode("utf-8")).hexdigest()


def stored_read(doc: dict, step: str) -> dict | None:
    """The read stored on the step's section, or None when there is none
    (or what is stored is not a sprite measures read)."""
    section = (doc.get("sections") or {}).get(step) or {}
    read = section.get("read")
    if not isinstance(read, dict) or read.get("kind") != READ_KIND:
        return None
    return read


def current_read(doc: dict, step: str, data: dict | None) -> dict | None:
    """The step's stored read when it still stands on what the record
    holds now — the route is sprite and the fingerprint matches. A stale
    read is no read: the step asks for a fresh one."""
    if route_of(data) != "sprite":
        return None
    read = stored_read(doc, step)
    if read is None or read.get("fingerprint") != fingerprint(doc, step, data):
        return None
    return read
