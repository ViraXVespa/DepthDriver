"""Brand assets coverage: a declaration, derived lockups, a prove check (schema dd.brand/1).

A project declares its brand in one file (`brand.yaml` in the project
folder): the wordmark and the face that draws it, the brand type (the
faces the project carries, by file), the lockup rules (which forms exist,
clear space, the heights surfaces consume, the smallest height a lockup
may be used at), and the design tokens (colours, spacing, motion timings)
a build reads instead of inventing. The declaration is data with a
schema, checked like every other declaration the tooling reads.

The content of a brand — which typeface, which colours, what the mark
says — is the product owner's call, per product. This module is the
coverage around that call: it invents no brand. What it refuses is the
undeclared state the coverage replaces: a face named by a system default
the project does not carry, a lockup assembled by hand, a colour no token
names. A face counts only as a font file inside the project folder, so
"the font the product never chose" cannot be declared by accident.

Derivation, not hand-assembly: `derive` renders the declared lockup
forms at the declared heights from the declaration alone and writes a
manifest (schema dd.brand-manifest/1) recording the provenance of every
file — the declaration's hash, each face file's hash and family, each
lockup's hash. A surface consumes the derived files and cites them.

The prove check (`check`) judges a surface's own record (schema
dd.brand-surface/1: the lockup files, font files and colours the surface
used, each by hash) against the declaration and the manifest, in the
prove family's standing classes: a lockup whose hash no derivation
produced is **drift** (a hand-made or stale lockup); a face or colour
the declaration does not carry is a **claim** failure (the surface
presents as the brand while its own record disagrees). Every failure
names its remedy.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from depthdriver import yamlio
from depthdriver.config.schema import validate

SCHEMA = "dd.brand/1"
MANIFEST_SCHEMA = "dd.brand-manifest/1"
SURFACE_SCHEMA = "dd.brand-surface/1"
FILE = "brand.yaml"
OUT_DIR = "brand"
MANIFEST_FILE = "brand-manifest.json"
FORMS = ("horizontal", "stacked", "wordmark", "mark")
_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
_SS = 4  # supersample, as the glyph renderer: draw large, shrink once


class BrandError(ValueError):
    """A declaration or surface record the brand coverage refuses, in plain words."""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _font_family(path: Path) -> str:
    from PIL import ImageFont

    try:
        return ImageFont.truetype(str(path), 24).getname()[0]
    except OSError as exc:
        raise BrandError(f"face file {path} does not load as a font: {exc}") from exc


def declaration_path(project: Path) -> Path:
    return Path(project) / FILE


def load_declaration(project: Path) -> dict:
    """Read and fully check a project's brand declaration.

    Schema first, then the semantic rules the schema cannot say: every
    face is a font file the project itself carries (never a system
    default, never a path out of the project), a face's declared family
    matches the file's own, the wordmark names a declared face, weight
    and colour, and the lockup rules agree with each other.
    """
    project = Path(project)
    path = declaration_path(project)
    if not path.is_file():
        raise BrandError(
            f"no brand declaration at {path}: a project declares its brand in {FILE} "
            f"(schema {SCHEMA}) — the wordmark's face, the lockup rules and the tokens. "
            "Until it does, surfaces start from undeclared typography.")
    try:
        doc = yamlio.load(path)
    except Exception as exc:
        raise BrandError(f"{path}: not readable YAML: {exc}") from exc
    if not isinstance(doc, dict):
        raise BrandError(f"{path}: the declaration must be a mapping")
    problems = validate(doc, "brand", where=str(path))
    if problems:
        raise BrandError("; ".join(problems))
    if not str(doc["name"]).strip():
        raise BrandError(f"{path}: name must not be empty")

    faces: dict[str, dict] = {}
    for key, face in doc["type"].items():
        rel = face["file"]
        if Path(rel).is_absolute() or ".." in Path(rel).parts:
            raise BrandError(
                f"{path}: face {key!r} names {rel!r}, outside the project: a brand face is a "
                "font file the project carries, never a system path. Copy the face the product "
                "actually chose into the project and name that file.")
        fpath = project / rel
        if not fpath.is_file():
            raise BrandError(
                f"{path}: face {key!r} names {rel!r}, which is not in the project: the "
                "declaration may only name font files the project carries.")
        family = _font_family(fpath)
        if face.get("family") and face["family"] != family:
            raise BrandError(
                f"{path}: face {key!r} declares family {face['family']!r} but {rel} is "
                f"{family!r}: the declaration must describe the file it carries.")
        faces[key] = {"file": rel, "path": fpath, "family": family,
                      "weights": [int(w) for w in face["weights"]],
                      "sha256": _sha256(fpath.read_bytes())}

    word = doc["wordmark"]
    if word["face"] not in faces:
        raise BrandError(
            f"{path}: the wordmark names face {word['face']!r}, which the declaration's type "
            f"does not carry (it carries: {', '.join(sorted(faces))})")
    if "weight" in word and int(word["weight"]) not in faces[word["face"]]["weights"]:
        raise BrandError(
            f"{path}: the wordmark's weight {word['weight']} is not among face "
            f"{word['face']!r}'s declared weights {faces[word['face']]['weights']}")
    colours = doc["tokens"]["colors"]
    if word["color"] not in colours:
        raise BrandError(
            f"{path}: the wordmark's colour {word['color']!r} is not a declared token "
            f"(tokens: {', '.join(sorted(colours))}): the wordmark renders in a token colour")
    text = word.get("text") or doc["name"]
    if not str(text).strip():
        raise BrandError(f"{path}: the wordmark's text must not be empty")

    lock = doc["lockups"]
    forms = list(lock["forms"])
    if "mark" in forms and not doc.get("mark"):
        raise BrandError(
            f"{path}: lockup form 'mark' is declared but the declaration carries no mark: "
            "declare the mark's text, or drop the form")
    if doc.get("mark") and not str(doc["mark"]["text"]).strip():
        raise BrandError(f"{path}: the mark's text must not be empty")
    heights = sorted({int(h) for h in lock["heights"]})
    min_height = int(lock.get("min_height", heights[0]))
    if min_height > heights[0]:
        raise BrandError(
            f"{path}: min_height {min_height} exceeds the smallest derived height "
            f"{heights[0]}: no derived lockup could lawfully be used")

    return {"name": doc["name"], "wordmark_text": str(text),
            "wordmark_face": word["face"],
            "wordmark_weight": int(word.get("weight", faces[word["face"]]["weights"][0])),
            "wordmark_color": word["color"],
            "tracking": float(word.get("tracking", 0.0)),
            "mark_text": str(doc["mark"]["text"]) if doc.get("mark") else None,
            "faces": faces, "forms": forms, "heights": heights,
            "clear_space": float(lock.get("clear_space", 0.5)),
            "min_height": min_height,
            "tokens": doc["tokens"],
            "declaration_sha256": _sha256(path.read_bytes())}


def _render_text(text: str, font_path: Path, height: int, colour: str, tracking: float):
    """One line of text as an RGBA image whose cap height is `height` px.

    Drawn supersampled and shrunk once, the glyph renderer's way. The
    font size is solved from the text's own measured height, so the
    declared height is the height the letters actually stand.
    """
    from PIL import Image, ImageDraw, ImageFont

    rgba = (int(colour[1:3], 16), int(colour[3:5], 16), int(colour[5:7], 16), 255)
    target = height * _SS
    probe = ImageFont.truetype(str(font_path), 100)
    box = probe.getbbox(text)
    size = max(8, round(100 * target / max(1, box[3] - box[1])))
    font = ImageFont.truetype(str(font_path), size)
    widths = [font.getlength(ch) for ch in text]
    step = tracking * size
    width = round(sum(widths) + step * max(0, len(text) - 1))
    img = Image.new("RGBA", (max(1, width), target * 2), (0, 0, 0, 0))
    pen = ImageDraw.Draw(img)
    x = 0.0
    for ch, w in zip(text, widths):
        pen.text((x, target // 2), ch, font=font, fill=rgba, anchor="la")
        x += w + step
    bbox = img.getbbox()
    img = img.crop(bbox) if bbox else img
    scale = height / max(1, img.height)
    return img.resize((max(1, round(img.width * scale)), height))


def _pad(img, height: int, clear_space: float):
    from PIL import Image

    pad = round(clear_space * height)
    if pad <= 0:
        return img
    out = Image.new("RGBA", (img.width + 2 * pad, img.height + 2 * pad), (0, 0, 0, 0))
    out.paste(img, (pad, pad))
    return out


def _compose(form: str, decl: dict, height: int):
    from PIL import Image

    face = decl["faces"][decl["wordmark_face"]]
    colour = decl["tokens"]["colors"][decl["wordmark_color"]].upper()
    word = _render_text(decl["wordmark_text"], face["path"], height, colour, decl["tracking"])
    if form == "wordmark":
        body = word
    elif form == "mark":
        body = _render_text(decl["mark_text"], face["path"], height, colour, 0.0)
    else:
        mark = _render_text(decl["mark_text"], face["path"], height, colour, 0.0)
        gap = round(decl["clear_space"] * height)
        if form == "horizontal":
            body = Image.new("RGBA", (mark.width + gap + word.width, height), (0, 0, 0, 0))
            body.paste(mark, (0, 0), mark)
            body.paste(word, (mark.width + gap, 0), word)
        else:  # stacked
            width = max(mark.width, word.width)
            body = Image.new("RGBA", (width, height * 2 + gap), (0, 0, 0, 0))
            body.paste(mark, ((width - mark.width) // 2, 0), mark)
            body.paste(word, ((width - word.width) // 2, height + gap), word)
    return _pad(body, height, decl["clear_space"])


def derive(project: Path, out: Path | None = None) -> dict:
    """Render the declared lockups from the declaration alone; write the manifest.

    Every form at every declared height, into `out` (default: the
    project's `brand/` folder). The manifest records each file's hash
    beside the declaration's and the faces', so a consumer — and the
    check — can prove a file is the derivation, not an assembly.
    """
    import io

    project = Path(project)
    decl = load_declaration(project)
    out = Path(out) if out is not None else project / OUT_DIR
    out.mkdir(parents=True, exist_ok=True)
    colour = decl["tokens"]["colors"][decl["wordmark_color"]].upper()
    lockups = []
    for form in decl["forms"]:
        for height in decl["heights"]:
            img = _compose(form, decl, height)
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            data = buf.getvalue()
            name = f"lockup-{form}-{height}.png"
            (out / name).write_bytes(data)
            lockups.append({"form": form, "height": height, "file": name,
                            "sha256": _sha256(data), "colors": [colour]})
    manifest = {"schema": MANIFEST_SCHEMA, "brand": decl["name"],
                "declaration_sha256": decl["declaration_sha256"],
                "faces": {key: {"file": f["file"], "family": f["family"],
                                "sha256": f["sha256"]}
                          for key, f in sorted(decl["faces"].items())},
                "tokens": decl["tokens"], "min_height": decl["min_height"],
                "lockups": lockups}
    (out / MANIFEST_FILE).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def load_manifest(project: Path, out: Path | None = None) -> dict:
    """The project's derived manifest, deriving fresh if none stands.

    A manifest whose declaration hash no longer matches the declaration
    is stale — the lockups it records were derived from another brand —
    so it is re-derived rather than trusted.
    """
    project = Path(project)
    out = Path(out) if out is not None else project / OUT_DIR
    mpath = out / MANIFEST_FILE
    if mpath.is_file():
        try:
            manifest = json.loads(mpath.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            manifest = None
        if manifest is not None and manifest.get("schema") == MANIFEST_SCHEMA:
            decl = load_declaration(project)
            if manifest.get("declaration_sha256") == decl["declaration_sha256"]:
                return manifest
    return derive(project, out)


def _nearest_token(colours: dict, hexvalue: str) -> str:
    target = tuple(int(hexvalue[i:i + 2], 16) for i in (1, 3, 5))
    best, best_dist = None, None
    for name, value in sorted(colours.items()):
        rgb = tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))
        dist = sum((a - b) ** 2 for a, b in zip(target, rgb))
        if best_dist is None or dist < best_dist:
            best, best_dist = (name, value.upper()), dist
    return f"{best[0]} {best[1]}"


def check_surface(project: Path, surface: dict) -> list[tuple[str, str]]:
    """Judge one surface's record against the declaration. Returns failures.

    Each failure is (class, message) in the prove family's classes —
    drift or claim — and every message names its remedy. An empty list
    is the pass: every lockup the derivation produced, every face the
    declaration carries, every colour a token.
    """
    project = Path(project)
    decl = load_declaration(project)
    manifest = load_manifest(project)
    if not isinstance(surface, dict) or surface.get("schema") != SURFACE_SCHEMA:
        return [("claim", f"the surface record must carry schema {SURFACE_SCHEMA}: "
                          "record the lockups, fonts and colours the surface used, "
                          "each file by its sha256")]
    failures: list[tuple[str, str]] = []
    derived = {row["sha256"]: row for row in manifest["lockups"]}
    for entry in surface.get("lockups", []):
        digest = str(entry.get("sha256", "")).lower()
        if digest not in derived:
            failures.append((
                "drift",
                f"lockup {entry.get('file', '?')} (sha256 {digest[:12]}…) is not a derived "
                "lockup: it was made by hand or from a superseded declaration. Remedy: run "
                "`dd brand derive` and build from the files it writes."))
    face_hashes = {f["sha256"]: (key, f) for key, f in manifest["faces"].items()}
    for entry in surface.get("fonts", []):
        digest = str(entry.get("sha256", "")).lower()
        if digest not in face_hashes:
            declared = "; ".join(f"{key}: {f['file']} ({f['family']})"
                                 for key, f in sorted(manifest["faces"].items()))
            failures.append((
                "claim",
                f"font {entry.get('file', '?')} (sha256 {digest[:12]}…) is not a face the "
                f"brand declares — a substituted or system font. The declaration carries: "
                f"{declared}. Remedy: render with a declared face file."))
    tokens = {value.upper(): name for name, value in decl["tokens"]["colors"].items()}
    for value in surface.get("colors", []):
        if not isinstance(value, str) or not _HEX.match(value):
            failures.append(("claim", f"colour {value!r} is not a hex colour: record the "
                                      "colours the surface used as #RRGGBB"))
        elif value.upper() not in tokens:
            failures.append((
                "claim",
                f"colour {value.upper()} is not a brand token. Remedy: use a declared "
                f"token — nearest is {_nearest_token(decl['tokens']['colors'], value.upper())}."))
    return failures


def _project(args) -> Path:
    """The project a brand command works on: --game's folder, else the
    first folder upward from here carrying a declaration.

    A brand declaration is carried by a project — a product's own tree,
    which need not be a DepthDriver game store (the GameRight ad's brand
    lives with GameRight) — so this lookup keys on brand.yaml itself,
    not on depthdriver.toml.
    """
    if getattr(args, "game", None):
        return Path(args.game).expanduser().resolve()
    start = Path.cwd().resolve()
    for folder in (start, *start.parents):
        if (folder / FILE).is_file():
            return folder
    raise BrandError(f"no {FILE} found from here upward: pass --game PROJECT naming the "
                     "folder that carries the brand declaration")


def _cmd_show(args) -> int:
    try:
        game = _project(args)
    except BrandError as exc:
        print(f"brand: {exc}")
        return 1
    try:
        decl = load_declaration(game)
    except BrandError as exc:
        print(f"brand: {exc}")
        return 1
    print(f"brand: {decl['name']} (schema {SCHEMA})")
    print(f"  wordmark: {decl['wordmark_text']!r} in face {decl['wordmark_face']!r} "
          f"weight {decl['wordmark_weight']}, token colour {decl['wordmark_color']!r}")
    if decl["mark_text"]:
        print(f"  mark: {decl['mark_text']!r}")
    for key, face in sorted(decl["faces"].items()):
        print(f"  face {key}: {face['file']} ({face['family']}, weights {face['weights']})")
    print(f"  lockups: forms {', '.join(decl['forms'])} at heights "
          f"{', '.join(str(h) for h in decl['heights'])} px, clear space "
          f"{decl['clear_space']}, min height {decl['min_height']} px")
    print(f"  tokens: colours {', '.join(sorted(decl['tokens']['colors']))}"
          + (f"; spacing {', '.join(sorted(decl['tokens'].get('spacing', {})))}"
             if decl["tokens"].get("spacing") else "")
          + (f"; motion {', '.join(sorted(decl['tokens'].get('motion', {})))}"
             if decl["tokens"].get("motion") else ""))
    return 0


def _cmd_derive(args) -> int:
    try:
        game = _project(args)
    except BrandError as exc:
        print(f"brand: {exc}")
        return 1
    try:
        manifest = derive(game, Path(args.out) if args.out else None)
    except BrandError as exc:
        print(f"brand: {exc}")
        return 1
    out = Path(args.out) if args.out else game / OUT_DIR
    print(f"brand: derived {len(manifest['lockups'])} lockup(s) for {manifest['brand']!r} "
          f"into {out} (manifest {MANIFEST_FILE})")
    for row in manifest["lockups"]:
        print(f"  {row['file']}  sha256 {row['sha256'][:12]}…")
    return 0


def _cmd_check(args) -> int:
    try:
        game = _project(args)
    except BrandError as exc:
        print(f"brand check: {exc}")
        return 1
    try:
        surface = json.loads(Path(args.surface).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"brand check: cannot read the surface record {args.surface}: {exc}")
        return 1
    try:
        failures = check_surface(game, surface)
    except BrandError as exc:
        print(f"brand check: {exc}")
        return 1
    if failures:
        for klass, message in failures:
            print(f"brand check FAIL [{klass}]: {message}")
        return 1
    print(f"brand check: PASS — every lockup derived, every face declared, "
          f"every colour a token of {load_declaration(game)['name']!r}")
    return 0


def add_parser(sub) -> None:
    p = sub.add_parser("brand", help="brand assets coverage: the declaration, derived lockups, the prove check")
    p.add_argument("--game", default=None, help="the project folder carrying brand.yaml (default: search upward from here)")
    inner = p.add_subparsers(dest="brand_cmd", required=True)
    s = inner.add_parser("show", help="show the project's brand declaration, checked")
    s.set_defaults(fn=_cmd_show)
    s = inner.add_parser("derive", help="derive the lockup files from the declaration")
    s.add_argument("--out", default=None, help="the folder to write into (default: the project's brand/ folder)")
    s.set_defaults(fn=_cmd_derive)
    s = inner.add_parser("check", help="prove a surface's record against the declaration")
    s.add_argument("surface", help="the surface record JSON (schema dd.brand-surface/1)")
    s.set_defaults(fn=_cmd_check)
