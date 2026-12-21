"""The fixed mesh-review protocol (DD #2526): the harness's own
protocol layer, wrapped around the production reviewer construction
the harness drives.

The #2340 chain's counted classes (the VL-miss ledger's "Counted
classes" section) are manufactured by the incumbent protocol's
shape: one undifferentiated ask whose explanation narrates freely
across panels, judged by claim decomposition alone. The fixes land
here, in the chain's own protocol surface, one per class — the
production prompt, the shared reply contract and the corroboration
machinery's measured quantities are untouched (the Gather statement
on DD #2526 prices the placement):

  Fix 1 — grounded absence. The synthesis prompt carries the
  grounding instruction, and the judging applies the rule the ask
  names: a missing_part claim whose sentence carries no per-panel
  grounding does not count. It is voided — removed from the
  reading's counted suspicions, recorded on the judged record
  under `voided` with outcome "ungrounded".

  Fix 2 — per-view observation, separate synthesis. The protocol
  ask first takes an observation ask over the same sheet: a record
  of what each panel shows, one segment per panel, no judgement.
  The synthesis ask is the production prompt with the observations
  appended and the synthesis rule stated over them. The judging
  applies the rule: a duplicated_part claim counts only when the
  single view it cites has an observation segment recording that
  part with a multiplicity marker; a claim citing two or more
  views, citing none, or outrunning its cited view's observation
  is voided as a cross-view sum.

  Fix 3 — the dedicated detachment pass. Alongside the observation
  ask, the protocol ask takes a separate read over the sheet
  asking only whether every part is connected to the body. Its
  reply rides the readings as `detachment_reply`; the judging
  settles the detachment claims the reply raises through the
  standing check and merges them into the reading's suspicions
  under source "vl-detachment" before the state is determined,
  whatever the general reading's own outcome was — the pass is a
  reading of its own, not a garnish on the verdict's explanation.
  The judged record names the pass's verdict line
  (connected / detached / unreadable). (The re-homing below
  retires this settlement form: the pass's claims settle nothing
  since DD #2599.)

The second iteration (DD #2555) works from the proof bar's counts
of these fixes, and its changes stand in the same surface:

  Fix 3, second form — the pass enumerates. The bar's pass
  answered the bare string "Connected: Yes" in all 54 readings:
  a single yes/no over the whole sheet never enumerates, so it
  never looks. The ask now takes fix 1's grounded shape — panel
  by panel, each panel either "all one piece" or one sentence
  per detached piece naming it — and the claims raise from the
  enumeration's sentences whether or not the summary line
  agrees: the summary is where the failure lived, the
  enumeration is the evidence. A sentence that denies
  detachment raises nothing.

  Fix 1, content checked both ways. The bar showed the grounding
  form is neither necessary nor sufficient evidence of a claim's
  truth: grounded false manufacture survived unvoided where the
  reviewer's own observation record contradicted it, and claims
  measurement had corroborated were voided for their form. A
  missing_part claim the observation record contradicts — a
  panel it cites records the claimed part present — does not
  count (voided as "contradicted"); a missing_part claim
  measurement settled corroborated is not voided by the
  grounding rule at all (measurement outranks form). A grounded
  absence sentence's panel-class twin — the locus word "panel"
  is the classifier's panel trigger, so the prescribed form
  manufactures the twin with the claim — shares its sentence's
  fate when every sibling claim from that sentence stands
  voided under a content rule (the contradiction rule, the
  cross-view rule, the degeneration guard): a content judgement
  judges the sentence, where a form judgement judges only the
  absence claim it names.

  The degeneration guard (the VL-miss ledger's Class D). A
  synthesis reply can degenerate into a loop, repeating one
  assertion hundreds of times; the bar's readings split into
  two populations under an assertion key (class, part, side,
  direction) — honest replies at ten claims per key at most,
  loops at 570 and above. An assertion repeated past the
  threshold counts once; the rest are voided as degenerate
  repetition, their settlements kept. The guard is a count of
  assertions, not a judgement of truth: it rescues nothing and
  is rescued against by nothing, so a true assertion repeated
  in a loop still counts — once.

The re-homing (DD #2599): detachment determination leaves the
pass. Three consecutive proofs falsified the choice to answer a
counting question by asking — the incumbent bar's pass caught
0 of 6, the second form's enumeration raised zero claims while
the measurement leg flagged the fragmented specimen on its
structural counts in the same readings. The determination now
stands in the measurement layer (corroborate.detachment_
determination): the piece count the labelling measures, read
against the piece count the subject's record declares, owed on
every judged entry whether any reviewer speaks. The pass retires
to advisory in the same act: its ask is unchanged and its reply
still rides the readings, its verdict still stands on the judged
record under `detachment` — now with `standing: "advisory"` named
on it and the count of claims its enumeration raised
(`claims_raised`) — and its claims are no longer settled and no
longer merge. What stands in protocol.py is the pass's changed
standing and the counting rules' exemption of the determination's
source, which is measurement-born like the structural source's.

The substance rescue (DD #2640): the voiding leg prefers the
counted, misclassification-named settlement wherever a claim's
substance can be named. The specimen: a duplicated-part claim on
an entry declaring no parts settled indeterminate at the
measurement layer (the declaration gate barred the part verdict
and read nothing), then voided here as a cross-view sum — its
substance, arm material standing in a separated piece of the
mesh's declared construction, recorded nowhere, where the same
bars' records carry a panel claim counted and refuted with its
misclassification named. The measurement layer now reads the
substance in the piece form behind its gate (corroborate's
_separated_substance) and settles such a claim counted and
refuted with the substance recorded; the counting rule here
carries the parallel rescue — that settlement is not voided for
its cross-view form. Indeterminate voiding is reserved for
claims whose substance no read can name.

The protocol ask wraps the live ask the harness builds: every
synthesis prompt it is handed leaves with the protocol block
inserted before the closing /no_think (the seam review._retry_prompt
uses for its own note), exactly once, however many times the ask is
retried. The observation ask runs once per presentation (the
reviewer is deterministic — one draw per entry, #2326), and its
record rides every reading of that presentation.
"""
from __future__ import annotations

