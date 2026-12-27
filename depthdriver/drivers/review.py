"""Pass/fail picture review with a vision-language model inside ComfyUI (the catalog's `review` workflow).

The checklist is a role in the game's ``style/checks.yaml`` (``game.checks``): each check is ``{id, fail_if}``,
optional checks per role live under ``optional``, and ``fix_library`` words the prompt fix for a failed id.
When the caller also passes the prompt that made the picture, each positive sentence must be visible and each
comma-separated negative tag must be absent; those become extra checks with ids ``p-...`` / ``n-...``.

A small model drops ids on a long list, so every ask is one check (an empty reply on a longer ask is split in
half). A check may name a ``region`` (``feet`` or ``thighs``) and the ask then sends that band of the figure.
The role's ``prepare`` (style/filters.yaml presets, see depthdriver.ops) makes filtered views too.

``ask`` is any ``(picture_path, text) -> reply_text`` callable, so the loop is testable without a model;
``comfy_asker`` builds the real one from the review workflow. A miss becomes a correction plan for auto-tune.

A check the reviewer never answers is not judged: it is named in the result's ``unjudged`` list, never
counted as a pass and never treated as a failure — the tune loop holds on it (see drivers/tune.py).
Only the ask itself returning no reply at all is an error: that is the review workflow failing,
not a check going unanswered.

The facing check is never asked blind: its comparator is the direction the view wants, which the
caller states in words (``facing=``). Without one it stands aside, named in the result's
``abstained`` list — never chargeable, so neither a pass, a failure, nor a hold.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Callable

from PIL import Image

from depthdriver.comfy.client import ComfyCancelled
from depthdriver.core.notproven import REVIEW_NOT_PROVEN, attach

Ask = Callable[[Path, str], str]


# One check per ask: a small model drops ids once the checklist is long.
BATCH = 1
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_SKIP = ("required and clearly visible:", "do not include ")
# Production notes in a generation prompt. They are not something the picture shows.
_NOTE = ("later piece", "later pieces", "later customization", "may stay", "may be present")



def role_spec(doc: dict, role: str) -> dict:

    spec = doc["roles"].get(role)
    if not isinstance(spec, dict):
        known = ", ".join(sorted(doc["roles"]))
        raise ValueError(f"unknown role {role!r}. Known roles: {known}")
    checks = spec.get("checks")
    if not isinstance(checks, list) or not checks:
        raise ValueError(f"role {role} has no checks")
    ids = [row.get("id") for row in checks]
    if any(not isinstance(i, str) or not i for i in ids) or len(ids) != len(set(ids)):
        raise ValueError(f"role {role} check ids must be unique strings")
    return spec

def extras_for_role(doc: dict, role: str, extra_ids: list[str] | None) -> list[str] | None:
    """Keep optional checks this role offers. A check that belongs to another view is skipped.

    An id that is not optional on any role is kept, so spec_for still rejects a typo.
    """
    if not extra_ids:
        return extra_ids
    optional = doc.get("optional") or {}
    if not isinstance(optional, dict):
        return list(extra_ids)
    offered_rows = optional.get(role) or []
    offered = {
        row.get("id") for row in offered_rows
        if isinstance(row, dict) and isinstance(row.get("id"), str)
    }
    known: set[str] = set()
    for rows in optional.values():
        if not isinstance(rows, list):
            continue
        for row in rows:
            if isinstance(row, dict) and isinstance(row.get("id"), str):
                known.add(row["id"])
    kept: list[str] = []
    for cid in extra_ids:
        if cid in offered or cid not in known:
            kept.append(cid)
    return kept


def spec_for(doc: dict, role: str, extra_ids: list[str] | None = None) -> dict:
    """Copy a role and append the optional checks this asset asked for. Unknown ids fail."""
    spec = role_spec(doc, role)
    if not extra_ids:
        return spec
    optional = doc.get("optional") or {}
    rows = optional.get(role) if isinstance(optional, dict) else None
    if not isinstance(rows, list):
        raise ValueError(f"role {role} has no optional checks")
    pool: dict[str, dict] = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"]:
            raise ValueError(f"role {role} optional check needs an id")
        pool[row["id"]] = row
    seen = {row["id"] for row in spec["checks"]}
    added = []
    for cid in extra_ids:
        if cid in seen:
            raise ValueError(f"check {cid} is already on {role}")
        row = pool.get(cid)
        if row is None:
            raise ValueError(f"role {role} has no optional check {cid}")
        added.append(row)
        seen.add(cid)
    out = dict(spec)
    out["checks"] = list(spec["checks"]) + added
    return out

def prompt_for(spec: dict) -> str:
    checks = spec["checks"]
    # One contract for both forms (issue #2152): the same opening, the same
    # reply schema, the same uncertainty line. Only the coverage and scope
    # lines scale with the check count — a long list is what the reply
    # drifts on, so the multi-check form says to include every id; the
    # single form, the one every production caller sends, answers one.
    # The schema charges no top-level verdict (issue #2149): no settler
    # reads one — kept_checks reads the checks list and the verdict is
    # recomputed from the per-check pass values — so the field is not
    # charged, and the line that taught the judge to compute it is gone.
    lines = [
        "Review this one image.",
        "Reply with one JSON object and no markdown.",
        '{"checks":[{"id":"...","pass":true|false,"reason":"..."}]}',
        "If you are unsure, set pass to false and say what you cannot see.",
    ]
    if len(checks) == 1:
        lines.append("Answer this one check. Judge only this check.")
    else:
        lines.append("Include every check id exactly once. Do not stop before the last id.")
        lines.append("Judge only the checks listed below.")
        lines.append("Checks:")
    for row in checks:
        lines.append(f"- {row['id']}: Fail if: {row['fail_if']}")
    # qwen3-vl-thinking recites about/allow until num_predict is gone and content stays empty.
    # Those notes stay on the role. The fail_if lines are the ask. /no_think leaves the JSON in content.
    lines.append("/no_think")
    return "\n".join(line for line in lines if line)


def _clear_run_outputs(client, item) -> None:
    """Clear one landed ask's own server-side outputs (issue #2916),
    through the client seam's clearing act where the client carries
    it. The ask's client is a structural seam — the real `Client`
    carries the act; a seam-shaped stand-in (a test's fake, a
    recording wrapper) may not, and its history items name no files
    on any disk in the first place. A clearing failure never fails
    the ask, on the funnel's own judgement: the reply is the ask's
    product, and a landed reply is not unmade by its housekeeping —
    the generation funnel, the path that makes the pile, is where
    the discipline's account stands on the record."""
    clear = getattr(client, "clear_outputs", None)
    if clear is None:
        return
    try:
        clear(item)
    except Exception:
        pass


