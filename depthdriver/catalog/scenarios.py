"""Scenarios: contributable routes to an outcome (schema dd.scenario/1).

A scenario is a small YAML file that names an outcome in plain words and the
features that reach it: subject types, bricks and pipeline ops pinned as
`id@major`, workflow kinds as unpinned slots, and the style packs it is known
to work with (docs/design/scenarios.md §5.6). Files live in two tiers, like
bricks and packs: the game's own `depthdriver/scenarios/<id>.yaml` is found
first, then the shipped `scenarios/<id>.yaml`; a game file with the same id
replaces the shipped one whole — files are never merged.

This module is the one place that loads, validates, matches, resolves and
applies scenarios, so the CLI, the JSON API, the MCP tools and the studio
card all read the same resolve report (§5.9, decision R5). Matching is
keywords only (§5.7, question 29): deterministic, no model, no cloud call.
Apply never overwrites a game's differing file silently (§5.7): a version
difference is a choice on the preview, and keeping yours relabels the route
"Built from parts, untested together".
"""
from __future__ import annotations

import re
from pathlib import Path

from depthdriver import shared, yamlio
from depthdriver.catalog import bricks as bricks_mod
from depthdriver.config.schema import validate
from depthdriver import shipcatalog as catalog
from depthdriver import hwprofiles as profiles
from depthdriver.style import packs as packs_mod

SCHEMA = "dd.scenario/1"
UNTESTED_LABEL = "Built from parts, untested together"
_PIN = re.compile(r"^[a-z0-9][a-z0-9_-]*@[0-9]+$")


# ---- loading -----------------------------------------------------------------

def parse_pin(ref: object) -> tuple[str, str] | None:
    """An `id@major` pin as (id, major), or None when it is not one."""
    if not isinstance(ref, str) or not _PIN.match(ref):
        return None
    name, _, major = ref.partition("@")
    return name, major


def _major(version: object) -> str:
    return str(version or "").split(".")[0]


def normalize_scenario(doc: object) -> dict:
    """Return a loaded scenario file with defaults filled in.

    Refused in plain words on an unknown schema or a bad shape."""
    if not isinstance(doc, dict):
        raise ValueError("a scenario file must be a mapping with schema dd.scenario/1")
    problems = validate(doc, "scenario", "scenario.yaml")
    if problems:
        raise ValueError("; ".join(problems))
    out = dict(doc)
    uses = dict(out.get("uses") or {})
    for key in ("types", "bricks", "ops", "kinds"):
        uses[key] = list(uses.get(key) or [])
    out["uses"] = uses
    out.setdefault("styles", [])
    out.setdefault("fits", [])
    out.setdefault("notes", [])
    return out


def load_scenario(path: str | Path) -> dict:
    """Load one scenario file from disk and return it with defaults filled in."""
    return normalize_scenario(yamlio.load(Path(path)))


def public_scenario(scenario: dict) -> dict:
    """A scenario as the surfaces show it: the file's own keys, no internals."""
    return {k: v for k, v in scenario.items() if not str(k).startswith("_")}


def scenario_summary(scenario: dict) -> dict:
    """One scenario as a list row: what it is and where it lives."""
    return {"id": scenario.get("id"), "version": scenario.get("version"),
            "label": scenario.get("label", ""), "asks": list(scenario.get("asks") or []),
            "source": scenario.get("_source", ""), "path": scenario.get("_path", "")}


def _scan(root: Path, source: str, prefix: str, seen: set, found: list, broken: list) -> None:
    """One tier of scenarios: every `<id>.yaml` directly under `root`."""
    if not root.is_dir():
        return
    for path in sorted(root.glob("*.yaml")):
        rel = f"{prefix}/{path.name}"
        try:
            doc = load_scenario(path)
        except Exception as exc:  # a file that will not load is listed, never fatal
            broken.append({"path": rel, "problem": str(exc).splitlines()[0] if str(exc) else "will not load"})
            continue
        sid = str(doc.get("id") or path.stem)
        if sid in seen:
            continue  # an earlier tier already named this scenario; the game is found first
        seen.add(sid)
        doc["_source"] = source
        doc["_path"] = rel
        doc["_file"] = str(path)
        found.append(doc)


def list_scenarios(game_root: str | Path) -> dict:
    """Every scenario DepthDriver can list, the game's tier first.

    A scenario file that will not load is listed under `broken` with the
    reason in plain words, and never breaks the list."""
    game_root = Path(game_root)
    found: list[dict] = []
    broken: list[dict] = []
    seen: set[str] = set()
    _scan(game_root / "depthdriver" / "scenarios", "game", "depthdriver/scenarios", seen, found, broken)
    _scan(shared("scenarios"), "builtin", "scenarios", seen, found, broken)
    return {"scenarios": found, "broken": broken}


