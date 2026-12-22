"""The story-scene panel composition: the one place a panel row
becomes a run's words and borrowed pictures.

A panels step makes one picture per panel row (design/story-scenes.md,
scene-panel-art): the row's description as the prompt's core, its
framing, the player-character framing in words (or, for a
character-slot panel, the words of the layer being made), each cast
subject's own description words, and the cast subjects' lent approved
pictures as the run's references. That composition stood only in the
studio's panels family (studio/panels.py), so the agent route — the
MCP surface and the generation seam behind it — planned the panels
step as a whole and could not obtain a panel's packet at all (issue
#2512). It lives here now, in the style layer both routes already
read: the studio's panels family speaks it for its picture jobs, and
the run composer's planning (drivers/run.py) speaks it for a run that
names a panel, so the local route and the agent route plan the same
per-panel runs. There is one composition; the surfaces differ only in
what they do with it (a job's log lines there, a plan's warnings
here).

Two readings the port settles, named so they stand on the record:

- A cast entry is read in the store's standing subject-reference
  forms: the bare subject id the studio's own tables write, or the
  `type/id` form links and authored panel tables name cast in
  (data's `_split_ref` is the same reading). A `type/id` whose type
  disagrees with the record it names binds nothing. The studio's
  reader took the bare id alone, so an authored table naming
  `npc/ikael` was refused there; the composition reads both forms
  now, on every route.
- A slot panel's layer is the caller's pick (the studio resolves it
  per job, a variant taking its source picture's layer). A caller
  that names no layer gets the generate default — the behind layer,
  the scene art the rest of the panel hangs on — which is the
  studio's own default for a generate.

The row's structured camera direction (issue #2539) leads the words
when the row names it: its shot size, angle and one camera move as
named values, rendered by camera_words below — the checkable part
of the direction, beside the framing's own words.
"""
from __future__ import annotations

from pathlib import Path

from depthdriver.core import pictures as picreg
from depthdriver.style import treatments as treat_mod
from depthdriver.style.compose import spoken_keys, subject_words

# How a story-scene panel's player-character framing is said in the panel's
# prompt (design/story-scenes.md): the anonymous framings, in words a
# picture model can stage. "absent" says nothing; "slot" is not said at all —
# a slot panel is made in layers, and the layer being made has its own words
# instead (PANEL_LAYER_WORDS, below).
PANEL_PLAYER_WORDS = {
    "from-behind": "the newcomer is seen from behind, face hidden",
    "silhouette": "the newcomer is a silhouette against the light, features hidden",
    "hands": "only the newcomer's hands and arms are in frame",
    "over-shoulder": "the newcomer is seen over a cast member's shoulder, face turned away",
    "hooded": "the newcomer is a hooded figure, face in shadow",
}
# The structured camera direction a panel row can carry (issue #2539,
# design/story-scenes.md): the shot's size and angle, and the one move
# the camera makes, with its speed. The type's panels table declares
# these as choice columns; the maps below are the vocabulary — their
# keys are the values the type declares, and PANEL_CAMERA_FIELDS is
# the same list read as value sets by the scene check (`dd check`
# judges a row's camera values against it, in data/__init__.py), so
# the type's options, the composer's words and the check are one list
# read three ways. The framing column stays the author's own words;
# these fields are the checkable, portable part of the direction —
# the part a video leg executes. The phrasing follows the H3 Director
# Kit's camera-writing rules (King Stanky, MIT; harvested for this
# build): one move per shot — structural here, a single choice — and
# `locked` speaking the static-camera rule's sense, that the camera
# does not move at all.
PANEL_SHOT_WORDS = {
    "wide": "a wide shot",
    "full": "a full shot",
    "medium": "a medium shot",
    "medium-close": "a medium close-up",
    "close": "a close-up",
    "detail": "an extreme close-up detail",
}
PANEL_ANGLE_WORDS = {
    "eye-level": "at eye level",
    "low": "from a low angle",
    "high": "from a high angle",
    "overhead": "from directly overhead",
    "front": "seen from the front",
    "three-quarter": "a front three-quarter view",
    "profile": "in profile",
    "from-behind": "from behind",
}
PANEL_MOVE_WORDS = {
    "locked": "the camera stays locked off, perfectly still",
    "push-in": "the camera pushes in",
    "pull-back": "the camera pulls back",
    "pan": "the camera pans",
    "tilt": "the camera tilts",
    "track": "the camera tracks with the subject",
}
PANEL_SPEED_WORDS = {
    "slow": "slowly",
    "steady": "at a steady pace",
    "fast": "quickly",
}
PANEL_CAMERA_FIELDS = {
    "shot_size": PANEL_SHOT_WORDS,
    "angle": PANEL_ANGLE_WORDS,
    "camera_move": PANEL_MOVE_WORDS,
    "camera_speed": PANEL_SPEED_WORDS,
}

