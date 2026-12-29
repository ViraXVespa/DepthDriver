"""Taking a sprite-route subject's body measures read (issue #1218).

The record half of the two routes — the route option, the stored read's
shape, its currency — lives in depthdriver.bodyroute, handed in on
the game at the load. This module
is the act: measure a subject's approved body pictures where they
stand and store the read on the record.

The read answers the subject's own measure list (the body step's
`measures` field), one entry per listed measure:

- a value, when a picture of an applicable view holds a silhouette the
  reader can measure: the number itself, the pixel widths behind a
  ratio, and the provenance — the picture's kept path, the view, and
  where the view came from (the picture's own tag, or the silhouette
  reader's classification when nothing tagged it).
- UNMEASURED with the reason, when it cannot: no approved picture of
  any applicable view holds a readable silhouette, or the silhouettes
  there are too small to measure. An unmeasured measure is a stated
  fact of the record, not a gap the step hides — the read is complete
  when every listed measure is accounted for, valued or named
  unmeasured.

Nothing here gates: bands and verdicts stay the proportion gate's
business on the tune and review paths. The read is evidence, stored
with its stamp and the fingerprint of what it was taken from, and the
step stands on it while that fingerprint matches (depthdriver.bodyroute).
"""
from __future__ import annotations

from depthdriver.config.host import who
from depthdriver.core import pictures as picreg
from depthdriver.core.store import Store
from depthdriver.grammar import now
from depthdriver.drivers import proportion

# The pixel widths a ratio's provenance carries: the widths the value
# was divided from, per measure.
_PX = {"head": ("head_px", "chest_px"), "thigh": ("thigh_px", "chest_px"),
       "calf": ("calf_px", "chest_px")}


def _routes(store: Store):
    """The body routes module, handed in on the game at the load
    (issue #1794): the route vocabulary and the read's fingerprint
    live in the machinery's package, and this layer may not import
    it. A game loaded without it is refused in plain words."""
    routes = store.game.body_routes
    if routes is None:
        raise ValueError("this game was loaded without its body routes — "
                         "load it through load_game, which hands them in")
    return routes


def _doc(store: Store, type_id: str, subject_id: str) -> dict:
    """One record, with get()'s refusals (this module cannot import the
    data package it belongs to, so the lines live here too)."""
    if type_id not in store.game.types:
        raise ValueError(f"unknown type {type_id!r}")
    doc = store.load(subject_id)
    if doc["type"] != type_id:
        raise ValueError(f"{subject_id} is a {doc['type']}, not a {type_id}")
    return doc


def _by_name(by: str | None) -> str:
    """Who is writing, by the house rule: the caller's name, else the host's."""
    return (by or "").strip() or who() or ""


def _readings_by_view(store: Store, pictures: list[dict]) -> dict[str, dict]:
    """Each recorded picture's silhouette readings, keyed by the view
    the picture stands as: its tagged view when it carries one, else
    the view its own silhouette reads as. A picture whose file is gone
    or which holds no silhouette contributes nothing here — the
    per-measure pass names that as its reason. The newest picture of a
    view stands for the view."""
    out: dict[str, dict] = {}
    for pic in pictures:
        path = store.game.root / pic["path"]
        if not path.is_file():
            continue
        tagged = pic.get("view") if pic.get("view") in proportion.VIEWS else None
        try:
            readings = proportion.silhouette_readings(path, view=tagged)
        except (ValueError, OSError):
            continue
        if readings is None:
            continue
        view = tagged or readings["view"]
        out[view] = {"picture": pic["path"], "view_from": "the picture's view tag" if tagged
                     else "the silhouette reader's classification", "readings": readings}
    return out