def get_scenario(game_root: str | Path, scenario_id: str) -> dict | None:
    """One scenario by id (the game's tier first), or None when none answers it."""
    for doc in list_scenarios(game_root)["scenarios"]:
        if doc.get("id") == scenario_id:
            return doc
    return None


# ---- validation (dd check, §5.6) ----------------------------------------------

def _brick_rows(game_root: Path) -> list[dict]:
    return bricks_mod.list_bricks(game_root)["bricks"]


def _starter_types() -> dict[str, dict]:
    """The starter types `dd init` ships, id -> the type document."""
    from depthdriver import PKG_DIR
    folder = PKG_DIR / "templates" / "project" / "depthdriver" / "types"
    if not folder.is_dir():
        return {}
    out: dict[str, dict] = {}
    for path in sorted(folder.glob("*.yaml")):
        try:
            doc = yamlio.load(path)
        except Exception:  # an unreadable starter is the starter tests' problem, not a scenario's
            continue
        if isinstance(doc, dict) and doc.get("id"):
            out[str(doc["id"])] = doc
    return out


def _type_version(spec: dict | None) -> str:
    """A type's version: the one its file declares, or 1.0.0 when it declares
    none — the packs rule, so a type written before versions existed still
    satisfies the @1 pins written against it."""
    return str((spec or {}).get("version") or "1.0.0")


def _known_ops(game) -> dict:
    """The ops DepthDriver can run here, id -> the Op (whose version an op
    pin checks against)."""
    from depthdriver import ops as dd_ops
    notes: list[str] = []
    try:
        return dict(dd_ops.available_ops(game, None, notes))
    except Exception:  # a broken game ops folder is dd check's other lines' job
        return dict(dd_ops.builtin_ops())


def validate_scenario(game, scenario: dict) -> list[str]:
    """Semantic problems in one loaded scenario, in plain words (empty = usable).

    The schema already checked the shape; this checks what it cannot: pins
    that name nothing in any tier, pins no available version satisfies,
    workflow kinds the catalog does not have, style refs no pack answers,
    `makes` types missing from `uses.types`, and links that do not fit."""
    from depthdriver.data import load_relations, relation_for

    where = f"scenario {scenario.get('id')!r}"
    out: list[str] = []
    uses = scenario.get("uses") or {}
    game_root = Path(game.root)
    bricks = _brick_rows(game_root)
    starters = _starter_types()
    known_ops = _known_ops(game)

    def check_pin(kind: str, ref: object, exists, versions) -> None:
        pin = parse_pin(ref)
        if pin is None:
            out.append(f"{where}: {kind} {ref!r} is not a pin like 'name@1'")
            return
        name, major = pin
        if not exists(name):
            out.append(f"{where}: {kind} {name!r} is not in any catalog DepthDriver can see")
            return
        if major not in versions(name):
            have = ", ".join(sorted(versions(name))) or "none"
            out.append(f"{where}: {kind} {name!r} has no version @{major} (found major {have})")

    def type_versions(name: str) -> set[str]:
        # The game's own type answers first (it shadows a starter of the
        # same id, as resolve reads it); a starter answers for a type the
        # game could still add.
        if name in game.types:
            return {_major(_type_version(game.types[name]))}
        if name in starters:
            return {_major(_type_version(starters[name]))}
        return set()

    for ref in uses.get("types") or []:
        check_pin("type", ref,
                  lambda n: n in game.types or n in starters,
                  type_versions)
    for ref in uses.get("bricks") or []:
        check_pin("brick", ref,
                  lambda n: any(b["id"] == n for b in bricks),
                  lambda n: {_major(b.get("version")) for b in bricks if b["id"] == n})
    for ref in uses.get("ops") or []:
        check_pin("op", ref,
                  lambda n: n in known_ops,
                  lambda n: {_major(known_ops[n].version)})
    for kind in uses.get("kinds") or []:
        if kind not in profiles.KINDS:
            out.append(f"{where}: workflow kind {kind!r} is not a kind DepthDriver knows")
    for ref in scenario.get("styles") or []:
        if ref == "any":
            continue
        try:
            pack = packs_mod.resolve_pack(game_root, ref)
        except ValueError:
            pack = None
        if pack is None:
            out.append(f"{where}: style {ref!r} is not a pack DepthDriver can see")

    pinned_types = set()
    for ref in uses.get("types") or []:
        pin = parse_pin(ref)
        if pin:
            pinned_types.add(pin[0])
    makes = scenario.get("makes") or []
    as_names = [m.get("as") for m in makes]
    if len(set(as_names)) != len(as_names):
        out.append(f"{where}: two outlines share the same name in 'makes'")
    try:
        relations = load_relations(game)
    except ValueError:
        relations = {"relations": []}
    by_as = {m.get("as"): m for m in makes}
    for outline in makes:
        if outline.get("type") not in pinned_types:
            out.append(f"{where}: makes a {outline.get('type')!r} but does not pin it in uses.types")
        link = outline.get("link")
        if not link:
            continue
        target = by_as.get(link.get("to"))
        if target is None:
            out.append(f"{where}: outline {outline.get('as')!r} links to {link.get('to')!r}, "
                       f"which this scenario does not make")
            continue
        rel = relation_for(relations, str(link.get("rel") or ""))
        if rel is None:  # the link may name the relation by its inverse (worn_by for wears)
            rel = next((r for r in relations.get("relations") or []
                        if r.get("inverse") == link.get("rel")), None)
            if rel is not None:
                if target.get("type") not in (rel.get("from") or []) or outline.get("type") not in (rel.get("to") or []):
                    out.append(f"{where}: link {link.get('rel')!r} does not go from a "
                               f"{target.get('type')} to a {outline.get('type')} in this game")
                continue
        if rel is not None:
            if outline.get("type") not in (rel.get("from") or []) or target.get("type") not in (rel.get("to") or []):
                out.append(f"{where}: link {link.get('rel')!r} does not go from a "
                           f"{outline.get('type')} to a {target.get('type')} in this game")
    if not scenario.get("asks"):
        out.append(f"{where}: asks is empty — say what a person might type for this outcome")
    return out


