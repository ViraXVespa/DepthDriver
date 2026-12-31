"""The story-scene treatment vocabulary: what a scene's authored
treatments are, what each one says, and what each panel of a span
carries (issue #2550, design/story-scenes.md).

A treatment is an authored effect over a span of a scene — a kind, a
strength, a span (one panel, a run of panels, the whole scene, or a
ramp between two strengths across a run) — recorded as a row of the
panels step's treatments table, beside the panels table itself. It
composes with the scene's style locks and never replaces one: the
lock is the standing look (per-layer since issue #2554's disposition
— locks are spatial before temporal), and a treatment is what the
film *does* to that look over its span, after which the standing
look resumes. A lock switch is a different object (#2554); nothing
here switches a lock.

Every kind carries a **nature**, and the nature is the execution
split (the H3 Director Kit's route discipline — spot first, then
route — King Stanky, MIT; harvested in h3-harvest/dd-2550-effects.md):

- **post** kinds are deterministic work the tooling applies exactly:
  the imaging `treat` op over a still, and the film job over a take's
  frames. Post kinds are **never spoken** in a panel's packet — the
  kit's flat-light rule is the reason: light and treatment words in
  prompt text ask the model to draw what the tooling applies exactly,
  and get rim glow and mud for it. A post treatment is data the
  execution legs consume, the way a camera value is.
- **generative** kinds have to be *drawn* differently, so they ride
  the packet as direction: the kind's words, built from the row's own
  `look` (the shift's target, in the author's words), held constant
  across the span — the same look at the same effective strength
  composes the same sentence on every panel it covers, so the shift
  reads as one treatment, not an improvisation per panel. On a ramp
  only the strength phrase moves, because a ramp *is* the authored
  change.

A treatment names the layer it acts on — the frame composite, or the
environment, subject or detail layer (the Author's layer model:
treatments are per-layer, not per-panel). In the one panel
composition, a generative treatment's words speak for the layer
being composed: on an ordinary panel every generative treatment
speaks; on a character-slot panel's behind layer the frame,
environment and detail treatments speak (the behind art is the
scene and its background detail), on its front layer the detail
treatments speak, and on the mask layer none do — the mask's words
ask for the mask itself. A post treatment naming one layer is lawful
data — the `treat` op applies it to that layer's picture on the
stills leg — but a film take is a composite, so the film compile
carries a layer-named post treatment in the segment's record with
the reason stated, never applied in silence and never dropped in
silence (style/film.py).

The vocabulary is one table read three ways, the camera pattern
(issue #2539): TREATMENT_KINDS below is the kinds and their natures,
the type's choice options are its keys, and `dd check` judges a
scene's treatment rows against it (data/__init__.py). The table is
also the seam the per-model derivations read (issue #2546):
`treatment_words` is the one function that turns a kind into packet
words, so a derivation layer overrides there, per model, and nowhere
else. This module builds no derivation.

The kit's library governance stands as the table's discipline: a
treatment row is a preset — it is never edited in place to become a
different treatment; a variant is a new row. And its flash-safety
rule stands as a constraint on future kinds: a kind that strobes
must declare its rate, and the scene check will refuse it above
three flashes a second. No strobing kind stands in this vocabulary,
so no rate field stands here either.
"""
from __future__ import annotations

# The layers a treatment can name (the Author's layer model), and the
# spans a treatment can cover. `frame` is the composite — the whole
# picture the layers make together — where post work over everything
# (the kit's grade and grain, applied last) belongs.
TREATMENT_LAYERS = ("frame", "environment", "subject", "detail")
TREATMENT_SPANS = ("panel", "run", "scene")

# The grade tints a color-grade or monochrome row's `look` can name:
# multipliers per channel, the kit's night-is-a-grade shape (a tone
# multiplied over the whole frame). The imaging leg reads the same
# table (imaging/treat.py), so the checkable name and the applied
# numbers are one list. An unnamed grade is `cool`.
GRADE_TINTS = {
    "cool": (0.84, 0.93, 1.14),
    "warm": (1.12, 0.99, 0.80),
    "sepia": (1.07, 0.96, 0.74),
    "faded": (1.03, 1.01, 0.95),
    "magenta": (1.16, 0.74, 1.13),
}
DEFAULT_TINT = "cool"

# The treatment kinds: each kind's nature, and — for post kinds — the
# fixed order the film leg applies them in when several stack on one
# take (the kit's order of operations: the grade and the grain go on
# last, over everything). `order` is meaningless for generative kinds.
TREATMENT_KINDS = {
    "style-shift": {"nature": "generative"},
    "blur": {"nature": "post", "order": 10},
    "chromatic-aberration": {"nature": "post", "order": 20},
    "glitch": {"nature": "post", "order": 30},
    "block-glitch": {"nature": "post", "order": 35},
    "vignette": {"nature": "post", "order": 40},
    "color-grade": {"nature": "post", "order": 50},
    "monochrome": {"nature": "post", "order": 60},
    "posterise": {"nature": "post", "order": 65},
    "sketch": {"nature": "post", "order": 68},
    "grain": {"nature": "post", "order": 70},
    "negative": {"nature": "post", "order": 75},
    "rotate": {"nature": "post", "order": 80},
}