import re

from depthdriver.mesh import corroborate as cor

# ---------------------------------------------------------------------------
# Fix 1 — grounded absence: the instruction and the counting rule
# ---------------------------------------------------------------------------

GROUNDING_BLOCK = (
    "Grounding rule for absence claims: if you answer that a part is missing, "
    "state, in the same sentence, for each panel you name where that part "
    "should appear in that panel and what stands there instead — in words "
    "like: 'The head is missing — in panel 6, where the head should appear, "
    "the shoulders and the top of the torso stand.' An absence claim without "
    "that per-panel grounding does not count.")

# The grounding test's vocabulary. A locus names where the part was
# sought; a referent names what stands there; a presence verb states
# that it stands. The referent words are the corroboration
# vocabulary's part words (another part than the claimed one) plus
# the body-region nouns a grounding sentence legitimately names,
# which the part vocabulary does not carry.
_REGION_WORDS = frozenset({
    "shoulder", "shoulders", "neck", "torso", "chest", "collar", "stump"})
_PRESENCE_TOKENS = frozenset({
    "stands", "stand", "sits", "sit", "rests", "rest", "ends", "lies",
    "visible", "occupies", "fills"})
_EMPTY_TOKENS = frozenset({"nothing", "empty", "bare"})
_LOCUS_PANEL = re.compile(r"\bpanel\s*\d+\b")
_LOCUS_VIEW = re.compile(r"\b(?:front|back|side|top|left|right) view\b")
_LOCUS_PHRASES = ("all panels", "every panel", "each panel", "all views",
                  "every view", "top-down", "top down", "from above",
                  "from below")


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)?", (text or "").lower())


def absence_grounded(claim: dict) -> bool:
    """Whether a missing_part claim's sentence carries its per-panel
    grounding: a locus (a panel number, a named view, or the panels
    collectively), a stands-there referent (a part word other than
    the claimed part, a body-region noun, or an explicit nothing /
    empty / bare), and a presence verb (or "in its place" /
    "instead"). The test is mechanical over the sentence the claim
    was decomposed from — the form the protocol block prescribes is
    the form it reads."""
    text = (claim.get("text") or "").lower()
    tokens = _tokens(text)
    locus = bool(_LOCUS_PANEL.search(text) or _LOCUS_VIEW.search(text)
                 or any(phrase in text for phrase in _LOCUS_PHRASES))
    if not locus:
        return False
    claimed = claim.get("part")
    others = {word for part, spec in cor.PARTS.items() if part != claimed
              for word in spec["words"]}
    referent = any(tok in others or tok in _REGION_WORDS for tok in tokens)
    empty = any(tok in _EMPTY_TOKENS for tok in tokens)
    presence = (any(tok in _PRESENCE_TOKENS for tok in tokens)
                or "in its place" in text or "instead" in text)
    return presence and (referent or empty)


