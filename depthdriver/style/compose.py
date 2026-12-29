"""Compose what a workflow is filled with: style lock + type style + step recipe + subject fields + adjust text.

Order (docs/CONFIG.md): ``[style].prompt``, then ``[style.types.<type>]`` (extended or replaced), then the
recipe prompt, then the subject's own words, then the adjust-panel text. Negatives combine the same way.
Workflow prompt nodes are saved empty, so this is the only place prompt text comes from.

The subject's own words are the step's declared prose fields — the fields the type declares with
kind ``long`` or ``text``, in declared order — plus any words a caller put in the fields dict
under a key the step does not declare at all (the studio's view runs add the view's `shows`
text that way, and it is the caller's to speak). What never speaks is a field the step declares
as data — a choice, a count, a pick, a table: data is consumed by the machinery as values, and
composing it raw put the animation step's ``directions`` choice at the end of its prompt as a
bare "1" (issue #1020). A type that wants a setting spoken declares a prose field for it — the
character type's animation step does exactly that with its "Prompt for every clip" long field.

One exception, declared by the recipe itself: a recipe carrying ``lock: false`` composes without the
style layer — its ask stands with only the subject's own words and the adjust text behind it, and its
own negative alone. That is for a step whose ask fills the whole frame (a seamless material), which
the lock's subject demand contradicts word for word.

The subject's own scoping (issue #2390): the staging a type layer and a recipe carry is written for
the type's usual subject — one prop, centered, on a plate — and a subject whose ask is not that shape
had no declaration it could make, so composition joined the staging and the contradicting ask
together and a reader (or nobody, on the sampler route) resolved it downstream. The subject's step
record can now declare its shape, in two reserved data keys that composition reads and never speaks:

- ``framing: full`` — the ask fills the whole frame. The type style layer stands down and the
  recipe's prompt stands down; the pack and game style words stay (they are the game's art style,
  not staging), and the subject's own words carry the ask. The shared `framing` field preset
  (catalog/fields.yaml) is how a type offers the declaration; composition reads the value from the
  step's fields whether the type declared the field or the subject's author wrote it directly.
- ``negative_drop: [...]`` — the views rows' declared-drop form at subject grain: named entries of
  the composed negative are removed (a wordmark subject drops `text` and `letters`), the rest of
  the avoid-list standing.

A subject that declares neither composes exactly as before. When a declaration fires, the result
carries a ``scoped`` record — what stood down, what was dropped, what was named but absent — and
the run plan carries it beside the prompt, so a scoped composition is never a silent one.

The subject's view stands down the recipe's (issue #2493): a recipe's staging names the type's
usual view — the enemy description recipe's front view is a design sheet's — while the subject's
own words may name the view the delivery needs, and joined as written the packet carried both for
a hand to resolve. When the subject's spoken words name a view the recipe's prompt names a
different one, the recipe's view phrase stands down and the subject's view rides in its own
words; the swap stands on the ``scoped`` record. A caller's own prompt is the caller's ask, not
the recipe's staging, and stands either way.

The composed negative is kept at entry grain (issue #2574). The lock's negative and the recipe's
are deduped against each other entry by entry — first occurrence wins, in its own words and
place — where whole-part joining accreted duplicates across the tiers and fused the seam's two
entries into one. And a recipe negative entry that names a register the lock does not use is
named on the result under ``cross_register``: the registers are the style packs (their labels,
ids and prompt phrases are the terms that name them, `style/packs.py`), the lock uses the pack
`style_for` names and whatever registers its own words speak, and any other pack's term standing
in the recipe's negative is a carry-over from another register's declaration. The terms stand —
the lock's own negative may argue against another register on purpose — the naming is the
record, so a cross-register composition is never a silent one either.

Duplicated material inside one composed string is named on the result under ``duplicated``
(issue #2777): an entry standing more than once in the string, and a block of entries
repeating as a block, read on the same entry grammar (`duplicated_entries`). Composition's
own negative is deduped at entry grain by construction, so the accretion this names enters
downstream of composition — a packet assembled from the composed text, a derivation's
additions joined whole — or inside a single authored part, and until this check only a
reader's eye caught it (Attempt 5's leg-1 packets all carried the same eight-term block
twice in one negative). The check counts and names only: the text stands exactly as
composed, and the naming is the record, so a duplicated packet is never a silent one either.
"""
from __future__ import annotations

