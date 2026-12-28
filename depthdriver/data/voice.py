"""A subject's voice: its references, its Situations, and its profile.

The voice block (`voice` on the subject record) is the reference pool's
parallel for sound (issue #1586, voice slice 4; the design's §1.2). A
voice reference is a span of ingested audio — cited the family's one
way, `audio-id@MM:SS-MM:SS` — seated in a named slot of a family:
`enrolment` (the audio the voice IS, the profile's basis),
`performance` (the voice in use), or `reference` (a voice it is
measured or directed against). The semantics are the pool's own
(#1100), carried over whole rather than reinvented:

- A slot holds exactly one **current** entry. Seating a reference in
  an occupied slot marks the previous occupant **superseded** — kept,
  dated, with the writer and the replacing citation named — and a
  superseded entry is history: queryable, never fed. Seating a
  superseded reference again makes it current.
- A **voice design change** — the subject's design prose rewritten
  (the data layer mirrors its prose note here), an enrolment reference
  superseded (the voice's basis moving under it), or a recast recorded
  by hand — is appended to the block's `design_changes`, stamps every
  other current voice reference as predating it, and drops a confirmed
  profile back to `proposed`: a recast can never silently inherit the
  old voice's passes.
- The **profile** is the measurable identity of the voice: the
  centroid and scatter the embedding step builds from the enrolment
  references (depthdriver.voice_embed.build_profile), with the
  embedder that produced them named. One current profile per subject;
  building a new one supersedes the old into `profile_history` with
  its stamp, and a profile stands `proposed` until a person confirms
  it (#1064's enrolment rule) — a proposed profile may be measured
  against, but it grounds no attribution.
- The block's **Situations** (`ref_rules`, the pool's shape) name the
  references a matching run is fed: when a step, a kind of run, or a
  workflow matches, the run is fed the named families or slots of the
  block, current entries only, in order.

The audio itself is never copied here: a voice reference cites an
audio record the store already holds with provenance, and the span is
judged against that record when the reference is seated.
"""
from __future__ import annotations

from depthdriver.config.host import who
from depthdriver.config.load import Game
from depthdriver.core.store import Store, empty_voice
from depthdriver.grammar import citation, now, parse_citation

FAMILIES = ("enrolment", "performance", "reference")
SOURCES = ("provided", "generated", "kept", "external")
WHEN_KEYS = ("step", "kind", "workflow")

# The subject's soft dirty flag for a design change is the pool's own
# (data.refs.DESIGN_DIRTY_REASON): one flag per subject, refreshed to
# the latest change's stamp by whichever block's change raised it.
DESIGN_DIRTY_REASON = "design changed"

# The family whose supersession moves the voice's basis: the enrolment
# references are what the profile is built from, the way the pool's
# identity family is what the subject is drawn from.
BASIS_FAMILY = "enrolment"


# ---- the record's block ---------------------------------------------------------

def _doc(store: Store, type_id: str, subject_id: str) -> dict:
    """One record, with get()'s refusals (this module cannot import the
    data package it belongs to, so the lines live here too)."""
    if type_id not in store.game.types:
        raise ValueError(f"unknown type {type_id!r}")
    doc = store.load(subject_id)
    if doc["type"] != type_id:
        raise ValueError(f"{subject_id} is a {doc['type']}, not a {type_id}")
    return doc


def _voice_of(doc: dict) -> dict:
    """The record's voice block; Store validation fills it on load, so a
    plain dict is always here — the fallback is for records read raw."""
    voice = doc.get("voice")
    if not isinstance(voice, dict):
        voice = doc["voice"] = empty_voice()
    for key in ("refs", "ref_rules", "design_changes", "profile_history"):
        if not isinstance(voice.get(key), list):
            voice[key] = []
    if "profile" not in voice:
        voice["profile"] = None
    return voice


def _by_name(by: str | None) -> str:
    """Who is writing, by the pool's rule: the caller's name, else the host's."""
    return (by or "").strip() or who()


def _sign(doc: dict, by: str | None) -> None:
    """Record who wrote, from --by or the host file's [me] name; skip when unknown."""
    name = _by_name(by)
    if name:
        doc["updated_by"] = name


