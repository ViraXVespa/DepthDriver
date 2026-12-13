#!/usr/bin/env python3
"""Fail when a front-door claim drifts from its registered proof status.

The registry (design/front-door-claims.yaml) lists the load-bearing
claims on the repo's own public surfaces — README.md and
docs/FEATURES.md (the showcase renders FEATURES.md, so it inherits) —
each with the proof status the canonical problem-set canon allows it
(proved / arriving / scoped), the canon situation it answers, and a
pointer at its proof. The canon's binding distinction (Marketing's
problem sets, Vira's #825 respec): the operations layer is proved;
generation results are the arriving proof and must not be presented
as demonstrated until the generation phase lands. That distinction
was breached silently twice — the README presenting generation
results as demonstrated (#854) and the social preview carrying the
pre-respec pitch (#855) — and both times the only detector was an
audit run by hand from another desk. This guard is the standing
detector for the surfaces this repo owns:

- The registry does not store the claims' wording. Each claim is
  marked where it stands on its surface with an HTML comment naming
  its registry id (`<!-- claim: <id> -->`); a registered claim with
  no marker, a marker naming no registered claim, and a marker on
  the wrong surface all fail. Rewording a claim is free — the copy
  is the Author's baseline, not a locked text (#1887) — but a claim
  cannot appear, vanish, or move surfaces without the registry
  knowing.
- A feature-tour row carrying no claim marker fails, and a row's
  state word must agree with the status of the claim(s) it marks:
  a plain "works" needs proved, a parenthesised qualification
  ("works (16 GB measured; others untested)") needs scoped, an
  elaboration after "works:" allows either.
- An arriving claim inside the README's "Proved, not promised"
  section fails unless its bullet carries the arriving label — and
  every bullet in that section must carry at least one claim
  marker, so a new proved item cannot slip in unregistered.
- An arriving claim's passage must carry its registered hedge, and
  a scoped claim's passage its registered scope: the registry
  records the qualification (a phrase, not the claim's wording),
  and a passage that drops it fails — the hedge is part of the
  claim's proof status, not of its copy.
- A registered figure (the smoke suite's size and composition) must
  equal the tree's own derivation (depthdriver.smoke.cases), so a
  count in the copy cannot stale as cases are added.

The guard cannot judge whether a proof is true — no guard can. It
keeps the surfaces' proof claims consistent with the registry: which
claims stand where, and at what status. The registry is the reviewed
record, and Marketing's claims-vs-live sweeps remain the check on
the registry itself (and on the surfaces outside this repo — the
wiki, the social preview — which this guard names as out of scope
rather than pretending to cover).

Run by tools/check_pr.py; run it by hand with
`python tools/front_door_check.py`.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from depthdriver import yamlio  # noqa: E402

REGISTRY = REPO / "design" / "front-door-claims.yaml"
STATUSES = ("proved", "arriving", "scoped")
DERIVATIONS = ("smoke-cases", "smoke-breakdown")
FEATURES = "docs/FEATURES.md"
README = "README.md"
PROVED_HEADING = "## Proved, not promised"
MARKER = re.compile(r"<!--\s*claim:\s*([A-Za-z0-9][A-Za-z0-9_-]*)\s*-->")


def normalise(text: str) -> str:
    """One passage, one shape: whitespace collapsed to single spaces
    and markdown emphasis and blockquote markers stripped, so a
    figure pattern matches its surface across line wraps and bold
    markers."""
    text = re.sub(r"\n\s*> ?", "\n", text)
    return re.sub(r"\s+", " ", text.replace("*", "").replace("`", "")).strip()


def claim_markers(text: str) -> list[str]:
    """The registry ids a passage marks, in order of appearance."""
    return MARKER.findall(text)


def strip_markers(text: str) -> str:
    """The passage with its claim markers removed — the markers are
    registry metadata, not copy."""
    return MARKER.sub("", text)


def load_registry(path: Path) -> list[dict]:
    doc = yamlio.load(path)
    if not isinstance(doc, dict) or not isinstance(doc.get("claims"), list):
        raise ValueError(f"{path}: the registry must be a mapping with a 'claims' list")
    return doc["claims"]


def check_registry(entries: list[dict]) -> list[str]:
    """The registry's own hygiene: every entry complete, statuses in
    the canon's vocabulary, ids unique, figures well-formed. A claim
    registered without its canon situation or its proof pointer is
    exactly the unsourced claim the canon's provenance discipline
    (R1/R2) refuses to ship. The registry carries no wording: an
    entry that stores a quote has rebuilt the second copy this
    registry exists to not be (#1887)."""
    problems: list[str] = []
    seen: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            problems.append(f"registry entry is not a mapping: {entry!r}")
            continue
        cid = entry.get("id")
        label = cid if isinstance(cid, str) and cid else "<unnamed>"
        if not isinstance(cid, str) or not cid:
            problems.append("a registry entry has no id")
        elif cid in seen:
            problems.append(f"{cid}: duplicate claim id")
        seen.add(str(cid))
        for field in ("surface", "canon", "proof"):
            if not isinstance(entry.get(field), str) or not entry[field].strip():
                problems.append(f"{label}: '{field}' is missing or empty")
        if "quote" in entry:
            problems.append(
                f"{label}: the registry no longer stores claim wording — "
                f"remove the quote and mark the claim on its surface with "
                f"<!-- claim: {label} --> instead")
        if entry.get("status") not in STATUSES:
            problems.append(
                f"{label}: status {entry.get('status')!r} is not one of "
                f"{', '.join(STATUSES)}")
        if entry.get("status") == "arriving" and (
                not isinstance(entry.get("hedge"), str)
                or not entry["hedge"].strip()):
            problems.append(
                f"{label}: an arriving claim registers its 'hedge' — the "
                f"qualification its passage must carry where it stands")
        if entry.get("status") == "scoped" and (
                not isinstance(entry.get("scope"), str)
                or not entry["scope"].strip()):
            problems.append(
                f"{label}: a scoped claim registers its 'scope' — the "
                f"qualification its passage must carry where it stands")
        figure = entry.get("figure")
        if figure is not None:
            if not isinstance(figure, dict) or figure.get("derive") not in DERIVATIONS:
                problems.append(
                    f"{label}: figure.derive must be one of {', '.join(DERIVATIONS)}")
            else:
                try:
                    re.compile(str(figure.get("pattern", "")))
                except re.error as exc:
                    problems.append(f"{label}: figure.pattern does not compile: {exc}")
                if not figure.get("pattern"):
                    problems.append(f"{label}: figure.pattern is missing")
    return problems


def feature_rows(text: str) -> list[tuple[str, str, list[str]]]:
    """The feature tour's rows as (feature wording, state word, claim
    ids the row marks), in file order. The header and separator rows
    are not features. The wording is the cell's text with its claim
    markers stripped — markers are registry metadata, not copy."""
    rows: list[tuple[str, str, list[str]]] = []
    for line in text.splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) != 3:
            continue
        _mark, feature, state = cells
        if feature == "Feature" or set(feature) <= {"-", ":"}:
            continue
        rows.append((strip_markers(feature).strip(), state,
                     claim_markers(feature)))
    return rows