import re
from pathlib import Path

from depthdriver.style import packs as packs_mod

PICTURE_KINDS = ("edit", "still", "multi-ref-still", "inpaint", "wang-tile", "frames", "video")

# A tag-pool name in a recipe prompt (docs/design/game-data.md): `{tags}` for the whole
# pool, `{tags: <relation>}` for one relation's part of it. Any other `{...}` name in a
# recipe is the game's own words and is left exactly as written.
TAG_REF = re.compile(r"\{\s*tags\s*(?::\s*([a-z0-9][a-z0-9_-]*)\s*)?\}")


def tag_refs(text: object) -> list[str | None]:
    """The tag-pool names a text uses, in order: None for `{tags}`, else the relation name."""
    return [m.group(1) for m in TAG_REF.finditer(str(text or ""))]


def expand_tags(text: object, pool: list[dict] | None, known_rels: set[str] | None = None) -> str:
    """One prompt text with its tag-pool names filled in from `pool` (tag_pool entries).

    `{tags}` becomes the whole pool and `{tags: <relation>}` only the entries that came
    through that relation, each pool in order, joined with commas; an empty part becomes
    nothing. A relation the game declares nowhere (when `known_rels` is given) is refused
    in plain words — a spelling mistake, not an empty pool. With no pool (a run with no
    subject) every name becomes nothing."""
    entries = pool or []

    def fill(match: re.Match) -> str:
        rel = match.group(1)
        if rel is not None and known_rels is not None and rel not in known_rels:
            raise ValueError(f"this prompt names tags from a relation called {rel!r}, "
                             f"but the game has no relation with that name")
        picked = entries if rel is None else [e for e in entries if e.get("rel") == rel]
        return ", ".join(str(e["tag"]) for e in picked)

    return TAG_REF.sub(fill, str(text or ""))


def _join(*parts: object) -> str:
    out: list[str] = []
    for part in parts:
        text = " ".join(str(part or "").split())
        if text and text not in out:
            out.append(text)
    return " ".join(out)


def subject_words(fields: dict | None, keys: list[str] | None = None) -> str:
    """The subject's own words for the prompt: the named long-text fields, in order (default: every non-empty string)."""
    fields = fields or {}
    keys = keys if keys is not None else [k for k, v in fields.items() if isinstance(v, str)]
    return _join(*(fields.get(k) for k in keys if isinstance(fields.get(k), str)))


# The views a staging text can name (issue #2493): the phrases a recipe or a
# subject's own words use to say which way the subject faces the reader.
VIEW_PHRASES = ("three-quarter view", "three quarter view", "front view", "side view",
                "back view", "rear view", "top-down view", "top down view", "profile view")


def named_view(text: object) -> str | None:
    """The view a text names, as the phrase stands in VIEW_PHRASES, or None."""
    low = str(text or "").lower()
    for phrase in VIEW_PHRASES:
        if phrase in low:
            return phrase
    return None


def _drop_phrase(text: str, phrase: str) -> str:
    """One text with a named phrase removed and the punctuation tidied: the gap
    it leaves closes up, and a doubled comma or a comma before a full stop goes
    with it."""
    i = text.lower().find(phrase)
    if i < 0:
        return text
    cut = text[:i] + text[i + len(phrase):]
    cut = re.sub(r"\s+", " ", cut)
    cut = re.sub(r",\s*,", ",", cut)
    cut = re.sub(r"\s+,", ",", cut)
    cut = re.sub(r",\s*\.", ".", cut)
    cut = re.sub(r"^\s*,\s*", "", cut)
    return cut.strip()