def _kept(text: str) -> bool:
    lowered = text.lower()
    if not any(ch.isalpha() for ch in text):
        return False
    if any(note in lowered for note in _NOTE):
        return False
    return not any(lowered.startswith(prefix) for prefix in _SKIP)


def _sentences(prompt: str) -> list[str]:
    text = " ".join(prompt.split())
    if not text:
        return []
    return [part.strip() for part in _SENTENCE.split(text) if _kept(part.strip())]


def _tags(negative: str) -> list[str]:
    out = []
    for part in negative.split(","):
        part = " ".join(part.split())
        if _kept(part):
            out.append(part)
    return out


def _clause_id(kind: str, text: str) -> str:
    norm = " ".join(text.lower().split())
    digest = hashlib.sha256(norm.encode("utf-8")).hexdigest()[:8]
    return ("p-" if kind == "present" else "n-") + digest


def clauses_from(prompt: str, negative: str) -> list[dict]:
    """Positive sentences must show. Negative tags must not. Repeats collapse."""
    rows: list[dict] = []
    seen: set[str] = set()
    for kind, texts in (("present", _sentences(prompt)), ("absent", _tags(negative))):
        for text in texts:
            cid = _clause_id(kind, text)
            if cid in seen:
                continue
            seen.add(cid)
            rows.append({"id": cid, "kind": kind, "text": text})
    return rows