def check_problems(game) -> list[str]:
    """Every scenario problem `dd check` reports: broken files, then semantics."""
    found = list_scenarios(game.root)
    out = [f"{b['path']}: {b['problem']}" for b in found["broken"]]
    for scenario in found["scenarios"]:
        out += validate_scenario(game, scenario)
    return out


# ---- resolve (§5.7) -------------------------------------------------------------

def _type_label(game, type_id: str) -> str:
    spec = game.types.get(type_id) or {}
    return str(spec.get("label") or type_id)


def _outline_name(base: str, label: str, first: bool) -> str:
    """The name of one subject Apply creates. The first one keeps the bare
    name; each later one adds its type's label. An outline Apply skips does
    not count, so Preview and Apply stay on the same names (issue #1279)."""
    return base if first else f"{base} {label.lower()}"


def _feature(kind: str, ref: str, name: str, words: str) -> dict:
    return {"kind": kind, "ref": ref, "id": name, "words": words}


def resolve_scenario(game, scenario: dict, profile: dict | None = None,
                     marks: dict | None = None, active_pack: dict | None = None) -> dict:
    """One scenario against one game and one profile: the shared resolve report.

    Every feature the scenario names is sorted into one of four buckets —
    `have` (You have this), `would_add` (Would add), `conflicts` (Different
    version) and `not_available` (Not available) — each entry named in plain
    words. The studio card, the CLI, the JSON API and the MCP tools all
    render this one report, so they can never disagree."""
    game_root = Path(game.root)
    uses = scenario.get("uses") or {}
    have: list[dict] = []
    would_add: list[dict] = []
    conflicts: list[dict] = []
    not_available: list[dict] = []
    bricks = _brick_rows(game_root)
    starters = _starter_types()
    known_ops = _known_ops(game)

    for ref in uses.get("types") or []:
        pin = parse_pin(ref) or (str(ref), "")
        name, major = pin
        label = _type_label(game, name)
        if name in game.types:
            version = _type_version(game.types[name])
            if _major(version) == major:
                have.append(_feature("type", ref, name, f"{label} type"))
            else:
                conflicts.append(_feature("type", ref, name,
                                          f"{label} type: you have version {version}, "
                                          f"this route was tested with @{major}"))
        elif name in starters:
            version = _type_version(starters[name])
            if _major(version) == major:
                would_add.append(_feature("type", ref, name, f"{label} type"))
            else:
                conflicts.append(_feature("type", ref, name,
                                          f"{label} type: version {version} is available, "
                                          f"this route was tested with @{major}"))
        else:
            not_available.append(_feature("type", ref, name, f"{label} type"))
    for ref in uses.get("bricks") or []:
        pin = parse_pin(ref) or (str(ref), "")
        name, major = pin
        rows = [b for b in bricks if b["id"] == name]
        game_rows = [b for b in rows if b["source"] == "game"]
        label = (rows[0].get("label") if rows else "") or name
        if any(_major(b.get("version")) == major for b in game_rows):
            have.append(_feature("brick", ref, name, f"{label} brick"))
        elif game_rows:
            have_major = _major(game_rows[0].get("version"))
            conflicts.append(_feature("brick", ref, name,
                                      f"{label} brick: you have version {game_rows[0].get('version')}, "
                                      f"this route was tested with @{major}"))
        elif any(_major(b.get("version")) == major for b in rows):
            would_add.append(_feature("brick", ref, name, f"{label} brick"))
        elif rows:
            conflicts.append(_feature("brick", ref, name,
                                      f"{label} brick: version {rows[0].get('version')} is available, "
                                      f"this route was tested with @{major}"))
        else:
            not_available.append(_feature("brick", ref, name, f"{label} brick"))
    for ref in uses.get("ops") or []:
        pin = parse_pin(ref) or (str(ref), "")
        name, major = pin
        if name in known_ops:
            version = str(known_ops[name].version or "1.0.0")
            if _major(version) == major:
                have.append(_feature("op", ref, name, f"{name} tool"))
            else:
                conflicts.append(_feature("op", ref, name,
                                          f"{name} tool: you have version {version}, "
                                          f"this route was tested with @{major}"))
        else:
            not_available.append(_feature("op", ref, name, f"{name} tool"))

    kind_rows: list[dict] = []
    # A mark's words are the mark's: "Marked working" is a person's claim, kept
    # apart from file presence (missing/saved) and from smoke run proof.
    state_words = {"working": "Marked working", "broken": "Marked broken"}
    for kind in uses.get("kinds") or []:
        wid, by = profiles.pick(kind, game.models, profile)
        workflow = catalog.workflow(wid) if wid else None
        if workflow is None:
            kind_rows.append({"kind": kind, "workflow": None, "workflow_label": "",
                              "state": "missing", "words": f"{catalog.KIND_WORDS.get(kind, kind)} — not set up yet"})
            not_available.append(_feature("kind", kind, kind, catalog.KIND_WORDS.get(kind, kind)))
            continue
        state = catalog.workflow_file_state(workflow)
        if marks:
            marked = ((marks.get("workflows") or {}).get(wid) or {}).get("state")
            if marked in state_words:
                state = marked
        words_state = state_words.get(state, "Not set up yet" if state == "missing" else "Not marked yet")
        kind_rows.append({"kind": kind, "workflow": wid, "workflow_label": workflow.get("label", wid),
                          "state": state,
                          "words": f"{workflow.get('label', wid)} — {words_state}"})
        have.append(_feature("kind", kind, kind,
                             f"{catalog.KIND_WORDS.get(kind, kind)} — {workflow.get('label', wid)}"))

    # Style fit (§5.7): what the scenario claims vs the game's active pack.
    styles_line = ""
    untested = bool(conflicts)
    style_refs = [s for s in scenario.get("styles") or []]
    if style_refs == ["any"]:
        styles_line = "Works with any style pack"
    elif style_refs:
        labels = []
        matched = False
        for ref in style_refs:
            try:
                pack = packs_mod.resolve_pack(game_root, ref)
            except ValueError:
                pack = None
            if pack is not None:
                labels.append(str(pack.get("label") or pack.get("id")))
                if active_pack and str(active_pack.get("id")) == str(pack.get("id")):
                    matched = True
        if matched and active_pack:
            styles_line = f"Known to work with your style ({active_pack.get('label') or active_pack.get('id')})"
        elif labels:
            mine = f"; your game uses {active_pack.get('label') or active_pack.get('id')} — untested together" if active_pack else ""
            styles_line = f"Known to work with {', '.join(labels)}{mine}"
            if active_pack:
                untested = True
        else:
            styles_line = "Known to work with a style pack this game does not have"
    profile_id = (profile or {}).get("id")
    if profile_id and profile_id in (scenario.get("fits") or []):
        fits_line = f"Measured on a PC like yours ({(profile or {}).get('vram_gb', '?')} GB)"
    else:
        fits_line = "No measurements on a PC like yours yet"

    makes_words = makes_sentence(game, scenario)
    return {
        "scenario": scenario_summary(scenario),
        "label": scenario.get("label", ""),
        "makes": list(scenario.get("makes") or []),
        "makes_words": makes_words,
        "have": have, "would_add": would_add, "conflicts": conflicts,
        "not_available": not_available,
        "kinds": kind_rows,
        "styles": styles_line,
        "fits": fits_line,
        "notes": [n for n in scenario.get("notes") or [] if isinstance(n, dict)],
        "route_label": UNTESTED_LABEL if untested else "",
        "problems": validate_scenario(game, scenario),
    }


