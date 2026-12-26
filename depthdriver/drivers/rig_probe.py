"""Whether an external auto-rigger can run on this machine — the probe half of ``drivers.rig``.

ComfyUI has no auto-rig node, so rigging is outside ComfyUI (allowed: rigging tools). The host file names the
checkouts: ``[rig] make_it_animatable = "..."`` and ``[rig] skintokens = "..."``. Make-It-Animatable v2 needs its
``app_v2.py``, an ``output/best*`` weight and the Mixamo template ``data/Mixamo/bones.fbx`` (not shipped by
anyone; you add it). SkinTokens needs its own Python, ``demo.py`` and checkpoints under ``hf/``.
A blocked rigger is a report, never an error.
"""
from __future__ import annotations

from pathlib import Path

VENV_MARKERS = ("pyvenv.cfg", "python.exe", "Scripts/python.exe", "bin/python", ".venv/pyvenv.cfg",
                ".venv/Scripts/python.exe", ".venv/bin/python", "venv/Scripts/python.exe", "venv/bin/python")
BONES = "data/Mixamo/bones.fbx"


def weight_files(folder: Path) -> list[Path]:
    if not folder.is_dir():
        return []
    return [p for pat in ("*.safetensors", "*.ckpt", "*.pt", "*.bin") for p in folder.rglob(pat) if p.is_file() and p.stat().st_size > 0]


def has_python(folder: Path) -> bool:
    return folder.is_dir() and any((folder / n).is_file() for n in VENV_MARKERS)


def probe(mia: Path | None, skin: Path | None, bones: Path | None = None) -> dict:
    mia_ok = bones_ok = skin_ok = skin_py = False
    reasons = []
    if mia is None:
        reasons.append("Make-It-Animatable is not set in the host file ([rig] make_it_animatable)")
    else:
        bones = bones or mia / BONES
        weights = list((mia / "output").glob("best*")) if (mia / "output").is_dir() else []
        mia_ok = (mia / "app_v2.py").is_file() and bool(weights)
        bones_ok = bones.is_file() and bones.stat().st_size > 0
        if not mia_ok:
            reasons.append("Make-It-Animatable v2 is missing app_v2.py or output/best weights"
                           + (f", and {BONES} is missing" if not bones_ok else ""))
        elif not bones_ok:
            reasons.append(f"Make-It-Animatable v2 weights are on disk but {BONES} is missing")
        else:
            reasons.append("Make-It-Animatable v2 can run")
    if skin is not None:
        skin_py = has_python(skin)
        skin_ok = skin_py and (skin / "demo.py").is_file() and bool(weight_files(skin / "hf"))
        if skin_py and not skin_ok:
            reasons.append("SkinTokens has its Python but demo.py or the hf checkpoints are missing")
        elif skin_ok:
            reasons.append("SkinTokens can run")
    return {"status": "ready" if (mia_ok and bones_ok) or skin_ok else "blocked", "mia": mia_ok, "skin": skin_ok,
            "bones": bones_ok, "reason": "; ".join(reasons)}


def probe_host(host: dict) -> dict:
    rig = host.get("rig") or {}
    mia, skin = rig.get("make_it_animatable") or "", rig.get("skintokens") or ""
    return probe(Path(mia).expanduser() if mia else None, Path(skin).expanduser() if skin else None)


__all__ = ["BONES", "VENV_MARKERS", "has_python", "probe", "probe_host", "weight_files"]