def batches_of(rows: list, size: int) -> list[list]:
    if size < 1:
        raise ValueError("batch size must be at least 1")
    if not rows:
        return []
    return [rows[i:i + size] for i in range(0, len(rows), size)]


def clause_checks(rows: list[dict]) -> list[dict]:
    out = []
    for row in rows:
        text = row["text"]
        if row["kind"] == "present":
            fail_if = f"This is missing or not clearly visible: {text}"
        elif row["kind"] == "absent":
            fail_if = f"This is visible: {text}"
        else:
            raise ValueError(f"clause kind must be present or absent, not {row['kind']!r}")
        out.append({"id": row["id"], "fail_if": fail_if})
    return out

def _emphasize(row: dict) -> tuple[str, str]:
    if not isinstance(row, dict):
        raise ValueError("prompt clause must be an object")
    text = row.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("prompt clause needs text")
    text = " ".join(text.split())
    kind = row.get("kind")
    if kind == "present":
        return (f"Required and clearly visible: {text}", "")
    if kind == "absent":
        return (f"Do not include {text.rstrip('.')}.", text)
    raise ValueError(f"clause kind must be present or absent, not {kind!r}")


def _merge_parts(parts: list[dict]) -> dict:
    checks: list[dict] = []
    failed: list[str] = []
    unjudged: list[str] = []
    for part in parts:
        checks.extend(part.get("checks") or [])
        for cid in part.get("failed") or []:
            if cid not in failed:
                failed.append(cid)
        for cid in part.get("unjudged") or []:
            if cid not in unjudged:
                unjudged.append(cid)
    # A judged failure decides its check; an unjudged reading of the same
    # check elsewhere does not soften it, so it leaves the unjudged list.
    unjudged = [cid for cid in unjudged if cid not in failed]
    out = {"verdict": "fail" if failed or unjudged else "pass", "checks": checks, "failed": failed}
    if unjudged:
        out["unjudged"] = unjudged
    return out


def assemble(role_parsed: dict, clauses: list[dict], parts: list[dict]) -> dict:
    """Join the role batches and the prompt batches. A shared id is an error."""
    role_ids = [row["id"] for row in role_parsed.get("checks") or []]
    overlap = [row["id"] for row in clauses if row["id"] in role_ids]
    if overlap:
        raise ValueError(f"prompt clause ids collide with role checks: {overlap}")
    merged = _merge_parts([role_parsed, *parts])
    merged["clauses"] = {row["id"]: {"kind": row["kind"], "text": row["text"]} for row in clauses}
    return merged

def _id_tokens(raw: str) -> list[str]:
    """An id's words, split the way the decorated-id repair compares them."""
    return [part for part in re.split(r"[^a-z0-9]+", raw.lower()) if part]


def _run_within(needle: list[str], haystack: list[str]) -> bool:
    """True when the needle's words appear as one unbroken run in the haystack."""
    if not needle or len(needle) > len(haystack):
        return False
    return any(haystack[start:start + len(needle)] == needle
               for start in range(len(haystack) - len(needle) + 1))


