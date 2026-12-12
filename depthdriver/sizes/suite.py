"""The size suite: the candidate pairs, the fixed asks, and the cases it
builds from them.

Q34 (docs/design/design-questions.md) asks what default sizes DepthDriver
should use when a game has no style pack: the draw size (what the game
draws the finished picture at) and the make size (what it is generated
at). The candidate pairs are configuration, not code — they live in
depthdriver/catalog/sizes.yaml, one line per pair, so reopening the
question with a new candidate is a one-line change and a re-run.

The asks are the manual Q34 test pack's three pictures, in the smoke
tradition of concrete, checkable words. They are not new test machinery:
each ask is a smoke workflow case — the profile's still case for figure
and item, the tile case for the tile — with its size set to the pair's
make size and, for the stills, the suite's own words and no reference
pictures (a reference is a fixed-size input; feeding one would put a
second size into a test that is only about the pair). The judges are the
smoke judges, unchanged.
"""
from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from pathlib import Path

from depthdriver import PKG_DIR, yamlio
from depthdriver.smoke import cases as cases_mod

CONFIG_FILE = PKG_DIR / "catalog" / "sizes.yaml"

# The fixed seed set — the benchmark set: three repetitions, enough to
# see variance. A batch records the set it used; scores from different
# seed sets are never mixed (a batch is one seed set).
SEEDS: tuple[int, ...] = (101, 202, 303)

# The figure ask: a character-style still, in the canonical still's own
# sentence shape. The still tradition's canonical ask is the potion
# bottle; a figure serves the size question better — a figure's fine
# detail is what a small draw size spends first — so the bottle ask is
# the item ask below, verbatim, where it belongs.
FIGURE_PROMPT = ("A single standing figure of a woman in a long red cloak, full body, "
                 "facing the camera, centered, on a plain white background, "
                 "nothing else in the picture.")


@dataclass(frozen=True)
class Pair:
    """One candidate: draw at `draw`, generate at `make`."""

    draw: int
    make: int

    @property
    def id(self) -> str:
        return f"{self.draw}-{self.make}"

    @property
    def name(self) -> str:
        """The pair as a person writes it: 128/256."""
        return f"{self.draw}/{self.make}"


@dataclass(frozen=True)
class Ask:
    """One fixed piece of work: which workflow kind supplies the setup,
    what words it is given, and which smoke judge reads the result."""

    id: str            # figure | item | tile
    label: str
    kind: str          # the workflow kind whose profile pick runs it
    prompt: str
    negative: str | None
    judge: str         # a judge key smoke judgeid knows


ASKS: tuple[Ask, ...] = (
    Ask("figure", "Figure (character-style still)", "still",
        FIGURE_PROMPT, cases_mod.STILL_NEGATIVE, "picture"),
    Ask("item", "Item (item-scale still)", "still",
        cases_mod.STILL_PROMPT, cases_mod.STILL_NEGATIVE, "picture"),
    Ask("tile", "Seamless tile", "tile",
        cases_mod.TILE_PROMPT, None, "tile"),
)

ASK_IDS = tuple(a.id for a in ASKS)


def ask_by_id(ask_id: str) -> Ask | None:
    for a in ASKS:
        if a.id == ask_id:
            return a
    return None


def load_pairs(path: Path | None = None) -> list[Pair]:
    """The candidate pairs from the configuration file, in file order."""
    doc = yamlio.load(path or CONFIG_FILE) or {}
    if not isinstance(doc, dict) or not isinstance(doc.get("pairs"), list):
        raise ValueError(f"{(path or CONFIG_FILE).name}: the size suite's pairs must be a list")
    pairs: list[Pair] = []
    for row in doc["pairs"]:
        if not isinstance(row, dict) or not row.get("draw") or not row.get("make"):
            raise ValueError(f"sizes.yaml: every pair needs a draw and a make size, got {row!r}")
        pairs.append(Pair(int(row["draw"]), int(row["make"])))
    if not pairs:
        raise ValueError("sizes.yaml: no candidate pairs are configured")
    return pairs


def pair_by_name(pairs: list[Pair], name: str) -> Pair | None:
    """A pair by the name a person writes (128/256) or its id (128-256)."""
    for p in pairs:
        if name in (p.name, p.id):
            return p
    return None


def derived_cases() -> dict:
    """Every derived workflow smoke case, by workflow id."""
    return {c.workflows[0]: c for c in cases_mod.derive_cases() if c.kind == "workflow"}


def case_for(ask: Ask, workflow_id: str, pair: Pair, derived: dict | None = None):
    """The smoke case this ask runs at this pair: the workflow's derived
    case, with the run's size set to the pair's make size, the ask's own
    words, and — for the stills — no reference pictures (see the module
    docstring). The fingerprint covers all of that, so a batch always
    knows exactly what it ran."""
    base = (derived or derived_cases()).get(workflow_id)
    if base is None:
        raise ValueError(f"no smoke case for workflow '{workflow_id}' — it has no saved file")
    run = dict(base.run)
    run["size"] = (pair.make, pair.make)
    run["prompt"] = ask.prompt
    run["pictures"] = []
    if ask.negative is not None:
        run["negative"] = ask.negative
    else:
        run.pop("negative", None)
    fingerprint = cases_mod._hash({
        "base": base.fingerprint, "ask": ask.id, "prompt": ask.prompt,
        "negative": ask.negative, "size": [pair.make, pair.make], "pictures": []})
    return dataclasses.replace(base, run=run, judge=ask.judge, fingerprint=fingerprint)


def fingerprint(pairs: list[Pair], asks: tuple[Ask, ...], setups: dict,
                seeds: tuple[int, ...]) -> str:
    """What a batch tested: the pairs, the asks (their words and their
    setups' case fingerprints at each pair), and the seed set. Two
    batches with different fingerprints are never compared as if they
    were one suite."""
    derived = derived_cases()
    cases = {}
    for pair in pairs:
        for ask in asks:
            case = case_for(ask, setups[ask.kind], pair, derived)
            cases[f"{pair.id}/{ask.id}"] = case.fingerprint
    return cases_mod._hash({"pairs": [p.id for p in pairs], "cases": cases,
                            "seeds": list(seeds)})
