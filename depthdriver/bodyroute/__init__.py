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
from typing import Protocol

ROUTES = ("mesh", "sprite")
READ_KIND = "sprite-measures"
PICTURE_EXT = {".png", ".jpg", ".jpeg", ".webp"}


class PictureRegistry(Protocol):
    """The picture registry's two reads this module works through —
    the store's registry module (depthdriver.core.pictures) satisfies
    it, handed in by the caller (issue #1794): this module is the pure
    record half and may not reach into the store for them."""

    def registry(self, doc: dict) -> dict: ...
    def picture_file(self, entry: dict) -> object: ...


def route_field(spec: dict) -> bool:
    """Whether a step's spec declares the route option at all."""
    return any(fd.get("key") == "route" for fd in spec.get("fields") or [])


def route_of(data: dict | None) -> str:
    """The route a subject's step data names; mesh when it names none
    (a record written before the option existed is on the mesh route)."""
    route = (data or {}).get("route")
    return route if route in ROUTES else "mesh"


def sprite_only(game) -> bool:
    """Whether bodies here are 2D only (issue #3044): the project says
    `[uses] bodies = "2d"`, or it says nothing and this machine's hardware
    profile leaves the mesh kind out. Read once per loaded game."""
    known = getattr(game, "_sprite_only", None)
    if known is not None:
        return known
    bodies = ((getattr(game, "config", None) or {}).get("uses") or {}).get("bodies")
    if bodies is not None:
        found = str(bodies) == "2d"
    else:
        from depthdriver.config.host import load_host
        from depthdriver import hwprofiles as profiles

        found = profiles.left_out("mesh", getattr(game, "models", {}), profiles.active(load_host())) is not None
    try:
        game._sprite_only = found
    except AttributeError:
        pass
    return found


def step_route(game, spec: dict, data: dict | None) -> str | None:
    """The route one step of this game takes, or None when it has none.
    Where bodies are 2D only, every step that needs a mesh is on the sprite route."""
    if "mesh" in (spec.get("needs") or []) and sprite_only(game):
        return "sprite"
    return route_of(data) if route_field(spec) else None


def routed(game, spec: dict, data: dict | None) -> dict:
    """The step's data with the route it takes written in."""
    route = step_route(game, spec, data)
    return {**(data or {}), "route": route} if route else (data or {})


def recorded_pictures(doc: dict, step: str, pictures: PictureRegistry) -> list[dict]:
    """The step's approved pictures as the record itself names them, in
    the order the record took them: each picture in the record's
    registry whose approval stands, as the file it stands on — the
    committed copy an approval kept when one was made, else the file
    it was registered with — and the view its standing tags (None when
    it tags none — the silhouette reader's own classification is the
    read's to use). Meshes, clips and sounds are not pictures."""
    out: list[dict] = []
    for entry in pictures.registry(doc).values():
        if not isinstance(entry, dict):
            continue
        if entry.get("state") != "approved":
            continue
        if entry.get("step") != step:
            continue
        standing = pictures.picture_file(entry)
        if not standing or Path(str(standing)).suffix.lower() not in PICTURE_EXT:
            continue
        out.append({"path": str(standing), "view": entry.get("view")})
    return out


def fingerprint(doc: dict, step: str, data: dict | None, pictures: PictureRegistry) -> str:
    """What a sprite read of this step stands on, as one digest: the
    route, the measure list and bands it answered, and the approved
    pictures it was taken from."""
    pics = sorted(({"path": p["path"], "view": p["view"]} for p in recorded_pictures(doc, step, pictures)),
                  key=lambda p: (p["path"], p["view"] or ""))
    basis = {"route": route_of(data), "measures": (data or {}).get("measures") or [],
             "bands": (data or {}).get("bands") or {}, "pictures": pics}
    return hashlib.sha256(json.dumps(basis, sort_keys=True).encode("utf-8")).hexdigest()


def stored_read(doc: dict, step: str) -> dict | None:
    """The read stored on the step's section, or None when there is none
    (or what is stored is not a sprite measures read)."""
    section = (doc.get("sections") or {}).get(step) or {}
    read = section.get("read")
    if not isinstance(read, dict) or read.get("kind") != READ_KIND:
        return None
    return read


def current_read(doc: dict, step: str, data: dict | None, pictures: PictureRegistry) -> dict | None:
    """The step's stored read when it still stands on what the record
    holds now — the route is sprite and the fingerprint matches. A stale
    read is no read: the step asks for a fresh one."""
    if route_of(data) != "sprite":
        return None
    read = stored_read(doc, step)
    if read is None or read.get("fingerprint") != fingerprint(doc, step, data, pictures):
        return None
    return read
