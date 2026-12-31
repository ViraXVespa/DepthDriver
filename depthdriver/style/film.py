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

- A run's model may carry a derivation (issue #2546): the caller
  that knows the run's model — the studio film job, the MCP
  packet surface — resolves it (style/derivations.py) and passes
  it in, and the compile renders the segment through it: the
  vocabulary's words spoken the model's way, the notation
  time-scaled first. The plan names the model and the derivation
  beside it; a model with no derivation compiles exactly the
  plain rendering, and the authored scene never changes either
  way.
- Per-panel durations stand as authored data (issue #2540, timing):
  a panel row's `seconds` is its clip's length, standing over the
  run's one `seconds` value where the row states one — the segment
  carries the effective length, and the panel's spoken lines fit to
  it, so authored timing fits them too. A beat's sync point — what
  its lines land against, in the author's words — rides the plan
  on the beat's lines as data; nothing speaks it in a prompt.
- Action direction stands on the panel row (issue #2541): the type
  declares the row's `action` field and the notation (issue #2585)
  is its form; the compile renders it into the segment prompt
  (action_words), beside the caller's adjust words — the adjust
  slot no longer carries the action in the field's place. The
  still's packet never carries it: the one panel composition does
  not read the field.
- A panel's spoken lines ride its segment as mouth direction
  (issue #2545): the compile walks the script step's beats — a
  beat with no panel named plays on the previous beat's panel, as
  the design states — resolves each beat's dialogue keys against
  the speaker's own dialog lines, and derives each line's viseme
  track (style/lipsync.py) keyed to its beat. The segment carries
  the tracks as its `lines` and speaks their direction in its
  prompt (lipsync.mouth_words). A line the record cannot resolve —
  a key the speaker's dialog does not hold, a speaker with no
  subject behind it, a player-character beat, whose lines have no
  dialog home in the store — derives no track and is named in the
  plan's notes, never silently dropped and never filled with
  invented text.
- A panel's sound cues ride its segment as placed data (issue
  #2543): a beat may name cues from the scene's declared sounds
  (the sounds brick's table on the panels step), and the compile
  resolves each beat's names against that table and carries them
  on the segment as its `cues`, beside its lines — each cue's
  name, its declared class and description where the declaration
  states them, and its beat's place. Nothing speaks a cue in a
  prompt: a cue is data for the legs that assemble the film, the
  way a beat's sync is. A cue name the scene does not declare is
  named in the plan's notes and carried nowhere; a declared cue
  no beat names is not a problem — it is game-side data the
  export carries.
- The last frame is the next panel's approved picture, when the next
  panel in table order holds one — the strongest continuity instrument
  the video leg has (the issue's own words). Whether it is *fed* is the
  route's fact, decided by frames_for: a route that takes two pictures
  (a two-slot workflow, or an agent backend declaring first-last-frame)
  is fed both frames; a route that takes one is fed the first frame
  alone, and the segment's standing last frame is named as unfed —
  never silently dropped.
- A panel's lettering (issue #2553) rides its segment as data,
  beside its details: each piece's key and text with the typesetting
  direction and timing it states — the legs that typeset and
  composite read it exactly, and nothing speaks it in a prompt,
  because text is typeset, never generated into art. A panel's
  declared generative fill (issue #2584) rides as data too, beside
  its spoken sentence in the prompt: the declaration itself, so an
  executing leg can tell the detail it must hold constant from the
  detail it is being asked to invent.
- A panel's standing locks (issue #2554) resolve at compile time
  too: the scene's lock schedule read for the panel — its layers'
  home locks and the switches that have landed by it — carried on
  the segment as data, the lock named as data the way a post
  treatment is, for the generation to honour. Nothing speaks a
  lock in a prompt: a lock is the standing look's name, not words
  to draw by.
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
from depthdriver.style import derivations as deriv_mod
from depthdriver.style import lipsync
from depthdriver.style import locks as lock_mod
from depthdriver.style import notation as notation_mod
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


def row_transition(row: dict) -> dict:
    """A panel row's authored transition into it (issue #2544), read
    tolerantly as the film's data: {kind, seconds} — the kind one of
    the vocabulary's (style/panels.py PANEL_TRANSITIONS), a row
    naming none or one the vocabulary does not hold reading as a
    plain cut, and the length standing only where the kind takes
    one, as a number of seconds more than none. A row the check
    would name — an unknown kind, a length standing on a splice, a
    dissolve with no length — reads here as the nearest executable
    form; naming it is `dd check`'s work. The transition is data the
    assembly and the join leg read; it is never spoken in a packet —
    transitions are composited in post, never rendered."""
    from depthdriver.style.panels import PANEL_TRANSITIONS

    kind = (row or {}).get("transition")
    kind = kind.strip() if isinstance(kind, str) else kind
    if kind not in PANEL_TRANSITIONS:
        return {"kind": "cut", "seconds": None}
    if not PANEL_TRANSITIONS[kind]:
        return {"kind": kind, "seconds": None}
    raw = (row or {}).get("transition_seconds")
    seconds = None
    if raw is not None and not isinstance(raw, bool):
        try:
            parsed = float(str(raw).strip())
        except (TypeError, ValueError):
            parsed = None
        if parsed is not None and parsed > 0:
            seconds = parsed
    return {"kind": kind, "seconds": seconds}


def plan_boundaries(plan: dict) -> list[dict]:
    """A compiled plan's boundaries, in order (issue #2544): the
    transition into each segment after the first, as {kind, seconds}
    — the list the join leg executes, one boundary per splice
    between the plan's segments. The first segment's own transition
    names nothing (nothing stands before it in the plan) and does
    not appear."""
    return [dict(s.get("transition") or {"kind": "cut", "seconds": None})
            for s in (plan or {}).get("segments") or []][1:]


def row_seconds(row: dict) -> float | None:
    """A panel row's authored length in seconds (issue #2540), or
    None when the row states none the compile can stand behind —
    blank, a word, zero or less. The scene check reports those
    standing as data; the compile reads what it can and lets the
    run's length stand, the way it reads camera values."""
    value = (row or {}).get("seconds")
    if isinstance(value, bool) or value is None:
        return None
    try:
        seconds = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    return seconds if seconds > 0 else None


def framing_seconds(row: dict) -> float | None:
    """The length a panel row's framing declares, or None (issue
    #3116): the storyboard flow's authored rows state the length
    inside the framing, as one whole ·-separated segment that is
    exactly a number of seconds and nothing else ("… · 1.5 s · …").
    Exactly one such segment, more than none, is a length the
    compile can stand behind; a framing carrying none — or carrying
    the shape twice over, two lengths and no way to choose — declares
    no length here. The framing's remaining words are the author's
    own, spoken in the panel's packet; only the declared segment is
    read as data, and only whole."""
    framing = (row or {}).get("framing")
    if not isinstance(framing, str):
        return None
    found: list[float] = []
    for segment in framing.split("·"):
        text = segment.strip()
        if not text.endswith("s"):
            continue
        try:
            seconds = float(text[:-1].strip())
        except ValueError:
            continue
        found.append(seconds)
    if len(found) != 1 or found[0] <= 0:
        return None
    return found[0]


def panel_length(row: dict) -> float | None:
    """A panel row's length for the cue sheet's declared timeline
    (issue #3116): the row's stated `seconds` first — the row's
    timing, the designed carriage (issue #2540), standing over any
    other statement the way it stands over the run's length — and
    where the row states none, the length its framing declares
    (framing_seconds). None where neither stands. The film leg's
    own length read stands untouched by this one: a segment's
    length is an execution read, with the run's length as its
    designed fallback; the sheet's timeline is the scene as
    authored, and reads what the authoring declared."""
    stated = row_seconds(row)
    if stated is not None:
        return stated
    return framing_seconds(row)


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


def move_words(row: dict, derivation: dict | None = None) -> str | None:
    """The row's camera move spoken as motion, or None when the row
    carries no move the vocabulary holds. Read tolerantly (the compile
    names #2539 as a dependency, it does not presume it): a row with no
    camera fields, or a value outside the vocabulary, says nothing —
    the check that judges camera values is dd check's, on that build.
    A derivation's motion phrasings (issue #2546) speak the terms they
    name; the terms they do not name speak from the standing maps."""
    moves, speeds = deriv_mod.motion_maps(derivation)
    move = str((row or {}).get("camera_move") or "").strip().lower()
    words = (moves or {}).get(move, _MOVE_WORDS.get(move))
    if words is None:
        return None
    if move != "locked":
        key = str(row.get("camera_speed") or "").strip().lower()
        speed = (speeds or {}).get(key, _SPEED_WORDS.get(key))
        if speed:
            words = f"{words} {speed}"
    return words


def action_words(row: dict, derivation: dict | None = None) -> str | None:
    """The row's action notation as packet words, or None: the
    notation parsed and rendered — under the run's model's
    derivation when one stands (its time scale applied first, its
    camera phrasings speaking the camera steps), the neutral
    rendering otherwise. Read tolerantly, the way the compile reads
    camera fields: a row with no action, or an action whose
    problems `dd check` reports, says nothing here — the check is
    where a broken notation is named, and the compile never speaks
    words the record cannot stand behind."""
    text = str((row or {}).get("action") or "").strip()
    if not text:
        return None
    steps, problems = notation_mod.parse_notation(text)
    if problems or not steps:
        return None
    return deriv_mod.derive_notation_words(steps, derivation)


def segment_prompt(game, store, panel: str, row: dict, adjust: str = "",
                   fields: dict | None = None,
                   mouth: str | None = None,
                   derivation: dict | None = None) -> str:
    """One segment's prompt: the panel's own composition, its camera
    move spoken as motion, the mouth direction of the lines spoken
    over it (issue #2545 — the compile composes it from the lines'
    tracks, lipsync.mouth_words), the row's action notation rendered
    as words, and the caller's adjust words. A composition the
    record cannot honour (a cast id with no subject behind it)
    refuses as a FilmError in the same plain words the composition
    itself uses.

    Under a derivation (issue #2546) every rendering above is the
    derivation's rendering of the same authored direction: the
    panel composition's camera and treatment words spoken through
    its phrasings, the move spoken its way, its own lip-sync
    sentence standing in for the neutral mouth direction when the
    panel carries spoken lines, and the notation time-scaled and
    rendered through it. The authored scene never changes — only
    the rendering the run's model receives."""
    cam_moves, cam_speeds = deriv_mod.camera_maps(derivation)
    try:
        words = panel_comp.panel_words(game, store, panel, row, fields=fields,
                                       camera_moves=cam_moves,
                                       camera_speeds=cam_speeds,
                                       treatment_frames=deriv_mod.treatment_frames(derivation))
    except panel_comp.PanelError as exc:
        raise FilmError(str(exc)) from None
    bits = [words] if words else []
    move = move_words(row, derivation)
    if move:
        bits.append(move[0].upper() + move[1:] + ".")
    if mouth:
        bits.append(deriv_mod.lip_sync_words(derivation) or mouth)
    action = action_words(row, derivation)
    if action:
        bits.append(action)
    if fields is not None:
        # The shot's internal cuts (issue #2563): the second
        # composition in sequence, spoken for the film leg to
        # execute — the still's words never carry them.
        bits.extend(s + "." for s in panel_comp.cut_part_words(fields,
                                                              panel))
        # The panel's authored animation (issue #2579): what the
        # shot does over its time, spoken for the film leg to
        # stage — the still's words never carry it.
        bits.extend(s + "." for s in panel_comp.animation_words(fields,
                                                                panel))
    if adjust and adjust.strip():
        bits.append(adjust.strip())
    return " ".join(bits)


def _beat_rows(doc: dict) -> list[dict]:
    """The script step's beat rows, in script order (the scene's
    script data stands in its `script` section, the reading
    data/__init__.py's scene validator uses)."""
    section = (doc.get("sections") or {}).get("script") or {}
    data = section.get("data") or {}
    return [b for b in data.get("beats") or [] if isinstance(b, dict)]


def _line_keys(beat: dict) -> list[str]:
    """A beat's dialogue keys, in order: the table's list form, or
    the newline form a hand-authored table may carry."""
    raw = beat.get("lines")
    if isinstance(raw, str):
        raw = raw.splitlines()
    return [str(k).strip() for k in raw or [] if str(k).strip()]


def _dialog_texts(store, speaker_id: str) -> dict[str, str]:
    """One subject's dialogue lines by key: its dialog step's lines
    table (the npc type's home) or its dialog facet's, whichever the
    record carries — the reading data/__init__.py's dialog index
    uses. A subject the store does not hold contributes nothing."""
    if store is None or not speaker_id or not store.exists(speaker_id):
        return {}
    doc = store.load(speaker_id)
    containers = []
    section = (doc.get("sections") or {}).get("dialog")
    if isinstance(section, dict) and isinstance(section.get("data"), dict):
        containers.append(section["data"])
    facet = (doc.get("facets") or {}).get("dialog")
    if isinstance(facet, dict):
        containers.append(facet)
    texts: dict[str, str] = {}
    for data in containers:
        for row in data.get("lines") or []:
            if isinstance(row, dict) and str(row.get("key") or "").strip():
                texts[str(row["key"]).strip()] = str(row.get("text") or "")
    return texts


def panel_lines(store, doc: dict, panel: str, *, seconds: float | None) -> tuple[list[dict], list[str]]:
    """(the spoken lines a panel carries, the notes naming the ones
    it cannot) for one panel of a scene: every beat that plays on
    the panel — its own panel named, or the panel carried forward
    over a beat that names none — contributes its lines in script
    order. Each resolved line's track is derived from its text
    (style/lipsync.py), keyed to its beat's place and its dialogue
    key, and fitted to its share of the segment's seconds when the
    compile carries one (the shares are proportional to the lines'
    estimates, and each track's `at` is where it starts inside the
    segment). A beat's sync point (issue #2540) — what its lines
    land against, in the author's words — rides each of the beat's
    lines as their `sync`, data for the legs that execute the
    scene; a beat naming none carries none. A line that cannot be
    resolved is named in the notes and derives nothing."""
    lines: list[dict] = []
    notes: list[str] = []
    current = ""
    for place, beat in enumerate(_beat_rows(doc), start=1):
        named = str(beat.get("panel") or "").strip()
        if named:
            current = named
        if current != panel:
            continue
        keys = _line_keys(beat)
        if not keys:
            continue
        sync = str(beat.get("sync") or "").strip()
        if beat.get("player"):
            notes.append(f"beat {place} is spoken by the player character, whose "
                         f"lines have no dialog home in the store — no mouth "
                         f"track is derived for {' or '.join(keys)}")
            continue
        ref = str(beat.get("speaker") or "").strip()
        speaker_doc = panel_comp.cast_subject(store, ref) if ref and store is not None else None
        if speaker_doc is None:
            notes.append(f"beat {place} names speaker {ref or '(none)'}, but there is "
                         f"no subject behind it to hold its lines — no mouth track "
                         f"is derived for {' or '.join(keys)}")
            continue
        texts = _dialog_texts(store, str(speaker_doc.get("id") or ""))
        for key in keys:
            text = texts.get(key)
            if text is None:
                notes.append(f"beat {place} names line {key!r}, which "
                             f"{speaker_doc.get('name') or ref}'s dialog does not "
                             f"hold — no mouth track is derived for it")
                continue
            if not text.strip():
                notes.append(f"beat {place} names line {key!r}, which stands "
                             f"empty in {speaker_doc.get('name') or ref}'s dialog "
                             f"— no mouth track is derived for it")
                continue
            track = lipsync.track_for_line(text, key=key,
                                           speaker=str(speaker_doc.get("id") or ""),
                                           beat=place)
            line = {"speaker": str(speaker_doc.get("name") or ref),
                    "speaker_id": str(speaker_doc.get("id") or ""),
                    "track": track, "at": 0.0}
            if sync:
                line["sync"] = sync
            lines.append(line)
    if seconds is not None and lines:
        total = sum(float(l["track"]["estimated_seconds"]) for l in lines)
        if total > 0:
            at = 0.0
            for line in lines:
                share = float(seconds) * float(line["track"]["estimated_seconds"]) / total
                line["track"] = lipsync.fit_track(line["track"], round(share, 3),
                                                  fit="segment")
                line["at"] = round(at, 3)
                at += share
    return lines, notes


def _cue_names(beat: dict) -> list[str]:
    """A beat's cue names, in order: the table's list form, or
    the newline form a hand-authored table may carry — the
    reading _line_keys gives a beat's dialogue keys."""
    raw = beat.get("cues")
    if isinstance(raw, str):
        raw = raw.splitlines()
    return [str(k).strip() for k in raw or [] if str(k).strip()]


def panel_cues(doc: dict, step: str, panel: str) -> tuple[list[dict], list[str]]:
    """(the sound cues a panel carries, the notes naming the ones
    it cannot) for one panel of a scene (issue #2543): every beat
    that plays on the panel — its own panel named, or the panel
    carried forward over a beat that names none — contributes its
    named cues in script order, resolved against the cues the
    scene declares in the step section's sounds table (the sounds
    brick's home on the type). Each carried cue stands as data —
    its name, its declared class and description where the
    declaration states them, and its beat's place — for the legs
    that assemble the film; nothing speaks a cue in a prompt. A
    cue a beat names that the scene does not declare is named in
    the notes and carried nowhere. A declared cue no beat names
    is not a problem: it is game-side data the export carries."""
    declared: dict[str, dict] = {}
    section = (doc.get("sections") or {}).get(step) or {}
    data = section.get("data") or {}
    for row in data.get("sounds") or []:
        if isinstance(row, dict):
            name = str(row.get("cue") or "").strip()
            if name and name not in declared:
                declared[name] = row
    cues: list[dict] = []
    notes: list[str] = []
    current = ""
    for place, beat in enumerate(_beat_rows(doc), start=1):
        named = str(beat.get("panel") or "").strip()
        if named:
            current = named
        if current != panel:
            continue
        for name in _cue_names(beat):
            row = declared.get(name)
            if row is None:
                notes.append(f"beat {place} names cue {name!r}, which this "
                             f"scene does not declare — no cue is carried "
                             f"for it")
                continue
            cue = {"cue": name, "beat": place}
            if row.get("class"):
                cue["class"] = str(row["class"])
            if row.get("describe"):
                cue["describe"] = str(row["describe"])
            cues.append(cue)
    return cues, notes


def scene_cue_sheet(doc: dict, step: str) -> dict:
    """The scene's whole cue sheet (issue #2840): every cue the scene's
    beats place, in script order, resolved against the step section's
    sounds table — each as data: its name, its declared class and
    description, the class's stated fields (its length range and
    loudness target, from the sound class table), its panel, its
    beat's place, and its beat's timestamp in the film.

    The timestamp is the compile's own arithmetic: the start of the
    panel the beat plays on, summing the authored lengths of the
    panels before it in table order — every panel, clip-asking or
    not, because the sheet's timeline is the scene's declared
    timeline, and a panel the film has not reached yet still
    occupies its span in it, gaps included (issue #3116). A panel's
    length is panel_length's read: its stated `seconds`, or the
    length its framing declares where it states none. Where a panel
    before it states no length the compile can stand behind, no time
    is invented: the cue's `at` stands None and the sheet's notes
    name the panel whose length is unstated. Cues the scene declares under
    the bed class stand apart in the sheet's `bed` — the bed is the
    one declaration a renderer lays under everything, not a cue at a
    moment. A cue a beat names that the scene does not declare is
    named in the notes and carried nowhere, panel_cues' own rule.
    Nothing here speaks a cue in a prompt; the sheet is data, and the
    legs that render sound read it.

    The sheet also carries the timeline's own span as `seconds`
    (issue #3202): the sum of every panel's declared length — the
    length the packet declares, which a sound run renders at. It
    stands as a number only where the compile can stand behind the
    whole timeline: every panel states a length, the way each cue's
    `at` is timed only over stated lengths before it. Where one
    panel states none, the span stands None beside the note naming
    that panel — no total is invented over a gap."""
    from depthdriver import sound_classes

    section = (doc.get("sections") or {}).get(step) or {}
    fields = section.get("data") or {}
    declared: dict[str, dict] = {}
    for row in fields.get("sounds") or []:
        if isinstance(row, dict):
            name = str(row.get("cue") or "").strip()
            if name and name not in declared:
                declared[name] = row
    starts: dict[str, float | None] = {}
    at = 0.0
    timed = True
    stated_panels = 0
    unstated: str | None = None
    for row in panel_comp.panel_rows(fields):
        pid = str(row.get("id") or "")
        if not pid:
            continue
        starts[pid] = round(at, 3) if timed else None
        secs = panel_length(row)
        if secs is None:
            timed = False
            if unstated is None:
                unstated = pid
        else:
            at += secs
            stated_panels += 1
    span = round(at, 3) if timed and stated_panels else None
    cues: list[dict] = []
    bed: list[dict] = []
    notes: list[str] = []
    untimed_named = False
    current = ""
    for place, beat in enumerate(_beat_rows(doc), start=1):
        named = str(beat.get("panel") or "").strip()
        if named:
            current = named
        for name in _cue_names(beat):
            row = declared.get(name)
            if row is None:
                notes.append(f"beat {place} names cue {name!r}, which this "
                             f"scene does not declare — no cue is carried "
                             f"for it")
                continue
            cue: dict = {"cue": name, "beat": place, "panel": current,
                         "at": starts.get(current)}
            if row.get("class"):
                cue["class"] = str(row["class"])
            if row.get("describe"):
                cue["describe"] = str(row["describe"])
            # The class's stated fields ride with the cue: its own named
            # class's, or the default class's where the row names none —
            # a cue runs under one either way, by the table's resolution.
            stated = sound_classes.stated_fields(
                str(row.get("class") or "") or sound_classes.default_key())
            if stated:
                cue["stated"] = stated
            if cue["at"] is None and current and not untimed_named:
                untimed_named = True
                notes.append(f"panel {unstated or current} states no length "
                             f"the compile can stand behind, so no cue at "
                             f"or after it carries a timestamp — their "
                             f"place is their panel and beat")
            (bed if cue.get("class") == "bed" else cues).append(cue)
    return {"cues": cues, "bed": bed, "notes": notes, "seconds": span}


def _segment(game, store, doc: dict, step: str, rows: list[dict], row: dict,
             *, seconds: float | None, takes: int, adjust: str,
             derivation: dict | None = None,
             notes: list[str] | None = None) -> dict | None:
    """One panel row's segment, or None — with the problem recorded on
    `problems` — when the row cannot be filmed as it stands. The
    segment carries the panel's spoken lines with their mouth
    tracks (panel_lines) and speaks their direction in its prompt;
    the lines it cannot resolve are named on the plan's `notes`."""
    panel = str(row.get("id") or "")
    authored = row_seconds(row)
    if authored is not None:
        seconds = authored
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
    # A row that stands as another panel (issue #2566) films from
    # its effective row: the source's picture under its own stated
    # fields — its length and transition are production fields and
    # stand as the row's own either way.
    row = panel_comp.effective_row(fields, row)
    resolved = treat_mod.post_treatments(fields, panel)
    frame_post = [t for t in resolved if t["layer"] == "frame"]
    treatment_notes = [
        f"panel {panel}: treatment {t['id'] or t['kind']} ({t['kind']}) targets "
        f"the {t['layer']} layer — a film take is a composite, so this leg does "
        f"not apply it; it stands for the stills leg, where the img treat op "
        f"applies it to that layer's picture"
        for t in resolved if t["layer"] != "frame"]
    lines, line_notes = panel_lines(store, doc, panel, seconds=seconds)
    if notes is not None:
        notes.extend(line_notes)
    cues, cue_notes = panel_cues(doc, step, panel)
    if notes is not None:
        notes.extend(cue_notes)
    speakers = {l["speaker_id"] for l in lines}
    others = False
    if store is not None:
        for entry in row.get("cast") or []:
            cdoc = panel_comp.cast_subject(store, str(entry).strip())
            if cdoc is not None and str(cdoc.get("id") or "") not in speakers:
                others = True
                break
    mouth = lipsync.mouth_words(lines, others=others)
    segment = {"panel": panel,
               "prompt": segment_prompt(game, store, panel, row, adjust,
                                        fields=fields, mouth=mouth,
                                        derivation=derivation),
               "first_frame": str(first.get("kept") or first["path"]),
               "last_frame": str(last.get("kept") or last["path"]) if last else None,
               "last_panel": last_panel,
               "treatments": frame_post,
               "treatment_notes": treatment_notes,
               "seconds": seconds, "takes": takes,
               "transition": row_transition(row),
               "lines": lines, "cues": cues}
    parts = panel_comp.cut_parts(fields, panel)
    if parts:
        # The shot's internal cuts as authored structure (issue
        # #2563), carried as data beside their spoken words.
        segment["parts"] = parts
    details = panel_comp.detail_state(fields, panel)
    if details:
        # The scene's standing detail objects standing in this
        # panel (issue #2581), carried as data only: a caption
        # face, an overlay format, a border — typeset text and
        # format the executing legs read exactly, never words the
        # prompt speaks.
        segment["details"] = details
    lettering = panel_comp.panel_lettering(fields, panel)
    if lettering:
        # The panel's lettering (issue #2553), carried as data
        # only, on the same rule as the details: the text and its
        # typesetting direction are typeset by the tooling, never
        # generated into art and never spoken in the prompt.
        segment["lettering"] = lettering
    fill = panel_comp.panel_fill(fields, panel)
    if fill:
        # The panel's generative fill declaration (issue #2584),
        # carried as data beside its spoken sentence: the latitude
        # the detail pass is sanctioned to invent within.
        segment["fill"] = fill
    animations = panel_comp.animation_data(fields, panel)
    if animations:
        # The panel's authored animation as structure (issues
        # #2579, #2567): the elements that move or hold over the
        # shot, their layers, shapes and ends — the declaration
        # the execution leg stages, carried as data beside its
        # spoken words.
        segment["animations"] = animations
    effects = panel_comp.panel_effects(fields, panel)
    if effects:
        # The panel's declared effects (issue #2897), carried as
        # data only, on the same rule as the lettering: an effect
        # is a layer with a source, geometry, blend and depth of
        # its own, laid by the tooling exactly — the still-side
        # leg over the frame, the composite step at its depth —
        # and its timing in the animations shape vocabulary is
        # this leg's to stage over the segment; it is never spoken
        # in the prompt.
        segment["effects"] = effects
    locks = lock_mod.panel_locks(fields, panel)
    if locks:
        # The locks standing on this panel (issue #2554), carried
        # as data: the schedule's resolution for the segment — the
        # standing look's name per layer, for the generation to
        # honour; never words the prompt speaks.
        segment["locks"] = locks
    props = panel_comp.prop_state(fields, panel)
    if props:
        # The scene's prop state standing in this panel (issue
        # #2565), carried as data: the counts and arrangements the
        # shot's content turns on, held by the record — never words
        # the prompt speaks.
        segment["props"] = props
    if derivation:
        # The run record's naming (issue #2546): the segment names
        # the derivation it was rendered under, the failure modes
        # it carries (so a bad take can be read against them), and
        # the data the run applies beyond the prompt — its negative
        # additions and strength defaults, standing as data for the
        # executing leg the way its treatments do.
        segment["derivation"] = {
            "name": deriv_mod.record_name(derivation),
            "model": str(derivation.get("model") or ""),
            "version": str(derivation.get("version") or "1.0.0"),
            "failure_modes": deriv_mod.failure_mode_names(derivation)}
        additions = deriv_mod.negative_additions(derivation)
        if additions:
            segment["negative_additions"] = additions
        strengths = deriv_mod.strength_defaults(derivation)
        if strengths:
            segment["strengths"] = strengths
    return segment


def compile_scene(game, store, doc: dict, step: str, *, seconds: float | None = None,
                  takes: int = 1, adjust: str = "", model: str | None = None,
                  derivation: dict | None = None) -> dict:
    """The clip plan for a scene: one segment per panel row that asks
    for a clip, in table order. An asking panel that cannot be filmed
    as it stands refuses the whole compile in plain words — a partial
    plan executed in silence would film a scene other than the one the
    record describes. A scene where no row asks compiles to an empty
    plan, and the caller says so.

    `model` and `derivation` are the run's rendering facts (issue
    #2546): the caller that knows the run's model resolves its
    derivation and passes both; the plan names them — the model,
    and the derivation as `<model>@<version>`, or None when the
    model carries none and the plain rendering stands."""
    fields = ((doc.get("sections") or {}).get(step) or {}).get("data") or {}
    rows = panel_comp.panel_rows(fields)
    segments = []
    notes: list[str] = []
    for row in rows:
        if not str(row.get("id") or "") or not row_wants_clip(row):
            continue
        segments.append(_segment(game, store, doc, step, rows, row,
                                 seconds=seconds, takes=takes, adjust=adjust,
                                 derivation=derivation, notes=notes))
    if segments:
        # The first filmed panel's transition names the move from
        # the panel before it in the table, but in the plan nothing
        # stands before it: it carries a cut, and the transitions
        # that join the plan are the later segments' own.
        segments[0]["transition"] = {"kind": "cut", "seconds": None}
    return {"schema": "dd.film-plan/1", "subject": doc.get("id"), "step": step,
            "model": model, "derivation": deriv_mod.record_name(derivation),
            "segments": segments, "notes": notes}


def compile_panel(game, store, doc: dict, step: str, panel: str, *,
                  seconds: float | None = None, takes: int = 1,
                  adjust: str = "", model: str | None = None,
                  derivation: dict | None = None) -> dict:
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
    notes: list[str] = []
    segment = _segment(game, store, doc, step, panel_comp.panel_rows(fields), row,
                       seconds=seconds, takes=takes, adjust=adjust,
                       derivation=derivation, notes=notes)
    return {"schema": "dd.film-plan/1", "subject": doc.get("id"), "step": step,
            "model": model, "derivation": deriv_mod.record_name(derivation),
            "segments": [segment], "notes": notes}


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
