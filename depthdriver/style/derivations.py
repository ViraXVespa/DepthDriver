"""Per-model derivations of the direction vocabulary (issue #2546,
design/derivations.md).

The direction vocabulary — camera (#2539), the action notation
(#2585), lip sync (#2545), treatments (#2550) — is authored once,
model-neutral. Models do not read neutrally, and a derivation is
where what one model reads best is written down: a data file per
model carrying the phrasings it reads best for the vocabulary's
terms, its strength/weight defaults, the negative additions its
quirks require, a time scale for the notation, and its known
failure modes with the wording that avoids them.

The form follows the style packs (style/packs.py): one YAML file
per model, the game's `depthdriver/derivations/<model>.yaml`
found first, the shipped `derivations/<model>.yaml` second, the
first tier that names a model answering for it whole-file. The
file's `model` must equal the name it answers under — a file that
names a different model than its filename is a problem, judged
where it loads. A file that will not load never answers, and
stands in the registry's `broken` list with its reason, the way a
broken pack does.

The application lives where the direction is rendered: the film
compile (style/film.py) reads the resolved derivation and speaks
through it — the seams keep their own override points
(`camera_words`' maps, the treatments' frames, the notation's
camera speaker), and this module owns the resolution, the
notation's derivation rendering, and the record's naming. A model
with no derivation gets the vocabulary's plain rendering: nothing
in this module is consulted on that path, and the rendering is
the one that stood before the layer existed.

Tuning lands here: `record_finding` writes what a tuning pass
learned into the model's game-tier file — created at 1.0.0 when
none stands, copied forward from a shipped file when one does,
its version raised on every write to a standing game file — so
the next run's record names the new rendering.
"""
from __future__ import annotations

import re
from pathlib import Path

from depthdriver import shared, yamlio
from depthdriver.config.schema import validate
from depthdriver.style import notation as notation_mod
from depthdriver.style import panels as panel_comp
from depthdriver.style import treatments as treat_mod

SCHEMA = "dd.derivation/1"
SUFFIX = ".yaml"

_MODEL_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]*$")

# The phrasing sections keyed by a closed vocabulary, and the
# vocabulary each is keyed by: a phrasing for a term the vocabulary
# does not hold can never be spoken, so it is a problem at load.
_KEYED_SECTIONS = ("camera", "speeds", "motion", "motion_speeds", "treatments")


class DerivationError(ValueError):
    """A derivation ask the form cannot honour, in plain words."""


def _vocabularies() -> dict[str, dict]:
    return {
        "camera": panel_comp.PANEL_MOVE_WORDS,
        "speeds": panel_comp.PANEL_SPEED_WORDS,
        "motion": panel_comp.PANEL_MOVE_WORDS,
        "motion_speeds": panel_comp.PANEL_SPEED_WORDS,
        "treatments": treat_mod.TREATMENT_KINDS,
    }


# ---------------------------------------------------------------- the form

def normalize_derivation(doc: object) -> dict:
    """Return a loaded derivation file with defaults filled in.

    Refused in plain words on an unknown schema or a bad shape."""
    if not isinstance(doc, dict):
        raise DerivationError("a derivation file must be a mapping with schema dd.derivation/1")
    problems = validate(doc, "derivation", "derivation.yaml")
    if problems:
        raise DerivationError("; ".join(problems))
    out = dict(doc)
    out.setdefault("version", "1.0.0")
    out.setdefault("label", "")
    out.setdefault("about", "")
    out.setdefault("phrasings", {})
    out.setdefault("strengths", {})
    out.setdefault("negative", [])
    out.setdefault("failure_modes", [])
    phrasings = dict(out["phrasings"] or {})
    for section in _KEYED_SECTIONS:
        phrasings.setdefault(section, {})
    phrasings.setdefault("lip_sync", "")
    out["phrasings"] = phrasings
    out["negative"] = [str(n).strip() for n in out["negative"] or [] if str(n).strip()]
    out["failure_modes"] = [dict(m) for m in out["failure_modes"] or []]
    return out


def load_derivation(path: str | Path) -> dict:
    """Load a derivation file from disk and return it with defaults
    filled in (plus `_dir`, its folder)."""
    path = Path(path)
    deriv = normalize_derivation(yamlio.load(path))
    deriv["_dir"] = path.parent
    return deriv


def public_derivation(deriv: dict) -> dict:
    """A derivation as the studio and the MCP server show it: the
    file's own keys, no internals."""
    return {k: v for k, v in deriv.items() if not str(k).startswith("_")}


