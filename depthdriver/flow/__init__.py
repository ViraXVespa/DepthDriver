"""Step flow per subject type: Start, the type's steps in order, then Send to the project.

What each step holds and does comes from the game's type files. Steps run in order; steps that share
a group open together and may be approved in any order, and the next step waits for the whole group.
A step is Done only when the user approves it and its needs are met. A Done step after an earlier step
that changed again is kept Done and flagged "might need a look".
"""
from __future__ import annotations

from depthdriver.config.load import Game
from depthdriver import shipcatalog as catalog
from depthdriver import chain
from depthdriver import bodyroute

EMPTY = (None, "", [], {})
STEP_WORDS = {"start": "Start", "export": "Send to the project"}


def prompt_actions() -> set[str]:
    return {a for a, s in catalog.actions().items() if s.get("prompt")}


def picture_makers() -> set[str]:
    return {a for a, s in catalog.actions().items() if s["makes"] in ("still", "mesh", "clip") and a not in ("reference", "preview", "preview-run")}


def action_labels() -> dict[str, str]:
    return {a: s["label"] for a, s in catalog.actions().items()}


def label(game: Game, type_id: str, step_id: str) -> str:
    if step_id in STEP_WORDS:
        return STEP_WORDS[step_id]
    try:
        spec = game.step_spec(type_id, step_id)
    except KeyError:
        spec = {}
    return spec.get("label") or step_id.replace("-", " ").replace("_", " ").capitalize()


def plan(game: Game, type_id: str, edits: object = None) -> list[dict]:
    """The type's steps in order, after a subject's own chain edits (None = as the type says).

    The pack's default steps are steps in the plan too, and so are steps a subject's
    edits inserted: every row can hold pictures, take a job and be approved, so a pack
    step gates the steps after it exactly like a type step does — and it asks for no
    fields and no pictures, so approving it is never blocked and it can never hold a
    subject up for good. A row says where it came from (`source`: "type", "pack" or
    "added"), the kind of a pack or added step, its settings (`params`, after any
    link) and the step it takes its settings from (`link`)."""
    makers = picture_makers()
    rows = []
    order, _problems = chain.apply_edits(game, type_id, edits)
    for entry in order:
        sid = entry["id"]
        if entry["source"] == "type":
            spec = game.step_spec(type_id, sid)
            fields, needs, group = spec["fields"], list(spec["needs"]), spec.get("group")
            open_question = spec.get("open_question")
        else:
            fields, needs, group, open_question = [], [], None, None
        if sid in ("start", "export"):
            kind = sid
        elif any(a in makers for a in entry["actions"]):
            kind = "pictures"
        else:
            kind = "fields"
        rows.append({"id": sid, "label": entry["label"], "kind": kind, "actions": list(entry["actions"]),
                     "needs": needs, "group": group, "open_question": open_question,
                     "stage": entry["stage"],
                     "stage_label": chain.STAGE_LABELS[entry["stage"]],
                     "bypassed": entry["bypassed"], "source": entry["source"], "step_kind": entry["kind"],
                     "params": entry["params"], "link": entry["link"],
                     "brick": entry["brick"], "as": entry["as"],
                     "fields": fields})
    return rows


def missing_fields(fields: list[dict], data: dict) -> list[str]:
    out = [fd["label"] for fd in fields if fd.get("required") and (data or {}).get(fd["key"]) in EMPTY]
    for fd in fields:
        have = (data or {}).get(fd["key"]) or []
        out += [f"{fd['label']}: {m}" for m in fd.get("must") or [] if isinstance(have, list) and have and m not in have]
    return out


def wanted_clips(row: dict, data: dict) -> list[str]:
    if not any(fd["key"] == "clips" for fd in row["fields"]):
        return []
    return [str(c) for c in ((data or {}).get("clips") or [])]


def wanted_panels(row: dict, data: dict) -> list[str]:
    """The panel ids a panels step's table names, in row order: each row is one
    picture the step must hold approved before it can finish (story scenes,
    docs/design/story-scenes.md). Rows without an id name nothing."""
    if not any(fd["key"] == "panels" for fd in row["fields"]):
        return []
    out: list[str] = []
    for r in (data or {}).get("panels") or []:
        pid = r.get("id") if isinstance(r, dict) else None
        if pid and str(pid) not in out:
            out.append(str(pid))
    return out


def wanted_panel_clips(row: dict, data: dict) -> list[str]:
    """The panel ids whose rows ask for a clip as well as a picture (the
    panels table's `clip` column): each is one clip the step must hold
    approved before it can finish, the way each wanted panel is one
    picture. The ask is the row's own — a ticked box, or the word forms
    a hand-authored table may carry."""
    if not any(fd["key"] == "panels" for fd in row["fields"]):
        return []
    out: list[str] = []
    for r in (data or {}).get("panels") or []:
        if not isinstance(r, dict):
            continue
        pid = r.get("id")
        if not pid or str(pid) in out:
            continue
        value = r.get("clip")
        wants = value.strip().lower() in ("true", "yes", "on", "1") \
            if isinstance(value, str) else bool(value)
        if wants:
            out.append(str(pid))
    return out


