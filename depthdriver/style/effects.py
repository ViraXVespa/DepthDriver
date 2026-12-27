"""The story-scene effects leg: a panel's declared effects, laid
as layers over its picture (issue #2897).

The declarations stand as data in the panels step's effects
table: one row is one effect on one panel — its kind; its source
(standing art, a declared plate, or a procedural render by its
own tool); its place and depth in the layer stack; its blend;
and its timing over the panel's span, in the animations table's
shape vocabulary. Until this leg, effects-class content had no
layer of its own: treatments modify declared content's rendering
and carry no source, geometry, blend or depth; the native leg's
assembler names effects in its stack but takes its pictures from
its caller; the benchmark's storm, whiteout, static and flash
frames were carried as panel prose or post treatments. This
module is the still-side leg the class stands up with. It stands
beside style/typeset.py, the typesetting leg, because its inputs
are storyboard declarations and a panel's approved picture — the
img root's ops are per-picture primitives that read no
declarations, and a declaration-reading tool stands where
declarations are read. It reads through the one composition's
own reads (style/panels.py — panel_effects) and starts from the
same picture pick the film compile starts from (style/film.py's
panel_picture); the rendering hand is style/effects_render.py,
split out under the file cap.

The composition route the class opens has three faces over the
one reader. The film compile carries a panel's effects onto its
segment as data, for the film leg to stage over the panel's span
(the timing's home — a still has no time, so this leg lays each
effect at its declared strength and carries its timing in the
account). The composite step (issue #2894) lays each effect
inside its stack at its declared depth. And this leg performs
the over-frame face on a panel's approved picture: the picture
is the flattened composite, so an effect declared over the plate
or over the subjects has no stack left to stand in — the leg
names it in the account as standing for the composite step at
its depth, never silently dropped.

An effect's source is resolved the standing ways and no third:
standing art is the named subject's approved picture (the pick
the composition itself lends); a declared plate is the pool
entry carrying the form the row names (issues #2561, #2568),
keyed off its flat ground and trimmed, the way a placed subject
is; a procedural render is drawn by the rendering hand for the
kinds it performs (static, flash, whiteout, glow) — a kind it
does not perform names art or a plate as its source, or stands
named in the account as unperformed, the typesetter's form for
objects it does not perform. A declaration whose named material
does not stand is a gap: every gap the panel carries is
collected and the run refuses once, naming them all, and no
partial picture is written — the composite step's refusal form.

Determinism: the output's pixels are a function of the source
picture's bytes, the panel's effect rows and the rendering
hand's tables — the same declarations over the same picture
render the same picture, byte for byte (the static's noise is
seeded from the declaration itself). The product is a new
picture written beside the panel's approved picture as its
effects still, with its account; it is not registered as
approved — approval is a person's act through the standing
machinery. No effect's art is generated here: generation keeps
its sanctioned place in the fill declaration, per panel, in the
open.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from depthdriver.data import refs
from depthdriver.imaging import crop as crop_mod
from depthdriver.imaging import key as key_mod
from depthdriver.style import effects_render
from depthdriver.style import film as film_mod
from depthdriver.style import panels as panel_comp


class EffectsError(Exception):
    """A panel's effects cannot be laid as they stand, in plain words."""


def _source_picture(store, root: Path, panel: str, effect: dict,
                    gaps: list[str]) -> Image.Image | None:
    """The picture an effect's declared source stands on, or None
    with the gap named on `gaps` — standing art and declared
    plates resolve here; a procedural source is the rendering
    hand's, and never reaches this read."""
    key = effect["key"]
    art = str(effect.get("art") or "").strip()
    source = effect.get("source") or "procedural"
    if not art:
        gaps.append(f"effect {key!r} on panel {panel} takes the "
                    f"{source} source but names no art subject")
        return None
    cdoc = panel_comp.cast_subject(store, art)
    if cdoc is None:
        gaps.append(f"effect {key!r} on panel {panel} names {art}, "
                    f"but there is no subject with that id")
        return None
    name = str(cdoc.get("name") or "").strip() or art
    if source == "plate":
        form = str(effect.get("form") or "").strip()
        if not form:
            gaps.append(f"effect {key!r} on panel {panel} takes the "
                        f"plate source but names no form — the pool "
                        f"entry carrying the form is the plate")
            return None
        pool = refs.run_pool(store, str(cdoc.get("type") or ""),
                             str(cdoc.get("id") or ""))
        entry = next((e for e in pool
                      if form in e["tags"] and e["exists"]), None)
        if entry is None:
            gaps.append(f"effect {key!r} on panel {panel} names the "
                        f"form {form!r} for {name}, but no entry in "
                        f"{name}'s reference pool carries that name")
            return None
        with Image.open(entry["file"]) as opened:
            keyed, _stats = key_mod.key(opened.convert("RGBA"))
        figure = crop_mod.trim(keyed)
        if figure.getchannel("A").getextrema()[1] < 1:
            gaps.append(f"keying {name}'s plate for effect {key!r} "
                        f"leaves nothing standing — the picture keys "
                        f"away whole")
            return None
        return figure
    crow = panel_comp.cast_picture(cdoc, root)
    if crow is None:
        gaps.append(f"{name} holds no approved picture yet — effect "
                    f"{key!r} on panel {panel} has no standing art "
                    f"to lay")
        return None
    with Image.open(root / str(crow["path"])) as opened:
        return opened.convert("RGBA")