def makes_sentence(game, scenario: dict) -> str:
    """The outlines in plain words: "Makes a hero, and outfits worn by the hero"."""
    parts = []
    labels = {m.get("as"): _type_label(game, str(m.get("type") or "")).lower()
              for m in scenario.get("makes") or []}
    for outline in scenario.get("makes") or []:
        words = f"a {labels.get(outline.get('as'), outline.get('type'))}"
        if outline.get("many"):
            words += " (as many as you need)"
        link = outline.get("link")
        if link and link.get("to") in labels:
            words += f" {str(link.get('rel') or '').replace('_', ' ')} the {labels[link['to']]}"
        parts.append(words)
    if not parts:
        return "Makes nothing"
    return "Makes " + ", and ".join(parts) if len(parts) > 1 else "Makes " + parts[0]


# ---- find (§5.7) ------------------------------------------------------------------

def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


# Filler words carry no route signal (§5.7): a label and a request that
# share only these have not been shown to be about the same thing.
_FILLER_WORDS = frozenset({
    "a", "an", "the", "and", "or", "of", "to", "in", "on", "at", "by",
    "for", "with", "as", "is", "are", "was", "were", "be", "been", "it",
    "its", "who", "whom", "that", "this",
})


def _content_words(text: str) -> set[str]:
    return {word for word in _tokens(text) if word not in _FILLER_WORDS}