def is_current(entry: dict) -> bool:
    """A voice reference a run may be fed: one no newer entry has superseded."""
    return not entry.get("superseded")


def citation_of(entry: dict) -> str:
    """One voice reference's citation, at the audio family's precision."""
    span = entry.get("span") or {}
    return citation(str(entry.get("audio") or ""),
                          float(span.get("start") or 0.0),
                          float(span.get("end") or 0.0))


def current_refs(doc: dict) -> list[dict]:
    """The block's current voice references, in record order."""
    return [e for e in _voice_of(doc)["refs"] if is_current(e)]


# ---- seating: the #1100 slot rule -------------------------------------------------

def _seat(doc: dict, entry: dict, by: str | None) -> list[dict]:
    """Seat an entry in its slot: the slot's other current entries are
    marked superseded — the stamp, the writer, and this entry's
    citation as what replaced them. Returns the entries superseded.
    The seated entry's own marks are cleared: being seated is the word
    that this reference is the slot's now, so a reference deliberately
    placed back into a slot is current again, whatever it predates."""
    family, slot = entry.get("family"), entry.get("slot")
    if not family or not slot:
        return []
    entry.pop("superseded", None)
    entry.pop("predates_design", None)
    stamp = now()
    name = _by_name(by)
    out: list[dict] = []
    for other in _voice_of(doc)["refs"]:
        if other is entry or not is_current(other):
            continue
        if other.get("family") == family and other.get("slot") == slot:
            mark: dict = {"at": stamp, "replaced_by": citation_of(entry)}
            if name:
                mark["by"] = name
            other["superseded"] = mark
            out.append(other)
    return out


def _seat_and_note(doc: dict, entry: dict, by: str | None) -> list[dict]:
    """Seat an entry and note the design change when the seating retires
    an enrolment reference: the seat-and-note every seating verb shares.
    Returns the entries superseded, the way `_seat` does."""
    displaced = _seat(doc, entry, by)
    if entry.get("family") == BASIS_FAMILY and displaced:
        note_voice_design_change(
            doc, "refs",
            f"the enrolment/{entry.get('slot')} voice reference was superseded",
            by, cause=entry)
    return displaced


# ---- design changes ---------------------------------------------------------------

def note_voice_design_change(doc: dict, what: str, detail: str,
                             by: str | None = None,
                             cause: dict | None = None) -> dict | None:
    """Record a voice design change on a record being written (the
    caller saves).

    Appends the change to voice.design_changes, stamps every other
    current voice reference as predating it (the entry that caused the
    change — the new enrolment reference — is of the new design and is
    not stamped; superseded entries are history already), drops a
    confirmed profile back to `proposed`, and raises the subject's soft
    "design changed" flag with the change's stamp, the way the pool's
    note does. `what` is "prose", "refs" or "recast"; `detail` names
    what moved, in words. Returns the change row.

    A subject with no voice references and no profile has no voice
    design to move: the note records nothing and returns None, so the
    data layer can mirror its prose notes here unconditionally.
    """
    voice = _voice_of(doc)
    if not voice["refs"] and voice.get("profile") is None:
        return None
    stamp = now()
    name = _by_name(by)
    change: dict = {"at": stamp, "what": what, "detail": detail}
    if name:
        change["by"] = name
    voice["design_changes"].append(change)
    for entry in voice["refs"]:
        if entry is cause or not is_current(entry):
            continue
        entry["predates_design"] = stamp
    profile = voice.get("profile")
    if profile is not None and profile.get("state") == "confirmed":
        profile["state"] = "proposed"
        profile.pop("confirmed_by", None)
        profile.pop("confirmed_at", None)
    dirty = doc.setdefault("dirty", {"hard": [], "soft": []})
    for flag in dirty["soft"]:
        if flag.get("reason") == DESIGN_DIRTY_REASON and flag.get("source") == doc["id"]:
            flag["at"] = stamp
            break
    else:
        dirty["soft"].append({"reason": DESIGN_DIRTY_REASON,
                              "source": doc["id"], "at": stamp})
    return change


# ---- the verbs: seating references --------------------------------------------------