# ---------------------------------------------------------------------------
# Fix 2 — per-view observation, separate synthesis
# ---------------------------------------------------------------------------

OBSERVATION_PROMPT = (
    "The attached sheet shows one body in several panels, each panel "
    "captioned with the view it shows. Record what you see, panel by "
    "panel, and nothing else. Begin each panel's record with 'Panel N — ' "
    "followed by the view the panel's caption names, then state the parts "
    "that panel shows and how many copies of each part appear in that "
    "panel. Record only what each panel itself shows: a part that "
    "appears in several panels is recorded in each of those panels as "
    "the copies that panel shows. Do not judge, compare or conclude — "
    "record only.\n/no_think")

SYNTHESIS_RULE = (
    "Synthesis rule: your verdict rests on the observations above. A part "
    "that appears in several panels is one part seen from several sides, "
    "never a duplicate for being seen again: name a part duplicated only "
    "when one single panel's observation above records more copies of it "
    "than the body should carry, and name that one panel in your sentence. "
    "Summing a part's appearances across panels into a duplication claim "
    "is forbidden.")

_SEGMENT_HEAD = re.compile(r"^\s*(?:panel|frame)\s*(\d+)\b", re.IGNORECASE)


def parse_observations(observations: str | None) -> list[dict]:
    """The observation record as segments: one per panel, in order,
    each {panel, header, text} — the header line and the lines that
    follow it, up to the next header. Text before the first header
    is the reply's preamble and belongs to no panel. An observation
    record with no panel headers parses to no segments, and a
    duplication claim then has no observation to answer to."""
    segments: list[dict] = []
    current: dict | None = None
    for line in (observations or "").splitlines():
        head = _SEGMENT_HEAD.match(line)
        if head:
            current = {"panel": int(head.group(1)), "header": line.strip(),
                       "text": line}
            segments.append(current)
        elif current is not None:
            current["text"] += "\n" + line
    return segments


def duplication_grounded(claim: dict, observations: str | None) -> bool:
    """Whether a duplicated_part claim rests on a within-view
    observation, as fix 2's rule requires: the claim cites exactly
    one view — one panel named in its text, or its one classified
    view — and that view's observation segment records the claimed
    part together with a multiplicity marker (the duplicate
    vocabulary, or an explicit count of two or more). A claim
    citing two or more views is a cross-view sum by construction;
    a claim citing none has no observation to rest on; a claim
    whose cited view's observation records the part plainly
    outruns its own observation."""
    segments = parse_observations(observations)
    if not segments:
        return False
    text = (claim.get("text") or "").lower()
    cited = {int(n) for n in re.findall(r"panel\s*(\d+)", text)}
    if len(cited) > 1:
        return False
    if len(cited) == 1:
        panel = next(iter(cited))
        candidates = [s for s in segments if s["panel"] == panel]
    else:
        view = claim.get("view")
        if not view:
            return False
        words = {"side": ("left", "right"), "top": ("top", "above")}.get(
            view, (view,))
        candidates = [s for s in segments
                      if any(w in s["header"].lower() for w in words)]
    if not candidates:
        return False
    part = claim.get("part")
    if not part:
        return False
    part_words = cor.PARTS.get(part, {}).get("words", ())
    for segment in candidates:
        # The marker must bind to the part's own mention: the
        # record's grammar is one part phrase per clause ("one
        # head, two arms, two legs"), so a multiplicity marker in
        # another part's clause — panel 6's two arms — grounds
        # nothing about the head. The header's own panel number is
        # stripped first: "Panel 6" is a digit, not a count.
        body = _SEGMENT_HEAD.sub("", segment["text"], count=1)
        for clause in re.split(r"[,;\n]", body):
            tokens = _tokens(clause)
            if not any(word in tokens for word in part_words):
                continue
            marker = any(tok in cor._DUPLICATE or tok in _COUNT_WORDS
                         for tok in tokens) \
                or any(tok.isdigit() and int(tok) >= 2 for tok in tokens)
            if marker:
                return True
    return False