def proved_bullets(readme: str) -> list[tuple[str, list[str]]] | None:
    """The bullets of the README's proved section, each as (normalised
    text, claim ids the bullet marks); None when the section itself
    is gone (a front door that lost its proved account has drifted
    past registration)."""
    lines = readme.splitlines()
    try:
        start = next(i for i, line in enumerate(lines)
                     if line.strip() == PROVED_HEADING)
    except StopIteration:
        return None
    bullets: list[tuple[str, list[str]]] = []
    current: list[str] | None = None
    for line in lines[start + 1:]:
        if line.startswith("## "):
            break
        if line.startswith("- "):
            if current is not None:
                raw = " ".join(current)
                bullets.append((normalise(strip_markers(raw)),
                                claim_markers(raw)))
            current = [line[2:]]
        elif current is not None:
            current.append(line)
    if current is not None:
        raw = " ".join(current)
        bullets.append((normalise(strip_markers(raw)), claim_markers(raw)))
    return bullets


def passages(path: str, text: str) -> list[tuple[str, list[str]]]:
    """The passages of a surface, each as (normalised text, claim ids
    it marks). A passage is the block a claim stands in: a feature
    tour row, a proved-section bullet, or a blank-line-separated
    block of the README. Hedges and scopes are judged per passage —
    a qualification standing in some other claim's passage does not
    qualify this one."""
    if path == FEATURES:
        return [(normalise(f"{feature} {state}"), marks)
                for feature, state, marks in feature_rows(text)]
    if path != README:
        return []
    found: list[tuple[str, list[str]]] = []
    lines = text.splitlines()
    try:
        start = next(i for i, line in enumerate(lines)
                     if line.strip() == PROVED_HEADING)
        end = next((i for i in range(start + 1, len(lines))
                    if lines[i].startswith("## ")), len(lines))
    except StopIteration:
        start = end = -1
    if start >= 0:
        found.extend(proved_bullets(text) or [])
    block: list[str] = []

    def flush() -> None:
        if not block:
            return
        raw = "\n".join(line for _i, line in block)
        first = block[0][0]
        if not (start >= 0 and start <= first < end):
            found.append((normalise(strip_markers(raw)),
                          claim_markers(raw)))
        block.clear()

    for i, line in enumerate(lines):
        if line.strip():
            block.append((i, line))
        else:
            flush()
    flush()
    return found


