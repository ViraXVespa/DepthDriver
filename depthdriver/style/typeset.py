"""The story-scene typesetting leg: a panel's lettering and standing
detail objects, rendered onto its picture (issue #2895).

The declarations stand as data (issues #2553, #2581): a *lettering*
table states typeset text as a panel's content — its key, the text
itself, and its typesetting as direction (the face, the weight, the
placement, the scale), with its hold and its entry and exit in the
timing form — and a *details* table states the scene's standing
detail objects once, their words the face, the format, the
placement, the rules they keep. Until this leg, exactly one
consumer read either: the film compile, which carries both onto
the panel's segment as data for legs that did not exist. This
module is the still-side leg the design names. It stands beside
style/film.py, the film compile's still-side sibling, because its
inputs are storyboard declarations and a panel's approved picture
— the img root's ops are per-picture primitives that read no
declarations, and a declaration-reading tool stands where
declarations are read. It reads through the one composition's own
reads (style/panels.py — panel_lettering, detail_state) and starts
from the same picture pick the film compile starts from
(style/film.py's panel_picture); the rendering hand is
style/typeset_render.py, split out under the file cap. The
composite step (issue #2894) calls this leg when it lands, and the
MCP surface serves it as the `typeset` tool.

The direction is prose ("a condensed grotesque", "low in the
frame"), so the rendering hand holds standing tables that read
it, stated there once: the standing face is Pillow's embedded
default at the computed size, with the CJK face standing as
the fallback for the glyphs it does not hold where this
machine has taken its optional download (issue #3197) — no
system font is ever resolved, so a render cannot vary with a
machine's font library, the form data/sheet.py's typesetting
of a reference sheet's identity lines already stands in — with
face words for the fixed-advance and condensed forms; weight
words stroked in the opposing ink;
placement words read as an anchor on two axes; the standing size
the frame height // 18 times the declared scale, refit once
against the frame; the ink white unless dark words state black.
Detail objects are performed in their kinds: a border is drawn on
the edges its words state, a face / caption / overlay object is
the panel's format object and fills the lettering rows' blanks (a
row's own direction stands over it, the override form detail_state
itself uses), and any other object is named in the account as
standing unperformed — never silently dropped. A lettering row is
performed only in glyphs the faces hold: the embedded face is
a small subset (it holds no CJK glyphs); a declared character
it lacks renders in the downloaded CJK face where that face
stands and holds it (issue #3197), and a character no standing
face renders — the CJK face undownloaded, or a glyph outside
both faces — would render as a placeholder box, so a row
holding one is not drawn — its account entry names the missing
glyphs as a refusal, in the same unperformed form (issue
#3080). A row's timing
(hold, enter, exit) is read and carried in the account; a still
has no time, so the still-side render stands at full strength —
the film leg performs timing over its segments, as it already
carries these rows as data.

Determinism: the output's pixels are a function of the source
picture's bytes, the panel's lettering rows, its detail objects,
the rendering hand's tables and this machine's CJK-download
standing — the same declarations over the same picture on the
same standing render the same picture, byte for byte, and the
account names the face where it drew, so the standing a render
was made under is read from its account. The product
is a new picture written beside the panel's approved picture as
its typeset still, with its account; it is not registered as
approved — approval is a person's act through the standing
machinery.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from depthdriver.style import film as film_mod
from depthdriver.style import panels as panel_comp
from depthdriver.style import typeset_render


class TypesetError(Exception):
    """A panel cannot be typeset as it stands, in plain words."""


def typeset_panel(game, store, doc: dict, step: str, panel: str,
                  *, out: str | None = None) -> dict:
    """One panel's typeset still: its approved picture with its
    lettering and detail objects rendered onto it, written beside
    the picture as <stem>.typeset.png (or at `out`, a path under
    the game root), with the render's account. Refuses in plain
    words when the panel does not stand, holds no approved
    picture, or declares nothing the typesetter performs."""
    fields = ((doc.get("sections") or {}).get(step) or {}).get("data") or {}
    if panel_comp.panel_row(fields, panel) is None:
        ids = ", ".join(str(r.get("id")) for r in panel_comp.panel_rows(fields)
                        if r.get("id")) or "none yet"
        raise TypesetError(f"There is no panel called {panel} on this step. "
                           f"Its panels are: {ids}.")
    rows = panel_comp.panel_lettering(fields, panel)
    objects = panel_comp.detail_state(fields, panel)
    words = " ".join(f"{o.get('name') or ''} {o.get('words') or ''}"
                     for o in objects).lower()
    if not rows and "border" not in words and not any(
            k in words for k in ("face", "caption", "overlay")):
        raise TypesetError(
            f"Panel {panel} declares no lettering and no detail object "
            f"the typesetter performs — nothing to typeset.")
    pic = film_mod.panel_picture(doc, game.root, step, panel)
    if pic is None:
        raise TypesetError(
            f"Panel {panel} asks to be typeset but holds no approved "
            f"picture to typeset onto — approve the panel's picture "
            f"first, then typeset it.")
    source = Path(game.root) / pic["path"]
    with Image.open(source) as opened:
        rendered, account = typeset_render.render(opened, rows, objects)
    target = Path(game.root) / out if out else \
        source.with_name(f"{source.stem}.typeset.png")
    target.parent.mkdir(parents=True, exist_ok=True)
    rendered.save(target, format="PNG")
    try:
        shown = str(target.relative_to(Path(game.root)))
    except ValueError:
        shown = str(target)
    return {"schema": "dd.typeset/1", "subject": doc.get("id"),
            "step": step, "panel": panel, "source": pic["path"],
            "output": shown, **account,
            "notes": ["The lettering's timing (hold, enter, exit) "
                      "rides in the account for the film leg; a still "
                      "stands at full strength."]}