# The layers a character-slot panel is made in (design/story-scenes.md):
# the scene art behind the character, the art in front of them, and the mask
# that says where in the frame they may show. A slot panel's pictures are
# full-canvas and tagged with the layer they are; the game stacks behind,
# the player's character, front, clipped by the mask. The words say each
# layer's job in terms a picture model can stage — the mask's words ask for
# the mask itself, not for a scene.
PANEL_SLOT_LAYERS = ("behind", "front", "mask")
PANEL_LAYER_WORDS = {
    "behind": "the scene is drawn behind where the character will stand, and that place is left empty, with no person in it",
    "front": "only the foreground pieces that stand in front of where the character will stand, the rest of the frame empty",
    "mask": "a plain black and white mask of the scene: a solid white silhouette of a standing figure where the character will stand, solid black everywhere else",
}

# The file kinds the studio's stills list derives from a picture's suffix
# (studio/stills.py): a cast picture is a still — a registered picture
# whose file is none of these, and not a clip.
_MESH_EXT = {".glb"}
_SOUND_EXT = {".wav", ".ogg", ".flac"}
_VIDEO_EXT = {".mp4", ".webm", ".mov"}


class PanelError(ValueError):
    """A panel ask the record cannot honour, in plain words for the
    caller (the studio wraps it in its own refusal shape; the run
    composer raises it as its run refusal)."""


def panel_rows(fields: dict | None) -> list[dict]:
    """The panels table's rows, in row order."""
    return [r for r in (fields or {}).get("panels") or [] if isinstance(r, dict)]


def panel_row(fields: dict | None, panel: str) -> dict | None:
    """The panel table's row for one panel id, or None."""
    return next((r for r in panel_rows(fields) if str(r.get("id") or "") == panel), None)


def cast_subject(store, cid: str) -> dict | None:
    """The record a panel's cast entry names, or None: the bare subject
    id, or the store's `type/id` reference form — a `type/id` whose
    type disagrees with the record it names binds nothing."""
    if store.exists(cid):
        return store.load(cid)
    type_id, _, subject_id = cid.partition("/")
    if type_id and subject_id and store.exists(subject_id):
        doc = store.load(subject_id)
        if doc.get("type") == type_id:
            return doc
    return None


def cast_words(game, store, panel: str, row: dict) -> str:
    """The identity words of a panel's cast: each cast subject's own
    description (its details section's words), in cast order — the words
    a panel's prompt carries for its people, beside the reference
    pictures their approved art lends the run (cast_lend). A cast id
    with no subject behind it is refused in plain words: silently
    dropping a named person would make a panel of the wrong people."""
    bits = []
    cast = [str(c).strip() for c in row.get("cast") or [] if str(c).strip()]
    if cast and store is None:
        raise PanelError(f"panel {panel} names a cast, but this run was given no "
                         "store to read them from — pass the store and subject "
                         "the run is for, or drop the panel")
    for cid in cast:
        cdoc = cast_subject(store, cid)
        if cdoc is None:
            raise PanelError(f"Panel {panel} names {cid} in its cast, but there is no subject "
                             f"with that id. Fix the panel's cast list, or make the subject first.")
        details = ((cdoc.get("sections") or {}).get("details") or {}).get("data") or {}
        # Speak the details step's prose only. A choice such as role
        # ("quest giver") is data, and speaking it puts the pick into
        # the panel prompt as if the person had written it (issue #1024).
        keys = spoken_keys(game, str(cdoc.get("type") or ""), "details", details)
        words = subject_words(details, keys)
        if words:
            bits.append(words)
    return ". ".join(bits)


def camera_words(row: dict, *, moves: dict | None = None,
                 speeds: dict | None = None) -> str | None:
    """One panel row's structured camera direction as prompt words
    (issue #2539): the shot phrase — its size and angle — then the
    move phrase, the one camera move with its speed. The composition
    is one and kind-blind, so the move words ride every packet the
    panel composes, still or video: the packet is the panel's
    direction record, and a leg that animates the panel (the video
    step, an assembly tween) executes the move from it. A value
    outside the vocabulary is not spoken — `dd check` reports it on
    the scene, as it reports a broken panel graph, so a typo is
    caught there and not silently carried. A speed is spoken only
    with a move, and never with `locked`, which already says the
    camera does not move. None when the row names no camera field.

    `moves` / `speeds` are a per-model derivation's phrasings
    (issue #2546, style/derivations.py): a term the derivation
    names is spoken its way, a term it does not name speaks from
    the standing maps — the override stands at this seam and
    nowhere else, so the neutral rendering is what stands when no
    derivation is passed."""
    shot = PANEL_SHOT_WORDS.get(str(row.get("shot_size") or "").strip())
    angle = PANEL_ANGLE_WORDS.get(str(row.get("angle") or "").strip())
    move_key = str(row.get("camera_move") or "").strip()
    move = (moves or {}).get(move_key, PANEL_MOVE_WORDS.get(move_key))
    bits: list[str] = []
    stance = ", ".join(bit for bit in (shot, angle) if bit)
    if stance:
        bits.append(stance)
    if move:
        speed_key = str(row.get("camera_speed") or "").strip()
        speed = (speeds or {}).get(speed_key, PANEL_SPEED_WORDS.get(speed_key))
        if speed and move_key != "locked":
            move = f"{move} {speed}"
        bits.append(move)
    return "; ".join(bits) if bits else None