def kept_checks(text: str, expected: list[str]) -> dict[str, dict]:
    """Valid asked checks from one reply. /no_think is ignored. Any other extra id fails."""
    raw = text.strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.lower().startswith("json"):
            raw = raw[4:]
        raw = raw.strip()
    try:
        doc = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"review was not JSON: {exc}") from exc
    if not isinstance(doc, dict):
        raise ValueError("review JSON must be an object")
    rows = doc.get("checks")
    if not isinstance(rows, list):
        raise ValueError("review checks must be a list")
    by_id: dict[str, dict] = {}
    allowed = set(expected)
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str):
            raise ValueError("each check needs a string id")
        # /no_think is the reply-budget mark on the ask. The model echoes it as a check id.
        if row["id"] == "/no_think":
            continue
        if row["id"] in by_id:
            raise ValueError(f"duplicate check {row['id']}")
        if not isinstance(row.get("pass"), bool):
            raise ValueError(f"check {row['id']} pass must be true or false")
        reason = row.get("reason", "")
        if not isinstance(reason, str):
            raise ValueError(f"check {row['id']} reason must be a string")
        by_id[row["id"]] = {"id": row["id"], "pass": row["pass"], "reason": reason.strip()}
    # A model sometimes decorates the id it was given (background_magenta for the
    # magenta check, no_text_visible for no_text). Map a stray id onto the one
    # still-missing check whose words appear as one unbroken run in the stray's
    # words, when the mapping is unambiguous — the verdict and reason stay the
    # model's own; only the label is straightened. A stray that also names
    # another missing check in full, its words present even if scattered, is a
    # fused row rather than a decoration, and is left to refuse below.
    extra = [cid for cid in by_id if cid not in allowed]
    claimed: set[str] = set()
    for cid in list(extra):
        parts = _id_tokens(cid)
        missing = [e for e in expected if e not in by_id and e not in claimed]
        hits = [e for e in missing if _run_within(_id_tokens(e), parts)]
        fused = [e for e in missing if e not in hits and set(_id_tokens(e)) <= set(parts)]
        if len(hits) == 1 and not fused:
            row = by_id.pop(cid)
            row["id"] = hits[0]
            by_id[hits[0]] = row
            claimed.add(hits[0])
            extra.remove(cid)
    if extra:
        missing = [cid for cid in expected if cid not in by_id]
        raise ValueError(f"check ids missing={missing} extra={extra}")
    return by_id


def parse_review(text: str, expected: list[str]) -> dict:
    """Turn a model reply into a verdict. A missing or extra check fails closed."""
    by_id = kept_checks(text, expected)
    missing = [cid for cid in expected if cid not in by_id]
    if missing:
        raise ValueError(f"check ids missing={missing} extra=[]")
    ordered = [by_id[cid] for cid in expected]
    failed = [row["id"] for row in ordered if not row["pass"]]
    return {"verdict": "fail" if failed else "pass", "checks": ordered, "failed": failed}

def _json_in(text: str, key: str = "checks") -> str:
    """Return the last JSON object that carries key. Trailing words stay out. A fragment returns empty."""
    decoder = json.JSONDecoder()
    start = len(text)
    while True:
        found = text.rfind("{", 0, start)
        if found < 0:
            return ""
        try:
            obj, end = decoder.raw_decode(text[found:])
        except json.JSONDecodeError:
            start = found
            continue
        value = obj.get(key) if isinstance(obj, dict) else None
        if isinstance(value, (list, dict)):
            return text[found:found + end].strip()
        start = found


def reply_text(content: str | None, thinking: str | None, key: str = "checks") -> str:
    """The review JSON from a reply. Content wins. A think trace is used when content has none."""
    picked = _json_in(content or "", key)
    if picked:
        return picked
    return _json_in(thinking or "", key)

def _history_text(node_out: object) -> str:
    """Text a SaveText node wrote into the prompt history."""
    if not isinstance(node_out, dict):
        return ""
    text = node_out.get("text")
    if isinstance(text, str):
        return text
    if isinstance(text, list) and text and isinstance(text[0], str):
        return text[0]
    return ""

def _halves(ids: list[str]) -> tuple[list[str], list[str]]:
    """Split one ask that came back empty. A single id is not split."""
    mid = len(ids) // 2
    return ids[:mid], ids[mid:]


