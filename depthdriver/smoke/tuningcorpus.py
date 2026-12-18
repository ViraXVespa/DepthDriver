"""The tuning corpus's bar set: what a specimen must state to stand
in a bar, and the check that refuses a set that states less
(issue #2340).

The occasion is one broken test. action:generate@decoration/art
stood in the smoke corpus's bar set through three bar runs as a
defect specimen whose expected answer flipped between standings —
a proper wooden barrel at one (pass), a solid black cylinder at
the next two (fail) — and whose defect no read in the chain could
settle. Its enrolment asked one question (the reviewer missed a
real defect on the case's current material, verified by viewing)
and the answer was true; the questions that would have caught the
state were never asked, because the corpus's enrolment form has
no field for their answers:

- No settling route. A defect specimen enrols with the read that
  settles its decisive property named — a standing measure, or a
  claim class the composition gate can arbitrate because a
  measurement corroborates or refutes claims of that class. The
  mesh corpus's enrolment form asks this in its own vocabulary
  (a harvested defect entry carries its `construction_check`);
  the smoke form never adopted the equivalent. A defect no route
  reaches is residue under the composition ruling, and residue
  does not stand in a bar's denominators: it stands in the corpus
  record as a named residue specimen, revisited when a read for
  its class lands.
- No pinned material. A specimen's picture is either reproduced —
  pinned by the case's inputs or construction, so a re-run
  reproduces it and the expected answer is a property of the
  case — or drawn: a free sample of a generator over a text ask,
  whose content nothing pins. A drawn specimen enrols only with
  its material pinned: the viewed artifact itself, held in the
  corpus's keeping with its sha256 stated, and the bar reviews
  that artifact. A drawn specimen standing on a live entry is a
  sample, not a specimen; its answer is a property of the draw.

A specimen statement is one JSON-shaped record:

    {"case": "workflow:sd15", "side": "defect", "expected": "fail",
     "fingerprint": "<the standing it is read at>",
     "decisive": "the card's contents: count, pairing, fill",
     "settles": {"kind": "measure",
                 "name": "contents reads (judge_contents)"},
     "material": {"kind": "reproduced"}}

`settles.kind` is "measure" or "claims" for a defect specimen
(its catch route), "reads" for a good specimen (the reads its
pass rests on, named in `names`), and "residue" for a specimen
no route reaches — which this check refuses inside a bar set,
because a bar set is what it is given. `material.kind` is
"reproduced", or "drawn" with `pinned_sha256` (and `pinned_name`
for the keeping's own reference) stated.

The check is called where the set is consumed: a pilot or bar
staging writes its set in this form and its prep runs
`check_bar_set` before the channel spends. Its known-answer
fixtures are the broken test's own record — the r8 statement of
decoration/art refuses on all three legs, and the cured set
passes whole (tests/unit/test_tuningcorpus.py). It is the sole
proof of the enrolment behaviour; the failure it prevents is
that bar.
"""

from __future__ import annotations

__all__ = ["check_bar_set", "SIDES", "SETTLES_KINDS", "MATERIAL_KINDS"]

SIDES = ("good", "defect")
SETTLES_KINDS = ("measure", "claims", "reads", "residue")
MATERIAL_KINDS = ("reproduced", "drawn")

_EXPECTED_FOR_SIDE = {"good": "pass", "defect": "fail"}
_CATCH_KINDS = ("measure", "claims")


def _is_sha256(value) -> bool:
    return (isinstance(value, str) and len(value) == 64
            and all(c in "0123456789abcdef" for c in value.lower())
            and value == value.lower())


def check_bar_set(specimens) -> list[str]:
    """The problems standing in a proposed bar set, in plain words.

    `specimens` is the set as data: a list of specimen statements
    in the form this module's docstring states. An empty list of
    problems is a set that may stand in a bar; anything else is a
    refusal, and the staging that reads it spends nothing.
    """
    problems: list[str] = []
    if not isinstance(specimens, list) or not specimens:
        return ["the bar set is empty or not a list of specimen statements"]
    seen: set[str] = set()
    for spec in specimens:
        if not isinstance(spec, dict):
            problems.append(f"a specimen statement is not a record: {spec!r}")
            continue
        case = spec.get("case")
        label = case if isinstance(case, str) and case else "<unnamed>"
        if not isinstance(case, str) or not case:
            problems.append("a specimen statement names no case")
        elif case in seen:
            problems.append(f"{case}: the case stands in the set twice")
        else:
            seen.add(case)
        side = spec.get("side")
        if side not in SIDES:
            problems.append(f"{label}: side {side!r} is not one of {SIDES}")
            side = None
        expected = spec.get("expected")
        if expected not in ("pass", "fail"):
            problems.append(f"{label}: expected {expected!r} is not 'pass' or 'fail'")
        elif side is not None and expected != _EXPECTED_FOR_SIDE[side]:
            problems.append(
                f"{label}: a {side} specimen's expected answer is "
                f"{_EXPECTED_FOR_SIDE[side]!r}, not {expected!r}")
        if not spec.get("fingerprint"):
            problems.append(f"{label}: no fingerprint stands — the standing "
                            "it is read at is unstated")
        if not (isinstance(spec.get("decisive"), str) and spec["decisive"].strip()):
            problems.append(f"{label}: no decisive property is named — "
                            "the property its verdict turns on is unstated")
        settles = spec.get("settles")
        if not isinstance(settles, dict) or settles.get("kind") not in SETTLES_KINDS:
            problems.append(f"{label}: no settling route is stated — "
                            "settles.kind is not one of "
                            f"{SETTLES_KINDS}")
        else:
            kind = settles["kind"]
            if kind == "residue":
                problems.append(
                    f"{label}: the specimen stands as residue — no read "
                    "reaches its decisive property — inside a bar set; "
                    "residue specimens stand in the corpus record, "
                    "outside the bar's denominators")
            if side == "defect" and kind not in _CATCH_KINDS:
                problems.append(
                    f"{label}: a defect specimen names no catch route — "
                    "settles.kind must be 'measure' or 'claims', the "
                    "routes a defect can be caught by")
            elif kind in _CATCH_KINDS and not (
                    isinstance(settles.get("name"), str)
                    and settles["name"].strip()):
                problems.append(
                    f"{label}: the {kind} route names no read — the "
                    "settling read is unstated")
            elif kind == "reads" and not (
                    isinstance(settles.get("names"), list)
                    and settles["names"]
                    and all(isinstance(n, str) and n.strip()
                            for n in settles["names"])):
                problems.append(
                    f"{label}: the reads route names no reads — the "
                    "reads its pass rests on are unstated")
        material = spec.get("material")
        if not isinstance(material, dict) or material.get("kind") not in MATERIAL_KINDS:
            problems.append(f"{label}: no material class is stated — "
                            "material.kind is not one of "
                            f"{MATERIAL_KINDS}")
        elif material["kind"] == "drawn" and not _is_sha256(material.get("pinned_sha256")):
            problems.append(
                f"{label}: the specimen's material is drawn — a free "
                "sample nothing pins — and no pinned artifact stands "
                "with it (pinned_sha256 unstated); a drawn specimen "
                "enrols only with the viewed artifact itself held in "
                "the corpus's keeping")
    return problems
