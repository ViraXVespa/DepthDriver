"""A described colour change, made exactly: parse the ask, recolour the
picture, and say what happened.

Why this exists: an SD img2img repaint cannot make a described colour
change on flat content (probed live 2026-12-07 — at the saved strength no
described change takes, and at full strength the model regenerates and
misbinds; a masked repaint cannot bind a new flat colour either). The
practitioner's recognised fix is to put the new colour in the pixels
first and let the repaint preserve it — which is what the variant action
does for a pure colour change: the change is made here, exactly, and no
model run is involved. Everything that is not a pure colour change keeps
the model path; this module's palette words are also what the variant's
detection floor compares (smoke/verdicts.py's colour bands, shared via
imaging.color), so a change that did not take can be said plainly
instead of silently succeeding.
"""
from __future__ import annotations

import re

import numpy as np
from PIL import Image

from . import color

# The colour words an ask can name: the judge's hue bands plus the
# no-hue words (gray is grey). Brown, gold and friends have no band of
# their own — they read as a band by hue — so they are not words here.
COLOUR_WORDS = ("red", "orange", "yellow", "green", "cyan", "blue", "purple",
                "pink", "white", "grey", "black")
_WORD = r"(red|orange|yellow|green|cyan|blue|purple|pink|grey|gray|white|black)"
_VERB = r"(?:change|turn|repaint|recolor|recolour|swap|replace|paint|make|color|colour)"
# "Change the blue circle to a yellow circle." — verb, source colour, a
# connective, target colour.
_TO_RE = re.compile(rf"\b{_VERB}\b[^.]*?\b{_WORD}\b[^.]*?\b(?:to|into|for)\b[^.]*?\b{_WORD}\b",
                    re.IGNORECASE)
# "Turn the red cloak blue." — verb, "the <source>" (the existing thing),
# then the target as the sentence's last word.
_END_RE = re.compile(rf"\b{_VERB}\b[^.]*?\bthe\s+{_WORD}\b[^.]*?\b{_WORD}\b\s*(?:[.!?]|$)",
                     re.IGNORECASE)
_ANY_WORD_RE = re.compile(rf"\b{_WORD}\b", re.IGNORECASE)

# A source colour under this share of the picture is not "in" the picture
# for the ask's purposes — a stray pixel of the named colour is not the
# thing the person means to change.
SOURCE_PRESENT_SHARE = 0.01


def _norm(word: str) -> str:
    word = word.lower()
    return "grey" if word == "gray" else word


def colour_words_in(text: str) -> list[str]:
    """The colour words a text names, distinct, in the order named."""
    out: list[str] = []
    for match in _ANY_WORD_RE.finditer(text or ""):
        word = _norm(match.group(1))
        if word not in out:
            out.append(word)
    return out


def parse_colour_change(text: str) -> tuple[str, str] | None:
    """(source, target) when the text asks for exactly one pure colour
    change — change language, a source colour and a different target
    colour, and no third colour named anywhere (a second change, or a
    scene described around the change, is the model path's work, not
    this fast path's). Anything else returns None."""
    if not text:
        return None
    if len(colour_words_in(text)) != 2:
        return None
    for pattern in (_TO_RE, _END_RE):
        match = pattern.search(text)
        if match:
            source, target = _norm(match.group(1)), _norm(match.group(2))
            if source != target:
                return source, target
    return None


def recolour(im: Image.Image, source: str, target: str) -> Image.Image:
    """The picture with every `source`-coloured pixel made `target`,
    exactly: a chromatic-to-chromatic change rotates those pixels' hues
    by the distance between the two bands' centres, so shading and
    variation inside the colour survive; an achromatic target drops the
    hue (white lifts the value, black crushes it, grey keeps it); an
    achromatic source takes the target's hue at a readable saturation.
    Pixels outside the source colour are returned untouched, value for
    value, and near-clear pixels never change. Raises ValueError when
    the picture holds no source colour to change."""
    rgba = im.convert("RGBA")
    arr = np.asarray(rgba).copy()
    rgb = arr[..., :3]
    names = color.pixel_colour_names(rgb)
    mask = (names == source) & (arr[..., 3] >= 16)
    if not mask.any():
        raise ValueError(f"the picture has no {source} in it to change")
    h, s, v = (part.copy() for part in color.hsv(rgb))
    if target in color.COLOUR_CENTRES and source in color.COLOUR_CENTRES:
        shift = color.COLOUR_CENTRES[target] - color.COLOUR_CENTRES[source]
        h[mask] = (h[mask] + shift) % 360.0
    elif target in color.COLOUR_CENTRES:
        h[mask] = color.COLOUR_CENTRES[target]
        s[mask] = np.maximum(s[mask], 0.55)
    else:
        # The value is scaled into the target's own band (imaging.color's
        # WHITE_VALUE / BLACK_VALUE lines), so the result reads as the
        # word that was asked for whatever the colour started at; grey
        # keeps its value, so its shading survives whole.
        s[mask] = 0.0
        if target == "white":
            v[mask] = color.WHITE_VALUE + (1.0 - color.WHITE_VALUE) * v[mask]
        elif target == "black":
            v[mask] = color.BLACK_VALUE * v[mask]
    changed = color.rgb_from_hsv(h, s, v)
    arr[..., :3] = np.where(mask[..., None], changed, rgb)
    return Image.fromarray(arr, "RGBA")