def seat_voice_ref(store: Store, type_id: str, subject_id: str, citation: str,
                   span: dict, family: str | None = None, slot: str | None = None,
                   source_kind: str = "provided", provenance: str | None = None,
                   by: str | None = None) -> dict:
    """Seat one voice reference on a subject: a span of ingested audio,
    cited `audio-id@MM:SS-MM:SS`, placed in a family slot when named,
    else loose in the block.

    The citation is judged against the audio's record when seated —
    the record must be in the store and the span inside it, refused in
    plain words otherwise — and the span is stored at the record's own
    precision. The judged span is handed in by the caller (`span` is
    the audio family's resolution of the citation against its record,
    `audio_ingest.span_at`'s result): the store records what it is
    handed and reaches into no machinery to fetch it (issue #1794).
    Seating into an occupied slot takes the slot over
    (#1100): the previous current entry is marked superseded, and when
    the slot is an enrolment one, the seating is a voice design change
    (every other current reference is stamped as predating it, and a
    confirmed profile drops back to proposed). Seating the reference
    already in the block moves it to the named seat; a superseded
    reference seated again is current again. Nothing is written on a
    refusal.
    """
    doc = _doc(store, type_id, subject_id)
    if source_kind not in SOURCES:
        raise ValueError(f"a voice reference's source is one of {', '.join(SOURCES)}")
    if (family is None) != (slot is None):
        raise ValueError("a voice reference sits in a slot of a family, or loose: "
                         "name the family and the slot together, or neither")
    if family is not None and family not in FAMILIES:
        raise ValueError(f"no voice family {family!r} — the families are: "
                         f"{', '.join(FAMILIES)}")
    audio_id, start, end = parse_citation(citation)
    if end is None:
        raise ValueError(f"{citation!r} names a moment, not a stretch — a voice "
                         "reference cites a span (audio-id@MM:SS-MM:SS)")
    voice = _voice_of(doc)
    entry = next((e for e in voice["refs"]
                  if e.get("audio") == audio_id
                  and (e.get("span") or {}).get("start") == span["start"]
                  and (e.get("span") or {}).get("end") == span["end"]), None)
    if entry is not None:
        if (entry.get("family"), entry.get("slot")) == (family, slot) \
                and is_current(entry):
            return doc  # already in the block, where it was asked to sit
        if family is None:
            entry.pop("family", None)
            entry.pop("slot", None)
        else:
            entry["family"] = family
            entry["slot"] = slot
            _seat_and_note(doc, entry, by)
        _sign(doc, by)
        return store.save(doc, propagate=False)
    entry = {"audio": audio_id,
             "span": {"start": span["start"], "end": span["end"]},
             "source": source_kind}
    if provenance:
        entry["from"] = provenance
    if family is not None:
        entry["family"] = family
        entry["slot"] = slot
    voice["refs"].append(entry)
    if family is not None:
        _seat_and_note(doc, entry, by)
    _sign(doc, by)
    return store.save(doc, propagate=False)


def find_voice_ref(doc: dict, name: str) -> dict:
    """One voice reference named by its citation, or by its audio id
    when exactly one entry cites that record. Refuses in plain words
    otherwise."""
    refs = _voice_of(doc)["refs"]
    for entry in refs:
        if citation_of(entry) == name:
            return entry
    named = [e for e in refs if e.get("audio") == name]
    if len(named) == 1:
        return named[0]
    if len(named) > 1:
        raise ValueError(f"more than one voice reference cites {name!r} — name it by "
                         f"its full citation: "
                         + ", ".join(citation_of(e) for e in named))
    raise ValueError(f"no voice reference {name!r} in {doc['id']}'s voice block — "
                     f"seat it first")


# ---- the profile ----------------------------------------------------------------------

def _stored_profile(built: dict) -> dict:
    """A build_profile result in the block's stored shape (§1.2): the
    centroid and scatter, the citations it was built from, and the
    embedder's identity — without the enrolment spans' vectors, which
    are re-derivable from the citations they came from."""
    return {"state": built["state"], "embedder": built["embedder"],
            "dim": built["dim"], "centroid": built["centroid"],
            "spread": built["spread"], "built_from": built["built_from"],
            "built_at": built["built_at"], "built_by": built["built_by"]}


