"""The story-scene film compile: a scene's panel rows become a clip plan.

A panels step makes one picture per panel row (style/panels.py — the one
panel composition); a row may also ask for a clip of itself (the panels
table's `clip` column), and this module is where that ask becomes a plan:
one segment per asking row, in table order, each segment carrying the
words its clip is made from, the frame it starts from, the frame it ends
on when the scene has one authored, and the takes it wants. The studio's
film job executes the plan through the route-neutral seam
(drivers/run.py); the MCP art-needs surface serves a segment's packet for
the agent route. There is one compile, the way there is one panel
composition — the surfaces differ only in what they do with it.

The shape is the H3 Director Kit's board compile (King Stanky, MIT —
h3-harvest/dd-2542-execution.md), pillaged, not ported: the kit compiles
a board file to per-segment prompts plus a lines table and a continuity
record, behind named gates. DepthDriver's board is the scene record
itself — no board file is invented — and its gates are the record's own
standings: a segment compiles only from an approved picture (the frame
gate), the compile refuses in plain words when an asking panel holds no
approved picture to start from (the compile gate), and the seam's
planning-time capability refusal stands unchanged behind it (the
capability gate). The kit's host and endpoint mechanics stand
quarantined in the harvest and do not enter here.

A segment's prompt is the panel's own composition (panel_words: the
row's description as the core, its framing, the player-character
framing, the cast's words, and the camera sentence when the row carries
camera direction — issue #2539) plus the row's camera move spoken as
motion, plus the caller's adjust words. The move is read tolerantly: a
row that carries no camera fields yet composes the panel's words alone,
and the compile is correct either way — richer when the fields stand.

What the compile names but does not invent:

- Per-panel durations do not stand as data (issue #2540, timing): a
  segment carries the run's one `seconds` value, or None — the
  workflow's saved length stands. The field is per segment so authored
  timing can land on it.
- Action direction has no field of its own yet (issue #2541): the
  caller's adjust words carry the action, in the segment prompt's
  adjust slot, until the field stands.
- The last frame is the next panel's approved picture, when the next
  panel in table order holds one — the strongest continuity instrument
  the video leg has (the issue's own words). Whether it is *fed* is the
  route's fact, decided by frames_for: a route that takes two pictures
  (a two-slot workflow, or an agent backend declaring first-last-frame)
  is fed both frames; a route that takes one is fed the first frame
  alone, and the segment's standing last frame is named as unfed —
  never silently dropped.
- A segment's authored treatments (issue #2550) resolve at compile
  time, the way its prompt does: the generative kinds are already in
  the segment's prompt, spoken by the one panel composition; the post
  kinds targeting the frame stand on the segment as data (kind,
  effective strength, look, seed — style/treatments.py's resolution),
  and the film job applies them to the take's frames after the render.
  A post treatment naming one layer does not execute on a take — a
  take is a composite — so it stands in the segment's
  `treatment_notes`, stated in the plan and logged by the job, the
  way an unfed last frame is a stated fact: it belongs to the stills
  leg, where the `treat` op applies it to that layer's picture.
"""
from __future__ import annotations

from pathlib import Path

from depthdriver.core import pictures as picreg
from depthdriver.style import panels as panel_comp
from depthdriver.style import treatments as treat_mod

# The file kinds that are not a panel's still (style/panels.py's reading,
# the studio stills list's derivation): a cast picture is a still — a
# registered picture whose file is none of these, and not a clip.
_MESH_EXT = {".glb"}
_SOUND_EXT = {".wav", ".ogg", ".flac"}
_VIDEO_EXT = {".mp4", ".webm", ".mov"}

# How a panel row's camera move (issue #2539's vocabulary) is spoken as
# motion in a clip's prompt: the still's camera sentence names the shot;
# these words set it moving. A speed speaks only with a move that has
# one — a locked camera holds, and holds at no speed.
_MOVE_WORDS = {
    "locked": "the camera holds still",
    "push-in": "the camera pushes in",
    "pull-back": "the camera pulls back",
    "pan": "the camera pans across the scene",
    "tilt": "the camera tilts",
    "track": "the camera tracks alongside the action",
}
_SPEED_WORDS = {"slow": "slowly", "steady": "steadily", "fast": "quickly"}


class FilmError(ValueError):
    """A film ask the record cannot honour, in plain words for the
    caller (the studio wraps it in its own refusal shape)."""


