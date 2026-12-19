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
  (connected / detached / unreadable).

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
# Fix 3 — the dedicated detachment pass
# ---------------------------------------------------------------------------

DETACHMENT_PROMPT = (
    "The attached sheet shows one body in several panels. Answer one "
    "question only: is every part of the body connected to the body — one "
    "piece, nothing broken off, floating beside it, or lying separate? "
    "Reply in exactly this form. First line: 'Connected: Yes' if every "
    "part is connected to the body, or 'Connected: No' if any part is "
    "not. Then, for each piece that is not connected, one sentence naming "
    "the piece and the word 'detached' — for example: 'A small fragment "
    "at the figure's left side is detached from the body.' Name nothing "
    "else: no other judgements, no other defects.\n/no_think")

_VERDICT_LINE = re.compile(r"connected\s*:\s*(yes|no)\b", re.IGNORECASE)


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
    claim shape, for the judging to settle through the standing
    check. Only a reply whose verdict line reads detached raises
    any: a connected verdict names no detached piece, and an
    unreadable reply's sentences cannot be trusted to answer the
    pass's question. Sentences the reply carries that classify to
    other classes are the pass speaking out of turn and are
    dropped — the pass answers one question."""
    if parse_detachment_verdict(reply) != "detached":
        return []
    return [claim for claim in cor.classify_text(reply or "")
            if claim.get("class") == "detachment"]


# ---------------------------------------------------------------------------
# The counting rules: which of a reading's settled claims count
# ---------------------------------------------------------------------------

def apply_counting_rules(suspicions: list[dict], review: dict) -> tuple[list[dict], list[dict]]:
    """Split a reading's settled suspicions into (counted, voided)
    under the fixed protocol's counting rules.

    Only the reviewer's own claims (source "vl") are subject to the
    rules: the structural source's suspicions are measurement-born
    and carry no narration to ground, and the detachment pass's
    claims answer a question that is its own grounding. A voided
    claim keeps its settlement on the record (settled_outcome) —
    the rule voids its counting, not its history. The duplication
    rule binds only readings that carry observations: a recorded
    reading taken under the incumbent protocol is scored under the
    incumbent counting, as the Gather statement on DD #2526 states."""
    counted: list[dict] = []
    voided: list[dict] = []
    observations = review.get("observations")
    for suspicion in suspicions:
        if suspicion.get("source") == "vl" \
                and suspicion.get("class") == "missing_part" \
                and not absence_grounded(suspicion):
            voided.append({**suspicion,
                           "settled_outcome": suspicion.get("outcome"),
                           "outcome": "ungrounded",
                           "reason": "the absence claim carries no per-panel "
                                     "grounding: it names no panel or view "
                                     "together with what stands at the part's "
                                     "place (DD #2526, fix 1)"})
        elif suspicion.get("source") == "vl" \
                and suspicion.get("class") == "duplicated_part" \
                and observations is not None \
                and not duplication_grounded(suspicion, observations):
            voided.append({**suspicion,
                           "settled_outcome": suspicion.get("outcome"),
                           "outcome": "voided",
                           "reason": "a cross-view sum: the claim cites no "
                                     "single view whose recorded observation "
                                     "records the multiplicity it asserts "
                                     "(DD #2526, fix 2)"})
        else:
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