def build_sprite_read(store: Store, type_id: str, subject_id: str, step: str = "body",
                      *, by: str | None = None) -> dict:
    """Measure a sprite-route subject's approved body pictures and store
    the read on the record. Returns the saved record.

    Refuses in plain words when the step declares no route option, when
    the subject is not on the sprite route, when the step lists no
    measures or a name that is not a measure, and when the step holds
    no approved picture at all — a read taken from nothing would be a
    fabrication in the mesh route's clothing. A picture that cannot be
    measured does not refuse the read: the measures it would have
    answered stand UNMEASURED with the reason."""
    doc = _doc(store, type_id, subject_id)
    spec = store.game.step_spec(type_id, step)
    routes = _routes(store)
    if routes.step_route(store.game, spec, None) is None:
        raise ValueError(f"{type_id}/{step} declares no body route — its subjects "
                         f"finish the step on the mesh route, as always")
    data = routes.routed(store.game, spec, ((doc.get("sections") or {}).get(step) or {}).get("data"))
    if routes.route_of(data) != "sprite":
        raise ValueError(f"{subject_id}'s {step} step is on the mesh route — "
                         f"set its route to sprite before taking a sprite read")
    names = [str(m) for m in data.get("measures") or []]
    if not names:
        raise ValueError(f"{subject_id}'s {step} step lists no measures to read")
    for name in names:
        if proportion.measure_views(name) is None:
            raise ValueError(f"unknown measure {name}. "
                             f"Known measures: {', '.join(proportion.measure_names())}")
    pictures = _routes(store).recorded_pictures(doc, step, picreg)
    if not pictures:
        raise ValueError(f"{subject_id}'s {step} step holds no approved picture — "
                         f"there is nothing to take a read from")
    by_view = _readings_by_view(store, pictures)
    entries: list[dict] = []
    for name in names:
        views = proportion.measure_views(name) or ()
        field = proportion.measure_field(name)
        entry: dict | None = None
        unmeasurable: str | None = None
        for view in views:
            got = by_view.get(view)
            if got is None:
                continue
            readings = got["readings"]
            if not readings["measurable"]:
                unmeasurable = view
                continue
            entry = {"id": name, "view": view,
                     "value": readings[field] if field else bool(readings["ears"]),
                     "from": {"picture": got["picture"], "view": view,
                              "view_from": got["view_from"]}}
            if name in _PX:
                num, den = _PX[name]
                entry["px"] = {num: readings[num], den: readings[den]}
            break
        if entry is None:
            if unmeasurable is not None:
                reason = (f"the approved {unmeasurable} picture's silhouette is too "
                          f"small to measure — too little figure to read")
            else:
                reason = (f"no approved picture of this measure's views "
                          f"({', '.join(views)}) on the {step} step holds a "
                          f"readable silhouette")
            entry = {"id": name, "unmeasured": reason}
        entries.append(entry)
    read = {"kind": _routes(store).READ_KIND, "route": "sprite", "step": step,
            "fingerprint": _routes(store).fingerprint(doc, step, data, picreg),
            "taken_at": now(), "taken_by": _by_name(by),
            "pictures": [{"path": p["path"], "view": p["view"]} for p in pictures],
            "measures": entries}
    section = doc.setdefault("sections", {}).setdefault(step, {"data": {}})
    section["read"] = read
    name = _by_name(by)
    if name:
        doc["updated_by"] = name
    return store.save(doc)


def sprite_read_view(store: Store, type_id: str, subject_id: str, step: str = "body") -> dict:
    """A subject's body route as the read surfaces show it: whether the
    step offers the option, the route its record names, and its sprite
    measures read — the stored one, and whether it still stands
    current on what the record holds now."""
    doc = _doc(store, type_id, subject_id)
    spec = store.game.step_spec(type_id, step)
    data = ((doc.get("sections") or {}).get(step) or {}).get("data") or {}
    routes = _routes(store)
    route = routes.step_route(store.game, spec, data)
    data = routes.routed(store.game, spec, data)
    return {"type": type_id, "id": subject_id, "step": step,
            "route_option": route is not None,
            "route": route or "mesh",
            "read": routes.stored_read(doc, step),
            "read_current": routes.current_read(doc, step, data, picreg) is not None}