# Which kinds read the row's `look`: a generative kind's look is its
# target's words; a grade kind's look names a tint. Every other kind
# reads no look, and the scene check says so when one is written.
LOOK_KINDS = ("style-shift", "color-grade", "monochrome", "sketch")

# The one kind that reads no strength: a rotate's turn is stated in
# the row's `degrees` (clockwise, the imaging suite's own convention
# — its file-level rotate op turns "by an angle in degrees,
# clockwise"), because a turn has no mix for a strength to state.
# It stands last in the application order: the turn is of the
# finished frame, after every kind that treats the picture's
# content. The scene check judges the form with the look rule's
# symmetry — a rotate names degrees and no strength, and a degrees
# value on any other kind is refused.
DEGREES_KINDS = ("rotate",)

# How a generative treatment's strength is said: the band floors are
# read top-down, the first whose floor the strength meets. The words
# are the only part of a generative treatment's sentence that a ramp
# moves.
STRENGTH_WORDS = ((0.67, "fully"), (0.34, ""), (0.0, "lightly"))


def treatment_rows(fields: dict | None) -> list[dict]:
    """The treatments table's rows, in row order."""
    return [r for r in (fields or {}).get("treatments") or [] if isinstance(r, dict)]


def _number(value) -> float | None:
    """An authored strength as a number, or None: table data may carry
    it as a number or as the word a hand-written table wrote."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return None
    return None


def _span_panels(fields: dict | None, row: dict, panel_ids: list[str]) -> list[str]:
    """The panels a treatment row's span covers, in panel-table order:
    a scene span covers every declared panel; a panel or run span
    covers the panels its `panels` list names (ids the scene does not
    declare name nothing — `dd check` reports them)."""
    span = str(row.get("span") or "panel").strip()
    if span == "scene":
        return list(panel_ids)
    named = row.get("panels")
    if isinstance(named, str):
        named = [ln.strip() for ln in named.splitlines()]
    wanted = {str(p).strip() for p in named or [] if str(p).strip()}
    return [pid for pid in panel_ids if pid in wanted]


def panel_treatments(fields: dict | None, panel: str) -> list[dict]:
    """One panel's resolved treatments, in table order: each covering
    row read as {id, kind, nature, layer, strength, look, span}, with
    `strength` the panel's *effective* strength — a ramp's strength
    interpolated across its span's panels in panel-table order (the
    first panel carries `strength`, the last `strength_to`, the ones
    between their share of the line). A rotate row resolves by its
    turn instead: its entry carries `degrees` in strength's place,
    the angle holding constant across its span. Rows the vocabulary
    does not hold (an unknown kind, an unnumbered strength, a rotate
    with no degrees) resolve to nothing: `dd check` reports them on
    the scene, the composition never speaks or applies a treatment
    it cannot read, and `unread_treatments` names them for a surface
    that must account for the panel's declarations whole."""
    from depthdriver.style.panels import panel_rows

    panel_ids = [str(r.get("id") or "") for r in panel_rows(fields) if r.get("id")]
    out: list[dict] = []
    for row in treatment_rows(fields):
        kind = str(row.get("kind") or "").strip()
        spec = TREATMENT_KINDS.get(kind)
        if spec is None:
            continue
        strength = _number(row.get("strength"))
        degrees = _number(row.get("degrees")) if kind in DEGREES_KINDS \
            else None
        if kind in DEGREES_KINDS:
            if degrees is None:
                continue
        elif strength is None:
            continue
        targets = _span_panels(fields, row, panel_ids)
        if panel not in targets:
            continue
        entry = {"id": str(row.get("id") or ""), "kind": kind,
                 "nature": spec["nature"],
                 "layer": str(row.get("layer") or "frame").strip(),
                 "look": str(row.get("look") or "").strip(),
                 "span": str(row.get("span") or "panel").strip()}
        if kind in DEGREES_KINDS:
            entry["degrees"] = degrees
        else:
            effective = strength
            far = _number(row.get("strength_to"))
            if far is not None and len(targets) > 1:
                share = targets.index(panel) / (len(targets) - 1)
                effective = strength + (far - strength) * share
            entry["strength"] = effective
        out.append(entry)
    return out