def validate_derivation(deriv: dict, where: str = "derivation") -> list[str]:
    """Semantic problems in one loaded derivation, in plain words
    (empty list = the derivation is usable).

    The schema already checked the shape; this checks what the
    schema cannot: phrasings keyed by terms the vocabulary holds,
    treatment frames that carry the look they frame, and failure
    modes that name their avoiding wording."""
    out: list[str] = []
    vocab = _vocabularies()
    phrasings = deriv.get("phrasings") or {}
    for section in _KEYED_SECTIONS:
        for term, words in (phrasings.get(section) or {}).items():
            if term not in vocab[section]:
                out.append(f"{where}: phrasings.{section} names {term!r}, which the "
                           f"vocabulary does not hold (its terms are: "
                           f"{', '.join(vocab[section])})")
            elif not str(words).strip():
                out.append(f"{where}: phrasings.{section}.{term} says nothing — "
                           f"fill it in or drop the term")
    for kind, frame in (phrasings.get("treatments") or {}).items():
        if kind in vocab["treatments"] and \
                vocab["treatments"][kind].get("nature") != "generative":
            out.append(f"{where}: phrasings.treatments.{kind} frames a post "
                       f"kind — post kinds are never spoken, so the frame can "
                       f"never be read; only generative kinds take frames")
        elif kind in vocab["treatments"] and "{look}" not in str(frame):
            out.append(f"{where}: phrasings.treatments.{kind} does not carry "
                       f"{{look}} — a treatment frame speaks the treatment's own "
                       f"look, so the frame must name where it goes")
    seen: set[str] = set()
    for mode in deriv.get("failure_modes") or []:
        name = str(mode.get("name") or "")
        if name in seen:
            out.append(f"{where}: failure mode {name!r} stands twice — one mode, "
                       f"one entry; a variant is a new name")
        seen.add(name)
        if not str(mode.get("avoid") or "").strip():
            out.append(f"{where}: failure mode {name!r} names no wording that "
                       f"avoids it — the avoid wording is the mode's usable half")
    return out


# ---------------------------------------------------------------- the registry

def _scan(root: Path, source: str, prefix: str, seen: set, out: list,
          broken: list) -> None:
    """One tier of derivations: every `<model>.yaml` under `root`."""
    if not root.is_dir():
        return
    for path in sorted(root.glob(f"*{SUFFIX}")):
        rel = f"{prefix}/{path.name}"
        stem = path.name[: -len(SUFFIX)]
        try:
            deriv = load_derivation(path)
        except (OSError, ValueError) as exc:
            broken.append({"path": rel, "problem": str(exc)})
            # The file named this model. Leaving it unclaimed let the
            # shipped file of the same model answer in its place, and
            # the game looked healthy (the packs' rule, issue #1329).
            seen.add(stem)
            continue
        model = str(deriv.get("model") or "")
        if model != stem:
            broken.append({"path": rel, "problem": f"the file names model "
                           f"{model!r} but stands as {stem!r} — a derivation "
                           f"answers under its filename, so the two must agree"})
            seen.add(stem)
            continue
        problems = validate_derivation(deriv, f"derivation {stem}")
        if problems:
            broken.append({"path": rel, "problem": "; ".join(problems)})
            seen.add(stem)
            continue
        if model in seen:
            continue  # an earlier tier already named this model; the game is found first
        seen.add(model)
        deriv["_source"] = source
        deriv["_path"] = rel
        out.append(deriv)


def _tiers(game_root: str | Path) -> tuple[list, list]:
    game_root = Path(game_root)
    out: list = []
    broken: list = []
    seen: set = set()
    _scan(game_root / "depthdriver" / "derivations", "game",
          "depthdriver/derivations", seen, out, broken)
    _scan(shared("derivations"), "builtin", "derivations", seen, out, broken)
    return out, broken


def derivation_summary(deriv: dict, source: str, rel: str) -> dict:
    """One derivation as a list row: what model it renders for, its
    version, and the shape of what it carries."""
    phrasings = deriv.get("phrasings") or {}
    return {"model": deriv.get("model"), "version": deriv.get("version"),
            "label": deriv.get("label", ""), "about": deriv.get("about", ""),
            "source": source, "path": rel,
            "phrasings": {s: sorted((phrasings.get(s) or {}).keys())
                          for s in _KEYED_SECTIONS},
            "lip_sync": bool(phrasings.get("lip_sync")),
            "time_scale": deriv.get("time_scale"),
            "strengths": dict(deriv.get("strengths") or {}),
            "negative": list(deriv.get("negative") or []),
            "failure_modes": [str(m.get("name") or "")
                              for m in deriv.get("failure_modes") or []]}


