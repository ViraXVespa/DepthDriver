"""The typesetting leg's rendering hand (issue #2895): the pure
picture work of style/typeset.py, split out under the file cap.

Given a picture, a panel's lettering rows as panel_lettering
reads them and its detail objects as detail_state reads them,
render returns the picture with the declarations performed on it
and the performance's account. It is pure: the same picture,
declarations and download standing render the same picture,
byte for byte — no clock, no randomness, no system fonts (the
standing face is Pillow's
embedded default at the computed size, the form data/sheet.py
typesets a reference sheet's identity lines in, and the glyphs
it does not hold are drawn from the CJK face where this
machine has taken its optional download — Noto Sans Mono CJK
SC, under the SIL Open Font License 1.1, fetched by
`dd style fetch-face` into the machine's asset home beside
the host file and resolved there, never from a machine's
font library: the standing face never varies, and the account
names the CJK face where it drew, so a render's standing is
read from its account, not assumed).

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
A lettering row is performed only in glyphs the faces hold: a
declared character the standing face cannot render is drawn
from the CJK face where the downloaded face stands and holds
it (issue #3197), and a character no standing face can render
would draw as a missing-glyph box, so a row holding one is
not drawn — its account entry names the missing glyphs as a
refusal, in the same unperformed form, and names the
undownloaded face where the download is the refusal's ground.
Never silent placeholder boxes (issue #3080).
"""

from __future__ import annotations

from PIL import Image, ImageDraw, ImageFont

from depthdriver.style.cjk_face import FACE_NAME as CJK_FACE_NAME
from depthdriver.style.cjk_face import face_path as _cjk_face_path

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


def _cjk_font(size: int):
    """The downloaded CJK face at a size, or None where it does
    not stand on this machine — the standing face's refusal
    form then stands alone, exactly as it stood before the
    download existed. The face resolves at its download home
    (style/cjk_face.py), never from a system font library."""
    try:
        return ImageFont.truetype(str(_cjk_face_path()), size)
    except OSError:
        return None


def _cjk_downloaded() -> bool:
    """Whether the CJK face's file stands at its download home
    — the read the refusal's account names its ground by."""
    return _cjk_face_path().is_file()


def _cjk_face_name(size: int) -> str:
    face = _cjk_font(size)
    if face is not None:
        try:
            return face.getname()[0]
        except Exception:
            pass
    return CJK_FACE_NAME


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


def _unrenderable(text: str, size: int) -> list[str]:
    """The declared characters neither the standing face nor
    the CJK face holds, in the text's own order — the glyphs a
    row still refuses by name. A character the standing face
    lacks is renderable where the CJK face holds it."""
    missing = _missing_glyphs(text, _font(size))
    if not missing:
        return []
    cjk = _cjk_font(size)
    if cjk is None:
        return missing
    also_missing = set(_missing_glyphs(text, cjk))
    return [ch for ch in missing if ch in also_missing]


def _cjk_glyphs(text: str, size: int) -> list[str]:
    """The declared characters drawn from the CJK face, in the
    text's own order: the ones the standing face lacks and the
    CJK face holds."""
    cjk = _cjk_font(size)
    if cjk is None:
        return []
    held = set(_missing_glyphs(text, cjk))
    return [ch for ch in _missing_glyphs(text, _font(size))
            if ch not in held]


