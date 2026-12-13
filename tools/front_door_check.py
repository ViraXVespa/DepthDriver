#!/usr/bin/env python3
"""Fail when a front-door claim drifts from its registered proof status.

The registry (design/front-door-claims.yaml) lists the load-bearing
claims on the repo's own public surfaces — README.md and
docs/FEATURES.md (the showcase renders FEATURES.md, so it inherits) —
each in its registered wording, with the proof status the canonical
problem-set canon allows it (proved / arriving / scoped), the canon
situation it answers, and a pointer at its proof. The canon's binding
distinction (Marketing's problem sets, Vira's #825 respec): the
operations layer is proved; generation results are the arriving proof
and must not be presented as demonstrated until the generation phase
lands. That distinction was breached silently twice — the README
presenting generation results as demonstrated (#854) and the social
preview carrying the pre-respec pitch (#855) — and both times the
only detector was an audit run by hand from another desk. This guard
is the standing detector for the surfaces this repo owns:

- A registered claim whose wording no longer matches its surface
  fails: copy edits pass through the registry, where the claim's
  status is written down, or they do not land.
- A feature-tour row the registry does not carry fails, and a row's
  state word must agree with its registered status: a plain "works"
  needs proved, a parenthesised qualification ("works (16 GB
  measured; others untested)") needs scoped, an elaboration after
  "works:" allows either.
- An arriving claim inside the README's "Proved, not promised"
  section fails unless its bullet carries the arriving label — and
  every bullet in that section must carry at least one registered
  claim, so a new proved item cannot slip in unregistered.
- A registered figure (the smoke suite's size and composition) must
  equal the tree's own derivation (depthdriver.smoke.cases), so a
  count in the copy cannot stale as cases are added.

The guard cannot judge whether a proof is true — no guard can. It
keeps the copy consistent with the registry, the way the VRAM guard
keeps restated figures consistent with the catalog; the registry is
the reviewed record, and Marketing's claims-vs-live sweeps remain
the check on the registry itself (and on the surfaces outside this
repo — the wiki, the social preview — which this guard names as out
of scope rather than pretending to cover).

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


def normalise(text: str) -> str:
    """One claim, one shape: whitespace collapsed to single spaces and
    markdown emphasis and blockquote markers stripped, so a quote
    matches its surface across line wraps and bold markers — the
    wording is what is registered, not the typesetting."""
    text = re.sub(r"\n\s*> ?", "\n", text)
    return re.sub(r"\s+", " ", text.replace("*", "").replace("`", "")).strip()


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
    (R1/R2) refuses to ship."""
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
        for field in ("surface", "quote", "canon", "proof"):
            if not isinstance(entry.get(field), str) or not entry[field].strip():
                problems.append(f"{label}: '{field}' is missing or empty")
        if entry.get("status") not in STATUSES:
            problems.append(
                f"{label}: status {entry.get('status')!r} is not one of "
                f"{', '.join(STATUSES)}")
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


def feature_rows(text: str) -> list[tuple[str, str]]:
    """The feature tour's rows as (feature wording, state word) pairs,
    in file order. The header and separator rows are not features."""
    rows: list[tuple[str, str]] = []
    for line in text.splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) != 3:
            continue
        _mark, feature, state = cells
        if feature == "Feature" or set(feature) <= {"-", ":"}:
            continue
        rows.append((feature, state))
    return rows


def proved_bullets(readme: str) -> list[str] | None:
    """The bullets of the README's proved section, each as one
    normalised string; None when the section itself is gone (a front
    door that lost its proved account has drifted past wording)."""
    lines = readme.splitlines()
    try:
        start = next(i for i, line in enumerate(lines)
                     if line.strip() == PROVED_HEADING)
    except StopIteration:
        return None
    bullets: list[str] = []
    current: list[str] | None = None
    for line in lines[start + 1:]:
        if line.startswith("## "):
            break
        if line.startswith("- "):
            if current is not None:
                bullets.append(normalise(" ".join(current)))
            current = [line[2:]]
        elif current is not None:
            current.append(line)
    if current is not None:
        bullets.append(normalise(" ".join(current)))
    return bullets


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
    by_surface: dict[str, list[dict]] = {}
    for entry in entries:
        if isinstance(entry, dict) and isinstance(entry.get("surface"), str):
            by_surface.setdefault(entry["surface"], []).append(entry)

    # Presence: the registered wording stands on its surface.
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        surface = entry.get("surface")
        quote = entry.get("quote")
        if not isinstance(surface, str) or not isinstance(quote, str):
            continue  # check_registry names the malformed entry
        if surface not in norm:
            problems.append(f"{entry.get('id')}: surface {surface} was not read")
            continue
        if normalise(quote) not in norm[surface]:
            problems.append(
                f"{entry.get('id')}: the registered wording is not on "
                f"{surface} — the copy drifted, or the registry was not "
                f"updated with it: {quote!r}")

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

    # The feature tour: every row registered, every state word honest.
    if FEATURES in surfaces:
        rows = feature_rows(surfaces[FEATURES])
        registered = [e for e in by_surface.get(FEATURES, [])
                      if isinstance(e.get("quote"), str)]
        for feature, state in rows:
            nfeature = normalise(feature)
            covering = [e for e in registered
                        if normalise(e["quote"]) in nfeature]
            if not covering:
                problems.append(
                    f"features: the tour row {feature!r} is not in the "
                    f"registry — a feature claimed on the front door with "
                    f"no registered proof status")
                continue
            for entry in covering:
                disagreement = state_allows(state, str(entry.get("status")))
                if disagreement:
                    problems.append(f"{entry.get('id')}: {disagreement}")

    # The proved section: every bullet registered; an arriving claim
    # only where its bullet says so.
    if README in surfaces:
        bullets = proved_bullets(surfaces[README])
        if bullets is None:
            problems.append(
                f"readme: the '{PROVED_HEADING}' section is missing from "
                f"README.md")
        else:
            readme_quotes = [(e, normalise(e["quote"]))
                             for e in by_surface.get(README, [])
                             if isinstance(e.get("quote"), str)]
            for bullet in bullets:
                if not any(q in bullet for _e, q in readme_quotes):
                    problems.append(
                        f"readme: a bullet in '{PROVED_HEADING}' carries no "
                        f"registered claim: {bullet[:80]!r}…")
            for entry, quote in readme_quotes:
                if entry.get("status") != "arriving":
                    continue
                for bullet in bullets:
                    if quote in bullet and "arriving" not in bullet.lower():
                        problems.append(
                            f"{entry.get('id')}: an arriving claim sits in "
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
          f"{len(surfaces)} surfaces, every one present at its registered "
          f"proof status")
    return 0


if __name__ == "__main__":
    sys.exit(main())