def _review_spec(ask: Ask, image: Path, spec: dict, label: str, log: Callable[[str], None] = print) -> dict:
    """Ask until every check in the spec has a verdict, or the replies give out.

    A reply that arrives but does not cover the checks it was asked — prose
    instead of the JSON, an empty checks list, an id that cannot be read —
    is asked once more; a check still uncovered after that is not judged:
    it comes back under ``unjudged``, never as a pass and never as a
    failure. Only the ask itself returning no reply text raises: that is
    the review workflow failing, not a check going unanswered."""
    expected = [row["id"] for row in spec["checks"]]
    by_row = {row["id"]: row for row in spec["checks"]}
    found: dict[str, dict] = {}
    queue: list[list[str]] = [list(expected)]
    retried: set[tuple[str, ...]] = set()
    asks = 0
    # A short reply can name one check and stop. An empty reply is split in half.
    while queue and asks < len(expected) * 2 + 2:
        pending = [cid for cid in queue.pop(0) if cid not in found]
        if not pending:
            continue
        asks += 1
        try:
            text = ask(image, prompt_for({"checks": [by_row[cid] for cid in pending]}))
            got = kept_checks(text, pending)
        except ComfyCancelled:
            raise  # a cancel is not an unusable reply: it ends the job as cancelled, never as a failed check
        except ValueError as exc:
            if "no review text" in str(exc):
                # The ask returned nothing at all. A longer ask is split; a
                # single unanswered ask is the asker's failure, not an
                # unjudged check.
                if len(pending) > 1:
                    left, right = _halves(pending)
                    log(f"{label} split {','.join(left)} | {','.join(right)}")
                    queue.insert(0, right)
                    queue.insert(0, left)
                    continue
                raise ValueError(f"{label} reply unusable ({exc})") from exc
            # A reply arrived but could not be read. Ask once more before
            # the uncovered checks are recorded as not judged.
            if tuple(pending) not in retried:
                retried.add(tuple(pending))
                log(f"{label} reply unusable, asking again: {exc}")
                queue.insert(0, pending)
                continue
            log(f"{label} reply unusable: {exc}")
            break
        added = [cid for cid in pending if cid in got]
        if not added:
            if len(pending) > 1:
                left, right = _halves(pending)
                log(f"{label} split {','.join(left)} | {','.join(right)}")
                queue.insert(0, right)
                queue.insert(0, left)
                continue
            if tuple(pending) not in retried:
                retried.add(tuple(pending))
                log(f"{label} reply missed {','.join(pending)}, asking again")
                queue.insert(0, pending)
                continue
            log(f"{label} reply missed {','.join(pending)}")
            break
        for cid in added:
            found[cid] = got[cid]
        rest = [cid for cid in pending if cid not in found]
        if rest:
            log(f"{label} still open: {','.join(rest)}")
            queue.insert(0, rest)
    missing = [cid for cid in expected if cid not in found]
    ordered = [found[cid] for cid in expected if cid in found]
    failed = [row["id"] for row in ordered if not row["pass"]]
    out = {"verdict": "fail" if failed or missing else "pass", "checks": ordered, "failed": failed}
    if missing:
        out["unjudged"] = missing
        log(f"{label} not judged: {','.join(missing)}")
    return out

# Height bands of the figure, matching the thigh and calf measures.
_BANDS = {
    "feet": (0.88, 1.0),
    "thighs": (0.62, 0.70),
}
_NAMED = {"feet": "feet", "thighs": "thighs"}


def region_of(check: dict) -> str | None:
    """The body region this one check names. Other checks use the full frame."""
    named = check.get("region")
    if isinstance(named, str) and named.strip():
        return named.strip()
    return _NAMED.get(str(check.get("id") or ""))


def crop_region(image: Image.Image, region: str) -> Image.Image:
    """Crop to the named band of the figure. The caller keeps the full frame."""
    band = _BANDS.get(region)
    if band is None:
        raise ValueError(f"unknown region {region}")
    from depthdriver.drivers import proportion

    mask, width, height = proportion._mask(image.convert("RGBA"))
    occupied = [y for y in range(height) if any(mask[y * width:(y + 1) * width])]
    if len(occupied) < 16:
        raise ValueError(f"{region} crop has no figure")
    top, bottom = occupied[0], occupied[-1]
    span = bottom - top + 1
    y0 = top + int(span * band[0])
    y1 = max(y0 + 1, min(height, top + int(span * band[1])))
    xs = [
        x
        for y in range(y0, y1)
        for x in range(width)
        if mask[y * width + x]
    ]
    if not xs:
        raise ValueError(f"{region} crop is empty")
    pad = 2
    x0 = max(0, min(xs) - pad)
    x1 = min(width, max(xs) + pad + 1)
    return image.crop((x0, y0, x1, y1))