def _phrase_in(phrase: list[str], tokens: list[str]) -> bool:
    """The phrase's words appear whole, in order, in the token list."""
    size = len(phrase)
    return size > 0 and any(tokens[start:start + size] == phrase
                            for start in range(len(tokens) - size + 1))


def find_scenarios(game, query: str, profile: dict | None = None,
                   marks: dict | None = None, active_pack: dict | None = None) -> list[dict]:
    """Up to three matches for the words, each with its resolve report.

    Deterministic ranking, the same on every surface: more matched asks
    first, then a label match, then measured evidence for this profile,
    then id order."""
    profile_id = (profile or {}).get("id")
    query_tokens = _tokens(query)
    query_words = _content_words(query)
    scored = []
    for scenario in list_scenarios(game.root)["scenarios"]:
        phrase_hits = sum(1 for ask in scenario.get("asks") or []
                          if isinstance(ask, str) and ask.strip()
                          and _phrase_in(_tokens(ask), query_tokens))
        label_words = _content_words(str(scenario.get("label") or ""))
        shared = label_words & query_words
        label_hit = 1 if shared and len(shared) >= min(2, len(label_words)) else 0
        if not phrase_hits and not label_hit:
            continue
        fits_hit = 1 if profile_id and profile_id in (scenario.get("fits") or []) else 0
        scored.append((-phrase_hits, -label_hit, -fits_hit, str(scenario.get("id")),
                       scenario))
    scored.sort(key=lambda row: row[:4])
    return [resolve_scenario(game, row[4], profile=profile, marks=marks, active_pack=active_pack)
            for row in scored[:3]]


# ---- apply (§5.8 preview, §5.3 step 4) ---------------------------------------------

def _ends_words(type_ids) -> str:
    """A relation's declared ends in plain words: 'a slime', 'a slime or a coin'."""
    words = [f"a {t}" for t in type_ids or []]
    if not words:
        return "nothing"
    if len(words) == 1:
        return words[0]
    return ", ".join(words[:-1]) + f" or {words[-1]}"


def _link_refusal(relations: dict, src_type: str, rel_name: str, dst_type: str) -> str | None:
    """Why this game's relations refuse the link src -rel-> dst, in plain
    words — or None when the link fits, or when no relation declares the
    name (the link is then untyped and any ends go).

    Mirrors the choice Apply makes: the relation the name declares first,
    then the one that declares the name as its inverse — that link is
    stored under the declaring relation, from the target, so its ends
    must fit the other way round."""
    rows = relations.get("relations") or []
    declared = next((r for r in rows if r.get("id") == rel_name), None)
    if declared is not None:
        if src_type in (declared.get("from") or []) and dst_type in (declared.get("to") or []):
            return None
        return (f"this game's '{rel_name}' goes from {_ends_words(declared.get('from'))} "
                f"to {_ends_words(declared.get('to'))}, not from a {src_type} to a {dst_type}")
    inverse = next((r for r in rows if r.get("inverse") == rel_name), None)
    if inverse is not None:
        if dst_type in (inverse.get("from") or []) and src_type in (inverse.get("to") or []):
            return None
        return (f"this game's '{inverse.get('id')}' goes from {_ends_words(inverse.get('from'))} "
                f"to {_ends_words(inverse.get('to'))}, so '{rel_name}' does not link "
                f"a {src_type} to a {dst_type}")
    return None


