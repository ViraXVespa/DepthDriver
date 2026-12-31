"""The story-scene panel composition: the one place a panel row
becomes a run's words and borrowed pictures.

A panels step makes one picture per panel row (design/story-scenes.md,
scene-panel-art): the row's description as the prompt's core, its
framing, the player-character framing in words (or, for a
character-slot panel, the words of the layer being made), each cast
subject's own description words and their appearance — the body
step's shape, under its own label, with the panel's named form
stated as governing that subject's design in the panel (issue
#2877) — and the cast subjects' lent approved pictures as the run's
references. That composition stood only in the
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

The scene's layers stand as data beside the row (the Author's layer
model, issues #2580, #2582 and #2564): a scene declares its
*environments* once — a location's identity words, its art, its
perspective data — and a panel row names the environment it stands
in, so the location's continuity is the storyboard's data rather
than prose repeated per panel; and a scene's *placements* place
each cast subject in a panel — where in the frame, at what depth,
at what size — the placement's height fed by the subject's standing
dimension information, its size derived from where it stands under
the environment's perspective (issue #2577) and its authored scale
(issue #2564) standing as the override on that derived default.
Both tables live on the panels step the
way treatments do, and the composition speaks both: the
environment's words as the panel's environment layer, ahead of the
panel's own words, and each placement as direction after the cast's
identity words. The environment's art lends its subject's approved
picture the way the cast's does (environment_lend, beside
cast_lend), and the run plan feeds it ahead of the cast — it is
the frame the cast stands in.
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

# The transitions a panel row can name into itself (issue #2544):
# how the film moves from the panel before it into this one, as a
# named value the assembly and join legs read — the checkable part
# of the join, the way the camera values are the checkable part of
# the direction. The value each kind carries is whether it takes a
# length: a dissolve and a fade run for a stated number of seconds;
# a cut and a match cut are splices and take none. A transition is
# never spoken in a packet — transitions are composited in post,
# never rendered (the kit's rule) — so the vocabulary carries no
# words, only the kinds and their lengths' standing. The type's
# panels table declares these as its transition column's options,
# the scene check (`dd check`, in data/__init__.py) judges a row's
# value against the same list, and the film compile and the clip
# join read it — one list read three ways, like the camera's.
PANEL_TRANSITIONS = {
    "cut": False,
    "dissolve": True,
    "fade": True,
    "match": False,
}

# The depth planes a placement can name (issues #2582, #2564): where
# in the environment's depth a placed subject stands. A named
# vocabulary like the camera's — the type's placements table declares
# these as its depth column's options, the composition renders them
# as the phrases below, and the scene check (`dd check`, in
# data/__init__.py) judges a row's depth against the same list, so
# the three readings are one list. The perspective derivation
# (issue #2577) reads the plane as the coarse form of the placement's
# depth; the environment's depth scale says what the planes cost.
PANEL_DEPTH_WORDS = {
    "foreground": "in the foreground",
    "midground": "in the midground",
    "background": "in the background",
}

# Where a depth plane stands on the depth reading the perspective
# derivation (issue #2577) computes over: the foreground limit, the
# midpoint, the background limit. The plane is the coarse form of a
# placement's depth; where the placement states where it stands down
# the frame and the environment states its horizon, the ground-plane
# reading between the two is the finer form (derived_factor, below).
PANEL_DEPTH_READINGS = {
    "foreground": 1.0,
    "midground": 0.5,
    "background": 0.0,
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


# The fields a referencing panel inherits from the panel it stands
# as (issue #2566): the picture itself — what it shows, who stands
# in it, where, and how it is framed, directed and moved. The
# production fields (a length, a transition, the clip ask, the slot
# geometry) are the row's own: a refrain returns as a new panel of
# the film, not as the same take.
PANEL_INHERITED_FIELDS = ("description", "cast", "environment",
                          "player", "framing", "shot_size", "angle",
                          "camera_move", "camera_speed", "action")


def _stated(row: dict, key: str) -> bool:
    """Whether a row states a field: not blank, in the table's own
    terms — an empty string or an empty list states nothing."""
    value = row.get(key)
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple)):
        return len(value) > 0
    return True


def effective_row(fields: dict | None, row: dict) -> dict:
    """The row a panel is composed from (issue #2566): the row
    itself, with each picture field it leaves blank inherited from
    the panel its `same_as` names — and that panel's own blanks
    inherited on up the chain, so a reference resolves to its root.
    The row's own stated fields always stand over the inherited
    ones; the production fields and the reference's own words
    (`same_as`, `changes`) are the row's own throughout. A chain
    that circles or names a panel the table does not hold resolves
    as far as it honestly can and stops — naming the break is
    `dd check`'s work, the way a camera value outside the
    vocabulary is not spoken here and is named there."""
    chain = [row]
    seen = {str(row.get("id") or "")}
    cursor = row
    while True:
        source_id = cursor.get("same_as")
        source_id = source_id.strip() if isinstance(source_id, str) \
            else source_id
        if not source_id or source_id in seen:
            break
        source = panel_row(fields, str(source_id))
        if source is None:
            break
        chain.append(source)
        seen.add(str(source_id))
        cursor = source
    if len(chain) == 1:
        return row
    merged = dict(row)
    for key in PANEL_INHERITED_FIELDS:
        if _stated(row, key):
            continue
        for source in chain[1:]:
            if _stated(source, key):
                merged[key] = source[key]
                break
    return merged


# The kinds a panel part can be (issues #2562, #2563): an inset
# stands inside the panel's frame; a cut follows the panel's
# composition inside the same shot. The type declares these as its
# parts table's kind options and the scene check judges a row's
# value against the same list — one list read three ways, like the
# camera's.
PART_KINDS = ("inset", "cut")


def part_rows(fields: dict | None) -> list[dict]:
    """The panel-parts table's rows, in row order (issues #2562,
    #2563): one row per sub-composition, on one panel."""
    return [r for r in (fields or {}).get("parts") or []
            if isinstance(r, dict)]


def panel_parts(fields: dict | None, panel: str,
                kind: str | None = None) -> list[dict]:
    """One panel's parts, in row order — of one kind, when a kind
    is named."""
    return [r for r in part_rows(fields)
            if str(r.get("panel") or "").strip() == panel
            and (kind is None
                 or str(r.get("kind") or "").strip() == kind)]


def _part_sentence(row: dict, lead: str) -> str | None:
    """One part spoken as a sentence of the packet: its name under
    the caller's lead, then its own content, framing and register
    as the clauses it states. A part that states nothing beyond its
    name speaks as its name alone."""
    name = str(row.get("name") or "").strip()
    if not name:
        return None
    clauses = [str(row.get(key) or "").strip().rstrip(".")
               for key in ("description", "framing", "register")]
    clauses = [c for c in clauses if c]
    head = f"{lead} {name}"
    return f"{head}: {', '.join(clauses)}" if clauses else head


def inset_words(fields: dict | None, panel: str) -> list[str]:
    """A panel's insets spoken as sentences (issue #2562): a second
    framed composition inside the panel's frame is part of the
    picture the still draws, so it speaks in the panel's words as
    structure — its name, its content, its framing, its register —
    not as prose inside the panel's description."""
    return [s for s in (_part_sentence(r, "Inset")
                        for r in panel_parts(fields, panel, "inset"))
            if s]


def cut_part_words(fields: dict | None, panel: str) -> list[str]:
    """A panel's internal cuts spoken as sentences (issue #2563):
    the shot's second composition in sequence, spoken for the film
    leg to execute — a still cannot show a sequence, so these words
    stand only in a film segment's prompt, never in a still's."""
    return [s for s in (_part_sentence(r, "Internal cut to")
                        for r in panel_parts(fields, panel, "cut"))
            if s]


def cut_parts(fields: dict | None, panel: str) -> list[dict]:
    """A panel's internal cuts as data (issue #2563): each cut's
    name, kind and the fields it states, carried in the film
    segment beside its spoken words — the authored structure an
    assembly leg reads exactly."""
    out = []
    for row in panel_parts(fields, panel, "cut"):
        name = str(row.get("name") or "").strip()
        if not name:
            continue
        part = {"name": name, "kind": "cut"}
        for key in ("description", "framing", "register"):
            value = row.get(key)
            if isinstance(value, str) and value.strip():
                part[key] = value.strip()
        out.append(part)
    return out


# The layers an animation can stand on and the timing shapes it
# can take (issues #2579, #2567): the layer model's split of a
# picture, and the shapes a change over a shot's time can take —
# a hold states no ends; a ramp, a step sequence and a loop each
# state both of theirs. The type declares these as its animations
# table's options and the scene check judges a row's values
# against the same lists — one list read three ways, like the
# parts'.
ANIMATION_LAYERS = ("frame", "environment", "subject", "detail")
ANIMATION_SHAPES = ("hold", "ramp", "steps", "loop")


def animation_rows(fields: dict | None) -> list[dict]:
    """The animations table's rows, in row order (issues #2579,
    #2567): one row per element that moves, or holds, inside one
    panel's shot."""
    return [r for r in (fields or {}).get("animations") or []
            if isinstance(r, dict)]


def panel_animations(fields: dict | None, panel: str) -> list[dict]:
    """One panel's animation rows, in row order."""
    return [r for r in animation_rows(fields)
            if str(r.get("panel") or "").strip() == panel]


def _animation_sentence(row: dict) -> str | None:
    """One animation spoken as a sentence for the film leg: the
    element, the layer it stands on, its shape with its ends where
    the shape states them, its own words, and when in the shot the
    change falls. An in-place change (issue #2567) speaks as its
    element with both ends standing — the held composition is the
    panel's own words, the change is this sentence."""
    element = str(row.get("element") or "").strip()
    if not element:
        return None
    shape = str(row.get("shape") or "").strip() or "hold"
    frm = str(row.get("from") or "").strip().rstrip(".")
    to = str(row.get("to") or "").strip().rstrip(".")
    if shape == "ramp":
        change = f"ramps from {frm} to {to}" if frm and to else "ramps"
    elif shape == "steps":
        change = f"steps from {frm} to {to}" if frm and to else "steps"
    elif shape == "loop":
        change = (f"loops between {frm} and {to}"
                  if frm and to else "loops")
    else:
        change = "holds"
    clauses = []
    layer = str(row.get("layer") or "").strip()
    if layer:
        clauses.append(f"the {layer} layer")
    clauses.append(change)
    words = str(row.get("words") or "").strip().rstrip(".")
    if words:
        clauses.append(words)
    at = str(row.get("at") or "").strip().rstrip(".")
    if at:
        clauses.append(f"at {at}")
    return f"Animation {element}: {', '.join(clauses)}"


def animation_words(fields: dict | None, panel: str) -> list[str]:
    """A panel's animations spoken as sentences (issue #2579):
    direction the film leg stages. A still cannot show a change
    over time, so these words stand only in a film segment's
    prompt, never in a still's packet."""
    return [s for s in (_animation_sentence(r)
                        for r in panel_animations(fields, panel))
            if s]


def animation_data(fields: dict | None, panel: str) -> list[dict]:
    """A panel's animations as data (issues #2579, #2567): each
    element with the layer, shape and fields it states, carried in
    the film segment beside its spoken words — the authored
    structure an execution leg stages exactly."""
    out = []
    for row in panel_animations(fields, panel):
        element = str(row.get("element") or "").strip()
        if not element:
            continue
        anim = {"element": element}
        for key in ("layer", "shape", "from", "to", "words", "at"):
            value = row.get(key)
            if isinstance(value, str) and value.strip():
                anim[key] = value.strip()
        out.append(anim)
    return out


def form_rows(fields: dict | None) -> list[dict]:
    """The cast-forms table's rows, in row order (issue #2568): one
    row names one cast subject's form on one panel."""
    return [r for r in (fields or {}).get("forms") or []
            if isinstance(r, dict)]


def panel_form(fields: dict | None, panel: str,
               subject: str) -> str | None:
    """The form a panel names for one of its cast (issue #2568), or
    None: the declarative naming the subject's reference pool
    resolves (see cast_words)."""
    for row in form_rows(fields):
        if str(row.get("panel") or "").strip() == panel \
                and str(row.get("subject") or "").strip() == subject:
            form = row.get("form")
            if isinstance(form, str) and form.strip():
                return form.strip()
    return None


def entity_rows(fields: dict | None) -> list[dict]:
    """The entities table's rows, in row order (issue #2569): the
    scene's panel-local entities, each declared once."""
    return [r for r in (fields or {}).get("entities") or []
            if isinstance(r, dict)]


def panel_entities(fields: dict | None, panel: str) -> list[dict]:
    """The entities standing in one panel (issue #2569), in table
    order: the rows whose panels list names this panel."""
    out = []
    for row in entity_rows(fields):
        panels = row.get("panels")
        if isinstance(panels, str):
            panels = panels.splitlines()
        named = {str(p).strip() for p in panels or [] if str(p).strip()}
        if panel in named:
            out.append(row)
    return out


def entity_words(fields: dict | None, panel: str) -> list[str]:
    """A panel's entities spoken as sentences (issue #2569): each
    entity standing in the panel speaks under its own label, set
    apart from the staging sentences the way a cast member's
    identity is — the description the scene declared once, spoken
    identically in every panel the entity stands in, so its
    continuity is the record's and not a restatement's."""
    bits = []
    for row in panel_entities(fields, panel):
        name = str(row.get("name") or "").strip()
        words = str(row.get("description") or "").strip().rstrip(".")
        if name and words:
            bits.append(f"Entity {name}: {words}")
    return bits


def detail_rows(fields: dict | None) -> list[dict]:
    """The scene-detail table's rows, in row order (issue #2581):
    one row declares one named detail treatment — a caption face,
    an overlay format, a border — standing over the whole scene,
    or over the panels its row names."""
    return [r for r in (fields or {}).get("details") or []
            if isinstance(r, dict)]


def _detail_panels(row: dict) -> list[str]:
    """The panels a detail row names, in row order — an empty
    list is the scene-wide scope."""
    panels = row.get("panels")
    if isinstance(panels, str):
        panels = panels.splitlines()
    return [str(p).strip() for p in panels or [] if str(p).strip()]


def detail_state(fields: dict | None, panel: str) -> list[dict]:
    """The detail objects standing in one panel (issue #2581):
    every scene-wide object, with a panel-named row of the same
    name standing over the scene-wide row for this panel — the
    override replaces the object's words and keeps its place in
    the order; an object named only for this panel appends in row
    order. Each object is {name, words}, carried in the panel's
    packet as data: a detail treatment is typeset text and format,
    never words a generation prompt speaks, so nothing here is
    spoken — the sameness the layer exists for is the record's,
    read exactly by the legs that typeset and composite."""
    out: list[dict] = []
    place: dict[str, int] = {}
    for row in detail_rows(fields):
        if _detail_panels(row):
            continue
        name = str(row.get("name") or "").strip()
        words = str(row.get("words") or "").strip()
        if not name or not words or name in place:
            continue
        place[name] = len(out)
        out.append({"name": name, "words": words})
    for row in detail_rows(fields):
        if panel not in _detail_panels(row):
            continue
        name = str(row.get("name") or "").strip()
        words = str(row.get("words") or "").strip()
        if not name or not words:
            continue
        if name in place:
            out[place[name]] = {"name": name, "words": words}
        else:
            place[name] = len(out)
            out.append({"name": name, "words": words})
    return out


# The forms a lettering row's entry and exit can take (issue
# #2553): how typeset text arrives on a panel and how it leaves.
# The type declares these as its lettering table's choice options
# and the scene check (`dd check`, in data/__init__.py) judges a
# row's values against the same lists — one list read three ways,
# like the camera's. Nothing here is spoken: the values are data
# the typesetting legs read, the way a transition's kind is.
LETTERING_ENTERS = ("cut", "fade", "type-on")
LETTERING_EXITS = ("cut", "fade")


def lettering_rows(fields: dict | None) -> list[dict]:
    """The lettering table's rows, in row order (issue #2553): one
    row is one piece of typeset text standing on one panel — a
    word, a number, a typeset beat — declared as storyboard data,
    the detail layer's lettering face."""
    return [r for r in (fields or {}).get("lettering") or []
            if isinstance(r, dict)]


def panel_lettering(fields: dict | None, panel: str) -> list[dict]:
    """One panel's lettering as data (issue #2553): each row naming
    the panel, read as {key, text} with the typesetting direction
    it states beside it — its face, weight, placement and scale,
    and its timing: the hold in seconds and the entry and exit
    forms. The lettering is typeset deterministically by the
    tooling and composited, the way the scene's detail objects are
    (issue #2581): it rides the panel's plan as data the
    typesetting legs read exactly, and is never spoken into a
    generation prompt — text is typeset, never generated into
    art. A row with no key or no text declares nothing and is
    carried nowhere; `dd check` names it on the scene."""
    out: list[dict] = []
    for row in lettering_rows(fields):
        if str(row.get("panel") or "").strip() != panel:
            continue
        key = str(row.get("key") or "").strip()
        text = str(row.get("text") or "").strip()
        if not key or not text:
            continue
        entry: dict = {"key": key, "text": text}
        for field in ("face", "weight", "placement", "enter", "exit"):
            value = row.get(field)
            if isinstance(value, str) and value.strip():
                entry[field] = value.strip()
        for field in ("scale", "hold"):
            number = _as_number(row.get(field))
            if number is not None:
                entry[field] = number
        out.append(entry)
    return out


# The effects layer's vocabularies (issue #2897): the kinds an
# effect can be, where its picture comes from, where it stands in
# the layer stack, and how it blends over what stands under it.
# The type declares these as its effects table's choice options
# and the scene check (`dd check`, in data/__init__.py) judges a
# row's values against the same lists — one list read three ways,
# like the camera's and the lettering's. Its timing takes the
# animations table's shape vocabulary (ANIMATION_SHAPES above):
# the standing shape for time-varying layer content, read the
# same way by both tables.
EFFECT_KINDS = ("lightning", "flash", "whiteout", "static", "glow",
                "rain", "snow", "fog", "custom")
EFFECT_SOURCES = ("art", "plate", "procedural")
EFFECT_DEPTHS = ("over-plate", "over-subjects", "over-frame")
EFFECT_BLENDS = ("normal", "screen", "add", "multiply", "overlay")


def effect_rows(fields: dict | None) -> list[dict]:
    """The effects table's rows, in row order (issue #2897): one
    row is one effect standing on one panel — a layer of its own
    in the panel's stack, declared with its kind, its source, its
    place and depth, its blend, and its timing."""
    return [r for r in (fields or {}).get("effects") or []
            if isinstance(r, dict)]


def panel_effects(fields: dict | None, panel: str) -> list[dict]:
    """One panel's effects as data (issue #2897): each row naming
    the panel, read as {key, kind} with the declaration it states
    beside it — its source (standing art, a declared plate, or a
    procedural render by its own tool) with the art subject and
    plate form the source names, its placement words, its depth
    in the layer stack, its blend, its strength and scale, its
    timing in the animations shape vocabulary (the shape, its
    ends, when in the shot it falls), and its own words. The
    effects are a layer the tooling lays — the composite step at
    the declared depth inside its stack, the still-side leg over
    the frame, the film compile carried as data beside them — and
    are never spoken into a generation prompt: an effect is
    content with a source and geometry of its own, not words for
    a model to improvise, the flat-light rule the treatments
    stand on carried to the layer that owns it. A row with no key
    or no kind declares nothing and is carried nowhere; `dd check`
    names it on the scene."""
    out: list[dict] = []
    for row in effect_rows(fields):
        if str(row.get("panel") or "").strip() != panel:
            continue
        key = str(row.get("key") or "").strip()
        kind = str(row.get("kind") or "").strip()
        if not key or not kind:
            continue
        entry: dict = {"key": key, "kind": kind}
        for field in ("source", "art", "form", "placement", "depth",
                      "blend", "shape", "from", "to", "at", "words"):
            value = row.get(field)
            if isinstance(value, str) and value.strip():
                entry[field] = value.strip()
        for field in ("strength", "scale"):
            number = _as_number(row.get(field))
            if number is not None:
                entry[field] = number
        out.append(entry)
    return out


# The declared elements' vocabularies (issue #3214): the kinds an
# element can be, and the landmark each kind binds on the figure it
# stands on. An element is content anchored to a placed figure —
# a rope at the figure's waist, a blindfold at its eyes — drawn
# from the figure's own geometry by the composite, where an effect
# is a layer standing on the frame. The type declares these as
# its elements table's choice options and the scene check
# (`dd check`, in data/__init__.py) judges a row's values against
# the same lists — one list read three ways, like the effects'.
ELEMENT_KINDS = ("rope", "blindfold", "strap")
ELEMENT_ANCHORS = {
    "rope": ("wrists", "wrists-out", "waist", "thighs"),
    "blindfold": ("eyes",),
    "strap": ("torso-diagonal",),
}
# Every anchor any kind binds — the type's anchor options.
ELEMENT_ANCHOR_WORDS = ("eyes", "wrists", "wrists-out", "waist",
                        "thighs", "torso-diagonal")


def element_rows(fields: dict | None) -> list[dict]:
    """The elements table's rows, in row order (issue #3214): one
    row is one element standing on one panel — a piece of content
    bound to one placed subject, declared with its kind, the
    landmark it binds on that figure, its extent, and its own
    words."""
    return [r for r in (fields or {}).get("elements") or []
            if isinstance(r, dict)]


def panel_elements(fields: dict | None, panel: str) -> list[dict]:
    """One panel's declared elements as data (issue #3214): each
    row naming the panel, read as {key, subject, kind, anchor}
    with the declaration it states beside it — its extent (the
    band's thickness as a share of the figure's height) and its
    own words. An element is performed by the composite at its
    subject's lay, drawn from the figure's geometry and clipped
    to the figure, and is never spoken into a generation prompt:
    it is content the tooling performs exactly, the flat-light
    rule the treatments and effects stand on carried to the
    figure's own layer. A row the vocabulary cannot read (an
    unknown kind, an anchor the kind does not bind, no subject,
    an extent that is no number) resolves to nothing here and is
    named by `unread_elements` for a surface that must account
    for the panel's declarations whole."""
    out: list[dict] = []
    for row in element_rows(fields):
        if str(row.get("panel") or "").strip() != panel:
            continue
        key = str(row.get("key") or "").strip()
        subject = str(row.get("subject") or "").strip()
        kind = str(row.get("kind") or "").strip()
        anchor = str(row.get("anchor") or "").strip()
        if not key or not subject or kind not in ELEMENT_KINDS \
                or anchor not in ELEMENT_ANCHORS[kind]:
            continue
        extent = row.get("extent")
        if extent is not None and not (isinstance(extent, str)
                                       and not extent.strip()):
            if _as_number(extent) is None:
                continue
        entry: dict = {"key": key, "subject": subject, "kind": kind,
                       "anchor": anchor}
        number = _as_number(row.get("extent"))
        if number is not None:
            entry["extent"] = number
        words = row.get("words")
        if isinstance(words, str) and words.strip():
            entry["words"] = words.strip()
        out.append(entry)
    return out


def unread_elements(fields: dict | None, panel: str) -> list[dict]:
    """One panel's declared elements the resolution cannot read,
    in table order, each as {key, problem} — the companion read
    to panel_elements, in unread_treatments' form (issue #3204):
    exactly the covering rows it resolves to nothing, each named
    with its cause in the scene check's own words. A surface that
    settles an account over the panel reads this to name what it
    did not perform, so a declaration is never dropped in
    silence."""
    out: list[dict] = []
    for row in element_rows(fields):
        if str(row.get("panel") or "").strip() != panel:
            continue
        key = str(row.get("key") or "").strip()
        subject = str(row.get("subject") or "").strip()
        kind = str(row.get("kind") or "").strip()
        anchor = str(row.get("anchor") or "").strip()
        label = f"element {key!r}" if key else "an element row"
        if not key:
            problem = (f"{label} names no key — an element is cited "
                       f"by its key; name one")
        elif not subject:
            problem = (f"{label} names no subject — an element binds "
                       f"a placed subject of its panel; name one")
        elif kind not in ELEMENT_KINDS:
            problem = (f"{label} names kind {kind!r}, which the "
                       f"elements vocabulary does not hold — its "
                       f"kinds are: {', '.join(ELEMENT_KINDS)}")
        elif anchor not in ELEMENT_ANCHORS[kind]:
            problem = (f"{label} is a {kind}, which binds "
                       f"{', '.join(ELEMENT_ANCHORS[kind])} — it "
                       f"names anchor {anchor!r}, which is no "
                       f"landmark of its kind")
        else:
            extent = row.get("extent")
            if extent is None or (isinstance(extent, str)
                                  and not extent.strip()) \
                    or _as_number(extent) is not None:
                continue
            problem = (f"{label} names extent {extent!r}, which is "
                       f"not a number — an extent is the band's "
                       f"thickness as a share of the figure's "
                       f"height, more than none")
        out.append({"key": key, "problem": problem})
    return out


def fill_rows(fields: dict | None) -> list[dict]:
    """The fills table's rows, in row order (issue #2584): one row
    declares one panel's detail generative — the storyboard saying
    that the panel's detail layer is invented by a generation pass,
    and with what latitude, instead of enumerating it."""
    return [r for r in (fields or {}).get("fills") or []
            if isinstance(r, dict)]


def panel_fill(fields: dict | None, panel: str) -> dict | None:
    """One panel's generative fill declaration (issue #2584), or
    None: {latitude} — the author's words naming what the pass may
    invent (shadows, background detail, texture). The boundary
    against a treatment (issue #2550) is the declaration's kind: a
    treatment modifies the rendering of declared content — a kind
    from a closed vocabulary, a strength, a look that is a
    rendering target; a fill invents content the storyboard
    declines to declare anywhere else, so it carries no kind and
    no strength — its latitude is open words. A row with no
    latitude sanctions nothing and is carried nowhere; `dd check`
    names it on the scene."""
    for row in fill_rows(fields):
        if str(row.get("panel") or "").strip() != panel:
            continue
        latitude = str(row.get("latitude") or "").strip()
        if latitude:
            return {"latitude": latitude}
    return None


def fill_words(fields: dict | None, panel: str) -> list[str]:
    """A panel's fill spoken as a sentence of the packet (issue
    #2584): the one place the composition sanctions invention —
    the detail layer is the model's to fill in, within the
    declared latitude — set apart under its own label the way a
    cast member's identity is, so the line between the detail the
    record holds constant and the detail it asks the pass to
    invent stands in the packet itself. The environment and
    subject layers are never the fill's: their declarations stand
    as they are spoken elsewhere in the packet."""
    fill = panel_fill(fields, panel)
    if fill is None:
        return []
    latitude = fill["latitude"].rstrip(".")
    return [f"Detail fill: {latitude}"]


def prop_rows(fields: dict | None) -> list[dict]:
    """The prop-state table's rows, in row order (issue #2565): one
    row sets one prop's state on one panel."""
    return [r for r in (fields or {}).get("props") or []
            if isinstance(r, dict)]


def prop_state(fields: dict | None, panel: str) -> list[dict]:
    """The prop state standing in one panel (issue #2565): every
    prop any row has set on that panel or an earlier one, in panel
    order, each field carrying the value the last row at or before
    the panel stated for it — a row restating only the count leaves
    the position standing as it was. Each state is {prop, count,
    position, arrangement} with only the fields that stand; a count
    reads as a whole number where it parses as one. The state is
    data the packets carry, never words they speak."""
    order = [str(r.get("id") or "") for r in panel_rows(fields)]
    if panel not in order:
        return []
    upto = order.index(panel)
    standing: dict[str, dict] = {}
    for row in prop_rows(fields):
        pid = str(row.get("panel") or "").strip()
        name = str(row.get("prop") or "").strip()
        if not name or pid not in order or order.index(pid) > upto:
            continue
        state = standing.setdefault(name, {"prop": name})
        count = row.get("count")
        if count is not None and not (isinstance(count, str)
                                      and not count.strip()):
            if not isinstance(count, bool):
                try:
                    number = float(str(count).strip())
                except (TypeError, ValueError):
                    number = None
                if number is not None and number == int(number):
                    state["count"] = int(number)
        for key in ("position", "arrangement"):
            value = row.get(key)
            if isinstance(value, str) and value.strip():
                state[key] = value.strip()
    return [s for s in standing.values()
            if any(k in s for k in ("count", "position", "arrangement"))]


def environment_rows(fields: dict | None) -> list[dict]:
    """The environments table's rows, in row order (issue #2580): the
    scene's declared locations, each named once and referenced by
    every panel that stands in it."""
    return [r for r in (fields or {}).get("environments") or []
            if isinstance(r, dict)]


def environment_row(fields: dict | None, env_id: str) -> dict | None:
    """The environments table's row for one environment id, or None."""
    return next((r for r in environment_rows(fields)
                 if str(r.get("id") or "") == env_id), None)


def placement_rows(fields: dict | None) -> list[dict]:
    """The placements table's rows, in row order (issues #2582,
    #2564): one row places one subject in one panel, so a subject
    stands on two rows of one panel when the panel places them
    twice — at two scales, say."""
    return [r for r in (fields or {}).get("placements") or []
            if isinstance(r, dict)]


def panel_environment(panel: str, fields: dict | None, row: dict) -> dict | None:
    """The environment row a panel row names, or None when it names
    none. A row naming an environment the scene does not declare is
    refused in plain words, the way a cast id with no subject behind
    it is refused: composing the panel without its location would
    silently drop the layer the row asked for."""
    name = str((row or {}).get("environment") or "").strip()
    if not name:
        return None
    if fields is None:
        raise PanelError(f"panel {panel} names the environment {name}, but this "
                         "run was given none of the step's data to read it "
                         "from — pass the step's fields, or drop the panel")
    env = environment_row(fields, name)
    if env is None:
        ids = ", ".join(str(r.get("id")) for r in environment_rows(fields)
                        if r.get("id")) or "none yet"
        raise PanelError(f"panel {panel} names environment {name!r}, but this "
                         f"scene does not declare it. Its environments are: {ids}.")
    return env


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


def form_entry(store, cdoc: dict, form: str) -> dict | None:
    """The first current pool entry carrying the form as a tag whose
    file stands, or None (issues #2568, #2561; the composite flow's
    selection, issue #2894 — the composition reads the pool here so
    the machinery does not reach the store direct)."""
    from depthdriver import video_ingest
    from depthdriver.data import refs

    try:
        pool = refs.run_pool(store, str(cdoc.get("type") or ""),
                             str(cdoc.get("id") or ""),
                             extract_frames=video_ingest.extract_frames,
                             format_time=video_ingest.format_time)
    except Exception:
        return None
    for entry in pool:
        if form in refs.entry_tags(entry) and entry.get("exists") \
                and entry.get("file"):
            return entry
    return None


def general_plate_entry(store, cdoc: dict) -> dict | None:
    """The subject's general plate — its first current untagged plate
    whose file stands — or None (issue #3079; the composite flow's
    formless selection, beside form_entry's): the plate carrying no
    form tag, the plate the plate design names for the placements
    that name no form. Read over the run pool, the way form_entry
    reads it, so the entry carries the run row's shape (its file,
    its path)."""
    from depthdriver import video_ingest
    from depthdriver.data import refs

    type_id = str(cdoc.get("type") or "")
    subject_id = str(cdoc.get("id") or "")
    plates = [e for e in refs.plate_entries(store, type_id, subject_id)
              if not refs.entry_tags(e)]
    if not plates:
        return None
    try:
        pool = refs.run_pool(store, type_id, subject_id,
                             extract_frames=video_ingest.extract_frames,
                             format_time=video_ingest.format_time)
    except Exception:
        return None
    by_path = {str(e.get("path") or ""): e for e in pool}
    for plate in plates:
        entry = by_path.get(str(plate.get("path") or ""))
        if entry is not None and entry.get("exists") and entry.get("file"):
            return entry
    return None


def _form_resolves(store, cdoc: dict, form: str) -> bool:
    """Whether a named form resolves for a subject (issues #2568,
    #2561): the subject's reference pool carries at least one
    current entry tagged with the name — the pool's per-entry
    dimension is the selection the panel's naming reads."""
    from depthdriver import video_ingest
    from depthdriver.data import refs

    try:
        pool = refs.run_pool(store, str(cdoc.get("type") or ""),
                             str(cdoc.get("id") or ""),
                             extract_frames=video_ingest.extract_frames,
                             format_time=video_ingest.format_time)
    except Exception:
        return False
    return any(form in refs.entry_tags(entry) for entry in pool)


def appearance_words(game, cdoc: dict) -> str:
    """One subject's appearance words (issue #2877): the body step's
    `shape` field — the field the catalog declares as the plain
    description the pictures follow — or "" when the record carries
    none. The step is found by the field it declares, across the
    type's steps in their declared order (the carried identity's
    read, drivers/run.py); a game that cannot state its steps falls
    back to the standing body step's name. The lore facet's
    appearance field is not read here: it is the sourced evidence
    list the shape is drawn from, and no composition speaks facet
    evidence — speaking it would carry the record's unranked
    per-form evidence into the packet beside the design it supports."""
    sections = cdoc.get("sections") or {}
    type_id = str(cdoc.get("type") or "")

    def said(step_id: str) -> str:
        data = (sections.get(step_id) or {}).get("data") or {}
        value = data.get("shape")
        return value.strip() if isinstance(value, str) else ""

    try:
        order = game.steps(type_id)
    except (KeyError, TypeError, AttributeError):
        order = []
    for step_id in order:
        try:
            spec = game.step_spec(type_id, step_id)
        except (KeyError, TypeError, AttributeError):
            continue
        fields = spec.get("fields") or []
        if any(isinstance(f, dict) and f.get("key") == "shape"
               for f in fields):
            return said(step_id)
    return said("body")


def cast_words(game, store, panel: str, row: dict,
               fields: dict | None = None) -> str:
    """The identity words of a panel's cast: each cast subject's own
    description (its details section's words), in cast order — the words
    a panel's prompt carries for its people, beside the reference
    pictures their approved art lends the run (cast_lend). A cast id
    with no subject behind it is refused in plain words: silently
    dropping a named person would make a panel of the wrong people.

    Each member's words stand under a standing identity label naming
    the subject — `Identity of <name>: <words>` — set apart from the
    panel's staging sentences (issue #2719). Identity prose is who a
    person is, and it carries narrative beats written as character
    colour; composed wholesale into the staging flow, a beat that
    describes something the character *does* reads as something to
    *show*, and a face close-up gains the props of a story the panel
    never stages. The label is the surface's separation: an answering
    seat can tell the identity text apart from what the panel stages,
    because the composition itself carries them as different kinds of
    text.

    The member's appearance stands beside their identity, under its
    own label — `Appearance of <name>: <words>` — the body step's
    shape, the design data of record, as a stated part of what the
    packet carries (issue #2877). Before it stood here, a subject's
    design reached a panel only where the panel's own words restated
    it by hand. And where the panel names the member's form and the
    name resolves, the packet states the precedence the Author's
    canon call sets for it: that form's design governs the subject
    in this panel, over the record's general design — a panel's
    design source named, never carried as an unranked contradiction
    for a generator or a seat to settle in silence."""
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
        name = str(cdoc.get("name") or "").strip() or cid
        form = panel_form(fields, panel, cid) \
            if fields is not None else None
        resolved = bool(form and _form_resolves(store, cdoc, form))
        if words:
            if resolved:
                # The panel's named form, selected (issue #2568):
                # the identity stands as the form's, and the
                # packet says which form it drew.
                bits.append(f"Identity of {name}, in the {form} "
                            f"form: {words}")
            else:
                bits.append(f"Identity of {name}: {words}")
        shape = appearance_words(game, cdoc)
        if shape:
            bits.append(f"Appearance of {name}: "
                        f"{' '.join(shape.split()).rstrip('.')}")
        if resolved:
            # The panel's named source, stated as the packet's
            # ranking (issue #2877): the named form's design
            # governs this subject in this panel, and the record's
            # general design — the identity and appearance the
            # packet carries above — stands behind it, named as
            # standing behind it.
            bits.append(f"Panel {panel} names the form {form!r} "
                        f"for {name}: that form's design governs "
                        f"{name} in this panel, over the record's "
                        f"general design")
        elif form and words:
            # An unresolvable name is named by the packet
            # itself (issue #2568's corollary, from
            # #2561): never silently dropped, never
            # silently honoured — the general identity
            # stands, and the packet says so.
            bits.append(f"Panel {panel} names the form "
                        f"{form!r} for {name}, but no entry "
                        f"in {name}'s reference pool carries "
                        f"that name — the general identity "
                        f"stands")
    return ". ".join(bits)


def _as_number(value) -> float | None:
    """A table value read as a number, or None: a blank, a bool or a
    word is no number. The scene check judges what stands outside a
    field's range; the composition reads what it can and speaks the
    rest as nothing, the way it reads camera values."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def _multiple_phrase(multiple: float) -> str:
    """A multiple as spoken words: twice and half carry their own
    words; any other multiple is stated as a number of times."""
    if abs(multiple - 2.0) < 1e-9:
        return "twice"
    if abs(multiple - 0.5) < 1e-9:
        return "half"
    return f"{multiple:g} times"


def _scale_clause(multiple: float) -> str:
    """An authored scale as its clause: 'at twice their standing
    height', 'at half their standing height', 'at 3 times their
    standing height'."""
    return f"at {_multiple_phrase(multiple)} their standing height"


def _derived_clause(multiple: float) -> str:
    """A derived factor as its clause: the scale clause attributed
    to the derivation — 'at half their standing height by the
    place's depth' — so a packet's reader can tell the place's
    dial from the author's (issue #2577)."""
    return f"{_scale_clause(multiple)} by the place's depth"


def derived_factor(env: dict | None, row: dict) -> float | None:
    """The multiple the environment's perspective derives for one
    placement (issue #2577): the share of its standing height a
    subject keeps at the depth it stands, computed from the
    environment's perspective data — or None when no derivation
    stands (the panel names no environment, or the environment
    states no depth scale), in which case a placement's size is
    exactly what its height and authored scale state.

    The depth reading t runs 0 at the background limit to 1 at the
    foreground limit. Where the placement states where it stands
    down the frame (`y`) and the environment states its horizon,
    the reading is the ground plane's: the horizon is the far
    limit, the frame's bottom the near one, and t is the share of
    that span the placement has crossed. Where either is absent,
    the named plane is the reading (PANEL_DEPTH_READINGS; a blank
    depth reads as the type's declared default, midground; a depth
    outside the vocabulary derives nothing — `dd check` reports it
    on the scene).

    Shrink across depth is multiplicative — a figure halves, then
    halves again — so the factor crosses from 1 at the foreground
    to the depth scale at the background geometrically:
    depth_scale ** (1 - t). The midground keeps the square root of
    the depth scale, the perspective midpoint, not the arithmetic
    one."""
    if env is None:
        return None
    depth_scale = _as_number(env.get("depth_scale"))
    if depth_scale is None:
        return None
    y = _as_number(row.get("y"))
    horizon = _as_number(env.get("horizon"))
    if y is not None and horizon is not None and horizon < 1.0:
        t = (y - horizon) / (1.0 - horizon)
    else:
        plane = str(row.get("depth") or "").strip() or "midground"
        t = PANEL_DEPTH_READINGS.get(plane)
        if t is None:
            return None
    t = min(1.0, max(0.0, t))
    if t >= 1.0:
        return 1.0
    return depth_scale ** (1.0 - t)


def _percent(share: float) -> str:
    """A share of the frame as a percent: '60%', '120%', '12.5%'."""
    return f"{share * 100:g}%"


def _across_phrase(x: float | None) -> str | None:
    """Where across the frame a placement stands, as words: the
    frame in thirds, the form a picture model stages."""
    if x is None:
        return None
    if x < 1 / 3:
        return "at the left of the frame"
    if x < 2 / 3:
        return "at the centre of the frame"
    return "at the right of the frame"


def _down_phrase(y: float | None) -> str | None:
    """Where down the frame a placement stands, as words, in the
    same thirds as _across_phrase."""
    if y is None:
        return None
    if y < 1 / 3:
        return "high in the frame"
    if y < 2 / 3:
        return "midway down the frame"
    return "low in the frame"


def placement_words(store, panel: str, fields: dict | None,
                    env: dict | None = None) -> list[str]:
    """The placement sentences of one panel (issues #2582, #2564):
    one per placement row naming the panel, in row order, then the
    panel's scale relation when its placements state one.

    A placement speaks as direction: where the subject stands in the
    frame (its position in thirds, its depth plane by name) and the
    size they take up — the placement's height, the subject's
    standing dimension stated as a share of the frame's height,
    multiplied by the row's effective multiple, spoken as a share
    of the frame and, where the multiple moves it, as the multiple
    of their standing height beside it. The effective multiple is
    the row's authored scale where the row states one (issue
    #2564: the multiple that overrides the derived default) and
    the perspective derivation's factor where it states none
    (issue #2577: derived_factor, read against the environment the
    panel names — the caller passes the row it resolved, `env`).
    A derived multiple is attributed in its clause ('by the
    place's depth'); an authored one stands bare, the author's
    own dial. The exact numbers stand in the table, the
    storyboard's data; the packet carries the phrases, the way the
    camera's named values ride as phrases. A vacated
    placement speaks the empty place: the subject is gone from where
    they stood. When two or more placed subjects carry sizes that
    differ by half again or more, the relation is stated once, from
    the tallest to the shortest — scale relations are the panel's
    facts as drawn, and the packet says them rather than leaving
    each panel's prose to imply them.

    A placement naming a subject with no record behind it is refused
    in plain words, as a cast entry is; a placement row naming no
    subject says nothing. A value outside its field's range is not
    spoken for what it is not — `dd check` reports it on the scene.
    """
    rows = [r for r in placement_rows(fields)
            if str(r.get("panel") or "").strip() == panel]
    if not rows:
        return []
    if store is None:
        raise PanelError(f"panel {panel} names placements, but this run was given no "
                         "store to read them from — pass the store and subject "
                         "the run is for, or drop the panel")
    bits: list[str] = []
    heights: list[tuple[str, float]] = []
    for r in rows:
        cid = str(r.get("subject") or "").strip()
        if not cid:
            continue
        if cast_subject(store, cid) is None:
            raise PanelError(f"Panel {panel} places {cid}, but there is no subject "
                             f"with that id. Fix the placement, or make the subject first.")
        where = [p for p in (_across_phrase(_as_number(r.get("x"))),
                             _down_phrase(_as_number(r.get("y")))) if p]
        depth = PANEL_DEPTH_WORDS.get(str(r.get("depth") or "").strip())
        if depth:
            where.append(depth)
        place = ", ".join(where)
        if r.get("vacated"):
            bits.append(f"{cid} is gone from where they stood"
                        + (f" {place}" if place else "")
                        + " — the place stands empty")
            continue
        height = _as_number(r.get("height"))
        scale = _as_number(r.get("scale"))
        derived = derived_factor(env, r) if scale is None else None
        multiple = scale if scale is not None else derived
        if multiple is None:
            clause = None
        elif derived is not None:
            clause = _derived_clause(multiple)
        else:
            clause = _scale_clause(multiple)
        sentence = f"{cid} stands" + (f" {place}" if place else "")
        if height is not None:
            spoken = height * multiple if multiple is not None else height
            sentence += (f", taking up {_percent(spoken)} of the "
                         "frame's height")
            if clause is not None and abs(multiple - 1.0) > 1e-9:
                sentence += f" ({clause})"
            heights.append((cid, spoken))
        elif clause is not None and abs(multiple - 1.0) > 1e-9:
            sentence += f", {clause}"
        bits.append(sentence)
    if len(heights) >= 2:
        tallest = max(heights, key=lambda h: h[1])
        shortest = min(heights, key=lambda h: h[1])
        if tallest[0] != shortest[0] and shortest[1] > 0 \
                and tallest[1] / shortest[1] >= 1.5:
            bits.append(f"{tallest[0]} stands "
                        f"{_multiple_phrase(tallest[1] / shortest[1])} "
                        f"the height of {shortest[0]}")
    return bits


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

    The environment the row names (issue #2580) speaks next, as the
    panel's environment layer — the location established before the
    panel's own words elaborate it — and the panel's placements
    (issues #2582, #2564) speak after the cast's words: who the
    people are, then where they stand.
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

    The panel's declared generative fill (issue #2584) speaks too,
    under its own label: the packet's one sanctioned invention.

    With `fields`, a row that stands as another panel (issue #2566)
    composes from its effective row (effective_row): the source
    panel's picture under this row's own stated fields, with the
    row's stated difference spoken as the words' closing sentence —
    the storyboard's refrain, the same frame returning with what
    changed said aloud.

    The keyword maps are a per-model derivation's phrasings
    (issue #2546): a derivation's phrasings ride into the camera
    and treatment words at their seams.
    A caller composing for a run whose model carries a derivation
    passes them; every other caller composes the neutral words."""
    if layer and layer not in PANEL_LAYER_WORDS:
        raise PanelError(f"There is no layer called {layer} on a slot panel. "
                         "Its layers are: behind, front and mask.")
    if fields is not None:
        # A row that stands as another panel (issue #2566) composes
        # from its effective row — the inheritance resolved against
        # the step's table — and its stated difference closes the
        # words below. A caller without the step's data composes
        # the row as it stands, as before.
        row = effective_row(fields, row)
    bits: list[str] = []
    camera = camera_words(row, moves=camera_moves, speeds=camera_speeds)
    if camera:
        bits.append(camera)
    env = panel_environment(panel, fields, row)
    if env is not None:
        env_words = str(env.get("description") or "").strip().rstrip(".")
        if env_words:
            bits.append(env_words)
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
    words = cast_words(game, store, panel, row, fields=fields)
    if words:
        bits.append(words)
    if fields is not None:
        bits.extend(entity_words(fields, panel))
        bits.extend(placement_words(store, panel, fields, env=env))
        bits.extend(treat_mod.spoken_treatments(fields, panel, layer,
                                                frames=treatment_frames))
        bits.extend(fill_words(fields, panel))
        bits.extend(inset_words(fields, panel))
        changes = str(row.get("changes") or "").strip().rstrip(".")
        if changes:
            bits.append(changes)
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


def environment_lend(store, root, fields: dict | None, row: dict):
    """(environment id, art subject id, lent picture or None) for the
    environment a panel row names (issue #2580) — None when the row
    names no environment, or the environment names no art (the place
    is then carried by its words alone, and there is nothing to
    lend). The lent picture is the art subject's, picked the way a
    cast member's is (cast_picture): the place's approved portrait
    of itself, so the same location looks like itself across a
    scene's panels. A None picture in the tuple is the silent case:
    the art subject holds no approved picture yet. An environment
    the scene does not declare lends nothing here — the composition
    refuses that panel first (panel_environment), so a lend read on
    its own never has to. An art id with no subject behind it is
    refused in plain words, as a cast entry is."""
    name = str((row or {}).get("environment") or "").strip()
    if not name:
        return None
    env = environment_row(fields, name)
    if env is None:
        return None
    art = str(env.get("art") or "").strip()
    if not art:
        return None
    doc = cast_subject(store, art)
    if doc is None:
        raise PanelError(f"the environment {name} names {art} for its art, but "
                         "there is no subject with that id. Fix the "
                         "environment's art, or make the subject first.")
    crow = cast_picture(doc, root)
    if crow is None:
        return name, art, None
    return name, art, Path(root) / str(crow.get("kept") or crow["path"])
