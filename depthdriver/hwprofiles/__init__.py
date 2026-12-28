"""Hardware profiles: what one size of machine runs (profiles/<id>.toml, schema dd.profile/1).

Selection, lowest to highest:
  1. the first catalog workflow of a kind,
  2. the active profile's [models] (the host file's [gpu] profile, or DD_GPU_PROFILE),
  3. the game's [models] picks.
A kind the profile leaves out — a [why] line for it and no [models] pick —
has no pick at all: the catalog fallback does not fire for it, because the
profile left it out on purpose (no setup of that kind fits this card). A
game's [models] pin still overrides the omission, on purpose.
A game pick that does not fit the profile is kept, and the studio and `dd doctor` say it is too big.
Fit comes from the catalog peak (vram_mib, measured) or the estimate (vram_est_mib), never invented here.
"""
from __future__ import annotations

import tomllib
from functools import lru_cache
from pathlib import Path

from depthdriver import shared
from depthdriver.config.schema import validate
from depthdriver import shipcatalog as catalog

PROFILES_DIR = shared("profiles")
DEFAULT = "16gb"
KINDS = ("still", "edit", "multi-ref-still", "inpaint", "denoise", "review", "mesh", "refine", "tile", "wang-tile", "frames", "audio", "video", "segment", "depth", "pose")
TIGHT_SHARE = 0.72  # reproduces the measured "Yes" / "Yes, tight" labels in docs/VRAM.md for 16 GB
FIT_WORDS = {
    "fits": "Fits this PC",
    "tight": "Tight fit on this PC",
    "heavy": "Heavy: slow on this PC",
    "too_big": "Too big for this PC",
    "unknown": "Size not measured yet",
}


def _read(path: Path) -> dict:
    # utf-8-sig, as the game config is read (config/load.py): a byte-order
    # mark an editor left in a profile is tolerated, and a file in another
    # encoding entirely is a parse problem in plain words (issue #1855).
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise tomllib.TOMLDecodeError(
            "is not UTF-8 text (saved as UTF-16?) — save it as UTF-8 and try again") from exc
    return tomllib.loads(text)


@lru_cache(maxsize=None)
def all_profiles() -> dict[str, dict]:
    """Every shipped profile by id, in VRAM order."""
    docs = [_read(p) for p in sorted(PROFILES_DIR.glob("*.toml"))]
    return {d["id"]: d for d in sorted(docs, key=lambda d: (d.get("vram_gb", 0), d.get("id", "")))}


def problems(path: Path | None = None) -> list[str]:
    """Schema and catalog problems for one profile file, or for every shipped one."""
    paths = [path] if path else sorted(PROFILES_DIR.glob("*.toml"))
    out: list[str] = []
    for p in paths:
        where = f"profiles/{p.name}"
        try:
            doc = _read(p)
        except (OSError, tomllib.TOMLDecodeError) as exc:
            out.append(f"{where}: {exc}")
            continue
        out += validate(doc, "profile", where)
        if doc.get("id") != p.stem:
            out.append(f"{where}: id {doc.get('id')!r} must match the file name {p.stem!r}")
        for kind, wid in (doc.get("models") or {}).items():
            w = catalog.workflow(str(wid))
            if kind not in KINDS:
                out.append(f"{where}: [models] {kind} is not a workflow kind")
            elif w is None:
                out.append(f"{where}: [models] {kind} = {wid!r} is not in workflows/catalog.yaml")
            elif w["kind"] != kind and not (kind == "still" and w["kind"] == "multi-ref-still"):
                # a multi-ref-still workflow may be the still pick, as in drivers.run.choose
                out.append(f"{where}: [models] {kind} = {wid!r} is a {w['kind']} workflow")
        for wid in doc.get("workflows") or {}:
            if catalog.workflow(wid) is None:
                out.append(f"{where}: [workflows.{wid}] is not in workflows/catalog.yaml")
        for wid in doc.get("also") or []:
            if catalog.workflow(str(wid)) is None:
                out.append(f"{where}: also names {wid!r}, which is not in workflows/catalog.yaml")
        for kind in doc.get("why") or {}:
            if kind not in KINDS:
                out.append(f"{where}: [why] {kind} is not a workflow kind")
    return out


