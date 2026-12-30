"""The typesetting leg's rendering hand (issue #2895): the pure
picture work of style/typeset.py, split out under the file cap.

Given a picture, a panel's lettering rows as panel_lettering
reads them and its detail objects as detail_state reads them,
render returns the picture with the declarations performed on it
and the performance's account. It is pure: the same picture and
declarations render the same picture, byte for byte — no clock,
no randomness, no system fonts (the face is Pillow's embedded
default at the computed size, the form data/sheet.py typesets a
reference sheet's identity lines in).

The direction is prose, read by the standing tables stated in
style/typeset.py's docstring: face words (mono renders
fixed-advance, condensed renders at CONDENSED_SQUASH of width),
weight words (bold and black stroke in the opposing ink),
placement words (an anchor on two axes, full-frame sizing a line
to the frame), the standing size (frame height // SIZE_DIVISOR
times the declared scale, refit once against FIT_SHARE of the
frame), and the ink (white unless dark words state black).
Detail objects are performed in their kinds: a border is drawn,
a face / caption / overlay object is the panel's format object
and fills the lettering rows' blanks, and any other object is
named in the account as standing unperformed — never dropped.
A lettering row is performed only in glyphs the face holds: a
declared character the face cannot render would draw as the
face's missing-glyph box, so a row holding one is not drawn —
its account entry names the missing glyphs as a refusal, in
the same unperformed form. Never silent placeholder boxes
(issue #3080).
"""

from __future__ import annotations

from PIL import Image, ImageDraw, ImageFont

SIZE_DIVISOR = 18
FIT_SHARE = 0.94
CONDENSED_SQUASH = 0.78
BORDER_DIVISOR = 48
_INKS = {"white": (255, 255, 255), "black": (16, 16, 16)}


def _font(size: int):
    try:
        return ImageFont.load_default(size)
    except TypeError:  # Pillow older than 10.1
        return ImageFont.load_default()


_NOTDEF = "\uffff"  # a noncharacter no face carries


def _mask(font, ch: str):
    m = font.getmask(ch, mode="L")
    return m.getbbox(), bytes(m)


def _missing_glyphs(text: str, font) -> list[str]:
    """The declared characters the face cannot render, in the
    text's own order. A character is missing when its mask is the
    face's missing-glyph box — byte for byte the mask of U+FFFF,
    a noncharacter no face carries, whose mask is that box. A
    character that renders blank (a space) draws nothing, not a
    box, and is never named."""
    box = _mask(font, _NOTDEF)
    missing, seen = [], set()
    for ch in text:
        if ch == "\n" or ch in seen:
            continue
        seen.add(ch)
        mask = _mask(font, ch)
        if mask[0] is not None and mask == box:
            missing.append(ch)
    return missing


def _face(words: str) -> str:
    if any(w in words for w in ("mono", "typewriter", "teletype")):
        return "mono"
    if "condensed" in words:
        return "condensed"
    return "standing"


def _weight(words: str) -> str:
    for name in ("black", "bold", "light"):
        if name in words:
            return name
    return "standing"


def _ink(words: str) -> str:
    return "black" if ("black" in words or "dark" in words) else "white"


def _placement(words: str) -> tuple[str, str, bool]:
    v = h = "centre"
    if "top" in words or "upper" in words:
        v = "top"
    if "low" in words or "bottom" in words or "lower" in words:
        v = "low"
    if "left" in words:
        h = "left"
    if "right" in words:
        h = "right"
    return v, h, ("full-frame" in words or "full frame" in words)