def _faces_for(text: str, size: int) -> dict:
    """Each distinct character of the text with the face that
    renders it: the standing face where it holds the glyph, the
    CJK face where it does not and the CJK face does. A row the
    render performs holds no character without a face — the
    render refuses such a row before a strip is built."""
    standing = _font(size)
    cjk = _cjk_font(size)
    faces = {}
    for ch in set(text):
        if ch == "\n":
            continue
        if cjk is not None and _missing_glyphs(ch, standing):
            faces[ch] = cjk
        else:
            faces[ch] = standing
    return faces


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
    """One lettering row's text as a transparent strip, drawn
    whole. Each character is drawn in the face that renders it:
    in a mono row the standing face's characters share the row's
    one fixed advance and a CJK-face character takes its own
    full cell beside them — the CJK face's grid, one CJK cell
    standing where its advance measures; in the other faces,
    runs of one face draw whole at their natural advance."""
    f = _font(size)
    faces = _faces_for(text, size)
    stroke = {"bold": max(1, size // 20),
              "black": max(1, size // 12)}.get(weight, 0)
    fill = _INKS[ink]
    stroke_fill = _INKS["black" if ink == "white" else "white"]
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    lines = text.split("\n") or [""]

    def runs(line: str) -> list:
        out = []
        for ch in line:
            ch_face = faces.get(ch, f)
            if out and out[-1][1] is ch_face:
                out[-1][0] += ch
            else:
                out.append([ch, ch_face])
        return out

    advance = 0.0
    if face == "mono":
        advance = max((probe.textlength(ch, font=f) for ch in set(text)
                       if faces.get(ch, f) is f), default=0.0)

    def cell(ch: str) -> float:
        ch_face = faces.get(ch, f)
        return advance if ch_face is f \
            else probe.textlength(ch, font=ch_face)

    widths, heights = [], []
    for line in lines:
        if face == "mono":
            widths.append(sum(cell(ch) for ch in line))
        else:
            widths.append(sum(probe.textlength(run, font=run_face)
                              for run, run_face in runs(line)))
        line_heights = []
        for run, run_face in runs(line) or [[" ", f]]:
            box = probe.textbbox((0, 0), run, font=run_face,
                                 stroke_width=stroke)
            line_heights.append(box[3] - box[1])
        heights.append(max(line_heights))
    pitch = max(heights) + max(2, size // 5)
    strip = Image.new("RGBA", (max(1, int(max(widths)) + 2 * stroke + 2),
                               max(1, pitch * len(lines))), (0, 0, 0, 0))
    draw = ImageDraw.Draw(strip)
    for i, line in enumerate(lines):
        y = i * pitch
        if face == "mono":
            x = float(stroke + 1)
            for ch in line:
                draw.text((x, y), ch, font=faces.get(ch, f), fill=fill,
                          stroke_width=stroke, stroke_fill=stroke_fill)
                x += cell(ch)
        else:
            x = float(stroke + 1)
            for run, run_face in runs(line):
                draw.text((x, y), run, font=run_face, fill=fill,
                          stroke_width=stroke, stroke_fill=stroke_fill)
                x += probe.textlength(run, font=run_face)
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
        missing = _unrenderable(str(row["text"]), size)
        if missing:
            named = ", ".join(f"{ch} (U+{ord(ch):04X})"
                              for ch in missing)
            entry["performed"] = None
            entry["missing_glyphs"] = [
                f"{ch} (U+{ord(ch):04X})" for ch in missing]
            if _cjk_downloaded():
                entry["note"] = (
                    f"neither the standing face nor the CJK face "
                    f"({_cjk_face_name(size)}) holds a glyph for "
                    f"{named} — the row stands unperformed: a "
                    f"declared character the faces cannot render "
                    f"is refused by name, never drawn as a "
                    f"placeholder box")
            else:
                entry["note"] = (
                    f"the standing face holds no glyph for "
                    f"{named}, and the CJK face "
                    f"({CJK_FACE_NAME}) is not downloaded on "
                    f"this machine — the row stands unperformed: "
                    f"a declared character the standing face "
                    f"cannot render is refused by name, never "
                    f"drawn as a placeholder box; "
                    f"`dd style fetch-face` downloads the face")
            account["lettering"].append(entry)
            continue
        cjk_glyphs = _cjk_glyphs(str(row["text"]), size)
        if cjk_glyphs:
            entry["cjk_face"] = _cjk_face_name(size)
            entry["cjk_glyphs"] = [
                f"{ch} (U+{ord(ch):04X})" for ch in cjk_glyphs]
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
