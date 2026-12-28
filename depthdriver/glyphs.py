"""Controller button glyph sets: shipped prompt art for gamepads (schema dd.glyphs/1).

A glyph set is contributable data, like a style pack or a brick: one file
(`glyphs.yaml`) naming a controller, the published sources its identities
follow, and one entry per canonical button identity — either a drawing
spec (exact geometry on a 96-unit grid, rendered by this module) or a
`missing` note saying in plain words why that platform has no honest
glyph for the prompt. The artwork is original: drawn from the specs, never
copied platform asset files. Platform marks remain their owners'
trademarks; a set depicts button identities for input prompts.

The registry follows the pack rule: a game's own sets
(`depthdriver/glyphs/<id>/glyphs.yaml`) are found first, the shipped sets
(`glyphs/<id>/glyphs.yaml`) fill in the ids the game does not name.

A game adopts a set with `dd glyphs add <set>`: one `ui` subject per
glyph, its record carrying the canonical identity and the platform's own
button name, and the rendered PNG kept as the subject's approved art — so
the glyphs load, check and export like any other subject, and the game
reads them from its export. The canonical identities are the shared
prompt vocabulary of the input system: a set that does not declare every
one (drawn, or missing with a reason) is refused, so no set can silently
lack a button.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from depthdriver import shared, yamlio
from depthdriver.config.schema import validate

SCHEMA = "dd.glyphs/1"
FILE = "glyphs.yaml"
VIEW = 96  # the drawing grid every spec is written on

# The canonical prompt vocabulary: every identity a gamepad-canonical input
# system can ask a player to press. Both shipped sets declare all of them.
CANONICAL: tuple[tuple[str, str], ...] = (
    ("face-bottom", "the bottom face button (confirm position)"),
    ("face-right", "the right face button (cancel position)"),
    ("face-left", "the left face button"),
    ("face-top", "the top face button"),
    ("bumper-left", "the left bumper / shoulder button"),
    ("bumper-right", "the right bumper / shoulder button"),
    ("trigger-left", "the left trigger"),
    ("trigger-right", "the right trigger"),
    ("stick-left", "the left stick"),
    ("stick-right", "the right stick"),
    ("stick-left-press", "the left stick clicked in"),
    ("stick-right-press", "the right stick clicked in"),
    ("dpad", "the directional pad as a whole"),
    ("dpad-up", "the directional pad, up"),
    ("dpad-down", "the directional pad, down"),
    ("dpad-left", "the directional pad, left"),
    ("dpad-right", "the directional pad, right"),
    ("centre-left", "the small centre-left button (View / Create position)"),
    ("centre-right", "the small centre-right button (Menu / Options position)"),
    ("system", "the system button (Xbox / PS)"),
    ("share", "the dedicated capture / share button"),
    ("touchpad", "the touch pad button"),
)
CANONICAL_IDS = [row[0] for row in CANONICAL]

_SHAPES = ("circle", "rect", "line", "poly", "arc", "text")
_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _colour(value: object, where: str) -> str:
    if not isinstance(value, str) or not _HEX.match(value):
        raise ValueError(f"{where}: colour {value!r} is not a hex colour like '#E81123'")
    return value.upper()


def _num(spec: dict, key: str, where: str, *, required: bool = True, default: float = 0.0) -> float:
    if required and (key not in spec or spec[key] is None):
        # A missing key must not become the default. Callers discard this
        # return and read the key back, which used to KeyError out of the
        # scan that is supposed to list a broken set (issue #1254).
        raise ValueError(f"{where}: needs a number for {key}")
    value = spec.get(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        if required:
            raise ValueError(f"{where}: {key} must be a number")
        return default
    return float(value)


def _check_primitive(spec: object, where: str) -> dict:
    """One drawing primitive, validated; geometry lives on the 96-unit grid."""
    if not isinstance(spec, dict):
        raise ValueError(f"{where}: a drawing step must be a mapping")
    shape = spec.get("shape")
    if shape not in _SHAPES:
        raise ValueError(f"{where}: shape {shape!r} is not one of {', '.join(_SHAPES)}")
    out = dict(spec)
    if shape == "circle":
        _num(out, "cx", where), _num(out, "cy", where), _num(out, "r", where)
    elif shape == "rect":
        for key in ("x", "y", "w", "h"):
            _num(out, key, where)
        _num(out, "rx", where, required=False)
    elif shape == "line":
        for key in ("x1", "y1", "x2", "y2"):
            _num(out, key, where)
    elif shape == "poly":
        points = out.get("points")
        if (not isinstance(points, list) or len(points) < 2
                or any(not isinstance(p, (list, tuple)) or len(p) != 2
                       or any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in p)
                       for p in points)):
            raise ValueError(f"{where}: points must be a list of [x, y] number pairs")
    elif shape == "arc":
        for key in ("cx", "cy", "r", "from", "to"):
            _num(out, key, where)
    elif shape == "text":
        if not isinstance(out.get("text"), str) or not out["text"]:
            raise ValueError(f"{where}: a text step needs its text (the button's own letters)")
        _num(out, "x", where), _num(out, "y", where), _num(out, "size", where)
    for key in ("fill", "stroke"):
        if key in out and out[key] is not None:
            out[key] = _colour(out[key], where)
    if "width" in out:
        _num(out, "width", where)
    coords: list[tuple[str, float]] = []
    if shape in ("circle", "arc"):
        coords = [("cx", out["cx"]), ("cy", out["cy"])]
    elif shape == "rect":
        coords = [("x", out["x"]), ("y", out["y"])]
    elif shape == "line":
        coords = [(k, out[k]) for k in ("x1", "y1", "x2", "y2")]
    elif shape == "poly":
        coords = [("point", v) for p in out["points"] for v in p]
    elif shape == "text":
        coords = [("x", out["x"]), ("y", out["y"])]
    for key, value in coords:
        if not 0.0 <= float(value) <= 96.0:
            raise ValueError(f"{where}: {key}={value:g} sits outside the 96-unit grid (0 to 96)")
    return out


def normalize_set(doc: object) -> dict:
    """Return a loaded glyph-set file with defaults filled in.

    Refused in plain words on an unknown schema, a bad shape, an identity
    outside the canonical vocabulary, a glyph with both or neither of a
    drawing and a missing-reason, or a canonical identity the set does not
    declare at all — a set may not silently lack a button.
    """
    if not isinstance(doc, dict):
        raise ValueError("a glyph set file must be a mapping with schema dd.glyphs/1")
    problems = validate(doc, "glyphs", "glyphs.yaml")
    if problems:
        raise ValueError("; ".join(problems))
    out = dict(doc)
    out.setdefault("version", "1.0.0")
    out.setdefault("label", out.get("id", ""))
    out.setdefault("short", out.get("label", ""))
    out.setdefault("about", "")
    out.setdefault("sources", [])
    out.setdefault("notes", [])
    seen: set[str] = set()
    glyphs: list[dict] = []
    for i, raw in enumerate(out.get("glyphs") or []):
        where = f"glyphs[{i}]"
        if not isinstance(raw, dict):
            raise ValueError(f"{where}: a glyph must be a mapping")
        glyph = dict(raw)
        gid = glyph.get("id")
        if gid not in CANONICAL_IDS:
            raise ValueError(f"{where}: {gid!r} is not a canonical button identity "
                             f"(one of: {', '.join(CANONICAL_IDS)})")
        if gid in seen:
            raise ValueError(f"{where}: {gid} is declared twice")
        seen.add(gid)
        has_draw = isinstance(glyph.get("draw"), list) and bool(glyph["draw"])
        has_missing = isinstance(glyph.get("missing"), str) and bool(glyph["missing"].strip())
        if has_draw == has_missing:
            raise ValueError(f"{where} ({gid}): give the glyph a drawing, or a missing note "
                             "saying why this platform has no honest glyph for it — not both, not neither")
        if has_draw:
            glyph["draw"] = [_check_primitive(p, f"{where} ({gid}) step {j}")
                             for j, p in enumerate(glyph["draw"])]
            glyph.pop("missing", None)
        else:
            glyph.pop("draw", None)
        glyph.setdefault("about", "")
        glyph.setdefault("position", "")
        glyphs.append(glyph)
    undeclared = [cid for cid in CANONICAL_IDS if cid not in seen]
    if undeclared:
        raise ValueError(f"the set does not declare every canonical button identity; "
                         f"missing declarations: {', '.join(undeclared)} "
                         "(declare each one drawn, or missing with the reason)")
    out["glyphs"] = glyphs
    return out


def load_set(path: str | Path) -> dict:
    """Load a glyph-set file from disk, normalized (plus `_dir`, its folder)."""
    path = Path(path)
    pack = normalize_set(yamlio.load(path))
    pack["_dir"] = path.parent
    return pack


def _scan(root: Path, source: str, prefix: str, seen: set, packs: list, broken: list) -> None:
    """One tier of sets: every `<dir>/<id>/glyphs.yaml` under `root`."""
    if not root.is_dir():
        return
    for folder in sorted(p for p in root.iterdir() if p.is_dir()):
        path = folder / FILE
        if not path.is_file():
            continue
        rel = f"{prefix}/{folder.name}/{FILE}"
        try:
            pack = load_set(path)
        except (OSError, ValueError) as exc:
            broken.append({"path": rel, "problem": str(exc)})
            continue
        pid = str(pack.get("id") or folder.name)
        if pid in seen:
            continue  # an earlier tier already named this set; the game is found first
        seen.add(pid)
        pack["_source"] = source
        pack["_path"] = rel
        packs.append(pack)


def list_sets(game_root: str | Path | None = None) -> dict:
    """Every glyph set DepthDriver can list: the game's own first, then the shipped sets.

    A set file that will not load is listed under `broken` with the reason
    in plain words, and never breaks the list.
    """
    packs: list[dict] = []
    broken: list[dict] = []
    seen: set[str] = set()
    if game_root is not None:
        _scan(Path(game_root) / "depthdriver" / "glyphs", "game", "depthdriver/glyphs", seen, packs, broken)
    _scan(shared("glyphs"), "builtin", "glyphs", seen, packs, broken)
    return {"sets": packs, "broken": broken}


def resolve_set(game_root: str | Path | None, set_id: object) -> dict:
    """The set an id names (the game's own first), or a plain-words refusal."""
    if not isinstance(set_id, str) or not set_id:
        raise ValueError("name a glyph set, for example 'xbox' or 'playstation'")
    found = list_sets(game_root)
    for pack in found["sets"]:
        if pack.get("id") == set_id:
            return pack
    known = ", ".join(str(p.get("id")) for p in found["sets"]) or "none"
    raise ValueError(f"no glyph set called {set_id!r} (known sets: {known})")


def set_summary(pack: dict) -> dict:
    """One set as a list row: identity coverage at a glance."""
    glyphs = pack.get("glyphs") or []
    return {"id": pack.get("id"), "version": pack.get("version"), "label": pack.get("label", ""),
            "short": pack.get("short", ""), "source": pack.get("_source", ""), "path": pack.get("_path", ""),
            "drawn": [g["id"] for g in glyphs if g.get("draw")],
            "missing": {g["id"]: g["missing"] for g in glyphs if g.get("missing")}}


def coverage(packs: list[dict]) -> dict:
    """Coverage of the canonical vocabulary across the given sets, gaps named."""
    rows = {}
    for cid, about in CANONICAL:
        row = {"about": about}
        for pack in packs:
            glyph = next((g for g in pack.get("glyphs") or [] if g["id"] == cid), None)
            if glyph is None:
                row[pack["id"]] = "undeclared"
            elif glyph.get("draw"):
                row[pack["id"]] = glyph["name"]
            else:
                row[pack["id"]] = "missing"
        rows[cid] = row
    return rows


# ---- rendering ---------------------------------------------------------------
# The specs are exact geometry; the renderer is deliberately dumb. It draws
# at four times the asked size and scales down, so edges land smooth at the
# game's UI canvas sizes. Text is the button's own letters — the platform
# mark itself, never prose baked into art.

_SS = 4


def _rgba(value: str) -> tuple[int, int, int, int]:
    return (int(value[1:3], 16), int(value[3:5], 16), int(value[5:7], 16), 255)


@lru_cache(maxsize=None)
def _font(size_px: int, bold: bool):
    """A sans face at one size, loaded once per (size, bold): the contact
    sheet's shrink-to-fit loop asks per step per cell, and reloading the
    font file each time cost ~600 loads for one 60-glyph sheet. Fonts are
    only ever read (measured and drawn with), never mutated. DejaVu comes
    first, then the Windows and macOS system faces (issue #3030)."""
    from PIL import ImageFont

    names = (["DejaVuSans-Bold.ttf", "arialbd.ttf", "Arial Bold.ttf"] if bold
             else ["DejaVuSans.ttf", "arial.ttf", "Arial.ttf"])
    for name in names + ["DejaVuSans.ttf"]:
        try:
            return ImageFont.truetype(name, size_px)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size_px)
    except TypeError:  # Pillow 10.0 takes no size
        return ImageFont.load_default()