def correction_plan(
    doc: dict,
    spec: dict,
    failed: list[str],
    clauses: dict | None = None,
    replace: dict | None = None,
) -> dict:
    """Decide how a failed locked-image review is fixed. No fix means hold, not a user handoff."""
    library = doc.get("fix_library") or {}
    flow = spec.get("flow")
    if flow not in ("prompt", "rebuild"):
        raise ValueError(f"role flow must be prompt or rebuild, not {flow!r}")
    if not failed:
        return {"action": "pass", "adds": [], "negatives": [], "failed": []}
    if flow == "rebuild":
        return {"action": "rebuild", "adds": [], "negatives": [], "failed": list(failed)}
    known = clauses or {}
    swapped = replace or {}
    missing = [cid for cid in failed if cid not in library and cid not in known and cid not in swapped]
    if missing:
        return {"action": "hold", "adds": [], "negatives": [], "failed": list(failed), "unfixed": missing}
    adds = []
    negatives = []
    for cid in failed:
        if cid in swapped:
            add, neg = str(swapped[cid]), ""
        elif cid in known:
            add, neg = _emphasize(known[cid])
        else:
            fix = library[cid]
            add = fix.get("add") or ""
            neg = fix.get("negative") or ""
        if add and add not in adds:
            adds.append(add)
        if neg and neg not in negatives:
            negatives.append(neg)
    return {"action": "prompt", "adds": adds, "negatives": negatives, "failed": list(failed)}


def _tag_keys(text: str) -> list[str]:
    keys = []
    for part in text.split(","):
        key = " ".join(part.split()).lower()
        if key:
            keys.append(key)
    return keys


def _whole_tags_hold(text: str, line: str) -> bool:
    """True when every comma-separated tag in line is already a whole tag.

    The match ignores case and spacing inside a tag. A shorter tag inside
    a longer one does not count (issue #1884).
    """
    wanted = _tag_keys(line)
    if not wanted:
        return True
    have = set(_tag_keys(text))
    return all(key in have for key in wanted)


def _whole_words_hold(text: str, line: str) -> bool:
    """True when line's words already occur in order as whole words.

    A word inside a longer word does not count (issue #1884). Letter case
    is ignored, and punctuation between words is not part of the match.
    """
    words = re.findall(r"\w+", line)
    if not words:
        return True
    pattern = r"(?<!\w)" + r"\W+".join(re.escape(word) for word in words) + r"(?!\w)"
    return re.search(pattern, text, flags=re.IGNORECASE) is not None


def _append_once(text: str, line: str, *, comma: bool) -> str:
    # Presence is a whole tag (comma form) or whole words (sentence form),
    # never a raw substring: a repair is not already there just because its
    # text sits inside a longer word or tag (issue #1884).
    held = _whole_tags_hold(text, line) if comma else _whole_words_hold(text, line)
    if held:
        return text
    if comma:
        return (text.rstrip(", ") + ", " + line).lstrip(", ")
    return (text.rstrip() + " " + line).strip()


def patch_prompt(prompt: str, negative: str, adds: list[str], negatives: list[str]) -> tuple[str, str]:
    """Append the plan's fixes once: sentences to the prompt, tags to the negative."""
    for line in adds:
        prompt = _append_once(prompt, line, comma=False)
    for bit in negatives:
        negative = _append_once(negative, bit, comma=True)
    return prompt, negative


def _safe(text: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in text)[:40] or "check"


def view_for(image: Path, check: dict, folder: Path) -> Path:
    """The picture one check sends: the named band of the figure, or the whole picture. The source is not changed."""
    region = region_of(check)
    if not region:
        return image
    folder.mkdir(parents=True, exist_ok=True)
    with Image.open(image) as im:
        crop = crop_region(im, region)
    out = folder / f"{image.stem}-{_safe(str(check.get('id') or 'check'))}.png"
    crop.save(out)
    return out