def _relations_of(game) -> dict:
    """The game's relations for a link read; an unreadable file reads as
    none declared, the same fallback validate and Apply already use."""
    from depthdriver.data import load_relations
    try:
        return load_relations(game)
    except ValueError:
        return {"relations": []}


def provenance(scenario: dict) -> str:
    """The stamp Apply writes on each subject it creates (OQ1)."""
    return f"{scenario.get('id')}@{scenario.get('version')}"


def plan_apply(game, scenario: dict, name: str, keep_mine: bool = False,
               report: dict | None = None) -> dict:
    """What Apply would do, without doing it: the preview sheet's data.

    Lists every file it would add or change and every subject it would
    create. A would-add type is not one of those files: Apply copies bricks
    only, and an outline whose type the game does not have is not a subject
    the preview names. Conflicts (§5.7) ride along as choices: keeping yours
    leaves the differing feature out and relabels the route untested.
    A link the game's relations refuse is named in `links_not_made`, the
    same rows Apply reports when it does not make the link.

    `report` is a resolve report the caller already computed for this same
    game and scenario (Apply does, for its would-add bricks): resolving is
    a pure read, so sharing it changes no answer — it only stops Apply
    paying for the same full resolve twice."""
    if report is None:
        report = resolve_scenario(game, scenario)
    files: list[dict] = []
    for feature in report["would_add"]:
        # A would-add starter type stays in the resolve report. Apply does
        # not write its file, so the preview must not promise one (issue #1278).
        if feature["kind"] != "brick":
            continue
        files.append({"path": f"depthdriver/bricks/{feature['id']}/brick.yaml",
                      "words": f"Add the {feature['words']}"})
    subjects = []
    base = (name or "").strip()
    made = False
    for outline in scenario.get("makes") or []:
        type_id = str(outline.get("type") or "")
        # Apply skips a type the game does not have, and that outline does
        # not take the bare name. The preview names only the subjects Apply
        # will create, in that order (issue #1279).
        if type_id not in game.types:
            continue
        label = _type_label(game, type_id)
        subject_name = _outline_name(base, label, not made)
        made = True
        subjects.append({"as": outline.get("as"), "type": outline.get("type"),
                         "name": subject_name, "many": bool(outline.get("many")),
                         "link": outline.get("link")})
        files.append({"path": f"subjects/{outline.get('type')}/<new>.json",
                      "words": f"New {label.lower()}: {subject_name}"})
    # A link this game's relations refuse is named here, in the preview,
    # as the row Apply will report — never discovered after the fact
    # (issue #1917). Only links between subjects the preview names can be
    # judged; a link to an outline Apply skips is that skip's own story.
    links_not_made: list[dict] = []
    planned = {str(s["as"]): s for s in subjects}
    relations = _relations_of(game)
    for subject in subjects:
        link = subject.get("link")
        if not link:
            continue
        target = planned.get(str(link.get("to")))
        if target is None:
            continue
        reason = _link_refusal(relations, str(subject["type"]),
                               str(link.get("rel") or ""), str(target["type"]))
        if reason:
            links_not_made.append({"as": subject["as"], "rel": str(link.get("rel") or ""),
                                   "to": link.get("to"), "reason": reason})
    return {"scenario": scenario_summary(scenario), "files": files, "subjects": subjects,
            "links_not_made": links_not_made,
            "conflicts": report["conflicts"], "not_available": report["not_available"],
            "route_label": UNTESTED_LABEL if (report["conflicts"] and keep_mine) or report["route_label"] else "",
            "provenance": provenance(scenario)}