def _line_strip(text: str, size: int, face: str, weight: str,
                ink: str) -> Image.Image:
    """One lettering row's text as a transparent strip, drawn whole."""
    f = _font(size)
    stroke = {"bold": max(1, size // 20),
              "black": max(1, size // 12)}.get(weight, 0)
    fill = _INKS[ink]
    stroke_fill = _INKS["black" if ink == "white" else "white"]
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    lines = text.split("\n") or [""]
    advance = 0.0
    if face == "mono":
        advance = max((probe.textlength(ch, font=f) for ch in set(text)),
                      default=0.0)
    widths, heights = [], []
    for line in lines:
        widths.append(advance * len(line) if face == "mono"
                      else probe.textlength(line, font=f))
        box = probe.textbbox((0, 0), line or " ", font=f,
                             stroke_width=stroke)
        heights.append(box[3] - box[1])
    pitch = max(heights) + max(2, size // 5)
    strip = Image.new("RGBA", (max(1, int(max(widths)) + 2 * stroke + 2),
                               max(1, pitch * len(lines))), (0, 0, 0, 0))
    draw = ImageDraw.Draw(strip)
    for i, line in enumerate(lines):
        y = i * pitch
        if face == "mono":
            for j, ch in enumerate(line):
                draw.text((stroke + 1 + j * advance, y), ch, font=f,
                          fill=fill, stroke_width=stroke,
                          stroke_fill=stroke_fill)
        else:
            draw.text((stroke + 1, y), line, font=f, fill=fill,
                      stroke_width=stroke, stroke_fill=stroke_fill)
    if face == "condensed":
        strip = strip.resize(
            (max(1, int(strip.width * CONDENSED_SQUASH)), strip.height),
            Image.LANCZOS)
    return strip


def _fit_size(text: str, size: int, face: str, weight: str, ink: str,
              frame_w: int, full: bool) -> tuple[Image.Image, int]:
    """The row's strip at its standing size, refit once against the
    frame: reduced to FIT_SHARE when it overflows, sized to
    FIT_SHARE when the declaration says full-frame."""
    strip = _line_strip(text, size, face, weight, ink)
    limit = FIT_SHARE * frame_w
    if (full and strip.width != int(limit)) or strip.width > limit:
        size = max(6, int(size * limit / max(1, strip.width)))
        strip = _line_strip(text, size, face, weight, ink)
    return strip, size


def _border(im: Image.Image, words: str) -> dict:
    """A detail object's border, drawn on the picture in place."""
    w, h = im.size
    band = max(2, h // BORDER_DIVISOR)
    if "long" in words:
        edges = ("left", "right")
    elif "short" in words:
        edges = ("top", "bottom")
    else:
        edges = ("left", "right", "top", "bottom")
    draw = ImageDraw.Draw(im)
    for edge in edges:
        box = {"left": (0, 0, band, h), "right": (w - band, 0, w, h),
               "top": (0, 0, w, band), "bottom": (0, h - band, w, h)}[edge]
        draw.rectangle(box, fill=(12, 12, 12))
    sprockets = "film" in words or "sprocket" in words
    if sprockets:
        hole, pitch = max(2, band // 2), band * 2
        for edge in edges:
            span = h if edge in ("left", "right") else w
            for at in range(pitch // 2, span - hole, pitch):
                if edge in ("left", "right"):
                    x = band // 4 if edge == "left" \
                        else w - band + band // 4
                    draw.rectangle((x, at, x + hole, at + band),
                                   fill=(205, 205, 205))
                else:
                    y = band // 4 if edge == "top" \
                        else h - band + band // 4
                    draw.rectangle((at, y, at + band, y + hole),
                                   fill=(205, 205, 205))
    return {"edges": list(edges), "band": band, "sprockets": sprockets}


def render(image: Image.Image, rows: list[dict],
           objects: list[dict]) -> tuple[Image.Image, dict]:
    """A picture with its panel's lettering and detail objects
    performed on it, and the performance's account."""
    im = image.convert("RGB")
    w, h = im.size
    account: dict = {"details": [], "lettering": []}
    fmt: dict = {}
    borders = []
    for obj in objects:
        words = f"{obj.get('name') or ''} {obj.get('words') or ''}".lower()
        if "border" in words:
            borders.append(obj)
        elif any(k in words for k in ("face", "caption", "overlay")):
            if not fmt:
                fmt = obj
            account["details"].append(
                {"name": obj["name"], "performed": "format"})
        else:
            account["details"].append(
                {"name": obj["name"], "performed": None,
                 "note": "no border and no format the typesetter "
                         "performs stands in its words — it stands "
                         "as data for the legs that read it"})
    fmt_words = (fmt.get("words") or "").lower() if fmt else ""
    for obj in borders:
        done = _border(im, (obj.get("words") or "").lower())
        account["details"].append({"name": obj["name"],
                                   "performed": "border", **done})
    placed = []
    for row in rows:
        face = _face(str(row["face"]).lower() if row.get("face")
                     else fmt_words)
        weight = _weight(str(row.get("weight") or "").lower())
        ink = _ink(f"{row.get('face') or ''} {fmt_words}".lower())
        v, hh, full = _placement(str(row.get("placement") or "").lower()
                                 or fmt_words)
        size = max(8, h // SIZE_DIVISOR)
        declared = row.get("scale")
        if isinstance(declared, (int, float)) and declared > 0:
            size = max(6, int(size * declared))
        entry = {"key": row["key"], "text": row["text"], "face": face,
                 "weight": weight, "ink": ink, "size": size,
                 "placement": "full-frame" if full else f"{v}-{hh}"}
        for field in ("hold", "enter", "exit"):
            if row.get(field) is not None:
                entry[field] = row[field]
        missing = _missing_glyphs(str(row["text"]), _font(size))
        if missing:
            named = ", ".join(f"{ch} (U+{ord(ch):04X})"
                              for ch in missing)
            entry["performed"] = None
            entry["missing_glyphs"] = [
                f"{ch} (U+{ord(ch):04X})" for ch in missing]
            entry["note"] = (
                f"the standing face holds no glyph for {named} — "
                f"the row stands unperformed: a declared character "
                f"the face cannot render is refused by name, never "
                f"drawn as a placeholder box")
            account["lettering"].append(entry)
            continue
        strip, size = _fit_size(str(row["text"]), size, face, weight,
                                ink, w, full)
        entry["size"] = size
        placed.append((entry, strip, (v, hh, full)))
        account["lettering"].append(entry)
    margin_x, margin_y = max(8, w // 40), max(8, h // 40)
    gap = max(2, h // SIZE_DIVISOR // 5)
    groups: dict[tuple[str, str, bool], list] = {}
    for item in placed:
        groups.setdefault(item[2], []).append(item)
    for (v, hh, full), items in groups.items():
        total = sum(s.height for _, s, _ in items) + gap * (len(items) - 1)
        if v == "top":
            y = margin_y
        elif v == "low":
            y = h - margin_y - total
        else:
            y = (h - total) // 2
        for entry, strip, _ in items:
            if hh == "left" or full:
                x = margin_x
            elif hh == "right":
                x = w - margin_x - strip.width
            else:
                x = (w - strip.width) // 2
            im.paste(strip, (x, y), strip)
            entry["at"] = [x, y]
            y += strip.height + gap
    return im, account
