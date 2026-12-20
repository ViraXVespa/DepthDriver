"""Registering a trained LoRA onto its subject (`dd data register-lora`, issue #1013, piece C).

Pieces A and B built the dataset and the training runner; this module
is the half that closes the loop. A training run's output — the
`.safetensors` the runner's job lands in the run folder — is installed
into ComfyUI's models/loras under its recorded name, and the
registration is written onto the subject record as a `lora` entry:
{name, strength, trigger, dataset, run}, the dataset and the run
carried as content-relative citations, so the LoRA's provenance
(which pool, which dataset, which run) stays citable the way the
dataset manifest keeps training images citable. Composition reads
the entry as the subject tier of the style merge: `subject_entry`
reads it off the record and `head_subject_lora` heads the composed
LoRA list with it — the only position a workflow that takes DD:lora
ever sees — applied by the run path (drivers/run.py).

The registration validates everything before anything is written —
the run record, the trained file standing in the run folder, the
dataset it trained from, the entry against the published subject
schema — then installs the file, then writes the record: the install
precedes the record write, so a record never names a file that is
not installed.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from depthdriver.config.host import load_host
from depthdriver.config.load import normalize_loras, validate_loras
from depthdriver.config.schema import validate as validate_schema
from depthdriver.core.store import Store
from depthdriver.data.train import RUN_SCHEMA


def loras_dir(host: dict) -> Path:
    """ComfyUI's loras folder, from the host file's [comfy] section:
    the models folder the host names (else the root's models folder),
    and its loras child — the resolution the doctor reads
    (cli/main.py). A host naming neither refuses, naming the keys."""
    comfy = host.get("comfy") or {}
    if comfy.get("models"):
        models = Path(comfy["models"]).expanduser()
    elif comfy.get("root"):
        models = Path(comfy["root"]).expanduser() / "models"
    else:
        raise ValueError("the host file names no ComfyUI models folder — set "
                         "[comfy] models, or [comfy] root (whose models folder "
                         "it is), in the host file, so the trained LoRA has "
                         "somewhere to be installed")
    return models / "loras"


def read_run_record(run_folder: Path) -> dict:
    """One run folder's record (dd.train-run/1), read as it stands:
    anything else refuses in plain words before anything is written."""
    path = run_folder / "run.json"
    if not path.is_file():
        raise ValueError(f"{run_folder} holds no run.json, so it does not read as "
                         "a training run folder — prepare one with "
                         "`dd data train-lora` and let its job land the output")
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"the run record in {run_folder} cannot be read ({exc})") from None
    if not isinstance(record, dict) or record.get("schema") != RUN_SCHEMA:
        raise ValueError(f"the record in {run_folder} is not a {RUN_SCHEMA} training "
                         "run record, so nothing is registered from it")
    return record


def subject_entry(record: dict | None) -> dict | None:
    """A subject record's `lora` entry, as composition reads it: the
    entry itself when the record carries one as a mapping, else
    None. A record without the entry — or no record at all — has no
    subject tier."""
    entry = record.get("lora") if isinstance(record, dict) else None
    return entry if isinstance(entry, dict) else None


def head_subject_lora(loras: list[dict], entry: dict | None) -> list[dict]:
    """The composed LoRA list with the subject tier headed onto it
    (issue #1013, piece C): the subject's own entry stands first —
    the only position a workflow that takes DD:lora ever sees — and
    wins a repeated name under the standing first-wins rule, the
    rest of the list keeping its order. No entry, the list stands
    exactly as composed."""
    if entry is None:
        return list(loras)
    return normalize_loras([entry] + list(loras))


def _citation(content: Path, path: Path, what: str) -> str:
    """A path as a content-relative citation. The subject record
    carries citations, not machine paths — the ref pool's paths are
    content-relative the same way — so a folder standing outside the
    game's content refuses, naming that."""
    try:
        return path.resolve().relative_to(content.resolve()).as_posix()
    except ValueError:
        raise ValueError(f"the {what} stands outside the game's content folder "
                         f"({path}), so it cannot be cited on the subject record — "
                         "the record carries content-relative citations, not "
                         "machine paths; train from a dataset inside the game "
                         "to register its LoRA") from None


def register_lora(store: Store, type_id: str, subject_id: str, run_folder: Path, *,
                  strength: float | None = None, host: dict | None = None,
                  by: str | None = None) -> dict:
    """Install one run's trained LoRA into ComfyUI's models/loras and
    write its registration onto the subject record; returns the report
    {subject, entry, installed}.

    The run record names the subject the run trained (a record naming
    another subject refuses; one naming none leaves the command's
    subject standing), the output name the file stands under, and the
    dataset it trained from. The strength is 1.0 unless one is named;
    the record's value is what composition reads thereafter. A file
    already standing in the loras folder under the recorded name is
    replaced — re-registering a newer run installs its artifact.
    """
    from depthdriver.data import _sign, get as get_record

    run_folder = Path(run_folder)
    record = read_run_record(run_folder)
    named = record.get("subject")
    if named is not None and (not isinstance(named, dict)
                              or (named.get("type"), named.get("id")) != (type_id, subject_id)):
        raise ValueError(f"the run in {run_folder} trained "
                         f"{named.get('type')}/{named.get('id')}, not "
                         f"{type_id}/{subject_id} — register it onto its own subject")
    output = str(record.get("output_name") or "")
    if not output:
        raise ValueError(f"the run record in {run_folder} names no output, so there "
                         "is no trained LoRA to register from it")
    trained = run_folder / f"{output}.safetensors"
    if not trained.is_file():
        raise ValueError(f"the run in {run_folder} has produced no {output}.safetensors "
                         "yet — the training job lands it in the run folder when it "
                         "finishes (train.log beside it says where the run stands)")
    dataset = record.get("dataset") or {}
    folder = dataset.get("folder")
    if not folder:
        raise ValueError(f"the run record in {run_folder} names no dataset, so the "
                         "registration would carry no provenance — nothing is registered")
    manifest = Path(folder) / "manifest.json"
    if not manifest.is_file():
        raise ValueError(f"the dataset the run trained from ({folder}) holds no "
                         "manifest.json any more, so the registration's citation "
                         "would dangle — nothing is registered")
    host = load_host() if host is None else host
    target_dir = loras_dir(host)
    checked = validate_loras([{"name": f"{output}.safetensors",
                               "strength": 1.0 if strength is None else strength}])[0]
    entry = {"name": checked["name"], "strength": checked["strength"],
             "trigger": dataset.get("trigger"),
             "dataset": _citation(store.game.content, manifest, "dataset"),
             "run": _citation(store.game.content, run_folder, "run folder")}
    doc = get_record(store, type_id, subject_id)
    doc["lora"] = entry
    _sign(doc, by)
    problems = validate_schema(doc, "subject", "subject record")
    if problems:
        raise ValueError("the subject record carrying this registration does not fit "
                         "its schema: " + "; ".join(problems[:3]))
    target_dir.mkdir(parents=True, exist_ok=True)
    installed = target_dir / entry["name"]
    shutil.copyfile(trained, installed)
    store.save(doc, propagate=False)
    return {"subject": f"{type_id}/{subject_id}", "entry": entry,
            "installed": str(installed)}