def apply_scenario(game, store, scenario: dict, name: str, keep_mine: bool = False) -> dict:
    """Do Apply: add what is missing, create the outlines with their links.

    Returns the plan plus the created subjects. A scenario with problems in
    the file itself cannot be applied (§5.6); features that are simply
    missing do not stop it — those outlines whose type the game does not
    have are named in `skipped`, never silently dropped. A link that is
    not made — the game's relations refuse it, or an outline it joins was
    skipped — is named in `links_not_made` with the reason, never silently
    dropped either (issue #1917)."""
    problems = validate_scenario(game, scenario)
    fatal = [p for p in problems if "links to" in p or "does not pin" in p or "is empty" in p]
    if fatal:
        raise ValueError(f"this scenario cannot be applied: {fatal[0]}")
    report = resolve_scenario(game, scenario)
    plan = plan_apply(game, scenario, name, keep_mine=keep_mine, report=report)
    # Add would-add bricks whose file can be copied whole from the shipped tier.
    copied: list[str] = []
    for feature in report["would_add"]:
        if feature["kind"] != "brick":
            continue
        src = shared("bricks") / feature["id"] / "brick.yaml"
        dest = Path(game.root) / "depthdriver" / "bricks" / feature["id"] / "brick.yaml"
        if src.is_file() and not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
            copied.append(str(dest.relative_to(Path(game.root))))
    created: list[dict] = []
    skipped: list[dict] = []
    by_as: dict[str, dict] = {}
    stamp = provenance(scenario)
    for outline in scenario.get("makes") or []:
        type_id = str(outline.get("type") or "")
        label = _type_label(game, type_id)
        subject_name = _outline_name(name.strip(), label, not by_as)
        if type_id not in game.types:
            skipped.append({"as": outline.get("as"), "type": type_id,
                            "reason": f"the {label} type is not in this game yet — it is on the Build list as not set up yet"})
            continue
        doc = store.create(type_id, subject_name)
        doc["scenario"] = stamp
        store.save(doc, propagate=False)
        by_as[str(outline.get("as"))] = doc
        created.append({"id": doc["id"], "type": type_id, "name": doc["name"], "scenario": stamp})
    # Links come after every outline exists, stored once on the from record.
    # A link that is not made is named in the result with its reason —
    # both subjects still stand created, but the drop is never silent.
    links_not_made: list[dict] = []
    for outline in scenario.get("makes") or []:
        link = outline.get("link")
        if not link:
            continue
        src_doc = by_as.get(str(outline.get("as")))
        dst_doc = by_as.get(str(link.get("to")))
        rel_name = str(link.get("rel"))
        if src_doc is None or dst_doc is None:
            absent = outline.get("as") if src_doc is None else link.get("to")
            links_not_made.append({"as": outline.get("as"), "rel": rel_name,
                                   "to": link.get("to"),
                                   "reason": f"the {absent!r} outline was not created, "
                                             f"so this link has nothing to join"})
            continue
        # The scenario's link names the outline it belongs to (`to`); the record
        # stores the link once, under the declared relation id, on the `from` record.
        from depthdriver.data import add_link
        relations = _relations_of(game)
        declared = next((r for r in relations.get("relations") or [] if r.get("id") == rel_name), None)
        inverse = next((r for r in relations.get("relations") or [] if r.get("inverse") == rel_name), None)
        try:
            if declared is not None:
                add_link(store, src_doc["type"], src_doc["id"], rel_name,
                         f"{dst_doc['type']}/{dst_doc['id']}")
            elif inverse is not None:
                add_link(store, dst_doc["type"], dst_doc["id"], str(inverse.get("id")),
                         f"{src_doc['type']}/{src_doc['id']}")
            else:
                add_link(store, src_doc["type"], src_doc["id"], rel_name,
                         f"{dst_doc['type']}/{dst_doc['id']}")
        except ValueError as exc:
            reason = _link_refusal(relations, src_doc["type"], rel_name,
                                   dst_doc["type"]) or str(exc)
            links_not_made.append({"as": outline.get("as"), "rel": rel_name,
                                   "to": link.get("to"), "reason": reason})
    return {**plan, "created": created, "skipped": skipped, "copied": copied,
            "links_not_made": links_not_made,
            "files_written": copied + [f"subjects/{c['type']}/{c['id']}.json" for c in created]}


# ---- setup generation (issue #1935) --------------------------------------------
#
# The shipped catalog stays empty (§5.10): no shipped scenario could fully
# resolve before the first bricks land. What a new game gets instead is a
# starter scenario per type it is set up to make, generated at setup time
# from the project's own configuration — the Author's ruling of 2026-12-13:
# "Starters for setting up based on the project configuration is what I
# had in mind." Three configuration facts pick the starters:
#
# - the types the game is set up with (its [types] order, as `dd init`
#   picked them) — one starter each;
# - the style pack the config names ([style] pack) — a starter is written
#   for that pack; a game naming none gets the standing default, [any];
# - the capabilities each type declares (its steps' `needs`) — each names
#   what the type's pipeline makes, and the workflow kind that makes it is
#   the run layer's own word (drivers/run.py's artifact-to-kind map, with
#   mesh naming its own kind). A capability with no kind word is not named
#   as a kind; a starter never invents a route's evidence, so `fits` is
#   never generated (measured evidence only, §5.5).
#
# A generated file is the game's own from the moment it stands: generation
# writes only files that do not already stand, so re-running setup fills
# in the starters of types a game has since picked and never overwrites
# one its owner edited — the `dd init` rule for every starter file. (The
# generated agent skills of #1802 regenerate on a setup change because
# they are instructions to an agent; scenarios are game content, so the
# init rule governs them instead.)

