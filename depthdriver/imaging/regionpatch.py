"""Region patches: a declared-region edit, applied atomically and audited.

The design is design/region-patches.md (issue #2091): a patch names
the one region it may touch before the edit, carries a hash of what
it read there, and either lands whole — with a counted audit of the
pixels it changed inside the region and the zero it changed outside
— or refuses by name and writes nothing. Two transports, one
semantics: a quote-free line form whose grammar is its shell safety,
and the same patch as JSON (stdin, a file, a stored record) for
anything the line alphabet cannot carry, a stamp's source path
being the standing example.
"""
from __future__ import annotations

import hashlib
import json
import re

import numpy as np
from PIL import Image

from . import compare, imgio, recolour

HASH_LEN = 12
LINE_OK = re.compile(r"^[A-Za-z0-9._/=+:;,-]*$")
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]*$")
OPS = ("fill", "swap", "copy", "stamp", "erase", "mirror", "shift")
GLOBAL_KEYS = ("palette", "style", "lock")
_HEX = re.compile(r"^[0-9a-f]{%d}$" % HASH_LEN)


class PatchRefused(ValueError):
    """A patch refused by name: a code, a plain sentence, and the
    corrected form of what was sent, where one exists."""

    def __init__(self, code, message, fix=None):
        self.code = code
        self.fix = fix
        text = f"{code}: {message}"
        if fix:
            text += f" Corrected form: {fix}"
        super().__init__(text)


def _global(key, name):
    return PatchRefused(
        "global-effect",
        f"{name!r} carries {key!r}: redefining a shared {key} inside a region patch "
        "would change pixels far outside the declared region. A global change is "
        "its own change, declared as one, never a passenger in a local edit")


def region_box(spec, size, parts=None):
    """A region spec ({box|cell|part: ...}) to a (left, top, right, bottom) box."""
    if not isinstance(spec, dict) or len(spec) != 1:
        raise PatchRefused("bad-region", f"a region is one of box, cell or part, written as one key — got {spec!r}")
    (kind, value), = spec.items()
    if kind == "box":
        try:
            vals = [int(v) for v in value]
            if len(vals) != 4:
                raise ValueError
            return imgio.parse_box(",".join(str(v) for v in vals), size)
        except (TypeError, ValueError):
            raise PatchRefused("bad-region", f"a box is x,y,w,h in pixels inside the {size[0]}x{size[1]} picture — got {value!r}") from None
    if kind == "cell":
        try:
            c, r, cols, rows = (int(v) for v in value)
        except (TypeError, ValueError):
            raise PatchRefused("bad-region", f"a cell is col,row,cols,rows — got {value!r}") from None
        if cols < 1 or rows < 1 or not (0 <= c < cols and 0 <= r < rows):
            raise PatchRefused("bad-region", f"cell {c},{r} is not in a {cols}x{rows} grid")
        cw, ch = size[0] // cols, size[1] // rows
        if not cw or not ch:
            raise PatchRefused("bad-region", f"a {cols}x{rows} grid is finer than the {size[0]}x{size[1]} picture")
        return (c * cw, r * ch, (c + 1) * cw, (r + 1) * ch)
    if kind == "part":
        if not isinstance(value, str) or not SLUG.match(value):
            raise PatchRefused("bad-region", f"a part name is a slug — got {value!r}")
        if not parts or value not in parts:
            raise PatchRefused("unknown-part", f"no part named {value!r} is declared for this picture — the calling surface names the parts and their boxes")
        return region_box({"box": parts[value]}, size, parts)
    raise PatchRefused("bad-region", f"a region is one of box, cell or part — got {kind!r}")


def region_hash(im, box):
    """The short hash a precondition names: the region's pixels, as read."""
    return hashlib.sha256(im.convert("RGBA").crop(box).tobytes()).hexdigest()[:HASH_LEN]


def verify_pair(before, after, box):
    """The counted audit of a before/after pair against a declared region."""
    if before.size != after.size:
        raise PatchRefused("size-mismatch", f"the two pictures differ in size ({before.size} vs {after.size}); a patch never resizes")
    delta = compare.delta_map(before.convert("RGBA"), after.convert("RGBA")) > 0
    inside = np.zeros(delta.shape, bool)
    inside[box[1]:box[3], box[0]:box[2]] = True
    return {"changed_inside": int((delta & inside).sum()), "changed_outside": int((delta & ~inside).sum())}


def _colour(value):
    try:
        return imgio.parse_color(value)
    except (TypeError, ValueError) as e:
        raise PatchRefused("bad-colour", str(e)) from None