def profile_view(profile: dict | None) -> dict | None:
    """A stored profile as the read surfaces show it: its identity,
    state and scatter, without the centroid vector itself."""
    if profile is None:
        return None
    out = {key: value for key, value in profile.items() if key != "centroid"}
    out["centroid_dim"] = profile["dim"]
    return out


def record_subject_profile(store: Store, type_id: str, subject_id: str,
                           built: dict, *, by: str | None = None,
                           reason: str | None = None) -> dict:
    """Record a built voice profile on the subject, `proposed`.

    `built` is the embedding step's own build (its `build_profile`
    result: centroid, scatter, the citations it was built from, the
    embedder's identity), handed in by the caller — the framework
    calls the embedding, the store only records the result (issue
    #1794). A profile already standing is superseded into the block's
    history with its stamp; the new profile names the supersession.
    Nothing is written on a refusal.
    """
    doc = _doc(store, type_id, subject_id)
    voice = _voice_of(doc)
    profile = _stored_profile(built)
    old = voice.get("profile")
    if old is not None:
        stamp = now()
        name = _by_name(by)
        mark: dict = {"at": stamp, "replaced_by": built["built_at"]}
        if name:
            mark["by"] = name
        old["superseded"] = mark
        voice["profile_history"].append(old)
        supersedes: dict = {"at": stamp}
        if reason:
            supersedes["reason"] = reason
        profile["supersedes"] = supersedes
    voice["profile"] = profile
    _sign(doc, by)
    return store.save(doc, propagate=False)


def confirm_subject_profile(store: Store, type_id: str, subject_id: str, *,
                            by: str | None = None) -> dict:
    """Confirm the subject's proposed voice profile: a person's word
    that this profile is the voice's enrolment anchor (#1064).

    Only a proposed profile can be confirmed, and only under a name —
    the caller's, or the host file's [me] name — because an anonymous
    confirmation is no enrolment at all. Nothing is written on a
    refusal.
    """
    doc = _doc(store, type_id, subject_id)
    voice = _voice_of(doc)
    profile = voice.get("profile")
    if profile is None:
        raise ValueError(f"{subject_id} has no voice profile to confirm — "
                         f"build one from its enrolment references first")
    if profile.get("state") != "proposed":
        raise ValueError(f"{subject_id}'s voice profile is already "
                         f"{profile.get('state')} — only a proposed profile "
                         f"can be confirmed")
    name = _by_name(by)
    if not name:
        raise ValueError("say who is confirming the profile (--by, or the host "
                         "file's [me] name) — a profile is confirmed by a "
                         "person, never anonymously")
    profile["state"] = "confirmed"
    profile["confirmed_by"] = name
    profile["confirmed_at"] = now()
    _sign(doc, by)
    return store.save(doc, propagate=False)


def recast_subject_voice(store: Store, type_id: str, subject_id: str,
                         detail: str, by: str | None = None) -> dict:
    """Record a voice design change by hand — a recast, a new synthetic
    voice, a new direction — with no reference moving.

    The change lands on the block the way every voice design change
    does: the other current references are stamped as predating it and
    a confirmed profile drops back to `proposed`, to be re-enrolled
    against the new voice. A subject with no voice references and no
    profile has no voice to recast — refused in plain words.
    """
    doc = _doc(store, type_id, subject_id)
    if not isinstance(detail, str) or not detail.strip():
        raise ValueError("a recast names what moved, in words — "
                         "for example 'recast: a new voice actor'")
    voice = _voice_of(doc)
    if not voice["refs"] and voice.get("profile") is None:
        raise ValueError(f"{subject_id} has no voice to recast — seat enrolment "
                         f"references first")
    note_voice_design_change(doc, "recast", detail.strip(), by)
    _sign(doc, by)
    return store.save(doc, propagate=False)


# ---- Situations -------------------------------------------------------------------------