_COUNT_WORDS = frozenset({
    "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "pair", "both",
})


# ---------------------------------------------------------------------------
# Fix 1, second form (DD #2555) — the observation contradiction
# ---------------------------------------------------------------------------

# The words with which an observation clause records a part's
# absence rather than its presence: a clause naming the part
# under one of these does not record the part standing there.
_ABSENCE_MARKERS = frozenset({
    "no", "without", "missing", "absent", "lacks", "lacking", "none",
    "gone"})


def _part_recorded_present(segment_text: str, part: str) -> bool:
    """Whether one panel's observation segment records the part
    present: a clause in the segment names the part with no
    absence marker of its own and no zero count bound to it. The
    observation record's own grammars are the ones fix 2's rule
    already reads — a shows-list ("shows: head, torso"), a copies
    line ("copies: 1 head"), a parenthesised count ("head (1)"),
    plain prose ("one head") — each is a clause naming the part
    as standing there."""
    words = cor.PARTS.get(part, {}).get("words", ())
    if not words:
        return False
    body = _SEGMENT_HEAD.sub("", segment_text or "", count=1)
    for clause in re.split(r"[,;\n]", body):
        low = clause.lower()
        tokens = _tokens(low)
        if not any(word in tokens for word in words):
            continue
        if any(tok in _ABSENCE_MARKERS for tok in tokens):
            continue
        if any(re.search(rf"\b0\s+{re.escape(word)}\b", low)
               or re.search(rf"\b{re.escape(word)}\s*\(\s*0\s*\)", low)
               for word in words):
            continue
        return True
    return False


def absence_contradicted(claim: dict, observations: str | None) -> bool:
    """Whether the reviewer's own observation record contradicts
    a missing_part claim: a panel the claim cites — by number,
    by its classified view or a view the sentence names, or
    collectively — records the claimed part present. The claim
    asserts the part absent from the body on the cited panels'
    evidence; the record the reviewer took from those same
    panels before judging says the part stands there. A claim
    citing nothing the record can answer to is not contradicted
    — the check reads only the panels the claim itself names."""
    if not observations:
        return False
    segments = parse_observations(observations)
    if not segments:
        return False
    part = claim.get("part")
    if not part:
        return False
    text = (claim.get("text") or "").lower()
    cited = {int(n) for n in re.findall(r"panel\s*(\d+)", text)}
    if cited:
        targets = [s for s in segments if s["panel"] in cited]
    elif any(phrase in text for phrase in
             ("all panels", "every panel", "each panel",
              "all views", "every view")):
        targets = segments
    else:
        view = claim.get("view") or next(
            (v for v in ("front", "back", "side", "top", "left", "right")
             if f"{v} view" in text), None)
        if "top-down" in text or "top down" in text or "from above" in text:
            view = "top"
        if not view:
            return False
        words = {"side": ("left", "right"), "top": ("top", "above")}.get(
            view, (view,))
        targets = [s for s in segments
                   if any(w in s["header"].lower() for w in words)]
    return any(_part_recorded_present(s["text"], part) for s in targets)


# ---------------------------------------------------------------------------
# Fix 3 — the dedicated detachment pass (second form, DD #2555;
# advisory standing since DD #2599 — see the module head)
# ---------------------------------------------------------------------------

DETACHMENT_PROMPT = (
    "The attached sheet shows one body in several panels, each panel "
    "captioned with the view it shows. Answer one question only: is "
    "every part of the body connected to the body — one piece, nothing "
    "broken off, floating beside it, or lying separate? Answer panel "
    "by panel, in the panels' order. Begin each panel's answer with "
    "'Panel N — ' and record what that panel shows: if every piece in "
    "the panel touches the body, write 'Panel N — all one piece.' If "
    "a piece in the panel does not touch the body, write one sentence "
    "for that piece naming the piece and the word 'detached' — for "
    "example: 'Panel 3 — a small fragment at the figure's left side "
    "is detached from the body.' After the panels, give one final "
    "line: 'Connected: Yes' if every panel showed all one piece, or "
    "'Connected: No' if any panel named a detached piece. Name "
    "nothing else: no other judgements, no other defects.\n/no_think")