def _check_op(op, size, parts):
    """Validate one op whole, before anything is applied."""
    if not isinstance(op, dict) or "op" not in op:
        raise PatchRefused("bad-op", f"an op is an object naming its op — got {op!r}")
    name = op["op"]
    for key in op:
        if key in GLOBAL_KEYS:
            raise _global(key, name)
    if name in GLOBAL_KEYS:
        raise _global(name, name)
    if name not in OPS:
        raise PatchRefused("unknown-op", f"no op named {name!r} — the patch ops are {', '.join(OPS)}")
    if "region" in op:
        raise PatchRefused("region-escape", f"the op {name!r} names its own region — ops write only in the patch's declared region; a second region is an escape")
    if name == "fill":
        if set(op) != {"op", "color"}:
            raise PatchRefused("bad-op", "the fill op takes color and nothing else")
        _colour(op["color"])
    elif name == "swap":
        if set(op) != {"op", "from", "to"}:
            raise PatchRefused("bad-op", "the swap op takes from and to, colour words, and nothing else")
        for word in (op["from"], op["to"]):
            if word not in recolour.COLOUR_WORDS and word != "gray":
                raise PatchRefused("bad-op", f"{word!r} is not a colour word — the words are {', '.join(recolour.COLOUR_WORDS)}")
    elif name == "copy":
        if set(op) != {"op", "from"}:
            raise PatchRefused("bad-op", "the copy op takes from, a region, and nothing else")
        region_box(op["from"], size, parts)
    elif name == "stamp":
        if set(op) != {"op", "source"} or not isinstance(op["source"], str) or not op["source"]:
            raise PatchRefused("bad-op", "the stamp op takes source, a picture file, and nothing else")
    elif name == "erase":
        if set(op) != {"op"}:
            raise PatchRefused("bad-op", "the erase op takes nothing — it clears its region to transparent")
    elif name == "mirror":
        if set(op) != {"op"}:
            raise PatchRefused("bad-op", "the mirror op takes nothing — it flips its region left-right")
    elif name == "shift":
        if set(op) != {"op", "dx", "dy"}:
            raise PatchRefused("bad-op", "the shift op takes dx and dy, whole pixels, and nothing else")
        for key in ("dx", "dy"):
            if isinstance(op[key], bool) or not isinstance(op[key], int):
                raise PatchRefused("bad-op", f"the shift op's {key} is a whole number of pixels — got {op[key]!r}")


def _apply_op(work, box, op, parts):
    w, h = box[2] - box[0], box[3] - box[1]
    if op["op"] == "fill":
        work.paste(Image.new("RGBA", (w, h), _colour(op["color"]) + (255,)), box[:2])
    elif op["op"] == "swap":
        try:
            words = ["grey" if w == "gray" else w for w in (op["from"], op["to"])]
            work.paste(recolour.recolour(work.crop(box), *words), box[:2])
        except ValueError as e:
            raise PatchRefused("no-source-colour", f"{e} — in the declared region") from None
    elif op["op"] == "copy":
        src = region_box(op["from"], work.size, parts)
        if (src[2] - src[0], src[3] - src[1]) != (w, h):
            raise PatchRefused("size-mismatch", f"the copy source is {src[2] - src[0]}x{src[3] - src[1]} and the region is {w}x{h} — a copy lands exact-size or not at all")
        work.paste(work.crop(src), box[:2])
    elif op["op"] == "stamp":
        src_im = imgio.load(op["source"])
        if src_im.size != (w, h):
            raise PatchRefused("size-mismatch", f"the stamp source is {src_im.size[0]}x{src_im.size[1]} and the region is {w}x{h} — a stamp lands exact-size or not at all")
        work.paste(src_im, box[:2])
    elif op["op"] == "erase":
        work.paste(Image.new("RGBA", (w, h), (0, 0, 0, 0)), box[:2])
    elif op["op"] == "mirror":
        work.paste(work.crop(box).transpose(Image.Transpose.FLIP_LEFT_RIGHT), box[:2])
    elif op["op"] == "shift":
        region = work.crop(box)
        moved = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        dx, dy = op["dx"], op["dy"]
        sx0, sy0 = max(0, -dx), max(0, -dy)
        sx1, sy1 = min(w, w - dx), min(h, h - dy)
        if sx1 > sx0 and sy1 > sy0:
            moved.paste(region.crop((sx0, sy0, sx1, sy1)), (sx0 + dx, sy0 + dy))
        work.paste(moved, box[:2])