def list_derivations(game_root: str | Path) -> dict:
    """Every derivation DepthDriver can list, as summaries an agent
    can read.

    The game's own derivations come first; shipped files fill in
    the models the game does not name. A file that will not load —
    or whose name and model disagree, or whose phrasings name
    terms the vocabulary does not hold — is listed under `broken`
    with the reason in plain words, and never breaks the list. A
    broken file keeps its model's name, so a shipped file of the
    same model does not fill in."""
    out, broken = _tiers(game_root)
    return {"derivations": [derivation_summary(d, d.get("_source", ""),
                                               d.get("_path", ""))
                            for d in out],
            "broken": broken}


def resolve_derivation(game_root: str | Path, model: str | None) -> dict | None:
    """The derivation a model name resolves to, or None when no
    derivation answers it — the neutral default's condition.

    The game's file answers first; a broken file does not answer,
    and it keeps its model's name so a shipped file cannot stand
    in for it (`list_derivations` is where the break is reported)."""
    if not model:
        return None
    out, _broken = _tiers(game_root)
    for deriv in out:
        if str(deriv.get("model")) == str(model):
            return deriv
    return None


def record_name(deriv: dict | None) -> str | None:
    """A derivation as a run record names it: `<model>@<version>`,
    or None when no derivation stands."""
    if not deriv:
        return None
    return f"{deriv.get('model')}@{deriv.get('version') or '1.0.0'}"


# ---------------------------------------------------------------- the reading

def phrasings(deriv: dict | None) -> dict:
    return (deriv or {}).get("phrasings") or {}


def camera_maps(deriv: dict | None) -> tuple[dict | None, dict | None]:
    """(move words, speed words) a derivation speaks camera steps
    with — each None when the derivation names none, which is the
    neutral rendering's condition at that seam."""
    p = phrasings(deriv)
    return (dict(p["camera"]) if p.get("camera") else None,
            dict(p["speeds"]) if p.get("speeds") else None)


def motion_maps(deriv: dict | None) -> tuple[dict | None, dict | None]:
    """(move words, speed words) a derivation speaks the film
    compile's move-as-motion with, in camera_maps' form."""
    p = phrasings(deriv)
    return (dict(p["motion"]) if p.get("motion") else None,
            dict(p["motion_speeds"]) if p.get("motion_speeds") else None)


def treatment_frames(deriv: dict | None) -> dict | None:
    """Per-kind treatment word frames a derivation speaks, or None."""
    p = phrasings(deriv)
    return dict(p["treatments"]) if p.get("treatments") else None


def lip_sync_words(deriv: dict | None) -> str | None:
    """The derivation's own lip-sync direction sentence, or None."""
    words = str(phrasings(deriv).get("lip_sync") or "").strip()
    return words or None


def negative_additions(deriv: dict | None) -> list[str]:
    return list((deriv or {}).get("negative") or [])


def strength_defaults(deriv: dict | None) -> dict:
    return dict((deriv or {}).get("strengths") or {})


def failure_mode_names(deriv: dict | None) -> list[str]:
    return [str(m.get("name") or "") for m in (deriv or {}).get("failure_modes") or []]


def _camera_speaker(deriv: dict):
    """A notation camera step's speaker under a derivation: the
    derivation's camera phrasings where it names them, the
    vocabulary's own words where it does not. None when the
    derivation names no camera phrasing at all — notation_words'
    own speaker then stands."""
    moves, speeds = camera_maps(deriv)
    if moves is None and speeds is None:
        return None
    moves = moves or {}
    speeds = speeds or {}

    def speak(step: dict) -> str | None:
        move = step["move"]
        words = moves.get(move, panel_comp.PANEL_MOVE_WORDS.get(move))
        if words is None:
            return None
        speed = step.get("speed")
        if speed and move != "locked":
            extra = speeds.get(speed, panel_comp.PANEL_SPEED_WORDS.get(speed))
            if extra:
                words = f"{words} {extra}"
        return words

    return speak


def derive_notation_words(steps: list[dict], deriv: dict | None) -> str | None:
    """Parsed notation steps as packet words under a derivation:
    the time scale applied first (the first transform a derivation
    performs — the kit's time_scale compensation, notation's own
    `scale_times`), then the neutral rendering with its camera
    steps spoken from the derivation's camera phrasings. The
    author's own action words are never rewritten — a derivation
    renders the direction, it does not re-author it. With no
    derivation this is `notation_words` itself."""
    if not deriv:
        return notation_mod.notation_words(steps)
    scale = deriv.get("time_scale")
    if scale:
        steps = notation_mod.scale_times(steps, float(scale))
    return notation_mod.notation_words(steps, camera_speaker=_camera_speaker(deriv))


# ---------------------------------------------------------------- tuning lands