def state_allows(state: str, status: str) -> str | None:
    """Whether a feature-tour state word agrees with a registered
    status; the disagreement, in plain words, or None when they agree.
    A state word this check has never seen is itself a problem: the
    tour inventing a new way to claim is drift in a fresh hat."""
    if state == "works":
        if status != "proved":
            return (f"the tour says plain 'works' but the claim is registered "
                    f"'{status}' — a claim short of proved must carry its "
                    f"qualification in the state word")
        return None
    if state.startswith("works ("):
        if status != "scoped":
            return (f"the tour qualifies its 'works' ({state}) but the claim "
                    f"is registered '{status}', not 'scoped' — register the "
                    f"scope, or drop the qualification")
        return None
    if state.startswith("works:"):
        if status not in ("proved", "scoped"):
            return (f"the tour says '{state}' but the claim is registered "
                    f"'{status}' — an arriving claim has no 'works' state")
        return None
    return f"the tour's state word {state!r} is not a state this check knows"


def check_claims(entries: list[dict],
                 surfaces: dict[str, str],
                 derivations: dict[str, tuple[int, ...]] | None = None
                 ) -> list[str]:
    """Every drift rule over the registered claims. `surfaces` maps
    repo-relative paths to their text; `derivations` maps derivation
    names to the numbers the tree derives (see smoke_derivations)."""
    problems: list[str] = []
    norm = {path: normalise(text) for path, text in surfaces.items()}
    registered: dict[str, dict] = {}
    by_surface: dict[str, list[dict]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        if isinstance(entry.get("id"), str):
            registered[entry["id"]] = entry
        if isinstance(entry.get("surface"), str):
            by_surface.setdefault(entry["surface"], []).append(entry)

    # Registration: the markers on each surface and the registry
    # agree — every marked claim is registered to that surface, and
    # every registered claim is marked exactly once where it stands.
    for path, text in surfaces.items():
        counts: dict[str, int] = {}
        for cid in claim_markers(text):
            counts[cid] = counts.get(cid, 0) + 1
            entry = registered.get(cid)
            if entry is None:
                problems.append(
                    f"{path}: a claim marker names '{cid}', which is not "
                    f"in the registry — register the claim, or remove "
                    f"the marker")
            elif entry.get("surface") != path:
                problems.append(
                    f"{cid}: marked on {path} but registered to "
                    f"{entry.get('surface')} — a claim stands on the "
                    f"surface its registry entry names")
        for cid, count in counts.items():
            if count > 1:
                problems.append(
                    f"{cid}: marked {count} times on {path} — a claim "
                    f"stands in one place; mark it once")
        for entry in by_surface.get(path, []):
            cid = entry.get("id")
            if isinstance(cid, str) and counts.get(cid, 0) == 0:
                problems.append(
                    f"{cid}: registered to {path} but not marked there "
                    f"— the claim was dropped from the copy, or its "
                    f"marker was: mark it with <!-- claim: {cid} --> "
                    f"where it stands, or remove the registry entry")

    # Hedges and scopes: an arriving claim's passage carries its
    # registered hedge; a scoped claim's passage carries its
    # registered scope. The phrase is the qualification, not the
    # claim's wording — rewording around it is free; dropping it
    # presents the claim as more than its registered status.
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        phrase = entry.get("hedge") or entry.get("scope")
        if not isinstance(phrase, str) or not phrase.strip():
            continue  # check_registry names the missing qualification
        surface = entry.get("surface")
        cid = entry.get("id")
        if surface not in surfaces or not isinstance(cid, str):
            continue
        standing = [text for text, marks in passages(surface,
                                                     surfaces[surface])
                    if cid in marks]
        if not standing:
            continue  # the registration rules name the missing marker
        needle = normalise(phrase).lower()
        if not any(needle in text.lower() for text in standing):
            kind = "hedge" if entry.get("hedge") else "scope"
            problems.append(
                f"{cid}: the claim's passage on {surface} does not "
                f"carry its registered {kind} {phrase!r} — a claim "
                f"short of proved stands with its qualification where "
                f"it stands, or is re-registered at the status its "
                f"passage actually claims")

    # Figures: a registered number equals the tree's own derivation.
    for entry in entries:
        if not isinstance(entry, dict) or not entry.get("figure"):
            continue
        figure = entry["figure"]
        surface = entry.get("surface")
        if surface not in norm:
            continue
        match = re.search(str(figure["pattern"]), norm[surface])
        if not match:
            problems.append(
                f"{entry.get('id')}: the figure pattern is not on {surface}: "
                f"{figure['pattern']!r}")
            continue
        if derivations is None or figure["derive"] not in derivations:
            problems.append(
                f"{entry.get('id')}: derivation {figure['derive']!r} was not "
                f"supplied, so the figure could not be checked")
            continue
        found = tuple(int(g) for g in match.groups())
        if found != derivations[figure["derive"]]:
            problems.append(
                f"{entry.get('id')}: {surface} says {found} but the tree "
                f"derives {derivations[figure['derive']]} "
                f"({figure['derive']}) — the figure drifted")

    # The feature tour: every row marked, every state word honest
    # against the status of the claim(s) the row marks.
    if FEATURES in surfaces:
        for feature, state, marks in feature_rows(surfaces[FEATURES]):
            if not marks:
                problems.append(
                    f"features: the tour row {feature!r} carries no claim "
                    f"marker — a feature claimed on the front door with "
                    f"no registered proof status")
                continue
            for cid in marks:
                entry = registered.get(cid)
                if entry is None or entry.get("surface") != FEATURES:
                    continue  # the registration rules name it
                disagreement = state_allows(state, str(entry.get("status")))
                if disagreement:
                    problems.append(f"{cid}: {disagreement}")

    # The proved section: every bullet marked; an arriving claim
    # only where its bullet says so.
    if README in surfaces:
        bullets = proved_bullets(surfaces[README])
        if bullets is None:
            problems.append(
                f"readme: the '{PROVED_HEADING}' section is missing from "
                f"README.md")
        else:
            for text, marks in bullets:
                readme_marks = [cid for cid in marks
                                if registered.get(cid, {}).get("surface")
                                == README]
                if not readme_marks:
                    problems.append(
                        f"readme: a bullet in '{PROVED_HEADING}' carries "
                        f"no claim marker: {text[:80]!r}…")
                    continue
                for cid in readme_marks:
                    if registered[cid].get("status") != "arriving":
                        continue
                    if "arriving" not in text.lower():
                        problems.append(
                            f"{cid}: an arriving claim sits in "
                            f"'{PROVED_HEADING}' without the arriving label "
                            f"on its bullet — the #854 shape: generation "
                            f"results presented as demonstrated")
    return problems


def smoke_derivations() -> dict[str, tuple[int, ...]]:
    """The figures the tree itself derives: the smoke suite's size and
    composition, from the same derivation the suite runs by."""
    from depthdriver.smoke.cases import derive_cases

    counts: dict[str, int] = {}
    total = 0
    for case in derive_cases():
        counts[case.kind] = counts.get(case.kind, 0) + 1
        total += 1
    return {
        "smoke-cases": (total,),
        "smoke-breakdown": (counts.get("workflow", 0), counts.get("action", 0),
                            counts.get("op", 0)),
    }


def main() -> int:
    try:
        entries = load_registry(REGISTRY)
    except (OSError, ValueError) as exc:
        print(f"front_door_check: the registry could not be read: {exc}")
        return 1
    problems = check_registry(entries)
    surfaces: dict[str, str] = {}
    for entry in entries:
        if isinstance(entry, dict) and isinstance(entry.get("surface"), str):
            path = REPO / entry["surface"]
            if entry["surface"] in surfaces:
                continue
            if not path.is_file():
                problems.append(
                    f"{entry.get('id')}: surface {entry['surface']} does not exist")
                continue
            surfaces[entry["surface"]] = path.read_text(encoding="utf-8")
    needs_figures = any(isinstance(e, dict) and e.get("figure") for e in entries)
    derivations = smoke_derivations() if needs_figures else None
    problems += check_claims(entries, surfaces, derivations)
    for problem in problems:
        print(f"front_door_check: {problem}")
    if problems:
        print(f"front_door_check: {len(problems)} front-door claim(s) drifted "
              f"from design/front-door-claims.yaml")
        return 1
    print(f"front_door_check: {len(entries)} claims registered across "
          f"{len(surfaces)} surfaces, every one marked at its registered "
          f"proof status")
    return 0


if __name__ == "__main__":
    sys.exit(main())