# The field kinds that are prose — words a person wrote for a model to read.
# Every other kind (choice, multi, bool, number, table, group, subject, ...)
# is data: settings and picks the machinery consumes as values, never as text.
PROSE_KINDS = ("long", "text")
SOUND_FIELDS = ("music", "voice")

# The subject-scoping keys (issue #2390, see the module note): reserved names in a
# step's fields that composition reads as declarations and never speaks, however
# they are stored — a `framing` written as a bare string would otherwise ride into
# the prompt as a caller's own words under the fallback below.
SCOPING_KEYS = ("framing", "negative_drop")


def scoping(fields: dict | None) -> tuple[bool, list[str]]:
    """The subject's scoping declarations in one step's fields: (fills the frame, negative drops).

    `framing` fires only on the value `full` — `plate`, the default, is the standing
    composition stated explicitly. `negative_drop` names whole entries of the composed
    negative, as a list or one comma-joined string. Anything else in either key is
    the game's own data and is left to it."""
    fields = fields or {}
    framing = fields.get("framing")
    full = isinstance(framing, str) and framing.strip().lower() == "full"
    raw = fields.get("negative_drop")
    if isinstance(raw, str):
        raw = raw.split(",")
    drops = [str(d).strip() for d in raw if str(d).strip()] if isinstance(raw, (list, tuple)) else []
    return full, drops


def _entries(text: object) -> list[str]:
    """A negative's entries: its comma-separated parts, stripped, the empties dropped.

    The one entry grammar every negative read in this module judges by."""
    return [part.strip() for part in str(text or "").split(",") if part.strip()]


def dedupe_negative(*parts: object) -> str:
    """The parts' entries as one negative, duplicates removed (issue #2574).

    Entries are matched whole and case-insensitively; the first occurrence
    wins, in its own words and place. The parts are read entry by entry and
    joined with ", " — joining the parts whole first would fuse the seam's
    two entries into one phantom entry and bury the duplicates inside it."""
    seen: set[str] = set()
    out: list[str] = []
    for part in parts:
        for entry in _entries(part):
            if entry.lower() not in seen:
                seen.add(entry.lower())
                out.append(entry)
    return ", ".join(out)


def _repeated_blocks(keys: list[str]) -> list[tuple[int, tuple[str, ...]]]:
    """The maximal blocks of entries that stand more than once in `keys`:
    (first position, block) pairs in first-position order.

    At each position the longest run that stands again later is the
    candidate; a candidate that stands inside a longer one is dropped —
    the longest naming carries its parts. A block of one entry is a
    repeated term, not a block, and is not named here."""
    found: dict[tuple[str, ...], int] = {}
    for i in range(len(keys)):
        best = 0
        for j in range(i + 1, len(keys)):
            run = 0
            while j + run < len(keys) and keys[i + run] == keys[j + run]:
                run += 1
            best = max(best, run)
        if best >= 2:
            found.setdefault(tuple(keys[i:i + best]), i)
    blocks = [(at, block) for block, at in found.items()
              if not any(block != other and block == other[k:k + len(block)]
                         for other in found for k in range(len(other) - len(block) + 1))]
    return sorted(blocks, key=lambda pair: (pair[0], -len(pair[1])))


