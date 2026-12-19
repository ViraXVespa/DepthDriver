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

The protocol ask wraps the live ask the harness builds: every
synthesis prompt it is handed leaves with the protocol block
inserted before the closing /no_think (the seam review._retry_prompt
uses for its own note), exactly once, however many times the ask is
retried.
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
    the rule voids its counting, not its history."""
    counted: list[dict] = []
    voided: list[dict] = []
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
        else:
            counted.append(suspicion)
    return counted, voided


# ---------------------------------------------------------------------------
# The protocol ask: the synthesis prompt, with the protocol block in it
# ---------------------------------------------------------------------------

def synthesis_prompt(prompt: str, observations: str | None) -> str:
    """The production-assembled prompt with the protocol block
    inserted before the closing /no_think — or appended where the
    prompt carries no such closing. Idempotent: a prompt already
    carrying the block is returned unchanged, so a retry (which
    re-derives its prompt from the original) is re-blocked and a
    blocked prompt is never double-blocked."""
    block = GROUNDING_BLOCK
    if block in prompt:
        return prompt
    base = prompt.rstrip()
    if base.endswith("/no_think"):
        base = base[: -len("/no_think")].rstrip()
        return f"{base}\n\n{block}\n/no_think"
    return f"{base}\n\n{block}"


class ProtocolAsk:
    """Wraps the live ask with the fixed protocol. Commit 1 carries
    the synthesis block (fix 1's instruction); the observation ask
    (fix 2) and the detachment pass (fix 3) extend this wrapper in
    their own commits."""

    def __init__(self, ask):
        self._ask = ask

    def __call__(self, picture, prompt):
        return self._ask(picture, synthesis_prompt(prompt, None))
