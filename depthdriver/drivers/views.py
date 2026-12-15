"""Matched views of one subject: per-view prompts from a recipe, and the 2x2 turnaround sheet.

A recipe may carry

    views:
      front: {prompt: "...facing the camera...", role: front-check, seed: 21}
      left:  {prompt: "...", negative_drop: [pointing pose], negative_add: [stick arm]}
      right: {...}
      back:  {prompt: "...", replace: {"A chest.": "The chest faces away."}}
    sheet:
      lead: One square image split into four equal cells. No border.
      cells: {front: Top-left cell, the front. , back: ..., left: ..., right: ...}
      pictures: {front: the clothed front, left: ..., back: ..., right: ...}
      redraw: Redraw every pictured view as the cell named above.

The recipe's own ``prompt`` is the shared body text; each view puts its own words first. ``replace`` swaps a
sentence of the shared text for that view only (a back cannot show the front). ``negative_drop``/``negative_add``
change the shared negative per view. All words live in the game's recipes; nothing here knows a body.

A recipe picks which set of views it works in with ``view_set``: ``four`` (the default — front, left,
right, back) or ``five`` (the same four plus a ``three-quarter`` slot after the front). The choice is the
recipe's own — per type and step, in the game's data — so one game's characters can carry the
three-quarter while another's stay with the turnaround four; neither set is a mandate (issue #925).
The three-quarter rides the view rows like any other view, with its own prompt, seed and role; which way
it turns is its prompt's to say, so FACING keeps only the cardinal views. The sheet stays the four
cardinal views under either set — a 2x2 turnaround has no fifth cell, and the three-quarter is made as
its own still through the rows.
"""
from __future__ import annotations

from PIL import Image

FOUR_VIEWS = ("front", "left", "right", "back")
FIVE_VIEWS = ("front", "three-quarter", "left", "right", "back")
VIEW_SETS = {"four": FOUR_VIEWS, "five": FIVE_VIEWS}
VIEWS = FOUR_VIEWS
# Row-major 2x2 grid: (slot, column, row).
SHEET_GRID = (("front", 0, 0), ("back", 1, 0), ("left", 0, 1), ("right", 1, 1))
SHEET_REFERENCES = ("front", "left", "back", "right")
_SEEDS = {"front": 21, "three-quarter": 26, "left": 31, "right": 41, "back": 51}
FACING = {"front": "down", "back": "up", "left": "right", "right": "left"}  # where the nose points on the plate

# The judge's words for what each cardinal view wants the subject to do,
# mirroring the shipped recipes' view prompts ("Facing the camera.",
# "In profile, facing left."). The checklist's facing check charges
# against these words when a caller denominates its view (drivers/
# review.py's `facing`); a different denomination from FACING above,
# which is the nose's direction on the game plate. The three-quarter is
# absent on purpose: which way it turns is its own prompt's to say, so
# no words are denominated for it here and its facing check stands aside.
DIRECTION_FOR_VIEW = {
    "front": "facing the camera",
    "left": "in profile, facing left",
    "right": "in profile, facing right",
    "back": "facing away from the camera",
}


def direction_for(view: str | None) -> str | None:
    """The wanted facing for one view slot, in the judge's words. None
    when the view denominates none (the three-quarter, or a slot the
    views machinery does not name)."""
    if not view:
        return None
    return DIRECTION_FOR_VIEW.get(view)


def _tags(text: str) -> list[str]:
    return [p.strip() for p in str(text or "").split(",") if p.strip()]


def view_negative(negative: str, view: dict) -> str:
    drop = {str(d).strip().lower() for d in view.get("negative_drop") or []}
    kept = [t for t in _tags(negative) if t.lower() not in drop]
    kept += [str(a).strip() for a in view.get("negative_add") or [] if str(a).strip() and str(a).strip() not in kept]
    return ", ".join(kept)


def _view_slots(recipe: dict) -> tuple[str, tuple[str, ...]]:
    """The (name, slots) of the view set the recipe chose: ``view_set``
    names it, "four" when the recipe does not say. A name that is not a
    set is refused in plain words — the schema refuses it too, but a
    recipe composed in memory meets this first."""
    name = recipe.get("view_set") or "four"
    if not isinstance(name, str) or name not in VIEW_SETS:
        raise ValueError(f"view_set is {name!r} — a recipe's view set is 'four' or 'five'")
    return name, VIEW_SETS[name]