def duplicated_entries(text: object) -> dict:
    """The duplicated material in one composed string (issue #2777).

    Read on the entry grammar (`_entries`): ``terms`` names each entry
    that stands more than once — the entry as first written, and its
    count — and ``blocks`` each maximal run of two or more entries that
    repeats as a block, with the count of its standings. Matching is
    whole-entry and case-insensitive, the grammar every negative read
    in this module judges by. An empty dict when nothing repeats. The
    check counts and names only; the string is never altered by it."""
    entries = _entries(text)
    keys = [entry.lower() for entry in entries]
    counts: dict[str, int] = {}
    for key in keys:
        counts[key] = counts.get(key, 0) + 1
    terms: list[dict] = []
    named: set[str] = set()
    for entry, key in zip(entries, keys):
        if counts[key] > 1 and key not in named:
            named.add(key)
            terms.append({"entry": entry, "count": counts[key]})
    blocks: list[dict] = []
    for at, block in _repeated_blocks(keys):
        standings = sum(1 for p in range(len(keys) - len(block) + 1)
                        if tuple(keys[p:p + len(block)]) == block)
        blocks.append({"entries": entries[at:at + len(block)], "count": standings})
    found: dict[str, list] = {}
    if terms:
        found["terms"] = terms
    if blocks:
        found["blocks"] = blocks
    return found


def cross_register_entries(game, avoid: object, words: dict) -> list[dict]:
    """The recipe negative's entries that name a register the lock does not use (issue #2574).

    One record per such entry — the entry as written, and the register it
    belongs to, by the pack's label. A register is a style pack, and its
    terms are the pack's own declarations (`packs.register_terms`). The
    lock uses the pack `style_for` names, and a register whose term the
    lock's own words (its prompt or its negative) already speak is the
    lock's own vocabulary, not a carry-over. A game with no root names no
    registers and reads as none."""
    root = getattr(game, "root", None)
    if root is None:
        return []
    used = (words.get("pack") or {}).get("id")
    lock_text = " ".join(str(words.get(key) or "") for key in ("prompt", "negative")).lower()
    out: list[dict] = []
    for entry in _entries(avoid):
        low = entry.lower()
        for pack in packs_mod.pack_records(root):
            if pack.get("id") == used:
                continue
            if any(term in low and term not in lock_text
                   for term in packs_mod.register_terms(pack)):
                out.append({"entry": entry,
                            "register": pack.get("label") or pack.get("id") or ""})
                break
    return out


def drop_negative_entries(negative: str, drops: list[str]) -> tuple[str, list[str], list[str]]:
    """One composed negative with the named entries removed: (kept, dropped, named-but-absent).

    Entries are the negative's comma-separated parts, matched whole and case-insensitively —
    the views rows' `negative_drop` form (drivers/views.py). A named entry that is not in
    the negative is reported, not swallowed: a drop that matches nothing is a fact the
    record should carry."""
    wanted = {d.lower() for d in drops}
    kept: list[str] = []
    dropped: list[str] = []
    for entry in _entries(negative):
        (dropped if entry.lower() in wanted else kept).append(entry)
    absent = [d for d in drops if d.lower() not in {e.lower() for e in dropped}]
    return ", ".join(kept), dropped, absent


def spoken_keys(game, type_id: str, step: str, fields: dict | None) -> list[str] | None:
    """The field keys compose speaks as the subject's own words for one step.

    The step's declared prose fields (kind `long` or `text`), in the order the type
    declares them, then any string a caller put in `fields` under a key the step
    does not declare — a caller's own words for this run, which are the caller's
    to speak. A field the step declares as data (any other kind) is never spoken,
    however it is stored: a choice stored as the string "1" is a value for the
    machinery, not prose (issue #1020).

    None when the game declares no such step — a caller composing for a step no
    type declares (the review driver's synthetic step is one) keeps the standing
    fallback of every string field."""
    try:
        spec = game.step_spec(type_id, step)
    except (KeyError, TypeError, AttributeError):
        return None
    declared = {f["key"]: f.get("kind") for f in spec.get("fields") or []
                if isinstance(f, dict) and f.get("key")}
    keys = [key for key, kind in declared.items() if kind in PROSE_KINDS]
    keys += [key for key, value in (fields or {}).items()
             if key not in declared and key not in SCOPING_KEYS and isinstance(value, str)]
    if "subject.description" in keys:
        # The description carried from an earlier step leads (#3071).
        keys.remove("subject.description")
        keys.insert(0, "subject.description")
    return keys