def row_wants_clip(row: dict) -> bool:
    """A panel row's own ask for a clip: the panels table's `clip`
    column, read the way authored table data reads it — a ticked box is
    True, and the word forms a hand-authored table may carry count the
    same way."""
    value = (row or {}).get("clip")
    if isinstance(value, str):
        return value.strip().lower() in ("true", "yes", "on", "1")
    return bool(value)


def panel_picture(doc: dict, root, step: str, panel: str) -> dict | None:
    """The panel's approved picture, as {path, kept, step} — the row a
    clip starts from.

    The pick reads the one picture registry the way cast_picture reads
    it for a cast member: an approved still on this step tagged with
    the panel, its standing file (the committed kept copy when the
    scratch file is gone), newest first — except that a character-slot
    panel's behind layer leads when it stands: the behind layer is the
    scene art the rest of the panel hangs on, so it is the frame the
    panel's clip starts from."""
    rows: list[tuple[bool, float, dict]] = []
    for entry in picreg.registry(doc).values():
        if not isinstance(entry, dict) or entry.get("state") != "approved":
            continue
        if entry.get("step") != step or str(entry.get("panel") or "") != panel:
            continue
        rel = None
        for cand in (entry.get("file"), entry.get("kept")):
            if cand and (Path(root) / str(cand)).is_file():
                rel = str(cand)
                break
        if rel is None:
            continue
        suffix = Path(rel).suffix.lower()
        if suffix in _MESH_EXT or suffix in _SOUND_EXT or suffix in _VIDEO_EXT \
                or entry.get("clip"):
            continue
        rows.append((entry.get("layer") != "behind",
                     (Path(root) / rel).stat().st_mtime,
                     {"path": rel, "kept": entry.get("kept"), "step": entry.get("step")}))
    if not rows:
        return None
    rows.sort(key=lambda r: (r[0], -r[1]))
    return rows[0][2]


def move_words(row: dict) -> str | None:
    """The row's camera move spoken as motion, or None when the row
    carries no move the vocabulary holds. Read tolerantly (the compile
    names #2539 as a dependency, it does not presume it): a row with no
    camera fields, or a value outside the vocabulary, says nothing —
    the check that judges camera values is dd check's, on that build."""
    move = str((row or {}).get("camera_move") or "").strip().lower()
    words = _MOVE_WORDS.get(move)
    if words is None:
        return None
    if move != "locked":
        speed = _SPEED_WORDS.get(str(row.get("camera_speed") or "").strip().lower())
        if speed:
            words = f"{words} {speed}"
    return words


def segment_prompt(game, store, panel: str, row: dict, adjust: str = "",
                   fields: dict | None = None) -> str:
    """One segment's prompt: the panel's own composition, its camera
    move spoken as motion, and the caller's adjust words — the slot
    action direction rides in until its own field stands (issue
    #2541). A composition the record cannot honour (a cast id with no
    subject behind it) refuses as a FilmError in the same plain words
    the composition itself uses."""
    try:
        words = panel_comp.panel_words(game, store, panel, row, fields=fields)
    except panel_comp.PanelError as exc:
        raise FilmError(str(exc)) from None
    bits = [words] if words else []
    move = move_words(row)
    if move:
        bits.append(move[0].upper() + move[1:] + ".")
    if adjust and adjust.strip():
        bits.append(adjust.strip())
    return " ".join(bits)