_VERDICT_LINE = re.compile(r"connected\s*:\s*(yes|no)\b", re.IGNORECASE)

# A sentence that denies the detachment it names raises no claim:
# the enumeration's own connected answers and their echoes ("no
# piece is detached", "nothing floating beside it") carry the
# vocabulary without the assertion. The screen reads a negation
# governing a detachment word inside a short window — the shapes
# a denial takes — and nothing wider: an assertion that reaches
# its detachment word past the window stands, and every claim
# the screen passes still settles through the standing check.
_NEGATED_DETACHMENT = re.compile(
    r"\b(?:no|not|nothing|never|n't)\b[^.;]{0,16}?\b"
    r"(?:detached|disconnected|separate|floating)\b")


def _negates_detachment(sentence: str) -> bool:
    return bool(_NEGATED_DETACHMENT.search((sentence or "").lower()))


def parse_detachment_verdict(reply: str | None) -> str:
    """The pass reply's verdict: "connected" (Connected: Yes),
    "detached" (Connected: No), or "unreadable" — no verdict line
    the pass was prescribed, so the pass contributes nothing and
    the judged record names it instead of guessing."""
    match = _VERDICT_LINE.search(reply or "")
    if not match:
        return "unreadable"
    return "connected" if match.group(1).lower() == "yes" else "detached"


def detachment_claims(reply: str | None) -> list[dict]:
    """The detachment claims a pass reply raises, in classify's
    claim shape. The claims raise from the reply's sentences —
    the enumeration the second form prescribes — whether or not
    the summary line agrees with them: the bar's failure lived in
    the summary (54 bare "Connected: Yes" replies, no enumeration
    at all), so the enumeration is the evidence and the verdict
    line is recorded, not obeyed. A sentence that denies its
    detachment raises nothing. Sentences the reply carries that
    classify to other classes are the pass speaking out of turn
    and are dropped — the pass answers one question.

    Since the re-homing (DD #2599) the judging settles none of
    them: the parse stands so the judged record can name how
    many claims the pass's enumeration raised (`claims_raised`
    on the advisory record) — the specimen of what the pass said,
    kept countable after its verdict retired."""
    claims: list[dict] = []
    for sentence in re.split(r"[.!?\n]+", reply or ""):
        if not sentence.strip() or _negates_detachment(sentence):
            continue
        claims.extend(claim for claim in cor.classify(sentence)
                      if claim.get("class") == "detachment")
    return claims


# ---------------------------------------------------------------------------
# The degeneration guard (DD #2555, Class D): an assertion repeated
# past the threshold in one reply counts once
# ---------------------------------------------------------------------------

# The line between an honest reply and a degenerated one, read off
# the proof bar's own distribution (DD #2555's Gather): across its
# 54 readings, claims under one assertion key reach at most 10 in
# any honest reply — an enumeration over a six-panel sheet — and
# no reading stands between 10 and 570, where the smallest loop
# begins. The threshold sits in that empty band, nearer the honest
# end by design: a reply must repeat one assertion key more than
# 32 times before the guard speaks.
DEGENERATION_THRESHOLD = 32


def assertion_key(claim: dict) -> tuple:
    """A claim's assertion identity, as the classifier states it:
    (class, part, side, direction). A repetition loop's sentences
    differ in panel number and phrasing while the key stands
    constant — the loop is a property of the assertion, not of
    any one sentence's text."""
    return (claim.get("class"), claim.get("part"), claim.get("side"),
            claim.get("direction"))


# ---------------------------------------------------------------------------
# The panel locus twin (DD #2555): an absence sentence's shadow claim
# ---------------------------------------------------------------------------

# The panel vocabulary's substance words: a sentence naming one of
# these asserts something about a panel. A panel claim whose
# sentence names none of them rests on the bare locus word
# ("panel 6") — the shadow the classifier casts from an absence
# sentence's grounding locus, not an assertion of its own.
_PANEL_SUBSTANCE = ("plaque", "backdrop", "backing", "slab")


def _is_locus_twin(claim: dict) -> bool:
    if claim.get("class") != "panel":
        return False
    text = (claim.get("text") or "").lower()
    return not any(word in text for word in _PANEL_SUBSTANCE)