def _unknown_views(name: str, unknown: list[str]) -> str:
    """The plain-words refusal for views named outside the recipe's set:
    a slot that lives in the other set is told where it lives, so the
    fix is one word; anything else is simply unknown."""
    elsewhere = [s for s in unknown if s in FOUR_VIEWS or s in FIVE_VIEWS]
    if elsewhere:
        other = "five" if elsewhere[0] in FIVE_VIEWS else "four"
        return (f"view(s) {', '.join(unknown)} are not in the {name}-view set — "
                f"{', '.join(elsewhere)} belong to the {other}-view set; "
                f"set view_set: {other} to use them")
    return f"unknown view(s): {', '.join(unknown)}"


def view_rows(recipe: dict, *, shared: str | None = None, negative: str | None = None, seeds: dict | None = None) -> list[dict]:
    """[{slot, role, seed, prompt, negative}] for every view the recipe names, in its view set's order."""
    views = recipe.get("views")
    if not isinstance(views, dict) or not views:
        raise ValueError("this recipe has no views")
    name, slots = _view_slots(recipe)
    body = " ".join(str((recipe.get("prompt") if shared is None else shared) or "").split())
    avoid = str((recipe.get("negative") if negative is None else negative) or "")
    rows = []
    for slot in slots:
        view = views.get(slot)
        if view is None:
            continue
        if not isinstance(view, dict) or not str(view.get("prompt") or "").strip():
            raise ValueError(f"view {slot} needs a prompt")
        text = body
        for old, new in (view.get("replace") or {}).items():
            text = text.replace(str(old), str(new))
        seed = (seeds or {}).get(slot)
        if seed is None:
            seed = view.get("seed")
        if seed is None:
            seed = _SEEDS[slot]
        rows.append({"slot": slot, "role": view.get("role") or recipe.get("role"),
                     "seed": int(seed),
                     "prompt": " ".join((str(view["prompt"]).strip() + " " + text).split()),
                     "negative": view_negative(avoid, view)})
    unknown = sorted(set(views) - set(slots))
    if unknown:
        raise ValueError(_unknown_views(name, unknown))
    return rows


def sheet_box(slot: str, size: int = 1024) -> tuple[int, int, int, int]:
    """Pixel box of one cell in a square 2x2 turnaround sheet."""
    cell = size // 2
    for name, col, row in SHEET_GRID:
        if name == slot:
            return (col * cell, row * cell, col * cell + cell, row * cell + cell)
    raise ValueError(f"unknown view {slot}")


def split_sheet(im: Image.Image) -> dict[str, Image.Image]:
    if im.width != im.height or im.width % 2:
        raise ValueError(f"a turnaround sheet is an even square, not {im.width}x{im.height}")
    return {slot: im.crop(sheet_box(slot, im.width)) for slot, _c, _r in SHEET_GRID}


def sheet_prompt(recipe: dict, pictures: int = 0, *, shared: str | None = None) -> str:
    """One image of four cells from the recipe's ``sheet`` and ``views`` text; `pictures` references attached in
    SHEET_REFERENCES order."""
    sheet = recipe.get("sheet")
    if not isinstance(sheet, dict):
        raise ValueError("this recipe has no sheet")
    if not 0 <= pictures <= len(SHEET_REFERENCES):
        raise ValueError(f"a turnaround sheet takes 0 to {len(SHEET_REFERENCES)} pictures")
    cells = sheet.get("cells") or {}
    views = recipe.get("views") or {}
    lines = [str(sheet.get("lead") or "One square image split into four equal cells. No border, no gutter, and no text.")]
    for slot, _c, _r in SHEET_GRID:
        lines.append(str(cells.get(slot) or "") + " " + str((views.get(slot) or {}).get("pose") or ""))
    body = recipe.get("prompt") if shared is None else shared
    if body:
        lines.append("All four cells are the same subject. " + str(body))
    if pictures:
        named = sheet.get("pictures") or {}
        lines.append(" ".join(f"Picture {i} is {named.get(slot, 'the ' + slot)}." for i, slot in enumerate(SHEET_REFERENCES[:pictures], 1)))
        if sheet.get("redraw"):
            lines.append(str(sheet["redraw"]))
    return " ".join(" ".join(lines).split())