def render_glyph(glyph: dict, size: int = 256):
    """Draw one glyph's spec to an RGBA image of `size` x `size`, transparent outside the marks."""
    from PIL import Image, ImageDraw

    scale = size * _SS / VIEW
    img = Image.new("RGBA", (size * _SS, size * _SS), (0, 0, 0, 0))
    pen = ImageDraw.Draw(img)

    def n(v: float) -> float:
        return v * scale

    def width(spec: dict) -> int:
        return max(1, round(_num(spec, "width", "draw", required=False, default=2.0) * scale))

    for spec in glyph.get("draw") or []:
        shape = spec["shape"]
        fill = _rgba(spec["fill"]) if spec.get("fill") else None
        stroke = _rgba(spec["stroke"]) if spec.get("stroke") else None
        if shape == "circle":
            box = [n(spec["cx"] - spec["r"]), n(spec["cy"] - spec["r"]),
                   n(spec["cx"] + spec["r"]), n(spec["cy"] + spec["r"])]
            pen.ellipse(box, fill=fill, outline=stroke, width=width(spec) if stroke else 1)
        elif shape == "rect":
            box = [n(spec["x"]), n(spec["y"]), n(spec["x"] + spec["w"]), n(spec["y"] + spec["h"])]
            rx = n(spec.get("rx") or 0)
            if rx:
                pen.rounded_rectangle(box, radius=rx, fill=fill, outline=stroke,
                                      width=width(spec) if stroke else 1)
            else:
                pen.rectangle(box, fill=fill, outline=stroke, width=width(spec) if stroke else 1)
        elif shape == "line":
            pts = [(n(spec["x1"]), n(spec["y1"])), (n(spec["x2"]), n(spec["y2"]))]
            pen.line(pts, fill=stroke or fill, width=width(spec), joint="curve")
            for x, y in pts:  # round caps
                r = width(spec) / 2
                pen.ellipse([x - r, y - r, x + r, y + r], fill=stroke or fill)
        elif shape == "poly":
            pts = [(n(x), n(y)) for x, y in spec["points"]]
            if fill:
                pen.polygon(pts, fill=fill)
                if stroke:
                    pen.line(pts + [pts[0]], fill=stroke, width=width(spec), joint="curve")
            elif stroke:
                pen.line(pts, fill=stroke, width=width(spec), joint="curve")
                for x, y in pts[1:-1]:
                    r = width(spec) / 2
                    pen.ellipse([x - r, y - r, x + r, y + r], fill=stroke)
        elif shape == "arc":
            box = [n(spec["cx"] - spec["r"]), n(spec["cy"] - spec["r"]),
                   n(spec["cx"] + spec["r"]), n(spec["cy"] + spec["r"])]
            pen.arc(box, start=float(spec["from"]), end=float(spec["to"]),
                    fill=stroke or fill, width=width(spec))
        elif shape == "text":
            font = _font(round(spec["size"] * scale), bool(spec.get("bold", True)))
            pen.text((n(spec["x"]), n(spec["y"])), spec["text"], font=font,
                     fill=fill or (255, 255, 255, 255), anchor="mm")
    return img.resize((size, size), Image.LANCZOS)