def apply_patch(im, patch, parts=None):
    """Apply a patch dict (from either transport) to a picture.

    Returns (new picture, the application record: id, region, expect,
    ops, and the audit counts). Refuses whole — PatchRefused — and
    the input picture is never modified.
    """
    im = im.convert("RGBA")
    if not isinstance(patch, dict) or "region" not in patch or "ops" not in patch:
        raise PatchRefused("bad-patch", "a patch is an object with a region and a list of ops")
    if patch.get("id") is not None and not (isinstance(patch["id"], str) and SLUG.match(patch["id"])):
        raise PatchRefused("bad-patch", f"a patch id is a slug — got {patch['id']!r}")
    box = region_box(patch["region"], im.size, parts)
    expect = patch.get("expect")
    if expect is not None:
        if not isinstance(expect, str) or not _HEX.match(expect):
            raise PatchRefused("bad-expect", f"expect is the region hash, {HASH_LEN} lowercase hex characters — got {expect!r}")
        now = region_hash(im, box)
        if expect != now:
            fix = _with_expect(patch["_line"], now) if patch.get("_line") else None
            raise PatchRefused("stale-base",
                               f"the region reads {now} now, not {expect} — the picture moved since "
                               "the patch was written; re-read the region and re-issue against what stands", fix)
    ops = patch["ops"]
    if not isinstance(ops, list) or not ops:
        raise PatchRefused("bad-patch", "a patch carries at least one op")
    for op in ops:
        _check_op(op, im.size, parts)
    work = im.copy()
    for op in ops:
        _apply_op(work, box, op, parts)
    audit = verify_pair(im, work, box)
    if audit["changed_outside"]:
        raise PatchRefused("region-escape", f"the patch changed {audit['changed_outside']} pixels outside its declared region — refused whole; an escape is the applier's defect, reported, never landed")
    record = {"id": patch.get("id"), "region": patch["region"], "expect": expect,
              "ops": [dict(op) for op in ops], **audit}
    return work, record


STACK_SCHEMA = "dd.patch-stack/1"


def new_stack():
    """An empty patch stack: the state-set form's starting record."""
    return {"schema": STACK_SCHEMA, "patches": []}


def _check_stack(stack):
    if not isinstance(stack, dict) or stack.get("schema") != STACK_SCHEMA \
            or not isinstance(stack.get("patches"), list):
        raise PatchRefused("bad-stack", f"a patch stack is a record of schema {STACK_SCHEMA} holding a patches list")
    seen = set()
    for entry in stack["patches"]:
        if not isinstance(entry, dict) or not isinstance(entry.get("patch"), dict) \
                or not isinstance(entry.get("enabled"), bool):
            raise PatchRefused("bad-stack", "a stack entry is {patch, enabled} — the patch record and whether it stands enabled")
        pid = entry["patch"].get("id")
        if not isinstance(pid, str) or not SLUG.match(pid):
            raise PatchRefused("bad-stack", "a patch in a stack names itself — every stacked patch carries an id slug, the name disable and revert address it by")
        if pid in seen:
            raise PatchRefused("bad-stack", f"the stack carries two patches named {pid!r} — a stack's names are its addresses, and an address names one patch")
        seen.add(pid)
    return stack


def load_stack(text):
    """A stack record out of JSON text, validated whole."""
    try:
        stack = json.loads(text)
    except json.JSONDecodeError as e:
        raise PatchRefused("bad-stack", f"the stack record does not read as JSON: {e}") from None
    return _check_stack(stack)


def _stack_copy(stack):
    return {"schema": STACK_SCHEMA, "patches": [dict(e) for e in stack["patches"]]}


def stack_add(stack, patch):
    """The stack with the patch appended, enabled. A patch enters a
    stack only under an id — the id is how the stack names it from
    then on — and a stack refuses a second patch under a standing
    id. The input stack is not modified."""
    _check_stack(stack)
    if not isinstance(patch, dict) or "region" not in patch or "ops" not in patch:
        raise PatchRefused("bad-patch", "a patch is an object with a region and a list of ops")
    pid = patch.get("id")
    if not isinstance(pid, str) or not SLUG.match(pid):
        raise PatchRefused("bad-stack", "a patch enters a stack only under an id — the id is how the stack names it for disable and revert")
    if any(e["patch"]["id"] == pid for e in stack["patches"]):
        raise PatchRefused("bad-stack", f"the stack already carries a patch named {pid!r}")
    out = _stack_copy(stack)
    out["patches"].append({"patch": patch, "enabled": True})
    return out