def unread_treatments(fields: dict | None, panel: str) -> list[dict]:
    """One panel's declared treatments the resolution cannot read,
    in table order, each as {id, kind, problem} — the companion read
    to panel_treatments: exactly the covering rows it resolves to
    nothing, each named with its cause in the scene check's own
    words (the treatment problems the scene check reports). A kind
    the vocabulary does not hold, a degrees kind whose turn does
    not read as a number, a kind whose strength does not read as a
    number. The composition never speaks these and no leg performs
    them; a surface that settles an account over the panel reads
    this to name what it did not perform, so a declaration is never
    dropped in silence (issue #3204)."""
    from depthdriver.style.panels import panel_rows

    panel_ids = [str(r.get("id") or "") for r in panel_rows(fields) if r.get("id")]
    out: list[dict] = []
    for row in treatment_rows(fields):
        kind = str(row.get("kind") or "").strip()
        if panel not in _span_panels(fields, row, panel_ids):
            continue
        tid = str(row.get("id") or "").strip()
        label = f"treatment {tid!r}" if tid else "a treatment"
        if kind not in TREATMENT_KINDS:
            problem = (f"{label} names kind {kind!r}, which the "
                       f"treatment vocabulary does not hold — its kinds "
                       f"are: {', '.join(TREATMENT_KINDS)}")
        elif kind in DEGREES_KINDS:
            if _number(row.get("degrees")) is not None:
                continue
            raw = row.get("degrees")
            if raw is None:
                problem = (f"{label} is a {kind}, which reads its turn "
                           f"from the row — name the turn in the row's "
                           f"degrees column")
            else:
                problem = (f"{label} names degrees {raw!r}, which is "
                           f"not a number — a turn is a number of "
                           f"degrees from -360 to 360")
        else:
            if _number(row.get("strength")) is not None:
                continue
            raw = row.get("strength")
            if raw is None:
                problem = (f"{label} names no strength — a treatment "
                           f"carries a strength from 0 to 1")
            else:
                problem = (f"{label} names strength {raw!r}, which is "
                           f"not a number — a treatment carries a "
                           f"strength from 0 to 1")
        out.append({"id": tid, "kind": kind, "problem": problem})
    return out


def treatment_words(treatment: dict, *, frames: dict | None = None) -> str | None:
    """One resolved treatment as packet words, or None — post kinds
    are never spoken (see the module note). A generative treatment's
    sentence is its look, said the same way on every panel its span
    covers at the same effective strength; the strength phrase is the
    ramp's only moving word. This is the seam the per-model
    derivations read (issue #2546): a derivation overrides a kind's
    words here, per model, and nowhere else — `frames` is that
    override, a kind-to-frame mapping whose frame carries `{look}`
    and `{strength}` where the look and the strength phrase go;
    a kind the mapping does not name speaks the neutral frame."""
    if treatment.get("nature") != "generative":
        return None
    look = str(treatment.get("look") or "").strip().rstrip(".")
    if not look:
        return None
    strength = float(treatment.get("strength") or 0.0)
    phrase = next(word for floor, word in STRENGTH_WORDS if strength >= floor)
    frame = (frames or {}).get(str(treatment.get("kind") or ""))
    if frame:
        said = str(frame).replace("{look}", look).replace("{strength}", phrase)
        return " ".join(said.split()).strip(" ,") or None
    if treatment.get("kind") == "style-shift":
        said = f"the whole picture rendered as {look}"
        return f"{said}, {phrase}" if phrase else said
    said = f"the whole picture given {look}"
    return f"{said}, {phrase}" if phrase else said


def spoken_treatments(fields: dict | None, panel: str, layer: str | None,
                      *, frames: dict | None = None) -> list[str]:
    """The treatment sentences one panel composition speaks, in table
    order: the generative treatments covering the panel, read for the
    layer being composed (see the module note for the slot-layer
    reading). An ordinary panel (layer None) hears every generative
    treatment; the mask layer hears none."""
    if layer == "mask":
        return []
    out: list[str] = []
    for t in panel_treatments(fields, panel):
        if layer == "behind" and t["layer"] not in ("frame", "environment", "detail"):
            continue
        if layer == "front" and t["layer"] != "detail":
            continue
        words = treatment_words(t, frames=frames)
        if words:
            out.append(words)
    return out


def post_treatments(fields: dict | None, panel: str) -> list[dict]:
    """One panel's resolved post treatments, in the fixed application
    order (the kit's order of operations), each read as the execution
    legs consume it: {id, kind, layer, strength, look, seed} — the
    seed derived from the treatment's id and the panel, so two panels
    under one grain treatment do not share one noise field, and the
    same panel treated again seeds identically. A rotate carries its
    `degrees` in strength's place (see DEGREES_KINDS)."""
    import zlib

    picked = [t for t in panel_treatments(fields, panel) if t["nature"] == "post"]
    picked.sort(key=lambda t: TREATMENT_KINDS[t["kind"]]["order"])
    out = []
    for t in picked:
        entry = {"id": t["id"], "kind": t["kind"], "layer": t["layer"],
                 "look": t["look"],
                 "seed": zlib.crc32(f"{t['id']}|{panel}".encode("utf-8"))}
        if t["kind"] in DEGREES_KINDS:
            entry["degrees"] = t["degrees"]
        else:
            entry["strength"] = t["strength"]
        out.append(entry)
    return out