def slot_panels(row: dict, data: dict) -> list[dict]:
    """The panels table's character-slot rows: a slot panel is finished only
    when its placement is filled in and its layers are approved (see
    _blocker), because that is what the game needs to composite the
    player's character into it."""
    if not any(fd["key"] == "panels" for fd in row["fields"]):
        return []
    return [r for r in (data or {}).get("panels") or []
            if isinstance(r, dict) and str(r.get("id") or "").strip()
            and str(r.get("player") or "absent") == "slot"]


def _placed(value: object) -> bool:
    """A slot placement coordinate counts when it is a number (a numeric
    string the table kept is just as good)."""
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return True
    if isinstance(value, str):
        try:
            float(value)
        except ValueError:
            return False
        return True
    return False


def wanted_views(row: dict, data: dict) -> list[str]:
    """The view ids a step declares in its `views` table (a building's linked
    exterior/interior set): each one wants an approved picture made for it,
    tagged with its id, the way a declared clip wants its animation."""
    if not any(fd["key"] == "views" for fd in row["fields"]):
        return []
    out = []
    for v in (data or {}).get("views") or []:
        if isinstance(v, dict) and str(v.get("id") or "").strip():
            out.append(str(v["id"]).strip())
    return out


def _has_facet_text(facets: dict | None) -> bool:
    """Written content in a facet (lore text, a tag) counts as a step's content too:
    a writing-only subject's step is not empty when its facets hold words."""
    for val in (facets or {}).values():
        if isinstance(val, list):
            if any(isinstance(v, str) and v.strip() for v in val):
                return True
        elif isinstance(val, dict):
            if any(isinstance(v, str) and v.strip() for v in val.values()):
                return True
        elif isinstance(val, str) and val.strip():
            return True
    return False


def _blocker(row: dict, mine: list[dict], data: dict, facets: dict | None = None,
             doc: dict | None = None, route: str | None = None, *, pictures) -> tuple[str | None, list[str]]:
    if row["kind"] in ("start", "export"):
        return None, []
    live = [s for s in mine if s.get("state") != "hidden"]
    if any(s.get("state") == "pending" for s in live):
        return "pending", []
    if any(s.get("state") == "rejected" for s in live):
        return "rejected", []
    gaps = missing_fields(row["fields"], data)
    if gaps:
        return "fields", gaps
    if row["fields"] and not any(v not in EMPTY for v in (data or {}).values()) and not _has_facet_text(facets):
        return "empty", []
    approved = [s for s in live if s.get("state") == "approved"]
    if "pictures" in row["needs"] and not any(s.get("kind") == "still" for s in approved):
        return "no_approved", []
    if "mesh" in row["needs"]:
        # A step that declares the route option can be on the sprite route
        # instead (issue #1218): then the mesh need is met by the subject's
        # 2D material — approved pictures plus a current sprite measures
        # read — and no mesh is asked for. A step with no route field, and
        # a subject that names no route, is on the mesh route as always.
        if route is None and bodyroute.route_field(row):
            route = bodyroute.route_of(data)
        if route == "sprite":
            if not any(s.get("kind") == "still" for s in approved):
                return "no_approved", []
            # A step that lists no measures stands on its pictures alone.
            if data.get("measures") and bodyroute.current_read(
                    doc or {}, row["id"], {**data, "route": "sprite"}, pictures) is None:
                if bodyroute.stored_read(doc or {}, row["id"]) is not None:
                    return "stale_measures_read", []
                return "no_measures_read", []
        elif not any(s.get("kind") == "mesh" for s in approved):
            return "no_mesh", []
    if "clips" in row["needs"]:
        have = {s.get("clip") for s in approved if s.get("kind") == "clip"}
        lack = [c for c in wanted_clips(row, data) if c not in have]
        if lack:
            return "no_clips", lack
    if "panels" in row["needs"]:
        slots = slot_panels(row, data)
        unplaced = [str(r["id"]).strip() for r in slots
                    if not (_placed(r.get("slot_x")) and _placed(r.get("slot_y")))]
        if unplaced:
            return "no_slot_place", unplaced
        layered = {(s.get("panel"), s.get("layer")) for s in approved if s.get("kind") == "still"}
        short = [str(r["id"]).strip() for r in slots
                 if any((str(r["id"]).strip(), layer) not in layered for layer in ("behind", "mask"))]
        if short:
            return "no_slot_layers", short
        have = {s.get("panel") for s in approved if s.get("kind") == "still"}
        lack = [p for p in wanted_panels(row, data) if p not in have]
        if lack:
            return "no_panels", lack
        filmed = {s.get("panel") for s in approved if s.get("kind") in ("clip", "video")}
        lack = [p for p in wanted_panel_clips(row, data) if p not in filmed]
        if lack:
            return "no_panel_clips", lack
    if "views" in row["needs"]:
        have = {s.get("view_for") for s in approved if s.get("kind") == "still"}
        lack = [v for v in wanted_views(row, data) if v not in have]
        if lack:
            return "no_views", lack
    return None, []


