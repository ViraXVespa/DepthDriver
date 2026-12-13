"""Portable character reference sheets (issue #1015): one composed image
that transmits a character's details, created from a subject's pictures,
locked against silent change, and registered on the subject's own record.

The sheet composes what a subject already holds — its full-body views,
its detail stills, a palette derived from those pictures, and typeset
identity lines — into a single PNG in the game's pictures folder. Every
word on it is typeset here; nothing is generated. The sheet registers as
a first-class entry in the subject's picture registry
(``sections.pictures.pictures``), and its registry row carries the whole
provenance: which subject, which source files (with their hashes), the
composed file's own hash, when it was composed, by whom, and its lock
state. Portable means the file plus that row: the row alone can audit
the sheet, and the file alone carries a summary of it in its footer.

Locking is a deliberate act recorded on the row. A locked sheet is never
overwritten or edited: composing again writes a new version beside it,
and ``verify_sheet`` reports a locked sheet whose file — or any of its
sources — no longer matches the recorded hashes. Re-locking is equally
deliberate: unlock, recompose, lock.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from depthdriver.core.store import Store
from . import get, set_field

GROUND = (20, 22, 26)
PANEL = (29, 32, 38)
INK = (232, 234, 238)
INK2 = (168, 173, 182)
WIDTH = 1600
MARGIN = 40
VIEW_ORDER = ("front", "side", "back", "other")
VIEW_LABELS = {"front": "FRONT VIEW", "side": "SIDE VIEW", "back": "BACK VIEW", "other": "OTHER VIEW"}
PALETTE_LABELS = ("LIGHT", "MID", "SHADOW", "ACCENT")
PICTURES_FIELD = "sections.pictures.pictures"


def _font(size: int):
    try:
        return ImageFont.load_default(size)
    except TypeError:  # Pillow older than 10.1
        return ImageFont.load_default()


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _registry_rows(doc: dict) -> list[dict]:
    section = ((doc.get("sections") or {}).get("pictures") or {}).get("data") or {}
    rows = section.get("pictures")
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def _sheet_rows(doc: dict) -> list[dict]:
    return [row for row in _registry_rows(doc) if isinstance(row.get("sheet"), dict)]


def _classify_view(row: dict) -> str | None:
    """A registry row's view, from its recorded pose/role or its file name —
    the dataset layer's classification, narrowed to the sheet's four."""
    from depthdriver.data.dataset import _view

    probe = {"args": {"role": str(row.get("pose") or "")}}
    return _view({}, probe, str(row.get("file") or ""))


def _default_views(doc: dict) -> dict[str, str]:
    """The subject's views from its picture registry: the first still
    classified for each of front / side / back / other."""
    found: dict[str, str] = {}
    for row in _registry_rows(doc):
        if row.get("sheet"):
            continue
        path = str(row.get("file") or "")
        if Path(path).suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
            continue
        view = _classify_view(row)
        if view and view not in found:
            found[view] = path
    return found


def _palette(images: list[Image.Image]) -> list[tuple[int, int, int]]:
    """Four colours that carry the composed pictures, lightest to darkest:
    the sheet grammar's LIGHT / MID / SHADOW / ACCENT, derived by
    quantizing the views together and ordering by luminance."""
    swatches: list[tuple[int, int, int]] = []
    thumbs = []
    for im in images:
        thumb = im.convert("RGB")
        thumb.thumbnail((256, 256))
        thumbs.append(thumb)
    if not thumbs:
        return swatches
    total_h = sum(t.height for t in thumbs)
    strip = Image.new("RGB", (max(t.width for t in thumbs), total_h))
    y = 0
    for t in thumbs:
        strip.paste(t, (0, y))
        y += t.height
    quantized = strip.quantize(colors=4, method=Image.Quantize.MEDIANCUT)
    palette = quantized.getpalette() or []
    counts = sorted(quantized.getcolors() or [], reverse=True)
    colours = []
    for _count, idx in counts:
        rgb = tuple(palette[idx * 3: idx * 3 + 3])
        if len(rgb) == 3 and rgb not in colours:
            colours.append(rgb)
    colours.sort(key=lambda c: 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2], reverse=True)
    return colours[:4]


def _fit(im: Image.Image, box_w: int, box_h: int) -> Image.Image:
    out = im.convert("RGB")
    out.thumbnail((box_w, box_h))
    return out


def compose_sheet(store: Store, type_id: str, subject_id: str, spec: dict | None = None,
                  by: str | None = None) -> dict:
    """Compose the subject's reference sheet and register it. Returns the
    new registry row. A locked sheet is never touched: the new sheet is
    the next version, registered beside any locked ones."""
    spec = spec or {}
    doc = get(store, type_id, subject_id)
    content = store.game.content
    views_in = spec.get("views") or {}
    views: dict[str, str] = {}
    if isinstance(views_in, dict) and views_in:
        for view in VIEW_ORDER:
            if views_in.get(view):
                views[view] = str(views_in[view])
    else:
        views = _default_views(doc)
    if not views:
        raise ValueError("the sheet needs at least one view picture: name them in the "
                         "spec's views, or register stills on the subject first")
    details = [str(p) for p in (spec.get("details") or [])][:4]
    lines = [str(x) for x in (spec.get("lines") or [])]
    if not lines:
        lines = [str(doc.get("name") or subject_id), str(doc.get("kind") or "")]
        if spec.get("height"):
            lines.append(f"Height: {spec['height']}")
    elif spec.get("height"):
        lines.append(f"Height: {spec['height']}")

    sources: list[dict] = []
    view_images: dict[str, Image.Image] = {}
    for view, rel in views.items():
        path = content / rel
        if not path.is_file():
            raise ValueError(f"the {view} view picture is not in the game: {rel}")
        view_images[view] = Image.open(path)
        sources.append({"file": rel, "sha256": _sha256(path), "role": f"view:{view}"})
    detail_images: list[tuple[str, Image.Image]] = []
    for rel in details:
        path = content / rel
        if not path.is_file():
            raise ValueError(f"a detail picture is not in the game: {rel}")
        detail_images.append((Path(rel).stem.replace("-", " ").replace("_", " "), Image.open(path)))
        sources.append({"file": rel, "sha256": _sha256(path), "role": "detail"})

    existing = _sheet_rows(doc)
    version = max((int(r["sheet"].get("version") or 0) for r in existing), default=0) + 1

    # ---- compose -------------------------------------------------------------
    view_h, detail_h = 520, 260
    header_h, palette_h, lines_h, footer_h = 110, 92, 30 * len(lines) + 24, 44
    height = (header_h + view_h + 34 + (detail_h + 34 if detail_images else 0)
              + palette_h + lines_h + footer_h + MARGIN)
    canvas = Image.new("RGB", (WIDTH, height), GROUND)
    draw = ImageDraw.Draw(canvas)
    y = MARGIN // 2
    draw.text((MARGIN, y), str(doc.get("name") or subject_id).upper(), font=_font(52), fill=INK)
    subline = " · ".join(p for p in (str(doc.get("kind") or ""), f"{type_id}/{subject_id}") if p)
    draw.text((MARGIN, y + 62), subline, font=_font(24), fill=INK2)
    y += header_h

    ordered = [v for v in VIEW_ORDER if v in view_images]
    cell_w = (WIDTH - MARGIN * (len(ordered) + 1)) // len(ordered)
    for i, view in enumerate(ordered):
        x = MARGIN + i * (cell_w + MARGIN)
        draw.rectangle([x, y, x + cell_w, y + view_h], fill=PANEL)
        fitted = _fit(view_images[view], cell_w - 16, view_h - 46)
        canvas.paste(fitted, (x + (cell_w - fitted.width) // 2, y + 8))
        label = VIEW_LABELS[view]
        draw.text((x + (cell_w - draw.textlength(label, font=_font(22))) / 2, y + view_h - 32),
                  label, font=_font(22), fill=INK)
    y += view_h + 34

    if detail_images:
        cell_w = (WIDTH - MARGIN * (len(detail_images) + 1)) // len(detail_images)
        for i, (label, im) in enumerate(detail_images):
            x = MARGIN + i * (cell_w + MARGIN)
            draw.rectangle([x, y, x + cell_w, y + detail_h], fill=PANEL)
            fitted = _fit(im, cell_w - 16, detail_h - 46)
            canvas.paste(fitted, (x + (cell_w - fitted.width) // 2, y + 8))
            text = label.upper()[:28]
            draw.text((x + (cell_w - draw.textlength(text, font=_font(20))) / 2, y + detail_h - 30),
                      text, font=_font(20), fill=INK)
        y += detail_h + 34

    colours = _palette(list(view_images.values()))
    if colours:
        cell_w = (WIDTH - MARGIN * (len(colours) + 1)) // len(colours)
        for i, rgb in enumerate(colours):
            x = MARGIN + i * (cell_w + MARGIN)
            draw.rectangle([x, y, x + cell_w, y + 44], fill=rgb)
            label = PALETTE_LABELS[i] if i < len(PALETTE_LABELS) else f"COLOUR {i + 1}"
            draw.text((x, y + 52), f"{label}  #{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}",
                      font=_font(20), fill=INK2)
        y += palette_h

    for line in lines:
        draw.text((MARGIN, y), line, font=_font(24), fill=INK)
        y += 30
    y += 24
    draw.text((MARGIN, y),
              f"Reference sheet v{version} · {type_id}/{subject_id} · composed {_now()} · "
              f"{len(sources)} source pictures · provenance on the subject record",
              font=_font(18), fill=INK2)

    rel_out = f"pictures/{subject_id}-sheet-v{version}.png"
    out_path = content / rel_out
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)

    row = {
        "file": rel_out,
        "status": "approved",
        "pose": "reference-sheet",
        "sheet": {
            "version": version,
            "sources": sources,
            "file_sha256": _sha256(out_path),
            "composed_at": _now(),
            "by": by,
            "locked": None,
        },
    }
    rows = [r for r in _registry_rows(doc)
            if not (isinstance(r.get("sheet"), dict) and not r["sheet"].get("locked"))]
    rows.append(row)
    set_field(store, type_id, subject_id, PICTURES_FIELD, rows)
    return row


def _latest_sheet_row(doc: dict, version: int | None) -> dict:
    rows = _sheet_rows(doc)
    if not rows:
        raise ValueError("the subject has no reference sheet yet")
    if version is not None:
        for row in rows:
            if int(row["sheet"].get("version") or 0) == version:
                return row
        raise ValueError(f"the subject has no reference sheet v{version}")
    return max(rows, key=lambda r: int(r["sheet"].get("version") or 0))


def _set_lock(store: Store, type_id: str, subject_id: str, version: int | None,
              locked: dict | None) -> dict:
    doc = get(store, type_id, subject_id)
    target = _latest_sheet_row(doc, version)
    rows = _registry_rows(doc)
    for row in rows:
        if row is target or row.get("file") == target.get("file"):
            row["sheet"]["locked"] = locked
    set_field(store, type_id, subject_id, PICTURES_FIELD, rows)
    return target


def lock_sheet(store: Store, type_id: str, subject_id: str, by: str | None = None,
               version: int | None = None) -> dict:
    """Lock the subject's reference sheet (the latest, or a named version):
    frozen against silent change until deliberately unlocked."""
    doc = get(store, type_id, subject_id)
    target = _latest_sheet_row(doc, version)
    if target["sheet"].get("locked"):
        raise ValueError(f"reference sheet v{target['sheet'].get('version')} is already locked")
    return _set_lock(store, type_id, subject_id, version, {"at": _now(), "by": by})


def unlock_sheet(store: Store, type_id: str, subject_id: str,
                 version: int | None = None) -> dict:
    """Unlock a locked sheet so it can be replaced by a recompose. The
    unlock is itself the deliberate act; the sheet's history stays on
    the record through its earlier versions."""
    doc = get(store, type_id, subject_id)
    target = _latest_sheet_row(doc, version)
    if not target["sheet"].get("locked"):
        raise ValueError(f"reference sheet v{target['sheet'].get('version')} is not locked")
    return _set_lock(store, type_id, subject_id, version, None)


def verify_sheet(store: Store, type_id: str, subject_id: str) -> list[str]:
    """Audit every registered sheet against its provenance: the sheet
    file's own hash, and every source's. Returns the problems found —
    a locked sheet with any drift is the silent change the lock exists
    to catch."""
    doc = get(store, type_id, subject_id)
    content = store.game.content
    problems: list[str] = []
    for row in _sheet_rows(doc):
        sheet = row["sheet"]
        tag = f"sheet v{sheet.get('version')}"
        path = content / str(row.get("file") or "")
        if not path.is_file():
            problems.append(f"{tag}: the sheet file is missing ({row.get('file')})")
            continue
        if _sha256(path) != sheet.get("file_sha256"):
            problems.append(f"{tag}: the sheet file has changed since it was composed")
        for source in sheet.get("sources") or []:
            src = content / str(source.get("file") or "")
            if not src.is_file():
                problems.append(f"{tag}: a source picture is missing ({source.get('file')})")
            elif _sha256(src) != source.get("sha256"):
                problems.append(f"{tag}: a source picture has changed since the sheet "
                                f"was composed ({source.get('file')})")
    return problems