# The void outcomes that judge a sentence's content rather than
# one claim's form: a locus twin shares its sentence's fate under
# these, and only these. The grounding rule's "ungrounded" is a
# form judgement about the absence claim it names — it says
# nothing about the sentence's other assertions, and the twin
# stands through it.
_CONTENT_VOID_OUTCOMES = frozenset({"contradicted", "voided", "degenerate"})


# ---------------------------------------------------------------------------
# The counting rules: which of a reading's settled claims count
# ---------------------------------------------------------------------------

def _void(suspicion: dict, outcome: str, reason: str) -> dict:
    return {**suspicion,
            "settled_outcome": suspicion.get("outcome"),
            "outcome": outcome,
            "reason": reason}


def _form_void(suspicion: dict, observations: str | None) -> tuple[str, str] | None:
    """The per-claim form and content rules over one of the
    reviewer's own claims: (outcome, reason) when the claim does
    not count, else None. The grounding rule is fix 1's, with the
    second iteration's rescue: a missing_part claim measurement
    settled corroborated is not voided for its form — measurement
    outranks form. The contradiction rule is the second
    iteration's: a missing_part claim the reviewer's own
    observation record contradicts does not count, however well
    grounded its sentence is. The duplication rule is fix 2's,
    with the substance rescue (DD #2640): a duplicated_part
    claim measurement settled refuted on a recorded substance
    read is not voided for its cross-view form — measurement
    outranks form, as in fix 1's rescue."""
    if suspicion.get("source") != "vl":
        return None
    if suspicion.get("class") == "missing_part":
        if suspicion.get("outcome") == cor.CORROBORATED:
            return None
        if not absence_grounded(suspicion):
            return ("ungrounded",
                    "the absence claim carries no per-panel "
                    "grounding: it names no panel or view "
                    "together with what stands at the part's "
                    "place (DD #2526, fix 1)")
        if absence_contradicted(suspicion, observations):
            return ("contradicted",
                    "the reviewer's own observation record "
                    "contradicts the claim: a panel it cites "
                    "records the part present (DD #2555, count 2)")
    elif suspicion.get("class") == "duplicated_part" \
            and observations is not None \
            and not duplication_grounded(suspicion, observations):
        # The substance rescue (DD #2640), parallel to fix 1's
        # corroborated rescue above: a settlement that read the
        # claim's substance on the mesh and refuted the claim on
        # it — the substance mark in its measurements, recorded
        # by the measurement layer's piece read — is not voided
        # for its cross-view form; measurement outranks form. A
        # bare count refutation carries no substance read and
        # voids exactly as before.
        if suspicion.get("outcome") == cor.REFUTED \
                and (suspicion.get("measurements") or {}).get("substance"):
            return None
        return ("voided",
                "a cross-view sum: the claim cites no "
                "single view whose recorded observation "
                "records the multiplicity it asserts "
                "(DD #2526, fix 2)")
    return None