_NEED_TO_KIND = {"pictures": "still", "panels": "still", "views": "still",
                 "clips": "video", "sound": "audio", "mesh": "mesh"}

_STARTER_HEADER = ("# A starter scenario, generated by `dd init` from this game's "
                   "configuration (issue #1935).\n"
                   "# It is yours: edit it freely — setup never overwrites a file "
                   "that stands.\n")


def _label_phrase(label: str) -> str:
    """A type label as a plain phrase: 'Sub boss' -> 'sub boss', while a
    word written in capitals keeps them ('NPC' stays 'NPC')."""
    return " ".join(w if w.isupper() else w.lower() for w in label.split())


def starter_scenario(game, type_id: str) -> dict:
    """The starter scenario for one of the game's types, built from the
    game's configuration: the type pinned at its own major, the workflow
    kinds its declared capabilities exercise, and the game's style pack
    (or the [any] default when the config names none)."""
    spec = game.types[type_id]
    label = str(spec.get("label") or type_id)
    phrase = _label_phrase(label)
    needs = {need for step in spec.get("steps") or [] for need in step.get("needs") or []}
    kinds = [kind for kind in profiles.KINDS
             if kind in {_NEED_TO_KIND[n] for n in needs if n in _NEED_TO_KIND}]
    pack_ref = _starter_pack_ref(game)
    asks = list(dict.fromkeys([phrase.lower(), f"new {phrase.lower()}",
                               type_id.replace("-", " ")]))
    return {
        "schema": SCHEMA,
        "id": f"starter-{type_id}",
        "version": "1.0.0",
        "label": f"One {phrase}",
        "asks": asks,
        "makes": [{"type": type_id, "as": type_id}],
        "uses": {"types": [f"{type_id}@{_major(_type_version(spec))}"],
                 "bricks": [], "kinds": kinds, "ops": []},
        "styles": [pack_ref] if pack_ref else ["any"],
    }


def _starter_pack_ref(game) -> str | None:
    """The style ref the starters are written for: the pack the game's
    config names, as an `id@major` ref — or None when the config names
    none, or names one DepthDriver cannot find (the [any] default then
    applies, and write_starters names the fact in its report)."""
    ref = str((game.config.get("style") or {}).get("pack") or "")
    pack = getattr(game, "pack", None)
    if not ref or pack is None:
        return None
    if "@" in ref:
        return ref
    return f"{pack.get('id')}@{_major(_type_version(pack))}"


def starter_scenarios(game) -> list[dict]:
    """One starter scenario per type the game is set up to make, in the
    game's configured type order."""
    order = [str(t) for t in (game.config.get("types") or {}).get("order") or []]
    ids = [t for t in order if t in game.types]
    ids += [t for t in game.type_ids() if t not in ids]
    return [starter_scenario(game, t) for t in ids]


def write_starters(game) -> dict:
    """Write the game's starter scenarios into its own tier, at setup.

    Only files that do not already stand are written — a standing file is
    the game's own and is never overwritten. Each candidate is validated
    before it is written (schema, then the semantic read `dd check`
    makes), so setup never writes a scenario its own check would name:
    one that would not validate is skipped and named in the report
    instead. Returns {written, kept, skipped, pack, pack_missing}:
    `pack` is the style ref the starters were written for (None for the
    [any] default) and `pack_missing` names that the config named a pack
    DepthDriver cannot find, so the default was taken in the open."""
    folder = Path(game.root) / "depthdriver" / "scenarios"
    written: list[str] = []
    kept: list[str] = []
    skipped: list[dict] = []
    for doc in starter_scenarios(game):
        path = folder / f"{doc['id']}.yaml"
        if path.exists():
            kept.append(doc["id"])
            continue
        try:
            candidate = normalize_scenario(doc)
        except ValueError as exc:
            skipped.append({"id": doc["id"], "problems": [str(exc)]})
            continue
        problems = validate_scenario(game, candidate)
        if problems:
            skipped.append({"id": doc["id"], "problems": problems})
            continue
        folder.mkdir(parents=True, exist_ok=True)
        path.write_text(_STARTER_HEADER + yamlio.dumps(doc), encoding="utf-8")
        written.append(doc["id"])
    named = str((game.config.get("style") or {}).get("pack") or "")
    return {"written": written, "kept": kept, "skipped": skipped,
            "pack": _starter_pack_ref(game),
            "pack_missing": bool(named) and getattr(game, "pack", None) is None}