# ---- making a new profile -----------------------------------------------------------
# A profile a person builds (the studio's hardware profile setup) is written
# into this same folder, in this same shape, and is validated by problems()
# before it lands — `dd profiles --check` then keeps it honest like any
# shipped profile. The header marker is how a made profile says where it
# came from; it is a comment, never a field, so the schema is untouched.

STUDIO_MARKER = "Made with the studio's hardware profile setup"


def _toml_string(value: object) -> str:
    import json

    return json.dumps(str(value), ensure_ascii=False)


def render_profile(doc: dict, *, studio: bool = False) -> str:
    """A profile doc as the TOML file that carries it, in the shipped order."""
    lines: list[str] = []
    if studio:
        lines += [f"# {STUDIO_MARKER}.",
                  "# Status is community: untested until someone's runs on this size of",
                  "# card measure it. Ran it? The numbers belong in the catalog (docs/VRAM.md)."]
    lines += [f"schema = {_toml_string(doc.get('schema') or 'dd.profile/1')}",
              f"id = {_toml_string(doc.get('id') or '')}",
              f"label = {_toml_string(doc.get('label') or '')}",
              f"status = {_toml_string(doc.get('status') or 'community')}",
              f"vram_gb = {int(doc.get('vram_gb') or 0)}",
              f"ram_gb = {int(doc.get('ram_gb') or 0)}"]
    if doc.get("about"):
        lines.append(f"about = {_toml_string(doc['about'])}")
    for key in ("vendor", "peaks"):
        if doc.get(key):
            lines.append(f"{key} = {_toml_string(doc[key])}")
    if doc.get("also"):
        lines.append("also = [" + ", ".join(_toml_string(v) for v in doc["also"]) + "]")
    if doc.get("tight_above_mib"):
        lines.append(f"tight_above_mib = {int(doc['tight_above_mib'])}")
    if doc.get("measured_on"):
        items = ", ".join(_toml_string(v) for v in doc["measured_on"])
        lines.append(f"measured_on = [{items}]")
    models = doc.get("models") or {}
    lines.append("")
    lines.append("[models]")
    for kind in KINDS:
        if kind in models:
            lines.append(f"{kind} = {_toml_string(models[kind])}")
    why = doc.get("why") or {}
    if why:
        lines.append("")
        lines.append("[why]")
        for kind in list(KINDS) + sorted(k for k in why if k not in KINDS):
            if kind in why:
                lines.append(f"{kind} = {_toml_string(why[kind])}")
    offload = doc.get("offload") or {}
    if offload:
        lines.append("")
        lines.append("[offload]")
        if offload.get("text_encoder"):
            lines.append(f"text_encoder = {_toml_string(offload['text_encoder'])}")
        for key in ("free_between_families", "lowvram"):
            if key in offload:
                lines.append(f"{key} = {'true' if offload[key] else 'false'}")
    limits = doc.get("limits") or {}
    if limits:
        lines.append("")
        lines.append("[limits]")
        for key in sorted(limits):
            lines.append(f"{key} = {int(limits[key])}")
    for wid, over in (doc.get("workflows") or {}).items():
        lines.append("")
        lines.append(f"[workflows.{wid}]")
        lines.append(f"fit = {_toml_string(over.get('fit') or '')}")
        lines.append(f"why = {_toml_string(over.get('why') or '')}")
    return "\n".join(lines) + "\n"


def origin_of(path: Path) -> str:
    """"studio" for a profile the studio's setup made, "shipped" otherwise."""
    try:
        head = path.read_text(encoding="utf-8", errors="replace")[:2048]
    except OSError:
        return "shipped"
    return "studio" if STUDIO_MARKER in head else "shipped"


def collect(extra_dir: Path | None = None) -> list[dict]:
    """Every profile on this machine, shipped folder first, then an extra
    folder's (practice mode keeps its own), each doc plus its "origin".
    An extra folder never shadows a profile id that already exists."""
    rows: list[dict] = []
    seen: set[str] = set()
    for path in sorted(PROFILES_DIR.glob("*.toml")):
        try:
            doc = _read(path)
        except (OSError, tomllib.TOMLDecodeError):
            continue
        rows.append({**doc, "origin": origin_of(path)})
        seen.add(str(doc.get("id")))
    if extra_dir is not None and Path(extra_dir).is_dir():
        for path in sorted(Path(extra_dir).glob("*.toml")):
            try:
                doc = _read(path)
            except (OSError, tomllib.TOMLDecodeError):
                continue
            if str(doc.get("id")) in seen:
                continue
            rows.append({**doc, "origin": "studio"})
            seen.add(str(doc.get("id")))
    return sorted(rows, key=lambda d: (int(d.get("vram_gb") or 0), str(d.get("id"))))