def panel_words(game, store, panel: str, row: dict, layer: str | None = None,
                fields: dict | None = None, *, camera_moves: dict | None = None,
                camera_speeds: dict | None = None,
                treatment_frames: dict | None = None) -> str | None:
    """One panel row's prompt words: its framing, its description as
    the core, the player-character framing in words (or, for a slot
    panel, the layer's own words), and each cast subject's own
    description words, so the model draws the people the row names.
    The row's structured camera direction, when it names any, leads
    the words (camera_words, issue #2539).
    They take the recipe text's place in a run; the step's style lock
    still goes in front of them (a caller's prompt never replaces the
    lock — compose joins the lock first). None when the row says
    nothing at all. A slot panel whose caller names no layer is
    composed at the behind layer, the generate default (see the
    module note).

    When the caller passes the step's `fields`, the scene's authored
    treatments ride too (issue #2550): the generative treatments
    covering this panel speak as the words' closing sentences, read
    for the layer being composed (style/treatments.py) — the same
    sentences on every panel of a span, so a treatment reads as one
    treatment. Post treatments never speak; the execution legs apply
    them. A caller without the step's data composes the panel alone,
    as before.

    The keyword maps are a per-model derivation's phrasings
    (issue #2546): `camera_moves` / `camera_speeds` ride into
    camera_words, `treatment_frames` into the treatments' words.
    A caller composing for a run whose model carries a derivation
    passes them; every other caller composes the neutral words."""
    if layer and layer not in PANEL_LAYER_WORDS:
        raise PanelError(f"There is no layer called {layer} on a slot panel. "
                         "Its layers are: behind, front and mask.")
    bits: list[str] = []
    camera = camera_words(row, moves=camera_moves, speeds=camera_speeds)
    if camera:
        bits.append(camera)
    for key in ("framing", "description"):
        text = str(row.get(key) or "").strip().rstrip(".")
        if text:
            bits.append(text)
    if layer:
        bits.append(PANEL_LAYER_WORDS[layer])
    elif str(row.get("player") or "absent") == "slot":
        bits.append(PANEL_LAYER_WORDS["behind"])
    else:
        phrase = PANEL_PLAYER_WORDS.get(str(row.get("player") or "absent"))
        if phrase:
            bits.append(phrase)
    words = cast_words(game, store, panel, row)
    if words:
        bits.append(words)
    if fields is not None:
        bits.extend(treat_mod.spoken_treatments(fields, panel, layer,
                                                frames=treatment_frames))
    return ". ".join(bits) + "." if bits else None


def cast_picture(doc: dict, root) -> dict | None:
    """The picture a story scene's panel generation borrows for one cast
    member: their approved portrait when they have one — the portrait is
    the picture a cast member is recognised by, and the design names it
    first among "their portrait and locked views" (design/story-scenes.md)
    — else their newest approved picture. The choice matters: a full-body
    design sheet fed as a panel reference redraws the sheet instead of
    steering the person (issue #229's live proof), where the portrait
    steers the person and leaves the panel's staging standing.

    The pick reads the one picture registry (core/pictures.py) the way
    the studio's stills list presents it: an approved still whose file
    stands (its committed kept copy when the scratch file is gone),
    newest first by the file's own time. The returned row names the
    standing file as `path` and the kept copy as `kept`, the shape the
    studio's stills rows carry."""
    rows: list[tuple[float, dict]] = []
    for entry in picreg.registry(doc).values():
        if not isinstance(entry, dict) or entry.get("state") != "approved":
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
        rows.append(((Path(root) / rel).stat().st_mtime,
                     {"path": rel, "kept": entry.get("kept"),
                      "step": entry.get("step")}))
    rows.sort(key=lambda r: -r[0])
    for _mtime, row in rows:  # newest first
        if row.get("step") == "portrait":
            return row
    return rows[0][1] if rows else None


def cast_lend(store, root, row: dict) -> tuple[list[tuple[str, Path]], list[str]]:
    """(lent, silent) for a panel's cast: each cast subject's lent
    approved picture as (the cast entry as authored, its file), in cast
    order — the designed route to a fixed cast member staying themselves
    across a scene's panels (design/story-scenes.md, issue #229) — and
    the cast entries that lend nothing because the subject holds no
    approved picture yet (their words in the prompt still carry them).
    A cast entry with no subject behind it is refused in plain words,
    as cast_words refuses it."""
    lend: list[tuple[str, Path]] = []
    silent: list[str] = []
    for cid in row.get("cast") or []:
        cid = str(cid).strip()
        if not cid:
            continue
        cdoc = cast_subject(store, cid)
        if cdoc is None:
            raise PanelError(f"there is no subject with the id {cid} named in this "
                             "panel's cast. Fix the panel's cast list, or make the "
                             "subject first.")
        crow = cast_picture(cdoc, root)
        if crow is None:
            silent.append(cid)
        else:
            lend.append((cid, Path(root) / str(crow.get("kept") or crow["path"])))
    return lend, silent