def effects_panel(game, store, doc: dict, step: str, panel: str,
                  *, out: str | None = None) -> dict:
    """One panel's effects still: its approved picture with its
    over-frame effects laid over it in row order, written beside
    the picture as <stem>.effects.png (or at `out`, a path under
    the game root), with the laying's account. Effects declared
    at a lower depth are named in the account as standing for the
    composite step. Refuses in plain words when the panel does not
    stand, holds no approved picture, declares no effects, or
    names material that does not stand."""
    fields = ((doc.get("sections") or {}).get(step) or {}).get("data") or {}
    if panel_comp.panel_row(fields, panel) is None:
        ids = ", ".join(str(r.get("id")) for r in panel_comp.panel_rows(fields)
                        if r.get("id")) or "none yet"
        raise EffectsError(f"There is no panel called {panel} on this step. "
                           f"Its panels are: {ids}.")
    rows = panel_comp.panel_effects(fields, panel)
    if not rows:
        raise EffectsError(
            f"Panel {panel} declares no effects — nothing to lay.")
    pic = film_mod.panel_picture(doc, game.root, step, panel)
    if pic is None:
        raise EffectsError(
            f"Panel {panel} asks for its effects but holds no approved "
            f"picture to lay them over — approve the panel's picture "
            f"first, then lay its effects.")
    source_path = Path(game.root) / pic["path"]
    with Image.open(source_path) as opened:
        base = opened.convert("RGB")
    gaps: list[str] = []
    entries: list[dict] = []
    laid_any = False
    for effect in rows:
        entry: dict = {"key": effect["key"], "kind": effect["kind"],
                       "source": effect.get("source") or "procedural",
                       "depth": effect.get("depth") or "over-frame",
                       "blend": effect.get("blend") or "normal"}
        for field in ("shape", "from", "to", "at"):
            if effect.get(field) is not None:
                entry[field] = effect[field]
        if entry["depth"] != "over-frame":
            entry["performed"] = None
            entry["note"] = (f"stands {entry['depth']} — the composite "
                             f"step lays it at its depth inside its "
                             f"stack; a still's approved picture is the "
                             f"flattened composite")
            entries.append(entry)
            continue
        layer = None
        if entry["source"] == "procedural":
            layer = effects_render.procedural_layer(effect, base.size,
                                                    panel)
            if layer is None:
                entry["performed"] = None
                entry["note"] = ("the rendering hand performs no "
                                 "procedural render of this kind — it "
                                 "names standing art or a plate as its "
                                 "source, or stands as data for a tool "
                                 "of its own")
                entries.append(entry)
                continue
        else:
            picture = _source_picture(store, Path(game.root), panel,
                                      effect, gaps)
            if picture is None:
                continue
            layer = effects_render.fit_layer(picture, base.size, effect)
            entry["via"] = entry["source"]
            if effect.get("art"):
                entry["art"] = effect["art"]
            if effect.get("form"):
                entry["form"] = effect["form"]
        strength = effect.get("strength")
        strength = strength if isinstance(strength, (int, float)) \
            and not isinstance(strength, bool) else 1.0
        entry["strength"] = strength
        base = effects_render.lay(base, layer, entry["blend"], strength)
        entry["performed"] = "laid"
        laid_any = True
        entries.append(entry)
    if gaps:
        raise EffectsError(f"Panel {panel}'s effects cannot be laid: "
                           + "; ".join(gaps) + ".")
    if not laid_any:
        raise EffectsError(
            f"Panel {panel} declares no effect this leg lays over the "
            f"frame — its effects stand at depths the composite step "
            f"lays, or in kinds the rendering hand does not perform.")
    target = Path(game.root) / out if out else \
        source_path.with_name(f"{source_path.stem}.effects.png")
    target.parent.mkdir(parents=True, exist_ok=True)
    base.save(target, format="PNG")
    try:
        shown = str(target.relative_to(Path(game.root)))
    except ValueError:
        shown = str(target)
    return {"schema": "dd.effects/1", "subject": doc.get("id"),
            "step": step, "panel": panel, "source": pic["path"],
            "output": shown, "effects": entries,
            "notes": ["An effect's timing (shape, from, to, at) rides "
                      "in the account for the film leg; a still stands "
                      "at the declared strength."]}