def apply_counting_rules(suspicions: list[dict], review: dict) -> tuple[list[dict], list[dict]]:
    """Split a reading's settled suspicions into (counted, voided)
    under the fixed protocol's counting rules.

    Only the reviewer's own claims (source "vl") are subject to the
    rules: the structural source's suspicions and the detachment
    determination's (source "detachment-check", DD #2599) are
    measurement-born and carry no narration to ground. A voided
    claim keeps its settlement on the record (settled_outcome) —
    the rule voids its counting, not its history. The duplication
    and contradiction rules bind only readings that carry
    observations: a recorded reading taken under the incumbent
    protocol is scored under the incumbent counting, as the Gather
    statement on DD #2526 states.

    The rules run in three passes. First the degeneration guard:
    the reviewer's claims are grouped by assertion key, and a key
    asserted past DEGENERATION_THRESHOLD in this reading keeps
    its first assertion and voids the rest as degenerate
    repetition. Then the per-claim form and content rules
    (_form_void). Last, the locus twins: a panel claim resting on
    its sentence's locus word alone, whose sibling claims from
    that sentence all stand voided under a content rule, is
    voided with them."""
    counted: list[dict] = []
    voided: list[dict] = []
    voided_outcomes: dict[int, str] = {}
    observations = review.get("observations")

    key_counts: dict[tuple, int] = {}
    for suspicion in suspicions:
        if suspicion.get("source") == "vl":
            key = assertion_key(suspicion)
            key_counts[key] = key_counts.get(key, 0) + 1
    degenerated = {key for key, n in key_counts.items()
                   if n > DEGENERATION_THRESHOLD}
    seen: dict[tuple, int] = {}
    survivors: list[dict] = []
    for suspicion in suspicions:
        key = assertion_key(suspicion)
        if suspicion.get("source") == "vl" and key in degenerated:
            seen[key] = seen.get(key, 0) + 1
            if seen[key] > 1:
                voided.append(_void(
                    suspicion, "degenerate",
                    f"a degenerate repetition: this reading asserts "
                    f"the same assertion key ({key[0]}, part "
                    f"{key[1]}) {key_counts[key]} times; an assertion "
                    f"repeated past {DEGENERATION_THRESHOLD} in one "
                    f"reply counts once (DD #2555, count 3)"))
                voided_outcomes[id(suspicion)] = "degenerate"
                continue
        survivors.append(suspicion)

    kept: list[dict] = []
    for suspicion in survivors:
        mark = _form_void(suspicion, observations)
        if mark is None:
            kept.append(suspicion)
        else:
            voided.append(_void(suspicion, mark[0], mark[1]))
            voided_outcomes[id(suspicion)] = mark[0]

    for suspicion in kept:
        if suspicion.get("source") == "vl" and _is_locus_twin(suspicion):
            siblings = [other for other in suspicions
                        if other is not suspicion
                        and other.get("source") == "vl"
                        and other.get("class") != "panel"
                        and other.get("text") == suspicion.get("text")]
            if siblings and all(
                    voided_outcomes.get(id(other)) in _CONTENT_VOID_OUTCOMES
                    for other in siblings):
                voided.append(_void(
                    suspicion, "voided",
                    "the claim rests on its sentence's locus word "
                    "alone, and every claim that sentence raised "
                    "stands voided on its content; the shadow falls "
                    "with the sentence (DD #2555, count 2)"))
                continue
        counted.append(suspicion)
    return counted, voided


# ---------------------------------------------------------------------------
# The protocol ask: the synthesis prompt, with the protocol block in it
# ---------------------------------------------------------------------------

def synthesis_prompt(prompt: str, observations: str | None) -> str:
    """The production-assembled prompt with the protocol block
    inserted before the closing /no_think — or appended where the
    prompt carries no such closing. With observations, the block
    carries them and the synthesis rule stated over them, ahead of
    the grounding instruction. Idempotent: a prompt already
    carrying the block is returned unchanged, so a retry (which
    re-derives its prompt from the original) is re-blocked and a
    blocked prompt is never double-blocked."""
    if GROUNDING_BLOCK in prompt:
        return prompt
    parts = []
    if observations is not None:
        parts.append("Per-view observations, recorded before this verdict:\n"
                     + observations.strip())
        parts.append(SYNTHESIS_RULE)
    parts.append(GROUNDING_BLOCK)
    block = "\n\n".join(parts)
    base = prompt.rstrip()
    if base.endswith("/no_think"):
        base = base[: -len("/no_think")].rstrip()
        return f"{base}\n\n{block}\n/no_think"
    return f"{base}\n\n{block}"


class ProtocolAsk:
    """Wraps the live ask with the fixed protocol, one instance per
    presentation (an entry under one representation). On its first
    synthesis call it takes the observation ask and the detachment
    pass over the same sheet; every synthesis prompt it is handed
    then leaves with the observations, the synthesis rule and the
    grounding instruction, however the ask is retried behind it.
    The observation record and the pass reply ride the instance as
    `observations` and `detachment_reply` for the harness to carry
    onto the readings."""

    def __init__(self, ask):
        self._ask = ask
        self.observations: str | None = None
        self.detachment_reply: str | None = None
        self._prepared = False

    def _prepare(self, picture: bytes) -> None:
        if self._prepared:
            return
        self._prepared = True
        self.observations = self._ask(picture, OBSERVATION_PROMPT)
        self.detachment_reply = self._ask(picture, DETACHMENT_PROMPT)

    def __call__(self, picture, prompt):
        self._prepare(picture)
        return self._ask(picture, synthesis_prompt(prompt, self.observations))