def _segment(game, store, doc: dict, step: str, rows: list[dict], row: dict,
             *, seconds: float | None, takes: int, adjust: str) -> dict | None:
    """One panel row's segment, or None — with the problem recorded on
    `problems` — when the row cannot be filmed as it stands."""
    panel = str(row.get("id") or "")
    first = panel_picture(doc, game.root, step, panel)
    if first is None:
        raise FilmError(f"panel {panel} asks for a clip but holds no approved "
                        f"picture to start it from — approve the panel's picture "
                        f"first, then film it")
    last, last_panel = None, None
    ids = [str(r.get("id") or "") for r in rows]
    following = ids[ids.index(panel) + 1] if panel in ids and ids.index(panel) + 1 < len(ids) else ""
    if following:
        nxt = panel_picture(doc, game.root, step, following)
        if nxt is not None:
            last, last_panel = nxt, following
    fields = ((doc.get("sections") or {}).get(step) or {}).get("data") or {}
    resolved = treat_mod.post_treatments(fields, panel)
    frame_post = [t for t in resolved if t["layer"] == "frame"]
    notes = [f"panel {panel}: treatment {t['id'] or t['kind']} ({t['kind']}) targets "
             f"the {t['layer']} layer — a film take is a composite, so this leg does "
             f"not apply it; it stands for the stills leg, where the img treat op "
             f"applies it to that layer's picture"
             for t in resolved if t["layer"] != "frame"]
    return {"panel": panel,
            "prompt": segment_prompt(game, store, panel, row, adjust, fields=fields),
            "first_frame": str(first.get("kept") or first["path"]),
            "last_frame": str(last.get("kept") or last["path"]) if last else None,
            "last_panel": last_panel,
            "treatments": frame_post,
            "treatment_notes": notes,
            "seconds": seconds, "takes": takes}


def compile_scene(game, store, doc: dict, step: str, *, seconds: float | None = None,
                  takes: int = 1, adjust: str = "") -> dict:
    """The clip plan for a scene: one segment per panel row that asks
    for a clip, in table order. An asking panel that cannot be filmed
    as it stands refuses the whole compile in plain words — a partial
    plan executed in silence would film a scene other than the one the
    record describes. A scene where no row asks compiles to an empty
    plan, and the caller says so."""
    fields = ((doc.get("sections") or {}).get(step) or {}).get("data") or {}
    rows = panel_comp.panel_rows(fields)
    segments = []
    for row in rows:
        if not str(row.get("id") or "") or not row_wants_clip(row):
            continue
        segments.append(_segment(game, store, doc, step, rows, row,
                                 seconds=seconds, takes=takes, adjust=adjust))
    return {"schema": "dd.film-plan/1", "subject": doc.get("id"), "step": step,
            "segments": segments}


def compile_panel(game, store, doc: dict, step: str, panel: str, *,
                  seconds: float | None = None, takes: int = 1,
                  adjust: str = "") -> dict:
    """The clip plan for one named panel — the caller's own ask, whether
    or not the row's clip column stands ticked (the counting reads the
    column; a named panel is an ask in itself, the way a named panel is
    for generate). A panel the table does not hold refuses in the
    composition's own plain words."""
    fields = ((doc.get("sections") or {}).get(step) or {}).get("data") or {}
    row = panel_comp.panel_row(fields, panel)
    if row is None:
        ids = ", ".join(str(r.get("id")) for r in panel_comp.panel_rows(fields)
                        if r.get("id")) or "none yet"
        raise FilmError(f"There is no panel called {panel} on this step. "
                        f"Its panels are: {ids}.")
    segment = _segment(game, store, doc, step, panel_comp.panel_rows(fields), row,
                       seconds=seconds, takes=takes, adjust=adjust)
    return {"schema": "dd.film-plan/1", "subject": doc.get("id"), "step": step,
            "segments": [segment]}


def frames_for(segment: dict, root, *, slots: int | None = None,
               capabilities=None) -> tuple[list[Path], str | None]:
    """(the frames a take of this segment is fed, the note when a
    standing last frame goes unfed) for one route.

    The route's fact comes from the caller, in the caller's own terms:
    `slots` — how many pictures the local route's workflow takes — or
    `capabilities` — the agent route's declared capability list. The
    first frame always goes in. The last frame goes in only where the
    route takes it (two or more slots, or the first-last-frame
    capability declared); anywhere else it is named in the returned
    note, in plain words, so an unfed frame is a stated fact of the
    run's record and never a silent drop."""
    frames = [Path(root) / str(segment["first_frame"])]
    note = None
    if segment.get("last_frame"):
        if slots is not None:
            fed = slots >= 2
            why = f"the video workflow takes {slots} picture{'s' if slots != 1 else ''}"
        elif capabilities is not None:
            fed = "first-last-frame" in capabilities
            why = "the declared route does not hold the first-last-frame capability"
        else:
            fed, why = False, "the route's picture count is not known"
        if fed:
            frames.append(Path(root) / str(segment["last_frame"]))
        else:
            note = (f"panel {segment['panel']}: panel {segment['last_panel']}'s approved "
                    f"picture stands as this clip's authored last frame, but {why} — "
                    f"it is not fed on this run")
    return frames, note