def stack_set_enabled(stack, patch_id, enabled):
    """The stack with the named patch enabled or disabled. A
    disabled patch stays in the stack and is skipped at render —
    disabling is a state, not a removal."""
    _check_stack(stack)
    out = _stack_copy(stack)
    for entry in out["patches"]:
        if entry["patch"]["id"] == patch_id:
            entry["enabled"] = enabled
            return out
    raise PatchRefused("unknown-patch", f"the stack carries no patch named {patch_id!r}")


def stack_remove(stack, patch_id):
    """The stack with the named patch reverted — taken out of the
    stack entirely, so the next render stands as if it had never
    been stacked."""
    _check_stack(stack)
    out = _stack_copy(stack)
    kept = [e for e in out["patches"] if e["patch"]["id"] != patch_id]
    if len(kept) == len(out["patches"]):
        raise PatchRefused("unknown-patch", f"the stack carries no patch named {patch_id!r}")
    out["patches"] = kept
    return out


def apply_stack(im, stack, parts=None):
    """Render a stack onto a picture: each enabled patch applied in
    order under the standing contract, each reading the picture the
    patches before it left — so a patch's precondition is judged
    against the running picture, and a stale one refuses the render
    whole, by name, with nothing written. Returns (the picture, the
    application records in order); a disabled patch contributes no
    record. The input picture is never modified."""
    _check_stack(stack)
    work = im
    records = []
    for entry in stack["patches"]:
        if not entry["enabled"]:
            continue
        work, record = apply_patch(work, entry["patch"], parts)
        records.append(record)
    return work, records


def _with_expect(line, now):
    parts = line.split(";")
    for i, directive in enumerate(parts):
        if directive.startswith("expect:"):
            parts[i] = f"expect:{now}"
            return ";".join(parts)
    parts.insert(1, f"expect:{now}")
    return ";".join(parts)


def _line_region(rest):
    kind, sep, spec = rest.partition("=")
    if not sep:
        raise PatchRefused("bad-region", f"a region is written box=.., cell=.. or part=.. — got {rest!r}")
    if kind == "part":
        if not SLUG.match(spec):
            raise PatchRefused("bad-region", f"a part name is a slug — got {spec!r}")
        return {"part": spec}
    if kind in ("box", "cell"):
        try:
            vals = [int(v) for v in spec.split("x")]
        except ValueError:
            raise PatchRefused("bad-region", f"a {kind} is whole numbers joined by x — got {spec!r}") from None
        if len(vals) != 4:
            raise PatchRefused("bad-region", f"a {kind} takes four numbers — got {spec!r}")
        return {kind: vals}
    raise PatchRefused("bad-region", f"a region is one of box, cell or part — got {kind!r}")


def _line_pairs(rest, name, keys):
    out = {"op": name}
    for pair in rest.split(","):
        key, sep, value = pair.partition("=")
        if key in GLOBAL_KEYS:
            raise _global(key, name)
        if not sep or key not in keys:
            raise PatchRefused("bad-op", f"the {name} op takes {', '.join(keys)} — got {pair!r}")
        out[key] = value
    missing = [k for k in keys if k not in out]
    if missing:
        raise PatchRefused("bad-op", f"the {name} op needs {', '.join(missing)}")
    return out


def _line_op(name, rest):
    if name == "fill":
        return _line_pairs(rest, name, ("color",))
    if name == "swap":
        return _line_pairs(rest, name, ("from", "to"))
    if name == "copy":
        return {"op": "copy", "from": _line_region(rest)}
    if name == "stamp":
        raise PatchRefused("line-form", "stamp names a source picture by path, and paths are exactly what shells mangle — send this patch in the structured form on stdin (--patch-stdin)")
    if name in ("erase", "mirror"):
        if rest:
            raise PatchRefused("bad-op", f"the {name} op takes nothing after its colon — got {rest!r}")
        return {"op": name}
    if name == "shift":
        pairs = _line_pairs(rest, name, ("dx", "dy"))
        for key in ("dx", "dy"):
            try:
                pairs[key] = int(pairs[key])
            except ValueError:
                raise PatchRefused("bad-op", f"the shift op's {key} is a whole number of pixels — got {pairs[key]!r}") from None
        return pairs
    return {"op": name}  # a global name: apply's check refuses it by name


