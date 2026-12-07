"""Hardware profiles: what one size of machine runs (profiles/<id>.toml, schema dd.profile/1).

Selection, lowest to highest:
  1. the first catalog workflow of a kind,
  2. the active profile's [models] (the host file's [gpu] profile, or DD_GPU_PROFILE),
  3. the game's [models] picks.
A game pick that does not fit the profile is kept, and the studio and `dd doctor` say it is too big.
Fit comes from the catalog peak (vram_mib, measured) or the estimate (vram_est_mib), never invented here.
"""
from __future__ import annotations

import tomllib
from functools import lru_cache
from pathlib import Path

from depthdriver import shared
from depthdriver.config.schema import validate
from depthdriver.core import catalog

PROFILES_DIR = shared("profiles")
DEFAULT = "16gb"
KINDS = ("still", "edit", "multi-ref-still", "inpaint", "denoise", "review", "mesh", "refine", "tile", "wang-tile", "frames", "audio", "video", "segment")
TIGHT_SHARE = 0.72  # reproduces the measured "Yes" / "Yes, tight" labels in docs/VRAM.md for 16 GB
FIT_WORDS = {
    "fits": "Fits this PC",
    "tight": "Tight fit on this PC",
    "heavy": "Heavy: slow on this PC",
    "too_big": "Too big for this PC",
    "unknown": "Size not measured yet",
}


def _read(path: Path) -> dict:
    with open(path, "rb") as fh:
        return tomllib.load(fh)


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
        for kind in doc.get("why") or {}:
            if kind not in KINDS:
                out.append(f"{where}: [why] {kind} is not a workflow kind")
    return out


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


def pick(kind: str | None, game_models: dict | None, profile: dict | None) -> tuple[str | None, str]:
    """(workflow id, who chose it) for a kind: "game", "profile" or "catalog"."""
    if not kind:
        return None, "catalog"
    for wid, by in (((game_models or {}).get(kind), "game"), (((profile or {}).get("models") or {}).get(kind), "profile")):
        if wid and catalog.workflow(str(wid)):
            return str(wid), by
    return next((w["id"] for w in catalog.workflows() if w["kind"] == kind), None), "catalog"


def summary(profile: dict | None, host: dict) -> dict:
    """What the studio shows about the active profile."""
    if profile is None:
        return {"id": active_id(host), "label": f"unknown profile {active_id(host)}", "status": "missing", "vram_gb": None}
    return {"id": profile["id"], "label": profile["label"], "status": profile["status"], "vram_gb": profile["vram_gb"],
            "about": profile.get("about", ""), "offload": profile.get("offload") or {}, "limits": profile.get("limits") or {}}
