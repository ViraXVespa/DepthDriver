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
"""
from __future__ import annotations

from PIL import Image

VIEWS = ("front", "left", "right", "back")
# Row-major 2x2 grid: (slot, column, row).
SHEET_GRID = (("front", 0, 0), ("back", 1, 0), ("left", 0, 1), ("right", 1, 1))
SHEET_REFERENCES = ("front", "left", "back", "right")
_SEEDS = {"front": 21, "left": 31, "right": 41, "back": 51}
FACING = {"front": "down", "back": "up", "left": "right", "right": "left"}  # where the nose points on the plate


def _tags(text: str) -> list[str]:
    return [p.strip() for p in str(text or "").split(",") if p.strip()]


def view_negative(negative: str, view: dict) -> str:
    drop = {str(d).strip().lower() for d in view.get("negative_drop") or []}
    kept = [t for t in _tags(negative) if t.lower() not in drop]
    kept += [str(a).strip() for a in view.get("negative_add") or [] if str(a).strip() and str(a).strip() not in kept]
    return ", ".join(kept)


def view_rows(recipe: dict, *, shared: str | None = None, negative: str | None = None, seeds: dict | None = None) -> list[dict]:
    """[{slot, role, seed, prompt, negative}] for every view the recipe names, in VIEWS order."""
    views = recipe.get("views")
    if not isinstance(views, dict) or not views:
        raise ValueError("this recipe has no views")
    body = " ".join(str(recipe.get("prompt") if shared is None else shared or "").split())
    avoid = str(recipe.get("negative") if negative is None else negative or "")
    rows = []
    for slot in VIEWS:
        view = views.get(slot)
        if view is None:
            continue
        if not isinstance(view, dict) or not str(view.get("prompt") or "").strip():
            raise ValueError(f"view {slot} needs a prompt")
        text = body
        for old, new in (view.get("replace") or {}).items():
            text = text.replace(str(old), str(new))
        rows.append({"slot": slot, "role": view.get("role") or recipe.get("role"),
                     "seed": int((seeds or {}).get(slot) or view.get("seed") or _SEEDS[slot]),
                     "prompt": " ".join((str(view["prompt"]).strip() + " " + text).split()),
                     "negative": view_negative(avoid, view)})
    unknown = sorted(set(views) - set(VIEWS))
    if unknown:
        raise ValueError(f"unknown view(s): {', '.join(unknown)}")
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