# The facing check is the one charge whose comparator is not in the
# picture: "the wrong way for this view" settles only against the
# direction this view wants, which never rides in the picture itself.
# The caller states it (review_image's `facing`, in words — see
# drivers/views.py's direction_for). Stated, the ask names it.
# Not stated, the check stands aside: named in the result's
# `abstained` list, never sent to a judge who would have to guess the
# comparator — an honest judge fails a correctly-facing picture under
# unsure-means-fail, and the manufactured fail derives a real
# regeneration (issue #2150). Abstained is not unjudged: the check was
# never chargeable, so it neither passes, fails, nor holds the tune loop.
FACING_CHECK = "facing"


def _facing_fail_if(direction: str) -> str:
    """The facing charge with its comparator named: the direction this
    view wants, in the caller's words."""
    return f"The subject is not {direction}, or which way it faces cannot be told."


def review_image(checks_doc: dict, image: Path, role: str, ask: Ask, *, extra: list[str] | None = None,
                 prompt: str | None = None, negative: str | None = None, views: list[Path] | None = None,
                 folder: Path | None = None, facing: str | None = None,
                 log: Callable[[str], None] = print) -> dict:
    """Review one picture against a role (plus optional checks and the prompt's own clauses).

    `views` are extra prepared pictures (filters); every role check is asked on the picture and on each view, and a
    check passes only when every picture passes it. `folder` holds region crops (default: next to the picture).

    `facing` states the direction this view wants the subject to face, in words ("facing the camera");
    it is the comparator the facing check charges against. Without it, a role's facing check stands aside
    and is named in the result's ``abstained`` list instead of being asked.

    A check no reply ever covers — on any of the pictures — is named in the result's ``unjudged`` list and
    keeps the verdict from being a pass; it is not a failure and drives no fix. A judged failure on any
    picture decides its check, even if another picture's ask went unanswered."""
    image = Path(image)
    if not image.is_file():
        raise ValueError(f"no image {image}")
    folder = Path(folder) if folder else image.parent / "views"
    spec = spec_for(checks_doc, role, extras_for_role(checks_doc, role, extra))
    pictures = [image, *[Path(v) for v in views or []]]
    sent: list[str] = []
    role_parts = []
    abstained: list[dict] = []
    rows = []
    for row in spec["checks"]:
        if row["id"] != FACING_CHECK:
            rows.append(row)
        elif facing:
            rows.append({**row, "fail_if": _facing_fail_if(facing)})
        else:
            abstained.append({"id": row["id"],
                              "reason": "no direction was stated for this view"})
    for row in rows:
        per_pic = []
        for pic in pictures:
            path = view_for(pic, row, folder)
            sent.append(str(path))
            per_pic.append(_review_spec(ask, path, {"checks": [row]}, f"check {row['id']}", log))
        failed = [r for part in per_pic for r in part["checks"] if not r["pass"]]
        judged = [part["checks"][0] for part in per_pic if part["checks"]]
        chosen = failed[0] if failed else (judged[0] if judged else None)
        part = {"checks": [chosen] if chosen else [], "failed": [row["id"]] if failed else []}
        if not failed and any(p.get("unjudged") for p in per_pic):
            part["unjudged"] = [row["id"]]
        role_parts.append(part)
    clauses = clauses_from(prompt or "", negative or "") if (prompt or negative) else []
    prompt_parts = []
    for group in batches_of(clauses, BATCH):
        batch = {"checks": clause_checks(group)}
        path = view_for(image, batch["checks"][0], folder)
        sent.append(str(path))
        prompt_parts.append(_review_spec(ask, path, batch, f"prompt check {group[0]['id']}", log))
    parsed = assemble(_merge_parts(role_parts), clauses, prompt_parts)
    parsed.update(image=str(image), sent=sent, role=role)
    if abstained:
        parsed["abstained"] = abstained
    # A passed checklist is not visual approval: say what it did not prove.
    return attach(parsed, REVIEW_NOT_PROVEN)