def write_profile(doc: dict, directory: Path | None = None) -> list[str]:
    """Write a new profile into `directory` (the shipped folder by default).

    Returns the problems that stopped the write — the same problems()
    `dd profiles --check` runs, judged on the rendered file — or [] when
    the profile landed. An existing id is refused, shipped or made: a new
    profile is a new file, never an overwrite. Nothing is written when
    problems come back.
    """
    import re as _re

    directory = Path(directory) if directory is not None else PROFILES_DIR
    pid = str(doc.get("id") or "")
    if not _re.fullmatch(r"[a-z0-9][a-z0-9-]*", pid):
        return [f"profile id {pid!r} must be lowercase letters, numbers and dashes, starting with a letter or number"]
    dest = directory / f"{pid}.toml"
    if dest.exists() or pid in all_profiles():
        return [f"a profile called {pid!r} already exists — pick a different id; a new profile never overwrites one"]
    try:
        directory.mkdir(parents=True, exist_ok=True)
        stage_dir = directory / ".staging"
        stage_dir.mkdir(exist_ok=True)
        stage = stage_dir / f"{pid}.toml"
        stage.write_text(render_profile(doc, studio=True), encoding="utf-8")
        probs = problems(stage)
        if probs:
            stage.unlink(missing_ok=True)
            return [p.replace(f"profiles/{pid}.toml", f"profile {pid!r}", 1) for p in probs]
        stage.replace(dest)
        if not any(stage_dir.iterdir()):
            stage_dir.rmdir()
    except OSError as exc:
        return [f"the profiles folder could not be written ({exc}) — the profile was not saved"]
    all_profiles.cache_clear()
    return []


def generic(all_docs: dict[str, dict] | None = None) -> dict[str, dict]:
    """The profiles of the generic size ladder: every profile that names no vendor."""
    docs = all_profiles() if all_docs is None else all_docs
    return {pid: d for pid, d in docs.items() if not d.get("vendor")}


def for_card(card: dict | None, all_docs: dict[str, dict] | None = None) -> dict | None:
    """The vendor profile measured for a card like this one, or None.

    A vendor profile matches when its vendor is the card's and the card's
    memory is within 2 GB of the profile's ram_gb — on unified memory the
    card's figure is the machine's memory, which ram_gb records."""
    if not card:
        return None
    docs = all_profiles() if all_docs is None else all_docs
    for d in docs.values():
        if d.get("vendor") and d["vendor"] == card.get("vendor") and d.get("measured_on") \
                and abs(float(card.get("vram_gb") or 0) - int(d.get("ram_gb") or 0)) <= 2:
            return d
    return None


def installs(profile: dict) -> list[str]:
    """Every workflow id a profile installs: its picks, then its `also` list."""
    picks = profile.get("models") or {}
    out = [picks[k] for k in KINDS if k in picks]
    return out + [str(w) for w in profile.get("also") or [] if str(w) not in out]


def active_id(host: dict) -> str:
    return str((host.get("gpu") or {}).get("profile") or DEFAULT)


def active(host: dict) -> dict | None:
    """The profile the host file names, or None when no such file ships."""
    return all_profiles().get(active_id(host))


def fit(profile: dict | None, w: dict) -> dict:
    """How one workflow fits a profile: {state, words, peak_mib, source, why}."""
    peak, source = w.get("vram_mib"), "measured"
    if peak is None and w.get("vram_est_mib") is not None:
        peak, source = w["vram_est_mib"], "estimate"
    if peak is None:
        source = None
    if profile is not None and profile.get("peaks") == "mps" and w.get("mps_mib"):
        peak, source = w["mps_mib"], "measured"
    out = {"peak_mib": peak, "source": source, "why": ""}
    if profile is None:
        return {**out, "state": "unknown", "words": FIT_WORDS["unknown"]}
    over = (profile.get("workflows") or {}).get(w["id"])
    if over:
        state, out["why"] = over["fit"], over["why"]
    elif peak is None:
        state = "heavy" if w.get("heavy") else "unknown"
    else:
        vram = int(profile["vram_gb"]) * 1024
        tight = int(profile.get("tight_above_mib") or round(vram * TIGHT_SHARE))
        state = "too_big" if peak > vram else "tight" if peak > tight else "fits"
    words = FIT_WORDS[state] + (" (estimate)" if source == "estimate" and not over else "")
    return {**out, "state": state, "words": words}