def render_set(pack: dict, out_dir: str | Path, size: int = 256) -> list[Path]:
    """Render every drawn glyph of a set to `<out>/<identity>.png`; returns the files."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    files: list[Path] = []
    for glyph in pack.get("glyphs") or []:
        if not glyph.get("draw"):
            continue
        path = out / f"{glyph['id']}.png"
        render_glyph(glyph, size).save(path)
        files.append(path)
    return files


def contact_sheet(pack: dict, cell: int = 176, cols: int = 6, label_h: int = 30):
    """A review sheet of the whole set: every glyph in a labelled grid.

    Missing glyphs get an empty cell with their name, so a gap is visible
    rather than silent. The labels are sheet furniture (the same licence
    as the preview montages' captions); the glyph PNGs themselves carry
    only the buttons' own marks.
    """
    from PIL import Image, ImageDraw

    glyphs = pack.get("glyphs") or []
    rows = (len(glyphs) + cols - 1) // cols
    sheet = Image.new("RGBA", (cols * cell, rows * (cell + label_h)), (24, 26, 31, 255))
    pen = ImageDraw.Draw(sheet)
    small = _font(15, False)

    def fit_font(text: str, start: int) -> object:
        size = start
        while size > 10 and pen.textlength(text, font=_font(size, True)) > cell - 10:
            size -= 1
        return _font(size, True)
    for i, glyph in enumerate(glyphs):
        x = (i % cols) * cell
        y = (i // cols) * (cell + label_h)
        if glyph.get("draw"):
            art = render_glyph(glyph, cell - 16)
            sheet.alpha_composite(art, (x + 8, y + 8))
        else:
            pen.rounded_rectangle([x + 26, y + 26, x + cell - 26, y + cell - 26],
                                  radius=12, outline=(120, 90, 90, 255), width=3)
            pen.text((x + cell / 2, y + cell / 2), "no glyph", font=small,
                     fill=(200, 140, 140, 255), anchor="mm")
        pen.text((x + cell / 2, y + cell + 8), glyph["name"], font=fit_font(glyph["name"], 19),
                 fill=(235, 237, 240, 255), anchor="ma")
    return sheet


# ---- adopting a set into a game ------------------------------------------------

def subject_id_for(pack_id: str, glyph_id: str) -> str:
    return f"glyph-{pack_id}-{glyph_id}"


def adopt(game, store, pack: dict, size: int = 256) -> dict:
    """Create one `ui` subject per drawn glyph of the set in the game's store.

    The subject's record carries the canonical identity and the platform's
    own button name (in its details), and the rendered PNG is kept beside
    the record as the subject's approved art — the same place the studio
    keeps an approved picture. Subjects that already exist are left alone
    and reported as skipped; a declared-missing glyph gets no subject (its
    absence is the set's honest answer, already in the data).
    """
    from depthdriver.grammar import now

    if "ui" not in game.types:
        raise ValueError("this game has no 'ui' type, so glyph subjects have nowhere to live; "
                         "add the ui starter type first")
    created: list[str] = []
    skipped: list[str] = []
    stamp = now()
    for glyph in pack.get("glyphs") or []:
        if not glyph.get("draw"):
            continue
        sid = subject_id_for(pack["id"], glyph["id"])
        if store.exists(sid):
            skipped.append(sid)
            continue
        name = f"{pack.get('short') or pack['id']} {glyph['name']}"
        doc = store.create("ui", name, sid)
        doc["sections"]["details"]["data"] = {
            "summary": (f"Controller prompt glyph: the {pack.get('label', pack['id'])} "
                        f"{glyph['name']} — canonical prompt '{glyph['id']}'."),
            "kind": "icon",
            "size": {"w": size, "h": size},
        }
        doc["sections"]["art"]["data"] = {
            "look": (glyph.get("about") or glyph["name"]),
            "glyph": {"set": pack["id"], "set_version": pack.get("version", "1.0.0"),
                      "identity": glyph["id"], "button": glyph["name"],
                      "position": glyph.get("position", "")},
        }
        folder = store.lay.subjects / "ui" / sid
        folder.mkdir(parents=True, exist_ok=True)
        png = folder / f"{glyph['id']}.png"
        render_glyph(glyph, size).save(png)
        rel = png.resolve().relative_to(game.root.resolve()).as_posix()
        doc["studio"] = {"schema": "dd.studio/1",
                         "history": [{"job": "glyphs-add", "cmd": "glyphs", "at": stamp, "status": "done"}],
                         "steps": {"details": {"done_at": stamp}, "art": {"done_at": stamp}},
                         "overrides": {}}
        from depthdriver.core import pictures as picreg
        picreg.add_picture(doc, {"file": rel, "cmd": "glyphs", "job": "glyphs-add", "at": stamp,
                                 "simulated": False, "step": "art", "kind": "still",
                                 "state": "approved", "kept": rel,
                                 "args": {"set": pack["id"], "glyph": glyph["id"]}})
        store.save(doc, propagate=False)
        created.append(sid)
    return {"created": created, "skipped": skipped,
            "missing": {g["id"]: g["missing"] for g in pack.get("glyphs") or [] if g.get("missing")}}


# ---- CLI -----------------------------------------------------------------------

def _game_store(args):
    from depthdriver import NAME
    from depthdriver.config.find import GameNotFound, find_game
    from depthdriver.config.load import load_game
    from depthdriver.core.store import Layout, Store

    try:
        root, _how = find_game(getattr(args, "game", None))
    except GameNotFound as exc:
        raise SystemExit(f"{NAME}: {exc}") from None
    game = load_game(root)
    return game, Store(game, Layout.real(game))


def _cmd_list(args) -> int:
    found = list_sets(_found_root(args))
    for pack in found["sets"]:
        row = set_summary(pack)
        gaps = ", ".join(row["missing"]) or "none"
        print(f"{row['id']} — {row['label']} (v{row['version']}, {row['source']})")
        print(f"  drawn: {len(row['drawn'])} of {len(CANONICAL_IDS)} canonical prompts; "
              f"declared missing: {gaps}")
    for bad in found["broken"]:
        print(f"broken set at {bad['path']}: {bad['problem']}")
    if len(found["sets"]) > 1:
        print("\ncoverage (canonical prompt -> each set's button):")
        for cid, row in coverage(found["sets"]).items():
            cells = " | ".join(f"{pid}: {row[pid]}" for pid in (p['id'] for p in found['sets']))
            print(f"  {cid}: {cells}")
    return 0


def _found_root(args):
    from depthdriver.config.find import find_game

    try:
        root, _how = find_game(getattr(args, "game", None))
    except Exception:
        return None
    return root


def _cmd_render(args) -> int:
    try:
        pack = resolve_set(_found_root(args), args.set)
    except ValueError as exc:
        print(f"dd glyphs: {exc}")
        return 1
    files = render_set(pack, args.out, size=args.size)
    sheet_path = Path(args.out) / f"{pack['id']}-sheet.png"
    contact_sheet(pack).save(sheet_path)
    print(f"rendered {len(files)} glyphs from the {pack['id']} set to {args.out}")
    print(f"contact sheet: {sheet_path}")
    for glyph in pack.get("glyphs") or []:
        if glyph.get("missing"):
            print(f"  no glyph for {glyph['id']}: {glyph['missing']}")
    return 0


def _cmd_add(args) -> int:
    game, store = _game_store(args)
    try:
        pack = resolve_set(game.root, args.set)
        result = adopt(game, store, pack, size=args.size)
    except ValueError as exc:
        print(f"dd glyphs: {exc}")
        return 1
    finally:
        store.close()
    print(f"added the {pack['id']} glyph set to {game.root}")
    print(f"  created: {len(result['created'])} subjects"
          + (f" ({', '.join(result['created'])})" if result["created"] else ""))
    if result["skipped"]:
        print(f"  already there, left alone: {', '.join(result['skipped'])}")
    for gid, reason in result["missing"].items():
        print(f"  no subject for {gid}: {reason}")
    return 0


def add_parser(sub) -> None:
    p = sub.add_parser("glyphs", help="controller button glyph sets: list, render, add to a game")
    p.add_argument("--project", "--game", dest="game", default=None, help="the project folder (default: search upward from here)")
    inner = p.add_subparsers(dest="glyph_cmd", required=True)
    s = inner.add_parser("list", help="list the glyph sets and their coverage")
    s.set_defaults(fn=_cmd_list)
    s = inner.add_parser("render", help="render a set's glyph PNGs and a contact sheet")
    s.add_argument("set", help="the set id, for example xbox")
    s.add_argument("--out", required=True, help="the folder to write the PNGs into")
    s.add_argument("--size", type=int, default=256, help="glyph size in pixels (default 256)")
    s.set_defaults(fn=_cmd_render)
    s = inner.add_parser("add", help="adopt a set into the game as ui subjects")
    s.add_argument("set", help="the set id, for example xbox")
    s.add_argument("--size", type=int, default=256, help="glyph size in pixels (default 256)")
    s.set_defaults(fn=_cmd_add)