def comfy_asker(game, *, client=None, workflow: str | None = None, timeout: float = 480, key: str = "checks",
                cancelled: Callable[[], bool] | None = None) -> Ask:
    """The real ask: fill the catalog's review workflow (DD:image, DD:prompt) and read the text it saves.

    `cancelled` is a no-arg callable the wait polls: when it turns true the wait interrupts
    the run and raises `ComfyCancelled`, which is never retried like a failed ask."""
    from depthdriver.comfy import workflows as W
    from depthdriver.comfy.client import ComfyCancelled
    from depthdriver.drivers import run as runner

    if client is None:
        from depthdriver.comfy.client import Client
        from depthdriver.config.host import load_host
        client = Client.from_host(load_host(), game.wip)

    def ask(picture: Path, text: str) -> str:
        with Image.open(picture) as im:
            width, height = im.size
        name = client.upload(Path(picture))
        p = runner.plan(game, "review", type_id="review", step="review", images=[Path(picture)], prompt=text,
                        workflow=workflow, names={Path(picture): name},
                        set_widgets={"Crop": {"width": width, "height": height, "x": 0, "y": 0}})
        last: Exception | None = None
        for _attempt in (1, 2):
            try:
                item = client.wait(client.queue(W.strip_meta(p.api)), timeout, cancelled=cancelled)
            except ComfyCancelled:
                raise  # a cancel is not a failed ask: the wait already interrupted the run
            except ValueError as exc:
                last = exc
                continue
            outs = item.get("outputs") if isinstance(item, dict) else None
            outs = outs if isinstance(outs, dict) else {}
            title = {node.get("_meta", {}).get("title"): nid for nid, node in p.api.items()}
            content = _history_text(outs.get(title.get("DD:save"), {}))
            thinking = _history_text(outs.get(title.get("Thinking"), {}))
            got = reply_text(content, thinking, key) if key else (content or thinking)
            if got:
                # The ask's close (issue #2916): its reply was read
                # out of the history item itself, so nothing of the
                # run was fetched — the files it saved server-side
                # are residue, and the ask clears its own here, the
                # way the run funnel clears a generation run's.
                _clear_run_outputs(client, item)
                return got
            last = ValueError("review returned no review text")
        raise ValueError("review returned no review text") from last

    return ask


# ---- describe a reference picture ---------------------------------------------------------------
REFERENCE_PROMPT = (
    "Look at this picture. Reply with one JSON object and no other text. "
    "description is one sentence of what is shown. "
    "body is a list of short notes about the body, the pose, and the camera, "
    "or an empty list when none of these are shown. "
    "traits is a list of short notes about visible clothes, hair, or features, "
    "or an empty list when none are shown."
)


def read_reference_reply(text: str) -> dict:
    """{description, body, traits} from a reply (the last JSON object that has them). A fragment raises."""
    decoder = json.JSONDecoder()
    start = len(text or "")
    while True:
        found = (text or "").rfind("{", 0, start)
        if found < 0:
            raise ValueError("reference returned no description")
        try:
            obj, _end = decoder.raw_decode(text[found:])
        except json.JSONDecodeError:
            start = found
            continue
        if isinstance(obj, dict):
            description = obj.get("description")
            body = obj.get("body", [])
            traits = obj.get("traits", [])
            notes = body + traits if isinstance(body, list) and isinstance(traits, list) else None
            if isinstance(description, str) and description.strip() and notes is not None and all(isinstance(n, str) for n in notes):
                return {"description": description.strip(), "body": body, "traits": traits}
        start = found


def describe(ask: Ask, image: Path) -> dict:
    """Ask the review model what a reference picture shows (two tries)."""
    last: Exception | None = None
    for _attempt in (1, 2):
        try:
            return read_reference_reply(ask(Path(image), REFERENCE_PROMPT))
        except ComfyCancelled:
            raise  # a cancel is not a failed description: it ends the job as cancelled
        except ValueError as exc:
            last = exc
    raise ValueError("reference returned no description") from last
