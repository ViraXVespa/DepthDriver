"""The shared core of `dd setup`: hardware poll, profile choice, download plans.

Nothing here prints or prompts — the CLI (and, later, the Studio) drives the
words. Downloads are the only network act, and a file's source is never
guessed: it comes from the `download` entry the workflow catalog records for
that file (HF repo + path, ComfyUI folder, exact size, license, gated flag).
A file with no recorded source is reported as a manual download, in the open.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

from depthdriver import __version__
from depthdriver import shipcatalog as catalog
from depthdriver import hwprofiles as profiles
from depthdriver.setup import gpu

NEAR_GB = 2  # Vira's rule: a profile counts as covering a card within 2 GB of its size.
HF_BASE = "https://huggingface.co"
GITHUB_BASE = "https://github.com"


# ---- hardware poll ----------------------------------------------------------------

def poll_gpu(runner=subprocess.run, opener=urlopen, comfy_url: str | None = None) -> dict | None:
    """The GPU setup profiles for: {name, vram_mib, vram_gb, vendor,
    unified, others}. None when no supported GPU answers.

    The discovery itself lives in setup.gpu and is vendor-neutral
    (issue #1950): ComfyUI's /system_stats first when its URL is known,
    then the vendor tools (nvidia-smi, rocm-smi, the macOS system
    report). A machine can hold several cards — a small display card
    beside a larger compute card is a common arrangement — so setup
    profiles for the card with the most memory (the first such card
    when several tie), never silently for whichever card happens to be
    listed first (issue #1362): `others` names every other card that
    answered, so the caller can say in the open that they were seen and
    not profiled for. The same read `dd doctor` makes — the doctor
    prints every card; setup needs them as data.
    """
    return gpu.poll(runner=runner, opener=opener, comfy_url=comfy_url)


def comfy_up(url: str, opener=urlopen) -> bool:
    """Is a ComfyUI answering at this URL? Setup never starts or installs one."""
    try:
        with opener(url, timeout=2) as resp:
            return bool(resp.status)
    except Exception:
        return False


# ---- profile choice ---------------------------------------------------------------

def is_verified(profile: dict) -> bool:
    """A profile is verified when it has actually been run and measured on that
    size of card. Only the reference profile carries that status today; every
    community profile is an untested recommendation until someone's runs land."""
    return profile.get("status") == "reference"


def measured_note(profile: dict, gpu_card: dict | None) -> str | None:
    """The plain-words note owed when the picked profile was measured on
    other hardware than this machine's — or None when no note is owed.

    A profile names the vendors and devices it was measured on
    (its `measured_on` record). A card of another vendor hears, in the
    open, that the profile has never been measured on a card like it:
    an NVIDIA-measured profile is never silently applied to an AMD or
    Apple machine (issue #1950). No note when the profile carries no
    measurement record — community profiles are untested on any card,
    and the flow already says so — or when this machine's vendor is
    among the measured."""
    measured = profile.get("measured_on") or []
    if not measured or not gpu_card:
        return None
    vendor = gpu_card.get("vendor") or "unknown"
    if vendor == "unknown" or any(vendor in entry.lower() for entry in measured):
        return None
    return (f"Note: the {profile['id']} profile was measured on {', '.join(measured)} — "
            f"never on a card like yours ({gpu_card['name']}). Its picks rest on the "
            "catalog's measured peaks, which depend on the model far more than on "
            "the card, but no run has measured this profile on your hardware yet.")


def assess(vram_gb: float, all_profiles: dict[str, dict] | None = None, card: dict | None = None) -> dict:
    """What setup can offer a card of `vram_gb` GB, under the ±2 GB rule.

    Returns {auto, near_untested, highest, below_all}:
    - auto: the verified profile within NEAR_GB of the card, when one exists
      (the closest such profile; the default flow takes it without asking).
    - near_untested: untested profiles within NEAR_GB, nearest first — offered
      as a choice, never taken silently.
    - highest: the largest profile shipped, offered as the other choice.
    - below_all: the card is smaller than every profile, beyond NEAR_GB of the
      smallest — no shipped profile is a honest offer; a new profile is the
      route (the Studio's profile setup), not a forced pick.
    """
    docs = all_profiles or profiles.all_profiles()
    profs = sorted(profiles.generic(docs).values(),
                   key=lambda p: (int(p["vram_gb"]), p["id"]))
    near = [p for p in profs if abs(int(p["vram_gb"]) - vram_gb) <= NEAR_GB]
    verified_near = [p for p in near if is_verified(p)]
    auto = min(verified_near, key=lambda p: (abs(int(p["vram_gb"]) - vram_gb), -int(p["vram_gb"])), default=None)
    near_untested = sorted((p for p in near if not is_verified(p)),
                           key=lambda p: (abs(int(p["vram_gb"]) - vram_gb), int(p["vram_gb"])))
    own = profiles.for_card(card, docs)
    if own is not None:
        # A profile measured on this vendor's hardware at this machine's
        # memory is the fit, ahead of the generic size ladder (issue #3035).
        auto = own
    return {
        "auto": auto,
        "near_untested": near_untested,
        "highest": profs[-1] if profs else None,
        "below_all": bool(profs) and vram_gb < int(profs[0]["vram_gb"]) and not near,
    }


def profile_workflows(profile: dict, uses=None) -> list[str]:
    """The workflow ids a profile picks, one per kind, in kind order.

    With a project's resolved [uses] (issue #1779), the picks narrow
    to the kinds the project uses and runs locally: a kind the project
    turns off, or routes to an agent, is not downloaded."""
    picks = profile.get("models") or {}
    out = [picks[k] for k in profiles.KINDS if k in picks
           and (uses is None or (uses.gate_open(k) and uses.kind_routed_local(k)))]
    for wid in profile.get("also") or []:
        kind = (catalog.workflow(str(wid)) or {}).get("kind")
        if kind and wid not in out and (uses is None or (uses.gate_open(kind) and uses.kind_routed_local(kind))):
            out.append(str(wid))
    return out


# ---- download plans ---------------------------------------------------------------

def plan_files(workflow_ids: list[str], models_dir: Path | None) -> list[dict]:
    """One row per model file the given workflows need, deduped by file name.

    Row: {file, workflows, source, source_conflicts, state, dest}. state is
    "ready" (present, and the size matches the recorded source when one is
    known), "wrong-size" (present but not the recorded size — never
    overwritten silently), "missing", or "unknown" (no models folder to look
    in). Presence is judged the way `dd doctor` judges it (issue #1745):
    a file whose source names a folder is only present at its dest — a
    copy in another folder is one the loader that reads it never sees,
    so the row reads "missing" and setup fetches the file to the right
    home. A file with no recorded folder is judged by its file name
    anywhere under the models folder. dest is where a download lands:
    <models>/<folder>/<file>.

    A file's source is resolved across every planned workflow that lists the
    file, never by visit order alone: a workflow that records no source for
    the file never overrides one that does. When two or more workflows record
    *different* sources for the same file, the first one recorded in plan
    order governs — and the disagreement is not silent: the row's
    `source_conflicts` lists every distinct recorded source with the
    workflows that recorded it ({source, workflows} per entry), so a caller
    can name the conflict in the open. Identical entries recorded by several
    workflows are one source, not a conflict; `source_conflicts` is empty.
    """
    present: dict[str, Path] = {}
    if models_dir is not None and models_dir.is_dir():
        present = {p.name: p for p in models_dir.rglob("*") if p.is_file()}
    rows: dict[str, dict] = {}
    recorded: dict[str, list[dict]] = {}
    for wid in workflow_ids:
        w = catalog.workflow(wid)
        if w is None:
            continue
        models = w.get("models") or {}
        sources = models.get("download") or {}
        for fname in models.get("files") or []:
            row = rows.setdefault(fname, {"file": fname, "workflows": [], "source": None,
                                          "source_conflicts": []})
            if wid not in row["workflows"]:
                row["workflows"].append(wid)
            src = sources.get(fname)
            if src is None:
                continue
            entries = recorded.setdefault(fname, [])
            entry = next((e for e in entries if e["source"] == src), None)
            if entry is None:
                entries.append({"source": src, "workflows": [wid]})
            elif wid not in entry["workflows"]:
                entry["workflows"].append(wid)
    for row in rows.values():
        entries = recorded.get(row["file"]) or []
        if entries:
            row["source"] = entries[0]["source"]
            if len(entries) > 1:
                row["source_conflicts"] = entries
        src = row["source"]
        row["dest"] = (models_dir / src["folder"] / row["file"]) if (src and models_dir is not None) else None
        if src and src.get("folder") and row["dest"] is not None:
            have = row["dest"] if row["dest"].is_file() else None
        else:
            have = present.get(row["file"])
        if models_dir is None:
            row["state"] = "unknown"
        elif have is None:
            row["state"] = "missing"
        elif src and src.get("size") and have.stat().st_size != int(src["size"]):
            row["state"] = "wrong-size"
        else:
            row["state"] = "ready"
    return [rows[k] for k in sorted(rows)]


def download_url(source: dict) -> str:
    if source.get("host") == "github":
        return f"{GITHUB_BASE}/{source['repo']}/releases/download/{source['path']}"
    return f"{HF_BASE}/{source['repo']}/resolve/main/{source['path']}"


def fetch(source: dict, dest: Path, opener=urlopen, token: str | None = None) -> Path:
    """Download one file to `dest`, via a .part file so a stopped run never
    leaves a half file at the real name (re-running setup resumes cleanly:
    finished files are skipped, partial ones start over). The size is checked
    against the catalog's recorded size when it has one. `token` is the user's
    own Hugging Face token (HF_TOKEN), sent only to Hugging Face, never stored.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    headers = {"User-Agent": f"DepthDriver/{__version__}"}
    if token and source.get("host") != "github":
        headers["Authorization"] = f"Bearer {token}"
    req = Request(download_url(source), headers=headers)
    try:
        with opener(req, timeout=60) as resp, open(part, "wb") as fh:
            shutil.copyfileobj(resp, fh, length=1024 * 1024)
    except Exception:
        part.unlink(missing_ok=True)
        raise
    if source.get("size") and part.stat().st_size != int(source["size"]):
        size = part.stat().st_size
        part.unlink(missing_ok=True)
        raise URLError(f"downloaded {size} bytes, the catalog records {source['size']} — the file was not kept")
    part.replace(dest)
    return dest


def hf_token(env: dict | None = None) -> str | None:
    env = os.environ if env is None else env
    return env.get("HF_TOKEN") or None