def left_out(kind: str | None, game_models: dict | None, profile: dict | None) -> str | None:
    """The profile's why line when the active profile leaves `kind` out
    on purpose — a [why] line for the kind and no [models] pick for it —
    else None. A game's [models] pin overrides the omission on purpose,
    so a kind the game names (with a workflow that stands) is never left
    out; a kind the profile picks is not left out either, whatever its
    why line says. This is the studio hardware page's own reading of a
    profile (its left_out list), spoken by the one module."""
    if not kind or profile is None:
        return None
    game_pick = (game_models or {}).get(kind)
    if game_pick and catalog.workflow(str(game_pick)):
        return None
    if (profile.get("models") or {}).get(kind):
        return None
    why = (profile.get("why") or {}).get(kind)
    return str(why) if why else None


def pick(kind: str | None, game_models: dict | None, profile: dict | None) -> tuple[str | None, str]:
    """(workflow id, who chose it) for a kind: "game", "profile" or "catalog".
    A kind the profile leaves out (left_out) has no pick — (None, "profile"):
    the catalog's first workflow of the kind is exactly what the profile
    was written to exclude, so the fallback does not fire for it."""
    if not kind:
        return None, "catalog"
    for wid, by in (((game_models or {}).get(kind), "game"), (((profile or {}).get("models") or {}).get(kind), "profile")):
        if wid and catalog.workflow(str(wid)):
            return str(wid), by
    if left_out(kind, game_models, profile) is not None:
        return None, "profile"
    return next((w["id"] for w in catalog.workflows() if w["kind"] == kind), None), "catalog"


def pick_tiered(kind: str | None, tiers: list[tuple[str, object]], profile: dict | None,
                game_models: dict | None = None) -> tuple[str | None, str]:
    """(workflow id, who chose it) down an ordered ladder of named picks,
    then the profile/catalog tail `pick` stands on.

    `tiers` is [(who, workflow id), ...] in standing order — the run
    path's ladder (issue #1820) is the game's own [models] pick, then
    the style pack's declared setup, then the step's unmarked model —
    and the first tier naming a workflow that stands in the catalog
    wins under its own name ("game", "pack", "step"). A tier naming a
    workflow that does not stand is passed over, the way `pick` passes
    a game pick that names nothing. The tail is `pick` with the game's
    models already spent: the profile's pick, its left-out verdict, or
    the catalog's first."""
    if not kind:
        return None, "catalog"
    for by, wid in tiers:
        if wid and catalog.workflow(str(wid)):
            if by == "step" and profile is not None and profile.get("vendor") \
                    and (profile.get("models") or {}).get(kind) and str(wid) not in installs(profile):
                # A vendor profile installs its own set; an unmarked step model
                # outside that set gives way to the profile's pick (#3070).
                continue
            return str(wid), by
    return _pick_tail(kind, game_models, profile)


def _pick_tail(kind: str, game_models: dict | None, profile: dict | None) -> tuple[str | None, str]:
    """`pick`'s profile/catalog half, for a ladder whose game tier was
    already read: the profile's pick, its left-out verdict (judged
    against the game's models, as `pick` judges it), or the catalog."""
    wid = ((profile or {}).get("models") or {}).get(kind)
    if wid and catalog.workflow(str(wid)):
        return str(wid), "profile"
    if left_out(kind, game_models, profile) is not None:
        return None, "profile"
    return next((w["id"] for w in catalog.workflows() if w["kind"] == kind), None), "catalog"


def summary(profile: dict | None, host: dict) -> dict:
    """What the studio shows about the active profile."""
    if profile is None:
        return {"id": active_id(host), "label": f"unknown profile {active_id(host)}", "status": "missing", "vram_gb": None}
    return {"id": profile["id"], "label": profile["label"], "status": profile["status"], "vram_gb": profile["vram_gb"],
            "about": profile.get("about", ""), "offload": profile.get("offload") or {}, "limits": profile.get("limits") or {}}
