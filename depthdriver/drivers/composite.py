"""Composite one panel's picture from its declared layers and the art
that already stands (issue #2894).

The panels step's other picture action generates: a model draws the
panel from its packet. This flow is the packet's other reader — the
one the layer declarations were always shaped for. A panel declares
its layers as data (design/story-scenes.md): an environment, the
placements that stand in it, the form each placed subject takes. The
composition (style/panels.py) speaks those declarations as a prompt;
this flow performs them as a picture, through the imaging suite's own
primitives, with no model run:

1. the environment's art — its subject's approved picture, lent the
   way a cast member's is (environment_lend) — is the base plate,
   and the plate's own size is the frame;
2. each placement, in row order, lays its subject's art down: the
   pool entry carrying the form the panel names for the subject
   (the #2561/#2568 tag selection), or — where the panel names no
   form — the subject's general plate, the untagged plate the
   plate design names for exactly those placements (issue #3079),
   or the subject's approved picture where no general plate
   stands — keyed off its flat
   ground (imaging.key), trimmed to its content (imaging.crop),
   scaled to the height the placement states, crossed with the
   perspective derivation the flow computes from the environment
   (style.panels.derived_factor — the authored scale stands as
   its override, issue #2564), and placed with its bottom-centre
   on the placement's anchor (imaging.compare.place). One lay is
   never keyed: a lay that covers the frame exactly — the
   placement states the frame's height (1.0) and the art, trimmed
   of any transparent margin and scaled by the placement's own
   derivation, stands at the frame's size — lays as the frame,
   unkeyed, and its laid entry names the fact (`unkeyed`): a
   full-frame plate's border is its own content (a face plate's
   hair), and keying it finds the plate colour in the picture
   itself (issue #3083). A keyed-path lay whose key finds no
   plate on the art's border — the detection accepts only a
   saturated plate colour, so art standing on an unsaturated
   ground (a provided reference sheet's white) keys not at
   all — lays whole as it stands, and its laid entry names
   that too (`unkeyed`, with the `ground` it stands on): the
   slab is never laid in silence (issue #3076);
3. the panel's post treatments are applied in their standing order
   (style.treatments.post_treatments, through imaging.treat);
4. the panel's declared effects (issue #2897) are laid inside the
   stack at their declared depth — over the plate before the
   placements, over the subjects before the treatments, over the
   finished frame after them — each in row order at its depth,
   performed the way the still-side leg performs them, through
   the machinery this module imports from that leg (its source
   resolution, its rendering hand), shared not copied: a still
   stands at the declared strength, the timing carried in the
   record's effects account, where an effect the hand performs
   no render of stands named unperformed, never silently dropped;
5. an effect laid after the placements whose performance is a
   full-field terminal state — the laid result stands identical
   over the base and over the base's inverse, so the base
   contributes nothing to it (a strobe's or a whiteout's white
   field, at full strength) — separates the still from the
   performance (issue #3191): the stack as it stands before that
   effect, finished with the panel's treatments where they stand
   after it, is written as the panel's still, and the stack
   completed as declared is written beside it in the still-side
   leg's naming (<stem>.effects.png) as its own artefact,
   performed but not the panel's picture — the separation
   Attempt 6's composite/effects split carried, restored inside
   the merged stack at the one point the still would otherwise
   be destroyed. An effect over the plate never separates:
   placements lay after it, so the picture still stands to be
   built over the performance;
6. the panel's declared elements (issue #3214) are drawn over
   each placed figure at its lay, in the figure's own
   coordinates, before it is laid — content anchored to the
   figure (a rope at its waist, a blindfold at its eyes, a strap
   across its torso), drawn from the figure's geometry and
   clipped to the figure by the elements' rendering hand
   (style/elements_render.py), so the elements take the lay's
   scale and the panel's treatments with the figure. An element
   is performed where its landmark stands in the figure's
   geometry, and named unperformed in the record with its cause
   where it does not — never silently omitted.

The anchor is the placement's standing point: its x and y are frame
shares, y the ground point the derivation itself reads against the
environment's horizon. An unstated x stands at the frame's centre;
an unstated y stands on the frame's bottom edge, where a standing
figure's feet rest.

A declaration whose art does not stand is a named gap, never an
invented picture: every gap the panel carries — a placement's or
an effect's — is collected and the run refuses once, naming them
all, and no partial composite is written. A treatment row the
resolution cannot read (a kind the vocabulary does not hold, a
turn or a strength that does not read as a number) is a gap of
the same kind: the account this flow settles is exhaustive over
the panel's declarations it performs, so the run refuses naming
the row and its cause rather than settle done over a declaration
dropped in silence (issue #3204). An element row stands the same
way: a row the resolution cannot read, and a row binding a
subject the panel places no standing figure of, are gaps of that
kind, collected and named the same way. A placement naming a
subject with no record behind it is refused the way the composition
itself refuses it. Lettering and standing detail objects are not
laid here — they are the typesetting leg's (issue #2895) — and
neither is generative fill, which keeps its sanctioned place as a
generation pass declared per panel.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import ImageChops

from depthdriver.imaging import color as color_mod
from depthdriver.imaging import compare as compare_mod
from depthdriver.imaging import crop as crop_mod
from depthdriver.imaging import imgio
from depthdriver.imaging import key as key_mod
from depthdriver.imaging import treat as treat_img
from depthdriver.style import effects as effects_mod
from depthdriver.style import effects_render
from depthdriver.style import elements_render
from depthdriver.style import panels as panel_comp
from depthdriver.style import treatments as treat_style

PanelError = panel_comp.PanelError


def _number(value) -> float | None:
    """A table value read as a number, or None — the composition's
    own reading (style/panels.py's _as_number), kept beside it: a
    blank, a bool or a word is no number."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def _border_ground(im) -> str:
    """The ground a picture stands on, as a hex colour: the median
    of the border samples the keyer's own plate detection reads
    (imaging.color's ring, at detect_colour's ring width). Named
    on a laid entry when the key finds no plate on that border —
    the ground is the fact the detection read and refused."""
    rgb = np.asarray(im.convert("RGB"))
    samples = color_mod.border_samples(rgb, 6)
    median = np.median(samples, axis=0)
    return imgio.hex_of(tuple(int(round(v)) for v in median))


def _select_art(store, root: Path, panel: str, cid: str, cdoc: dict,
                form: str | None, gaps: list[str]) -> tuple[Path, dict] | None:
    """(art file, its record) for one placement's subject, or None
    with the gap named on `gaps`: the form's pool entry where the
    panel names a form; else the subject's general plate — the
    plate channel the plate design names for a placement naming
    no form (issue #3079) — or the subject's approved picture
    where no general plate stands: the standing selections, and
    no further invented."""
    name = str(cdoc.get("name") or "").strip() or cid
    if form:
        entry = panel_comp.form_entry(store, cdoc, form)
        if entry is not None:
            return entry["file"], {"via": "form", "form": form,
                                    "path": entry["path"]}
        gaps.append(f"panel {panel} names the form {form!r} for {name}, "
                    f"but no entry in {name}'s reference pool carries "
                    f"that name")
        return None
    plate = panel_comp.general_plate_entry(store, cdoc)
    if plate is not None:
        return plate["file"], {"via": "general plate",
                                "path": plate["path"]}
    crow = panel_comp.cast_picture(cdoc, root)
    if crow is not None:
        return root / str(crow.get("kept") or crow["path"]), \
            {"via": "approved picture", "path": crow["path"]}
    gaps.append(f"{name} holds no approved picture yet and no general "
                f"plate stands in their reference pool, and panel "
                f"{panel} names no form for them — there is no "
                f"standing art to lay")
    return None


def _effect_entry(effect: dict) -> dict:
    """One declared effect's account entry, in the still-side
    leg's shape (style/effects.py): the declaration it states —
    its kind, its source, its depth, its blend — with its timing
    carried beside it, and `performed` standing None until the
    stage at its depth lays it or names it."""
    entry: dict = {"key": effect["key"], "kind": effect["kind"],
                   "source": effect.get("source") or "procedural",
                   "depth": effect.get("depth") or "over-frame",
                   "blend": effect.get("blend") or "normal"}
    for field in ("shape", "from", "to", "at"):
        if effect.get(field) is not None:
            entry[field] = effect[field]
    entry["performed"] = None
    return entry


def _effect_layer(effect: dict, entry: dict, picture,
                  panel: str, size, base=None):
    """One effect's layer, in the still-side leg's performance
    terms: a procedural layer rendered by the hand (a transform
    kind works `base`, the picture the stage stands on), or a
    frame-sized layer made of the source picture the resolution
    stood (`picture`, resolved before the stage runs). Returns
    the layer, or None where no tool performs a procedural
    render of the kind — the entry then names it, the leg's
    form for kinds of its own it does not perform."""
    if entry["source"] == "procedural":
        layer = effects_render.procedural_layer(effect, size, panel,
                                                base)
        if layer is None:
            entry["note"] = ("the rendering hand performs no "
                             "procedural render of this kind — it "
                             "names standing art or a plate as its "
                             "source, or stands as data for a tool "
                             "of its own")
        return layer
    layer = effects_render.fit_layer(picture, size, effect)
    entry["via"] = entry["source"]
    if effect.get("art"):
        entry["art"] = effect["art"]
    if effect.get("form"):
        entry["form"] = effect["form"]
    return layer


def _strength_of(effect: dict, entry: dict) -> float:
    """An effect's declared strength, read into its account
    entry: the stated number, or full strength where the
    declaration states none (or no number)."""
    strength = effect.get("strength")
    strength = strength if isinstance(strength, (int, float)) \
        and not isinstance(strength, bool) else 1.0
    entry["strength"] = strength
    return strength


def _lay_effect(base, effect: dict, entry: dict, picture,
                panel: str):
    """One effect laid over `base` at its declared strength.
    Returns the new base. An effect the hand performs no
    procedural render of is laid nowhere, and its entry names
    it."""
    layer = _effect_layer(effect, entry, picture, panel, base.size,
                          base)
    if layer is None:
        return base
    strength = _strength_of(effect, entry)
    entry["performed"] = "laid"
    return effects_render.lay(base, layer, entry["blend"], strength)


def _lay_effect_watched(base, effect: dict, entry: dict, picture,
                        panel: str, watch: dict):
    """One effect laid at a depth the separation watches — over
    the subjects or over the frame, the depths after the last
    placement lays (issue #3191). The laying itself proceeds
    exactly as declared; beside it, the performance is tested
    for a full-field terminal state: laid over the base's
    inverse as well as over the base, and where the two results
    stand byte-identical the base contributed nothing to the
    performance — the entry names the fact (`terminal`), and
    the first such effect separates the still from the
    performance: the base as it stands before it is kept in
    `watch` as the still, to be written as the panel's picture
    while the completed stack stands beside it as the
    performance's own artefact."""
    layer = _effect_layer(effect, entry, picture, panel, base.size,
                          base)
    if layer is None:
        return base
    strength = _strength_of(effect, entry)
    entry["performed"] = "laid"
    laid = effects_render.lay(base, layer, entry["blend"], strength)
    inverse = ImageChops.invert(base.convert("RGB"))
    twin = effects_render.lay(inverse, layer, entry["blend"], strength)
    if twin.tobytes() == laid.tobytes():
        entry["terminal"] = True
        if watch["still"] is None:
            watch["still"] = base.copy()
    return laid


def _lay_depth(base, pairs: list, resolved: dict, panel: str):
    """One depth's effects laid over `base`, in row order: each
    pair is an effect and its account entry, the entry marked as
    the laying or the naming leaves it."""
    for effect, entry in pairs:
        base = _lay_effect(base, effect, entry,
                           resolved.get(effect["key"]), panel)
    return base


def _lay_depth_watched(base, pairs: list, resolved: dict,
                       panel: str, watch: dict):
    """One watched depth's effects laid over `base`, in row
    order, under the separation watch (issue #3191): each pair
    is an effect and its account entry, the entry marked as the
    laying, the naming or the separation leaves it."""
    for effect, entry in pairs:
        base = _lay_effect_watched(base, effect, entry,
                                   resolved.get(effect["key"]),
                                   panel, watch)
    return base


def composite_panel(store, root: Path, fields: dict | None, panel: str,
                    dest: Path) -> dict:
    """Composite one panel's picture from its declared layers and
    write it to `dest`. Returns the composite's record: its size,
    one laid entry per placement laid (the subject, the art's
    source, its scale, and where it landed — and, for a lay no
    keying cut, the `unkeyed` fact, with the `ground` it stands
    on where the key found no plate on its border), one
    treatments entry per post treatment performed (its id, its
    kind, the layer it stands at — its depth — its strength, and
    its look where one stands; a rotate's entry carries its
    degrees in strength's place), the elements account — one
    entry per declared element, drawn over its figure at its lay
    or named unperformed with its cause (issue #3214) — and the
    effects account — one entry per declared effect, laid at its
    depth or named unperformed — so a reader of the record can
    tell what the still contains beyond its lays (issues #3082,
    #3076). Where
    an effect laid after the placements performs a full-field
    terminal state, the record carries the separation (issue
    #3191): the effect's entry is marked `terminal`, the still
    written to `dest` is the stack as it stood before that
    effect, and the record's `effects_output` names the
    completed stack written beside it as the performance's own
    artefact. Raises PanelError, naming every gap, when a
    declaration the panel makes has no standing art to perform
    it."""
    row = panel_comp.panel_row(fields, panel)
    if row is None:
        ids = ", ".join(str(r.get("id")) for r in panel_comp.panel_rows(fields)
                        if r.get("id")) or "none yet"
        raise PanelError(f"There is no panel called {panel} on this step. "
                         f"Its panels are: {ids}.")
    row = panel_comp.effective_row(fields, row)
    env = panel_comp.panel_environment(panel, fields, row)

    gaps: list[str] = []
    base_path: Path | None = None
    if env is None:
        gaps.append(f"panel {panel} names no environment — a composite "
                    f"is built on the environment's art; declare the "
                    f"panel's environment, or generate the panel instead")
    else:
        lend = panel_comp.environment_lend(store, root, fields, row)
        env_id = str(env.get("id") or "")
        if lend is None:
            gaps.append(f"the environment {env_id} names no art subject "
                        f"— the composite has no base plate to build on")
        elif lend[2] is None:
            gaps.append(f"the environment {env_id}'s art subject "
                        f"{lend[1]} holds no approved picture yet — "
                        f"the composite has no base plate")
        else:
            base_path = lend[2]

    picked: list[tuple[dict, dict, Path, dict]] = []
    for r in panel_comp.placement_rows(fields):
        if str(r.get("panel") or "").strip() != panel:
            continue
        cid = str(r.get("subject") or "").strip()
        if not cid or r.get("vacated"):
            continue
        cdoc = panel_comp.cast_subject(store, cid)
        if cdoc is None:
            raise PanelError(f"Panel {panel} places {cid}, but there is no "
                             f"subject with that id. Fix the placement, or "
                             f"make the subject first.")
        form = panel_comp.panel_form(fields, panel, cid)
        got = _select_art(store, root, panel, cid, cdoc, form, gaps)
        if got is not None:
            picked.append((r, cdoc, got[0], got[1]))

    effects = panel_comp.panel_effects(fields, panel)
    entries: list[dict] = []
    resolved: dict[str, object] = {}
    for effect in effects:
        entry = _effect_entry(effect)
        entries.append(entry)
        if entry["depth"] not in panel_comp.EFFECT_DEPTHS:
            entry["note"] = (f"stands at depth {entry['depth']!r}, "
                             f"which is no depth in the stack — "
                             f"the scene check names it on the scene")
            continue
        if entry["source"] != "procedural":
            picture = effects_mod.source_picture(store, root, panel,
                                                 effect, gaps)
            if picture is not None:
                resolved[effect["key"]] = picture
    for unread in treat_style.unread_treatments(fields, panel):
        gaps.append(unread["problem"])
    elements = panel_comp.panel_elements(fields, panel)
    placed = {str(r.get("subject") or "").strip()
              for r in panel_comp.placement_rows(fields)
              if str(r.get("panel") or "").strip() == panel
              and str(r.get("subject") or "").strip()
              and not r.get("vacated")}
    for element in elements:
        if element["subject"] not in placed:
            gaps.append(f"element {element['key']!r} on panel {panel} "
                        f"binds {element['subject']}, but the panel "
                        f"places no standing figure of theirs to "
                        f"anchor it")
    for unread in panel_comp.unread_elements(fields, panel):
        gaps.append(unread["problem"])
    if gaps:
        raise PanelError(f"Panel {panel} cannot be composited: "
                         + "; ".join(gaps) + ".")

    by_depth: dict[str, list] = {}
    for effect, entry in zip(effects, entries):
        by_depth.setdefault(entry["depth"], []).append((effect, entry))

    base = imgio.load(base_path)
    width, height = base.size
    base = _lay_depth(base, by_depth.get("over-plate", []),
                      resolved, panel)
    laid: list[dict] = []
    element_entries: list[dict] = []
    for r, cdoc, art, source in picked:
        cid = str(r.get("subject") or "").strip()
        name = str(cdoc.get("name") or "").strip() or cid
        authored = _number(r.get("scale"))
        derived = panel_comp.derived_factor(env, r) \
            if authored is None else None
        multiple = authored if authored is not None else derived
        if multiple is None:
            multiple = 1.0
        stated = _number(r.get("height"))

        def scale_for(figure) -> float:
            rendered = stated * height * multiple if stated is not None \
                else figure.height * multiple
            return rendered / figure.height

        loaded = imgio.load(art)
        plain = crop_mod.trim(loaded)
        scale = scale_for(plain)
        unkeyed = (int(round(plain.width * scale)) == width
                   and int(round(plain.height * scale)) == height)
        stats: dict | None = None
        if unkeyed:
            # A lay that covers the frame exactly lays as the frame,
            # unkeyed: its border is its own content, and keying it
            # would find the plate colour in the picture itself.
            figure = plain
        else:
            keyed, stats = key_mod.key(loaded)
            figure = crop_mod.trim(keyed)
            scale = scale_for(figure)
        if figure.getchannel("A").getextrema()[1] < 1:
            raise PanelError(f"keying {name}'s art leaves nothing "
                             f"standing — the picture keys away whole, "
                             f"so panel {panel} cannot be composited "
                             f"from it")
        rows_here = [e for e in elements if e["subject"] == cid]
        if rows_here:
            # The figure's declared elements, drawn over it in its
            # own coordinates before it is laid (issue #3214): the
            # account names each performed, or unperformed with
            # its cause — never silently omitted.
            figure, outcomes = elements_render.draw_elements(
                figure, rows_here)
            for element, outcome in zip(rows_here, outcomes):
                entry = {"key": element["key"], "subject": cid,
                         "kind": element["kind"],
                         "anchor": element["anchor"], **outcome}
                if "extent" in element:
                    entry["extent"] = element["extent"]
                element_entries.append(entry)
        x = _number(r.get("x"))
        y = _number(r.get("y"))
        anchor_base = ((x if x is not None else 0.5) * width,
                       (y if y is not None else 1.0) * height)
        try:
            placed = compare_mod.place(base, figure, 1.0, scale,
                                       (figure.width / 2, figure.height),
                                       anchor_base)
        except ValueError:
            raise PanelError(f"{name} lands outside the frame at "
                             f"panel {panel}'s placement anchor — "
                             f"the composite cannot be made as "
                             f"declared") from None
        base = placed["image"]
        scaled = placed["scaled"]
        entry = {"subject": cid, **source, "file": str(art),
                 "scale": scale, "left": placed["left"],
                 "top": placed["top"],
                 "size": [int(scaled.shape[1]), int(scaled.shape[0])]}
        if unkeyed:
            entry["unkeyed"] = True
        elif stats is not None and stats.get("colour") is None:
            # The key found no plate on the art's border — the
            # detection accepts only a saturated plate colour, so
            # art standing on an unsaturated ground (a white
            # reference sheet) keys not at all and the picture
            # laid whole, unkeyed in fact. The entry names it and
            # the ground it stands on: the slab is never laid in
            # silence (issue #3076).
            entry["unkeyed"] = True
            entry["ground"] = _border_ground(loaded)
        laid.append(entry)
    watch: dict = {"still": None}
    base = _lay_depth_watched(base, by_depth.get("over-subjects", []),
                              resolved, panel, watch)
    posts = treat_style.post_treatments(fields, panel)
    still = watch["still"]
    if posts:
        base = treat_img.apply_treatments(base, posts)
        if still is not None:
            # The still is the panel's picture in its finished
            # form: where the separation stands before the
            # treatments, they finish the still as they finish
            # the performance.
            still = treat_img.apply_treatments(still, posts)
    base = _lay_depth_watched(base, by_depth.get("over-frame", []),
                              resolved, panel, watch)
    if still is None:
        still = watch["still"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    record = {"path": dest, "panel": panel, "size": [width, height],
              "laid": laid, "elements": element_entries,
              "treatments": [{"id": t["id"], "kind": t["kind"],
                              "layer": t["layer"],
                              **({"degrees": t["degrees"]}
                                 if t["kind"] == "rotate"
                                 else {"strength": t["strength"]}),
                              **({"look": t["look"]} if t["look"] else {})}
                             for t in posts],
              "effects": entries}
    if still is None:
        imgio.save(base, dest)
        return record
    # A terminal performance separated the still (issue #3191):
    # the still stands at dest as the panel's picture, and the
    # completed stack stands beside it in the still-side leg's
    # naming, as the performance's own artefact.
    imgio.save(still, dest)
    performed = dest.with_name(f"{dest.stem}.effects.png")
    imgio.save(base, performed)
    record["effects_output"] = performed
    return record