def parts_from_record(doc):
    """The parts a store record declares, as the name -> [x, y, w, h]
    map `region_box` resolves against — or None when the record
    declares none. The homes read in the marker gate's reader's
    order: a subject record's parts section
    (`sections.parts.data.parts`) first, then a `parts` facet, then
    a top-level `parts` list — a cutout record's parts (schema
    dd.cutout/1) stand in that last home. Each entry is a
    {name, box} pair; the box is [x, y, w, h] or "x,y,w,h". A
    record whose parts entries are misshapen refuses bad-parts —
    a part addressed from a record the record itself cannot state
    is not guessed at."""
    if not isinstance(doc, dict):
        return None
    candidates = []
    sections = doc.get("sections")
    if isinstance(sections, dict):
        section = sections.get("parts")
        if isinstance(section, dict):
            data = section.get("data")
            if isinstance(data, dict):
                candidates.append(data.get("parts"))
    facets = doc.get("facets")
    if isinstance(facets, dict):
        candidates.append(facets.get("parts"))
    candidates.append(doc.get("parts"))
    for cand in candidates:
        if isinstance(cand, dict):
            cand = cand.get("parts")
        if isinstance(cand, (list, tuple)) and cand:
            out = {}
            for entry in cand:
                if not isinstance(entry, dict) or not isinstance(entry.get("name"), str) \
                        or not entry.get("name") or "box" not in entry:
                    raise PatchRefused("bad-parts", "a parts record entry names a part and its box — {name, box}")
                box = entry["box"]
                try:
                    vals = [int(v) for v in str(box).replace(" ", "").split(",")] \
                        if isinstance(box, str) else [int(v) for v in box]
                    if len(vals) != 4:
                        raise ValueError
                except (TypeError, ValueError):
                    raise PatchRefused("bad-parts", f"the part {entry['name']!r} declares box {box!r} — a box is x,y,w,h, four whole numbers") from None
                out[entry["name"]] = vals
            return out
    return None


def parse_line(text):
    """The line form to a patch dict. The grammar is the safety: any
    character outside the line alphabet refuses as shell-mangled."""
    line = text.strip("\n")
    if not line:
        raise PatchRefused("bad-line", "the patch line is empty — send a patch, or use --patch-stdin for the structured form")
    bad = next((ch for ch in line if not LINE_OK.match(ch)), None)
    if bad is not None:
        raise PatchRefused("shell-mangled",
                           f"the line carries {bad!r}, which the patch alphabet excludes (letters, digits "
                           "and -._/=+:;,) — a shell between the sender and this tool mangles quotes, "
                           "substitutions and spaces, and this reads as that corruption, not as a patch "
                           "error. Send the patch in the structured form on stdin (--patch-stdin), or "
                           "rewrite it inside the line alphabet")
    patch = {"ops": [], "_line": line}
    for i, directive in enumerate(line.split(";")):
        name, sep, rest = directive.partition(":")
        if not sep or not name:
            raise PatchRefused("bad-line", f"directive {directive!r} is not in the name:args shape")
        if name == "region":
            if i != 0 or "region" in patch:
                raise PatchRefused("bad-line", "the region is declared once, first — it is the declaration every other directive is judged against")
            patch["region"] = _line_region(rest)
        elif name in ("expect", "id"):
            if name in patch:
                raise PatchRefused("bad-line", f"{name} is named once")
            if name == "id" and not SLUG.match(rest):
                raise PatchRefused("bad-line", f"a patch id is a slug — got {rest!r}")
            patch[name] = rest
        elif name in OPS or name in GLOBAL_KEYS:
            if "region" not in patch:
                raise PatchRefused("bad-line", "the region is declared first — an op before the declaration has nothing to be judged against")
            patch["ops"].append(_line_op(name, rest))
        else:
            raise PatchRefused("unknown-op", f"no directive named {name!r} — the directives are region, expect, id and the ops {', '.join(OPS)}")
    if "region" not in patch:
        raise PatchRefused("bad-line", "the patch declares no region — the region is declared first, before any op")
    if not patch["ops"]:
        raise PatchRefused("bad-line", "the patch carries no ops")
    return patch


def parse_record(text):
    """The structured form (stdin, a file, a stored record) to a patch dict."""
    try:
        patch = json.loads(text)
    except json.JSONDecodeError as e:
        raise PatchRefused("bad-json", f"the structured patch does not parse: {e.msg} at line {e.lineno} column {e.colno}") from None
    if not isinstance(patch, dict):
        raise PatchRefused("bad-patch", "a patch is a JSON object with a region and ops")
    extra = [k for k in patch if k not in ("id", "region", "expect", "ops")]
    if extra:
        raise PatchRefused("bad-patch", f"a patch carries id, region, expect and ops — not {', '.join(sorted(extra))}")
    return patch