def compose(game, type_id: str, step: str, *, kind: str = "still", fields: dict | None = None,
            field_keys: list[str] | None = None, adjust: str = "", prompt: str | None = None,
            negative: str | None = None, use_refs: bool | None = None,
            tags_pool: list[dict] | None = None, known_rels: set[str] | None = None,
            family: str | None = None) -> dict:
    """{prompt, negative, refs, palette, model, role, loras} for one run.

    `prompt` / `negative` replace the recipe text (the adjust panel's "write my own"), never the style lock.
    Reference pictures from the style lock attach to the picture kinds by default, so a project's
    established look carries from one run to the next; a ``[style].apply_refs_to`` list, when the
    project declares one, names the kinds instead; `use_refs` says otherwise (More settings). `loras` is the style lock's LoRA list, in order: the run
    path fills a workflow's LoRA slots (DD:lora, DD:lora2, ...) from the run's whole list in order
    (the pack setup's stack stands in it, ahead of the lock's — drivers/run.py's pack tier). The subject tier
    (issue #1013, piece C) is not composed here: the run path heads the composed list with the
    subject record's own `lora` entry itself (data/lora.py's `head_subject_lora`, applied in
    drivers/run.py), so this list is the lock's alone.

    `field_keys` names which of `fields` are spoken as the subject's own words; the default
    (None) speaks the step's declared prose fields and any caller-added words, never its
    declared data fields (see `spoken_keys`).

    A recipe declaring `lock: false` stands its ask without the style layer (see the module note): no
    lock prompt in front, no lock negative, no lock reference pictures. The palette and the LoRAs still
    come from the style — they are the game's look machinery, not subject words, the same split the
    run driver's solo makes (drivers/run.py).

    The subject's own scoping declarations in `fields` (see the module note, issue #2390) scope the
    staging to the subject: `framing: full` stands the type style layer and the recipe's prompt
    down — a `prompt` a caller wrote for this run is the caller's own ask, not the recipe's
    staging, and stands — and `negative_drop` removes named entries from the composed negative.
    When either fires, the result carries a `scoped` record of what stood down and what dropped.

    The composed negative is deduped at entry grain across the lock and the recipe (issue
    #2574), and when the lock stands, a recipe entry naming a register the lock does not use
    is carried on the result as a `cross_register` record — the entry and the register it
    belongs to (see the module note). With the style layer stood down (`lock: false`) there
    is no lock in the packet for a term to be cross against, and no record stands.

    Duplicated material in the composed text — an entry standing more than once, a block
    of entries repeating as a block — is carried on the result as a `duplicated` record,
    per field (issue #2777, see the module note): the repeated terms and blocks, named.
    The text itself is never altered by the naming.

    Tag-pool names (`{tags}`, `{tags: <relation>}`) in the recipe text — or in a `prompt` /
    `negative` written in its place — are filled in from `tags_pool` (the subject's pool, as
    `data.tag_pool` returns it); the style lock's prompt and the subject's own words are not
    recipes and are never expanded.

    `family` is the model family that draws the run. A family with fitted starter prompts
    (style/model_prompts.py, issue #3050) gets the subject's words first and those prompts in
    place of the starter texts the project left as shipped, named under `fitted`. A caller's
    own `prompt` composes as before."""
    style = game.style_for(type_id)
    recipe = game.recipe(type_id, step) or {}
    if field_keys is None:
        field_keys = spoken_keys(game, type_id, step, fields)
        if field_keys and kind in PICTURE_KINDS:
            # A sound field says nothing a picture can show (#3071).
            field_keys = [k for k in field_keys if k not in SOUND_FIELDS]
    full, drops = scoping(fields)
    # The recipe's own declaration that its ask stands without the style lock
    # (issue #628, the smoke prompt audit — the #572 family): the tile, Wang
    # and biome-material asks demand a material filling the whole frame, no
    # objects, and the lock in front of them demands "one clear subject,
    # clean readable silhouette" — a subject the ask forbids. The workflow
    # texture cases shed the same lock by travelling solo (#623); an action
    # run's ask lives in its step's recipe rather than in a case definition,
    # so the recipe is where the declaration belongs. Only the lock's words
    # and pictures stand down; the ask keeps its own negative, and the
    # palette and LoRAs still apply.
    locked = recipe.get("lock") is not False
    # The subject's framing declaration (issue #2390): the same stand-down one
    # layer down, declared by the subject the staging contradicts. The type
    # layer is staging for the type's usual subject; the pack and game words
    # are the game's art style and stay. Refs, palette and LoRAs still read
    # the full style — they are look machinery, not staging words.
    words = game.style_for(type_id, include_type=False) if full else style
    fitted = None
    if family and prompt is None and locked:
        from depthdriver.style import model_prompts

        fitted = model_prompts.fit(game, family, type_id, step, words, recipe, include_type=not full)
    body = "" if full and prompt is None else expand_tags(
        prompt if prompt is not None else fitted["recipe"] if fitted else recipe.get("prompt"),
        tags_pool, known_rels)
    # The subject's view stands down the recipe's (issue #2493, see the module
    # note): only the recipe's own text is staging — a caller's prompt given
    # for this run is the caller's ask and stands.
    view_swap = None
    if prompt is None and body:
        recipe_view = named_view(body)
        subject_view = named_view(subject_words(fields, field_keys))
        if recipe_view and subject_view and recipe_view.replace("-", " ") != subject_view.replace("-", " "):
            body = _drop_phrase(body, recipe_view)
            view_swap = {"recipe": recipe_view, "subject": subject_view}
    avoid = expand_tags(negative if negative is not None else recipe.get("negative"), tags_pool, known_rels)
    negative = dedupe_negative(words.get("negative") if locked else "", avoid)
    cross = cross_register_entries(game, avoid, words) if locked else []
    dropped: list[str] = []
    absent: list[str] = []
    if drops:
        negative, dropped, absent = drop_negative_entries(negative, drops)
    declared_refs = style.get("apply_refs_to")
    if use_refs is not None:
        refs_on = use_refs
    elif declared_refs is not None:
        refs_on = kind in declared_refs
    else:
        # Undeclared: the lock's references seed every picture kind, the
        # route's own cure for look drift between runs (issue #1816) — a
        # project narrows it by declaring the list.
        refs_on = kind in PICTURE_KINDS
    refs_on = refs_on if locked else False
    refs = [str((game.content / r).resolve()) if not Path(r).is_absolute() else r for r in style.get("refs") or []] if refs_on else []
    subject = subject_words(fields, field_keys)
    if fitted:
        text = _join(subject.rstrip(".") + "." if subject else "", fitted["style"], body, adjust)
    else:
        text = _join(words.get("prompt") if locked else "", body, subject, adjust)
    out = {
        "prompt": text,
        "negative": negative,
        "refs": refs,
        "palette": style.get("palette") or "",
        "model": recipe.get("model"),
        "role": recipe.get("role"),
        "loras": style.get("loras") or [],
    }
    if full or drops or view_swap:
        scoped: dict[str, object] = {}
        if full:
            stood_down = (["type style"] if locked else []) + (["recipe prompt"] if prompt is None else [])
            scoped.update({"framing": "full", "stood_down": stood_down})
        if drops:
            scoped.update({"negative_dropped": dropped, "negative_drop_absent": absent})
        if view_swap:
            scoped.update({"view": view_swap})
        out["scoped"] = scoped
    if fitted:
        out["fitted"] = {"family": fitted["family"], "order": "subject first", "swapped": fitted["swapped"]}
    if cross:
        out["cross_register"] = cross
    duplicated: dict[str, dict] = {}
    for field in ("prompt", "negative"):
        found = duplicated_entries(out[field])
        if found:
            duplicated[field] = found
    if duplicated:
        out["duplicated"] = duplicated
    return out