def _check_voice_use_name(name: str) -> None:
    """One `use` name must be a voice family, or a slot of one, written
    `family` or `family/slot`. Plain-words refusals."""
    if not isinstance(name, str) or not name.strip() or name.strip() != name:
        raise ValueError(f"a Situation's use names are words like 'enrolment' or "
                         f"'enrolment/anchor' — got {name!r}")
    family, _, slot = name.partition("/")
    if family not in FAMILIES:
        raise ValueError(f"no voice family {family!r} — the families are: "
                         f"{', '.join(FAMILIES)}")
    if slot and (not slot.strip() or slot.strip() != slot or "/" in slot):
        raise ValueError(f"a Situation's use names a slot as one word after the "
                         f"family, like 'enrolment/anchor' — got {name!r}")


# ---- the shipped catalog, handed in --------------------------------------------
# The store side may not reach into the machinery's catalog module
# (issue #1794), so the shipped catalog's reads ride on the Game:
# load_game hands them in at the load, and a game that never came
# through load_game is refused in plain words rather than read past.

def _shipped_workflows(game: Game) -> list[dict]:
    rows = game.shipped_workflows
    if rows is None:
        raise ValueError("this game was loaded without its shipped catalog — "
                         "load it through load_game, which hands the catalog in")
    return rows


def _shipped_workflow(game: Game, workflow_id: str) -> dict | None:
    return next((w for w in _shipped_workflows(game) if w["id"] == workflow_id), None)


def _shipped_kind_words(game: Game) -> dict:
    words = game.shipped_kind_words
    if words is None:
        raise ValueError("this game was loaded without its shipped catalog — "
                         "load it through load_game, which hands the catalog in")
    return words


def validate_voice_rule(game: Game, type_id: str, rule) -> dict:
    """One voice Situation, checked and normalised, or refused in plain
    words. The shape is the pool's: {"when": {...}, "use": [...]} — the
    `when` names at least one of a step of the type, a kind of run, or
    a workflow; the `use` names at least one voice family or slot.
    Nothing else rides on a rule."""
    if not isinstance(rule, dict):
        raise ValueError("a Situation is an object with a when and a use")
    for key in rule:
        if key not in ("when", "use"):
            raise ValueError(f"a Situation carries a when and a use, not {key!r}")
    when = rule.get("when")
    if not isinstance(when, dict) or not when:
        raise ValueError("a Situation needs a when — name a step, a kind of run, or a "
                         "workflow it is for; a rule for every run would feed the "
                         "voice's references to runs that never asked for them")
    for key in when:
        if key not in WHEN_KEYS:
            raise ValueError(f"a Situation's when names a step, a kind or a workflow, "
                             f"not {key!r}")
    out_when: dict[str, str] = {}
    for key in WHEN_KEYS:
        value = when.get(key)
        if value is None:
            continue
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"a Situation's {key} must be a name")
        out_when[key] = value.strip()
    if "step" in out_when and out_when["step"] not in game.steps(type_id):
        known = ", ".join(game.steps(type_id))
        raise ValueError(f"a {type_id} has no step {out_when['step']!r} — its steps "
                         f"are: {known}")
    if "kind" in out_when:
        kinds = sorted({w["kind"] for w in _shipped_workflows(game)})
        if out_when["kind"] not in kinds:
            raise ValueError(f"no kind of run is called {out_when['kind']!r} — the "
                             f"kinds are: {', '.join(kinds)}")
    if "workflow" in out_when and _shipped_workflow(game, out_when["workflow"]) is None:
        raise ValueError(f"no workflow is called {out_when['workflow']!r}")
    use = rule.get("use")
    if not isinstance(use, list) or not use:
        raise ValueError("a Situation needs a use — name at least one voice family "
                         "or slot it feeds, like 'enrolment' or 'enrolment/anchor'")
    for name in use:
        _check_voice_use_name(name)
    return {"when": out_when, "use": [str(n) for n in use]}


def _step_label(game: Game, type_id: str, step: str) -> str:
    for s in (game.types.get(type_id) or {}).get("steps") or []:
        if s.get("id") == step:
            return str(s.get("label") or step)
    return step


def voice_use_words(name: str) -> str:
    """One `use` name in words: the family, or family — slot."""
    family, _, slot = str(name).partition("/")
    if not slot:
        return family
    return f"{family} — {slot}"


def _kind_words(game: Game, kind: str) -> str:
    """A workflow kind in mid-sentence words (the pool's rule_words
    helper, carried over: the shipped kind words' sentence form)."""
    words = _shipped_kind_words(game).get(kind, kind)
    if len(words) > 1 and words[1].islower():
        words = words[0].lower() + words[1:]
    return words