def states(game: Game, doc: dict, stills: list[dict], busy: dict[str, str] | None = None,
           *, pictures) -> list[dict]:
    """Status of every step. busy maps step id -> running job id.
    pictures is the store's picture registry, handed in by the caller
    (issue #1794): the sprite route's read currency is judged through
    it, and this module may not reach into the store for it."""
    busy = busy or {}
    ui = doc.get("studio") or {}
    marks = ui.get("steps") or {}
    rows = plan(game, doc["type"], (doc.get("chain") or {}).get("edits"))
    labels = {r["id"]: r["label"] for r in rows}
    out: list[dict] = []
    blocked_by: str | None = None
    group_gate: dict[str, str | None] = {}
    for i, row in enumerate(rows):
        sid = row["id"]
        mark = marks.get(sid) or {}
        done_at = mark.get("done_at") or ""
        mine = [s for s in stills if s.get("step") == sid]
        live = [s for s in mine if s.get("state") != "hidden"]
        pending = [s for s in live if s.get("state") == "pending"]
        approved = [s for s in live if s.get("state") == "approved"]
        data = ((doc.get("sections") or {}).get(sid) or {}).get("data") if row["kind"] not in ("start", "export") else None
        started = bool(live) or bool(data) or sid in busy or (sid == "start" and bool(ui.get("reference")))
        route = bodyroute.step_route(game, row, data)
        if row.get("bypassed"):
            status = "bypassed"
        elif done_at:
            status = "done"
        elif sid in busy:
            status = "in_progress"
        elif pending:
            status = "needs_ok"
        elif started:
            status = "in_progress"
        else:
            status = "not_started"
        grp = row["group"]
        gate = group_gate.setdefault(grp, blocked_by) if grp else blocked_by
        blocker, lack = (None, []) if (done_at or row.get("bypassed")) else _blocker(
            row, mine, data or {}, doc.get("facets"), doc, route, pictures=pictures)
        out.append({**row, "status": status, "done_at": done_at or None,
                    # Who finished / reopened the step rides with its stamp
                    # (#1946); a mark written before approvers were recorded
                    # carries neither, and the row says None — approver
                    # unknown, never a guessed name.
                    "done_by": mark.get("done_by") or None, "reopened_by": mark.get("reopened_by") or None,
                    "available": gate is None and not row.get("bypassed"),
                    "route": route,
                    "blocked_by": gate, "blocked_by_label": labels.get(gate) if gate else None,
                    "pictures": len(live), "pending": len(pending), "approved": len(approved),
                    "media_word": "sounds" if live and all(s.get("kind") == "sound" for s in live) else "pictures",
                    "job": busy.get(sid), "can_finish": gate is None and not done_at and not row.get("bypassed") and blocker is None and sid != "export",
                    "finish_blocker": blocker, "finish_missing": lack, "stale": False, "stale_because": None,
                    "autotune": bool(mark.get("autotune"))})
        last_in_group = grp and (i + 1 >= len(rows) or rows[i + 1]["group"] != grp)
        if grp:
            if last_in_group and blocked_by is None:
                blocked_by = next((s["id"] for s in out if s["group"] == grp and not s["done_at"] and not s.get("bypassed")), None)
        elif not done_at and not row.get("bypassed") and blocked_by is None:
            blocked_by = sid
    for i, st in enumerate(out):
        if st["status"] != "done":
            continue
        for prev in out[:i]:
            if prev["status"] == "bypassed":
                continue
            if st["group"] and prev["group"] == st["group"]:
                continue
            if prev["status"] != "done" or (prev["done_at"] or "") > (st["done_at"] or ""):
                st["stale"], st["stale_because"] = True, prev["label"]
                break
    return out


def available(game: Game, action: str, type_id: str, step: str, simulated: bool) -> tuple[bool, str | None]:
    """(ok, gap). Practice mode runs everything. Real mode needs the action ported and, if it reads one, the step's recipe."""
    spec = catalog.actions()[action]
    if simulated:
        return True, None
    if not spec.get("wired"):
        return False, f"action:{action}"
    if spec.get("recipe") and game.recipe(type_id, step) is None:
        return False, f"recipe:{type_id}/{step}"
    return True, None