def _model_key(model: object) -> str:
    key = str(model or "").strip()
    if not _MODEL_RE.match(key):
        raise DerivationError(f"{model!r} is not a model name a derivation can "
                              f"answer for — a model name is lowercase letters, "
                              f"digits, dashes, dots and underscores, like "
                              f"'wan2.2-ti2v-5b'")
    return key


def _bump(version: str) -> str:
    parts = str(version or "1.0.0").split(".")
    try:
        parts[-1] = str(int(parts[-1]) + 1)
    except ValueError:
        parts.append("1")
    return ".".join(parts)


def record_finding(game_root: str | Path, model: str, *,
                   failure_mode: dict | None = None,
                   phrasings_in: dict | None = None,
                   negative: list[str] | None = None,
                   strengths: dict | None = None) -> dict:
    """Write one tuning finding into a model's derivation file —
    the durable, portable home the findings land in (the card's
    fourth acceptance line).

    The write lands in the game's own tier
    (`depthdriver/derivations/<model>.yaml`): created at version
    1.0.0 when no game file stands — copied forward from a shipped
    file when one answers for the model, so nothing the shipped
    file knew is lost — and a write to a standing game file raises
    its version, so the next run's record names the new rendering.
    A failure mode replaces the entry of its own name or is added;
    phrasings merge per term; negative additions join, each once;
    strengths merge per name. The result is judged before it is
    written: a finding that would break the file refuses in plain
    words and nothing is written. Returns the written derivation."""
    key = _model_key(model)
    game_root = Path(game_root)
    folder = game_root / "depthdriver" / "derivations"
    path = folder / f"{key}{SUFFIX}"
    stood = path.is_file()
    if stood:
        deriv = load_derivation(path)
    else:
        base = resolve_derivation(game_root, key)
        if base is not None:
            deriv = {k: v for k, v in public_derivation(base).items()}
            deriv = normalize_derivation(deriv)
        else:
            deriv = normalize_derivation({"schema": SCHEMA, "model": key})
    if failure_mode is not None:
        mode = dict(failure_mode)
        name = str(mode.get("name") or "")
        if not name:
            raise DerivationError("a failure mode finding names its mode — the "
                                  "name is how the next finding replaces it")
        modes = [m for m in deriv["failure_modes"] if str(m.get("name")) != name]
        modes.append({"name": name, "problem": str(mode.get("problem") or ""),
                      "avoid": str(mode.get("avoid") or "")})
        deriv["failure_modes"] = modes
    if phrasings_in:
        for section, terms in phrasings_in.items():
            if section == "lip_sync":
                deriv["phrasings"]["lip_sync"] = str(terms)
                continue
            if section not in _KEYED_SECTIONS:
                raise DerivationError(f"phrasings.{section} is not a phrasing "
                                      f"section — its sections are: "
                                      f"{', '.join(_KEYED_SECTIONS)}, lip_sync")
            merged = dict(deriv["phrasings"].get(section) or {})
            merged.update({str(k): str(v) for k, v in dict(terms).items()})
            deriv["phrasings"][section] = merged
    if negative:
        joined = list(deriv["negative"])
        for entry in negative:
            entry = str(entry).strip()
            if entry and entry not in joined:
                joined.append(entry)
        deriv["negative"] = joined
    if strengths:
        merged = dict(deriv["strengths"])
        merged.update({str(k): float(v) for k, v in dict(strengths).items()})
        deriv["strengths"] = merged
    if stood:
        deriv["version"] = _bump(str(deriv.get("version") or "1.0.0"))
    problems = validate_derivation(deriv, f"derivation {key}")
    if problems:
        raise DerivationError("; ".join(problems))
    folder.mkdir(parents=True, exist_ok=True)
    path.write_text(yamlio.dumps(_written_form(deriv)), encoding="utf-8")
    return load_derivation(path)


def _written_form(deriv: dict) -> dict:
    """A derivation as its file is written: the file's own keys,
    with the loader's empty defaults left out — an absent section
    and an empty one mean the same thing to the loader, and the
    file a person reads should carry only what the model knows."""
    out = public_derivation(deriv)
    for key in ("label", "about"):
        if not out.get(key):
            out.pop(key, None)
    phrasings = dict(out.get("phrasings") or {})
    for section in (*_KEYED_SECTIONS, "lip_sync"):
        if not phrasings.get(section):
            phrasings.pop(section, None)
    if phrasings:
        out["phrasings"] = phrasings
    else:
        out.pop("phrasings", None)
    for key in ("strengths", "negative", "failure_modes"):
        if not out.get(key):
            out.pop(key, None)
    if deriv.get("time_scale") is None:
        out.pop("time_scale", None)
    return out