def voice_rule_words(game: Game, type_id: str, rule: dict) -> str:
    """One voice Situation read in plain words, the sentence the
    surfaces show: "When the run is the Dialog step, use enrolment."
    Total — a rule whose names the block no longer knows still reads,
    with the names it carries."""
    when = rule.get("when") or {}
    parts = []
    if when.get("step"):
        parts.append(f"the run is the {_step_label(game, type_id, str(when['step']))} step")
    if when.get("kind"):
        parts.append(f"the run makes {_kind_words(game, str(when['kind']))}")
    if when.get("workflow"):
        wf = _shipped_workflow(game, str(when["workflow"]))
        parts.append(f"the run uses the {(wf or {}).get('label') or when['workflow']} workflow")
    uses = ", then ".join(voice_use_words(n) for n in rule.get("use") or [])
    return f"When {' and '.join(parts)}, use {uses}."


def subject_voice_rules(store: Store, type_id: str, subject_id: str) -> list[dict]:
    """The subject's own voice Situations, as stored on its record."""
    voice = _voice_of(_doc(store, type_id, subject_id))
    rules = voice.get("ref_rules")
    return [r for r in rules if isinstance(r, dict)] if isinstance(rules, list) else []


def set_voice_ref_rules(store: Store, type_id: str, subject_id: str, rules,
                        by: str | None = None) -> dict:
    """Replace a subject's voice Situations with a new list, whole.

    Every rule is validated first (validate_voice_rule's plain words)
    and an exact repeat — the same when and use as another rule in the
    list — is refused. Nothing is written on a refusal.
    """
    doc = _doc(store, type_id, subject_id)
    if not isinstance(rules, list):
        raise Va
    checked = [validate_voice_rule(store.game, type_id, rule) for rule in rules]
    seen: set[str] = set()
    for rule in checked:
        key = repr(sorted(rule["when"].items())) + "|" + ",".join(rule["use"])
        if key in seen:
            raise ValueError(f"that Situation is already in the list — "
                             f"{voice_rule_words(store.game, type_id, rule)}")
        seen.add(key)
    voice = _voice_of(doc)
    voice["ref_rules"] = checked
    _sign(doc, by)
    return store.save(doc, propagate=False)


def add_voice_ref_rule(store: Store, type_id: str, subject_id: str, rule,
                       by: str | None = None) -> dict:
    """Add one voice Situation to a subject's list, after the ones it has."""
    rules = subject_voice_rules(store, type_id, subject_id)
    rules.append(rule)
    return set_voice_ref_rules(store, type_id, subject_id, rules, by=by)


def remove_voice_ref_rule(store: Store, type_id: str, subject_id: str, number: int,
                          by: str | None = None) -> dict:
    """Take one voice Situation off a subject's list, by the number the
    rule lists show (the first rule is 1)."""
    rules = subject_voice_rules(store, type_id, subject_id)
    if not 1 <= number <= len(rules):
        raise ValueError(f"there is no Situation number {number} — {subject_id} has "
                         f"{len(rules)} of them" if rules else
                         f"there is no Situation number {number} — {subject_id} has none")
    del rules[number - 1]
    return set_voice_ref_rules(store, type_id, subject_id, rules, by=by)


def rule_matches(rule: dict, situation: dict | None) -> bool:
    """Whether a rule speaks for one run: every name in its `when` is
    the run's own. A run that cannot name one of them (no situation at
    all) is matched by no rule — the pool's rule, unchanged."""
    if not situation:
        return False
    when = rule.get("when") or {}
    return all(situation.get(key) == value for key, value in when.items())


def _resolve_voice_use(doc: dict, name: str) -> list[dict]:
    """One `use` name against the block: the family's current entries
    (in record order), or the slot's. Superseded entries never resolve:
    history is never fed."""
    family, _, slot = str(name).partition("/")
    out = []
    for entry in _voice_of(doc)["refs"]:
        if not is_current(entry) or entry.get("family") != family:
            continue
        if slot and entry.get("slot") != slot:
            continue
        out.append(entry)
    return out


def voice_rule_feed(store: Store, type_id: str, subject_id: str, rule: dict) -> dict:
    """What one voice Situation would feed from the subject's block as
    it stands now: the references (in feeding order, each once, as
    citations with their seats), and the use names that hold no current
    reference at all. The read surfaces' preview, mirroring the pool's
    rule_feed."""
    doc = _doc(store, type_id, subject_id)
    fed: list[dict] = []
    seen: set[str] = set()
    empty: list[str] = []
    for name in rule.get("use") or []:
        entries = _resolve_voice_use(doc, str(name))
        if not entries:
            empty.append(str(name))
            continue
        for entry in entries:
            cite = citation_of(entry)
            if cite not in seen:
                seen.add(cite)
                fed.append({"citation": cite, "audio": entry["audio"],
                            "family": entry.get("family"), "slot": entry.get("slot"),
                            "source": entry.get("source")})
    return {"fed": fed, "empty": empty}


def voice_feed(store: Store, type_id: str, subject_id: str,
               situation: dict | None) -> dict:
    """What a run in one situation is fed from the subject's voice
    block: every matching Situation's references, in rule order, each
    once — the enrolment audio a dialog run is conditioned on, named
    by citation. Use names holding nothing current are named in the
    warnings, never silently skipped."""
    doc = _doc(store, type_id, subject_id)
    fed: list[dict] = []
    seen: set[str] = set()
    warnings: list[str] = []
    for rule in subject_voice_rules(store, type_id, subject_id):
        if not rule_matches(rule, situation):
            continue
        for name in rule.get("use") or []:
            entries = _resolve_voice_use(doc, str(name))
            if not entries:
                warnings.append(f"a Situation names {name}, which holds no current "
                                f"voice reference, so that part fed nothing")
                continue
            for entry in entries:
                cite = citation_of(entry)
                if cite not in seen:
                    seen.add(cite)
                    fed.append({"citation": cite, "audio": entry["audio"],
                                "family": entry.get("family"),
                                "slot": entry.get("slot"),
                                "source": entry.get("source")})
    return {"fed": fed, "warnings": warnings}


# ---- reading: the block as the surfaces show it ------------------------------------------

def voice_view(store: Store, type_id: str, subject_id: str) -> dict:
    """One subject's voice block as the read surfaces show it: every
    reference with its citation and its standing (current, superseded,
    predating the latest design change), the seats and what fills
    them, the stale list — the current references that predate a design
    change, with the change's stamp, the regeneration need the block
    carries — the Situations, the design changes, and the profile
    (current and history) without the centroid vectors. Emptiness and
    staleness are computed here, never stored, so the view cannot drift
    from the block it describes."""
    doc = _doc(store, type_id, subject_id)
    voice = _voice_of(doc)
    entries = []
    for entry in voice["refs"]:
        item = dict(entry)
        item["citation"] = citation_of(entry)
        item["current"] = is_current(entry)
        entries.append(item)
    seats: dict[tuple[str, str], dict | None] = {}
    for item in entries:
        if item.get("family") and item.get("slot"):
            key = (str(item["family"]), str(item["slot"]))
            seats.setdefault(key, None)
            if item["current"]:
                seats[key] = item
    stale = [{"citation": e["citation"], "since": e["predates_design"]}
             for e in entries if e["current"] and e.get("predates_design")]
    counts = {"refs": len(entries),
              "current": sum(1 for e in entries if e["current"]),
              "superseded": sum(1 for e in entries if not e["current"]),
              "stale": len(stale),
              "design_changes": len(voice["design_changes"])}
    return {"subject": {"id": doc["id"], "type": doc["type"], "name": doc["name"]},
            "refs": entries,
            "seats": [{"family": fam, "slot": slot, "entry": entry}
                      for (fam, slot), entry in sorted(seats.items())],
            "loose": [e for e in entries if not e.get("family")],
            "stale": stale,
            "ref_rules": voice.get("ref_rules") or [],
            "design_changes": voice.get("design_changes") or [],
            "profile": profile_view(voice.get("profile")),
            "profile_history": [profile_view(p)
                                for p in voice.get("profile_history") or []],
            "counts": counts}
