"""The LoRA training runner (`dd data train-lora`, issue #1013, piece B).

Piece A taught the dataset build to describe a folder in the Kohya
family's own dataset-config form; this is the half that turns that
folder into a trained LoRA. The runner is a launcher, not a trainer:
it refreshes the dataset (for a subject, through piece A's path), writes
a run folder beside the dataset holding everything needed to reproduce
the run — the dataset TOML, the full training argument set, the
generated job script and the run record (`dd.train-run/1`) — and
submits ONE laptop-queue job that runs the trainer on the gpu-host and
lands the output `.safetensors` and the trainer log back in the run
folder.

The trainer is architecture-routed over the Kohya family, in the
family's own vocabulary (the terms stated on issue #1013): sd-scripts'
`sdxl_train_network.py` (SDXL) and `flux_train_network.py` (FLUX.1),
and musubi-tuner's `flux_2_train_network.py` for FLUX.2 — preceded by
its two pre-caching steps, which are part of that route's form. The
trainer checkouts and the model weights are machine paths: they are
named per run or in the host file's [train] section, never in this
repo, and a trainer checkout is pinned by commit in the run record —
the job refuses a checkout that has moved off its pin.

Per-architecture defaults (dim/alpha, learning rate, epochs, seed, the
route's memory flags) are the runner's shipped config, train.toml
beside this module — config, not code; a run overrides them by name
and the record carries what was used either way.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tomllib
from datetime import datetime
from pathlib import Path

from depthdriver.config.host import load_host, weight_identity
from depthdriver.config.schema import validate as validate_schema
from depthdriver.core.store import Store, _write
from depthdriver.grammar import slug
from depthdriver.data.dataset import DATASET_SCHEMA, KOHYA_CONFIG, write_dataset

RUN_SCHEMA = "dd.train-run/1"
DEFAULTS_FILE = Path(__file__).with_name("train.toml")

ARCHITECTURES = ("sdxl", "flux1", "flux2-klein")

# The route per architecture: which trainer repo runs it, the train
# entry point, the LoRA network module in that family's own naming, and
# the model weights the entry point takes — each model keyed as the run
# config names it, with the trainer's own argument and the host-file key
# that can carry the path when a run does not name it.
ROUTES = {
    "sdxl": {
        "repo": "sd-scripts", "host_key": "sd_scripts", "entry": "sdxl_train_network.py",
        "network_module": "networks.lora",
        "models": (("base", "--pretrained_model_name_or_path", "sdxl_base"),),
    },
    "flux1": {
        "repo": "sd-scripts", "host_key": "sd_scripts", "entry": "flux_train_network.py",
        "network_module": "networks.lora_flux",
        "models": (("base", "--pretrained_model_name_or_path", "flux1_base"),
                   ("clip_l", "--clip_l", "flux1_clip_l"),
                   ("t5xxl", "--t5xxl", "flux1_t5xxl"),
                   ("ae", "--ae", "flux1_ae")),
    },
    "flux2-klein": {
        "repo": "musubi-tuner", "host_key": "musubi", "entry": "flux_2_train_network.py",
        "network_module": "networks.lora_flux_2",
        "models": (("dit", "--dit", "flux2_dit"),
                   ("vae", "--vae", "flux2_vae"),
                   ("text_encoder", "--text_encoder", "flux2_text_encoder")),
    },
}


def load_defaults() -> dict:
    """The runner's shipped per-architecture defaults (train.toml)."""
    doc = tomllib.loads(DEFAULTS_FILE.read_text(encoding="utf-8"))
    return doc["defaults"]


def queue_client_path(env: dict | None = None) -> Path:
    """The laptop-queue client: DD_LAPTOP_QUEUE names it directly when
    the variable stands; else the laptop-queue.py standing in the home
    workspace folder."""
    env = os.environ if env is None else env
    pointed = env.get("DD_LAPTOP_QUEUE")
    return Path(pointed) if pointed else Path.home() / "workspace" / "laptop-queue.py"  # release-check: allow (the laptop queue's fixed home)


def submit_training_job(script: Path, title: str, *, client: Path | None = None) -> str:
    """Submit one prepared job script to the laptop queue and return its
    job id. The queue's refusal is the queue's own words, carried."""
    client = queue_client_path() if client is None else client
    if not client.is_file():
        raise ValueError(f"the laptop-queue client stands at {client} — "
                         "it is not there, so the training job cannot be submitted; "
                         "name it with DD_LAPTOP_QUEUE or prepare the run with "
                         "submit=False and submit the job script by hand")
    out = subprocess.run([sys.executable, str(client), "submit", "--by", "dd-train-lora",
                          "--title", title, "--script", str(script)],
                         capture_output=True, text=True)
    if out.returncode != 0:
        raise ValueError("the laptop queue refused the training job: "
                         + (out.stderr.strip() or out.stdout.strip()
                            or f"exit {out.returncode}"))
    for line in out.stdout.splitlines():
        if line.strip():
            return line.strip()
    raise ValueError("the laptop queue answered the submission with no job id")


def _num(value: float) -> str:
    return "%g" % value


def build_steps(arch: str, *, models: dict, cfg: dict, dataset_config: Path,
                run_folder: Path, output_name: str) -> list[dict]:
    """The route's steps for one run: each a launcher ('python' or
    'accelerate'), the trainer entry it runs, and its argument list in
    the family's own form. The FLUX.2 route carries its two pre-caching
    steps ahead of the train step, as musubi's form requires."""
    route = ROUTES[arch]
    dim, alpha = cfg["network_dim"], cfg["network_alpha"]
    lr, epochs, seed = _num(cfg["learning_rate"]), cfg["epochs"], cfg["seed"]
    flags = list(cfg.get("flags") or [])
    config, out_dir = str(dataset_config), str(run_folder)
    if arch == "sdxl":
        args = ["--pretrained_model_name_or_path", models["base"],
                "--dataset_config", config, "--output_dir", out_dir,
                "--output_name", output_name,
                "--network_module", route["network_module"],
                "--network_dim", str(dim), "--network_alpha", _num(alpha),
                "--learning_rate", lr, "--max_train_epochs", str(epochs),
                "--seed", str(seed), "--mixed_precision", "bf16",
                "--gradient_checkpointing", "--cache_latents",
                "--cache_text_encoder_outputs", *flags]
        return [{"name": "train", "launcher": "accelerate",
                 "script": route["entry"], "args": args}]
    if arch == "flux1":
        args = ["--pretrained_model_name_or_path", models["base"],
                "--clip_l", models["clip_l"], "--t5xxl", models["t5xxl"],
                "--ae", models["ae"],
                "--dataset_config", config, "--output_dir", out_dir,
                "--output_name", output_name,
                "--network_module", route["network_module"],
                "--network_dim", str(dim), "--network_alpha", _num(alpha),
                "--learning_rate", lr, "--max_train_epochs", str(epochs),
                "--seed", str(seed), "--mixed_precision", "bf16",
                "--gradient_checkpointing", "--cache_latents", *flags]
        return [{"name": "train", "launcher": "accelerate",
                 "script": route["entry"], "args": args}]
    version = cfg["model_version"]
    cache_text_args = ["--dataset_config", config,
                       "--text_encoder", models["text_encoder"],
                       "--model_version", version, "--batch_size", "16"]
    if "--fp8_text_encoder" in flags:
        cache_text_args.append("--fp8_text_encoder")
    train_args = ["--model_version", version,
                  "--dit", models["dit"], "--vae", models["vae"],
                  "--text_encoder", models["text_encoder"],
                  "--dataset_config", config,
                  "--sdpa", "--mixed_precision", "bf16",
                  "--timestep_sampling", "flux2_shift", "--weighting_scheme", "none",
                  "--optimizer_type", "adamw8bit",
                  "--learning_rate", lr, "--gradient_checkpointing",
                  "--max_data_loader_n_workers", "2",
                  "--persistent_data_loader_workers",
                  "--network_module", route["network_module"],
                  "--network_dim", str(dim), "--network_alpha", _num(alpha),
                  "--max_train_epochs", str(epochs),
                  "--save_every_n_epochs", "1",
                  "--seed", str(seed),
                  "--output_dir", out_dir, "--output_name", output_name, *flags]
    return [{"name": "cache-latents", "launcher": "python",
             "script": "flux_2_cache_latents.py",
             "args": ["--dataset_config", config, "--vae", models["vae"],
                      "--model_version", version]},
            {"name": "cache-text-encoder-outputs", "launcher": "python",
             "script": "flux_2_cache_text_encoder_outputs.py",
             "args": cache_text_args},
            {"name": "train", "launcher": "accelerate",
             "script": route["entry"], "args": train_args}]


# ---- the musubi dataset config (issue #2668) --------------------------------
#
# The dataset folder's config is written in the Kohya family's shared
# form — sd-scripts' dialect (dataset.py's kohya_config_text) — and a
# dataset is read as it stands, for any route. musubi-tuner's config
# schema takes that form only in its own dialect, so the flux2-klein
# run's copy is translated in prepare_run, where the route is known.
# The key sets below are the whole of what the shared writer emits; a
# key outside them is a dialect drift this translation does not know,
# and the run refuses it in plain words rather than dropping it
# silently — the silence is how the stale keys reached a real trainer
# unexamined (DD #1013's acceptance leg, the run that surfaced this).

_GENERAL_KEYS = ("caption_extension", "shuffle_caption", "keep_tokens")
_DATASET_KEYS = ("resolution", "batch_size", "enable_bucket", "min_bucket_reso",
                 "max_bucket_reso", "bucket_reso_steps", "bucket_no_upscale",
                 "subsets")
_SUBSET_KEYS = ("image_dir", "class_tokens", "num_repeats")


def _toml_scalar(value) -> str:
    """One TOML scalar in the generated config's form: a JSON-escaped
    string, a lowercase boolean, a bare number."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return json.dumps(value)
    return str(value)


def _known_keys(section: dict, known: tuple, where: str) -> None:
    for key in section:
        if key not in known:
            raise ValueError(f"the dataset config's {where} carries {key!r}, which "
                             "the musubi translation does not know — the shared "
                             "config's dialect has drifted past it; extend the "
                             "translation in depthdriver/data/train.py (issue "
                             "#2668) before this run can be prepared")


def musubi_dataset_config_text(source_text: str) -> str:
    """The dataset config in musubi-tuner's dialect, translated from the
    shared sd-scripts form the dataset folder carries.

    [general] keeps caption_extension alone: shuffle_caption and
    keep_tokens are sd-scripts caption behaviour with no musubi
    counterpart (its config schema refuses both), and nothing is lost
    with them — the captions as written already open with the trigger
    word, so there is no class-tokens mechanism for them to protect.
    The bucket range keys drop (musubi derives its buckets from the
    dataset's resolution); enable_bucket and bucket_no_upscale carry
    over as they stand. Each subset stands as its own [[datasets]]
    block: image_dir becomes image_directory and num_repeats stands at
    the dataset level; class_tokens drops for the caption reason above.
    """
    doc = tomllib.loads(source_text)
    general = doc.get("general") or {}
    _known_keys(general, _GENERAL_KEYS, "[general] section")
    lines = ["# Generated by `dd data train-lora` — the musubi-tuner dialect of",
             "# the dataset folder's dataset_config.toml (issue #2668). Do not edit.",
             "# The folder's own config stands in the family's shared form; this",
             "# run's trainer reads its own schema's dialect, translated at prepare.",
             "", "[general]"]
    if "caption_extension" in general:
        lines.append(f"caption_extension = {_toml_scalar(general['caption_extension'])}")
    for dataset in doc.get("datasets") or []:
        _known_keys(dataset, _DATASET_KEYS, "[[datasets]] block")
        for subset in dataset.get("subsets") or [{}]:
            _known_keys(subset, _SUBSET_KEYS, "[[datasets.subsets]] block")
            lines += ["", "[[datasets]]"]
            for key in ("resolution", "batch_size", "enable_bucket",
                        "bucket_no_upscale"):
                if key in dataset:
                    lines.append(f"{key} = {_toml_scalar(dataset[key])}")
            if "image_dir" in subset:
                lines.append(f"image_directory = {_toml_scalar(subset['image_dir'])}")
            if "num_repeats" in subset:
                lines.append(f"num_repeats = {_toml_scalar(subset['num_repeats'])}")
    return "\n".join(lines) + "\n"


_PS_SAFE = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-/:=\\")


def _psq(token: str) -> str:
    """One token in the job script: bare when it is plain, single-quoted
    (PowerShell's own quoting) when it carries anything else."""
    if token and all(ch in _PS_SAFE for ch in token):
        return token
    return "'" + token.replace("'", "''") + "'"


def _psq_str(token: str) -> str:
    """A value in expression position (an assignment's right-hand side):
    always a single-quoted string — a bare path there is not a string to
    PowerShell, it is a syntax error."""
    return "'" + token.replace("'", "''") + "'"


def job_script_text(record: dict, steps: list[dict]) -> str:
    """The run's job script (PowerShell, the queue's script kind): it
    verifies the trainer checkout stands at its pinned commit, resolves
    the trainer's own venv, runs the route's steps in order, and tees
    everything to the run folder's train.log — so the log and the
    output .safetensors land in the run folder, beside the record.

    Each step runs in its own pipeline to train.log, under a
    step-scoped $ErrorActionPreference of 'Continue', and the exit
    check throws only after that pipeline has run to completion
    (issue #2673). The form this script took before — every step
    inside one piped block under 'Stop', the throw inside it —
    lost a failed step's error output twice over: under 'Stop' the
    first line the trainer writes to its error stream ends the
    pipeline as a terminating error, so the traceback never flows
    at all; and what did flow stood in a pipeline the throw then
    tore down before it flushed. Under 'Continue' in the step's
    own scope the streams flow as records to the log — each
    stringified on its way, so the log holds the trainer's own
    lines, not PowerShell's rendering of them as error records —
    and the exit code, checked after in the script's own scope,
    does the stopping. Nothing may throw inside a step's pipeline."""
    trainer = record["trainer"]
    lines = ["# Generated by `dd data train-lora` — the training job for one run "
             "(issue #1013, piece B). Do not edit; the run record beside it "
             "is the run's citation.",
             "$ErrorActionPreference = 'Stop'",
             # The trainer's Python children speak UTF-8 whatever the
             # host console's code page says (issue #2684): a trainer
             # print carrying a character outside the code page raises
             # UnicodeEncodeError inside the print and kills the run
             # at a status line, not a model boundary — run 9 of the
             # #1013 leg died at an accelerate status print that way.
             "$env:PYTHONUTF8 = '1'",
             "$env:PYTHONIOENCODING = 'utf-8'",
             f"$trainer = {_psq_str(trainer['checkout'])}"]
    if trainer.get("commit"):
        lines += [f"$expectedCommit = {_psq_str(trainer['commit'])}",
                  "$actualCommit = git -C $trainer rev-parse HEAD",
                  "if ($actualCommit -ne $expectedCommit) { throw \"the trainer "
                  "checkout stands at $actualCommit, not the pinned "
                  "$expectedCommit - refusing to train on a moved trainer\" }",
                  "Write-Output \"trainer: " + trainer["repo"] + " at $actualCommit\""]
    lines += ["$python = if (Test-Path \"$trainer\\venv\\Scripts\\python.exe\") "
              "{ \"$trainer\\venv\\Scripts\\python.exe\" } else { 'python' }",
              "$accelerate = if (Test-Path \"$trainer\\venv\\Scripts\\accelerate.exe\") "
              "{ \"$trainer\\venv\\Scripts\\accelerate.exe\" } else { 'accelerate' }",
              "function Find-TrainerScript([string]$name) {",
              "    if (Test-Path \"$trainer\\src\\musubi_tuner\\$name\") "
              "{ return \"$trainer\\src\\musubi_tuner\\$name\" }",
              "    if (Test-Path \"$trainer\\$name\") { return \"$trainer\\$name\" }",
              "    throw \"the trainer checkout holds no $name\"",
              "}",
              "$trainLog = " + _psq_str(record["run_folder"] + "\\train.log")]
    for step in steps:
        program = "$accelerate" if step["launcher"] == "accelerate" else "$python"
        prefix = (["launch", "--num_cpu_threads_per_process", "1", "--mixed_precision", "bf16"]
                  if step["launcher"] == "accelerate"
                  and record["trainer"]["repo"] == "musubi-tuner"
                  else ["launch"] if step["launcher"] == "accelerate" else [])
        tokens = [program, *[_psq(t) for t in prefix],
                  f"(Find-TrainerScript {_psq(step['script'])})",
                  *[_psq(t) for t in step["args"]]]
        lines.append("Write-Output " + _psq(f"== step: {step['name']}")
                     + " | Tee-Object -FilePath $trainLog -Append")
        lines.append("& { $ErrorActionPreference = 'Continue'; & " + " ".join(tokens)
                     + " 2>&1 } | ForEach-Object { \"$_\" } "
                     "| Tee-Object -FilePath $trainLog -Append")
        lines.append(f"if ($LASTEXITCODE -ne 0) {{ throw \"the {step['name']} "
                     f"step failed with exit $LASTEXITCODE\" }}")
    return "\n".join(lines) + "\n"


def _resolve_models(arch: str, named: dict | None, host: dict) -> dict:
    """The run's model paths: named on the run first, the host file's
    [train] section behind them; a weight neither names refuses the run
    in plain words, naming where it can be named."""
    train_cfg = host.get("train") or {}
    out = {}
    for key, _arg, host_key in ROUTES[arch]["models"]:
        value = (named or {}).get(key) or train_cfg.get(host_key)
        if not value:
            raise ValueError(f"the {arch} route trains from a {key} weight, and no "
                             f"path is named for it — name it on the command or set "
                             f"[train] {host_key} in the host file (machine paths "
                             "live there, never in a repo)")
        out[key] = str(value)
    return out


def _weight_identities(arch: str, models: dict) -> dict:
    """Each resolved weight's identity, read where the [train] pointers
    are consumed (issue #2738) — before a run folder is written or a job
    submitted, not inside a trainer's loader an hour into a run.

    A weight standing on this machine is read from its own header; the
    read identity is the run record's citation of what was actually
    consumed. A weight that does not stand here records as None — the
    run may be prepared on one machine for a trainer on another, and
    prepare-anywhere stands.

    The flux2-klein route's form assertion: its shipped flags quantize
    the publisher's plain weights at load (--fp8_base --fp8_scaled for
    the DiT, --fp8_text_encoder for the encoder — train.toml's stated
    form, and the scaled switch is refused by the trainer itself
    against an already-fp8 checkpoint). A weight on that route already
    standing in fp8 form is the wrong form for its slot — the stale
    stratum's fp8 DiT and fp8-mixed encoder are the specimen — and the
    run refuses here, naming the weight, its form and the cure."""
    host_keys = {k: h for k, _a, h in ROUTES[arch]["models"]}
    out = {}
    for key, value in models.items():
        try:
            identity = weight_identity(value)
        except ValueError as exc:
            raise ValueError(f"the {arch} route's {key} weight: {exc}") from None
        if identity is not None and arch == "flux2-klein":
            fp8 = [d for d in identity.get("dtypes") or [] if d.startswith("F8")]
            if fp8:
                raise ValueError(
                    f"the flux2-klein route's {key} weight stands at {value} in "
                    f"fp8 form ({', '.join(fp8)}) — the route trains from the "
                    "publisher's plain weight and applies its own fp8 "
                    "quantization at load (train.toml's flags), so an "
                    "already-fp8 file is the wrong form for the slot; name "
                    f"the plain bf16 file on the command or set [train] "
                    f"{host_keys[key]} in the host file")
        out[key] = identity
    return out


def _read_dataset_folder(folder: Path) -> tuple[Path, dict]:
    """A dataset folder read as it stands: its manifest must be a
    dataset manifest carrying piece A's kohya record, and the config it
    names must stand in the folder — anything else refuses in plain
    words before a run folder is written."""
    manifest_path = folder / "manifest.json"
    if not manifest_path.is_file():
        raise ValueError(f"{folder} holds no manifest.json, so it does not read as "
                         "a dataset folder — build one with `dd data export-dataset "
                         "--kohya` or name a subject instead")
    try:
        doc = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"the dataset manifest in {folder} cannot be read ({exc})") from None
    if not isinstance(doc, dict) or doc.get("schema") != DATASET_SCHEMA:
        raise ValueError(f"the manifest in {folder} is not a {DATASET_SCHEMA} "
                         "dataset manifest, so no run is prepared from it")
    if not doc.get("kohya"):
        raise ValueError(f"the dataset in {folder} carries no kohya config record, "
                         "so no trainer can read it as it stands — rebuild it with "
                         "`dd data export-dataset --kohya`, or name the subject and "
                         "let the runner refresh it")
    if not (folder / KOHYA_CONFIG).is_file():
        raise ValueError(f"the dataset in {folder} names a kohya config that does "
                         f"not stand in the folder ({KOHYA_CONFIG} is missing)")
    if not doc.get("entries"):
        raise ValueError(f"the dataset in {folder} holds no pictures, so there is "
                         "nothing to train on")
    return folder, doc


def prepare_run(store: Store | None = None, *, subject: tuple[str, str] | None = None,
                dataset: Path | None = None, arch: str,
                models: dict | None = None, trainer: str | None = None,
                trainer_commit: str | None = None,
                network_dim: int | None = None, network_alpha: float | None = None,
                learning_rate: float | None = None, epochs: int | None = None,
                seed: int | None = None, model_version: str | None = None,
                repeats: int | None = None,
                submit: bool = True, submitter=None,
                host: dict | None = None, stamp: str | None = None) -> tuple[Path, dict]:
    """Prepare one training run and (unless `submit` is False) submit
    its job; returns the run folder and the run record.

    The dataset comes from a subject — refreshed through piece A's
    path, the ref pool as it stands — or from a dataset folder read as
    it stands. The run folder lands beside the dataset as
    `<dataset>.runs/<stamp>/`. `submitter` is the queue submission
    callable (script, title) -> job id; the default is the laptop
    queue's own client.
    """
    if arch not in ROUTES:
        raise ValueError(f"the architecture is one of {', '.join(ARCHITECTURES)} — "
                         f"{arch!r} names no route the runner holds")
    if (subject is None) == (dataset is None):
        raise ValueError("name a subject or a dataset folder — exactly one")
    host = load_host() if host is None else host
    train_cfg = host.get("train") or {}
    route = ROUTES[arch]

    cfg = dict(load_defaults()[arch])
    for key, value in (("network_dim", network_dim), ("network_alpha", network_alpha),
                       ("learning_rate", learning_rate), ("epochs", epochs),
                       ("seed", seed), ("model_version", model_version)):
        if value is not None:
            cfg[key] = value
    if not isinstance(cfg["network_dim"], int) or cfg["network_dim"] < 1:
        raise ValueError("network_dim is a whole number of one or more")
    if not isinstance(cfg["epochs"], int) or cfg["epochs"] < 1:
        raise ValueError("epochs is a whole number of one or more")
    if cfg["network_alpha"] < 0:
        raise ValueError("network_alpha is zero or more")
    if cfg["learning_rate"] <= 0:
        raise ValueError("learning_rate is more than zero")
    if arch == "flux2-klein" and not cfg.get("model_version"):
        raise ValueError("the flux2-klein route names a model version "
                         "(klein-base-4b unless a run says otherwise)")

    if subject is not None:
        if store is None:
            raise ValueError("a subject names a game store to refresh its dataset from")
        folder, manifest = write_dataset(store, source="refs", subject=subject,
                                         kohya=True, repeats=repeats)
    else:
        if repeats is not None:
            raise ValueError("repeats names the dataset build's repeats — a dataset "
                             "folder is read as it stands, so it names nothing here; "
                             "name the subject to refresh its set")
        folder, manifest = _read_dataset_folder(Path(dataset).resolve())
    folder = Path(folder)

    models = _resolve_models(arch, models, host)
    identities = _weight_identities(arch, models)
    checkout = trainer or train_cfg.get(route["host_key"])
    if not checkout:
        raise ValueError(f"the {arch} route runs from a {route['repo']} checkout, and "
                         f"no path is named for it — name it on the command or set "
                         f"[train] {route['host_key']} in the host file")
    commit = trainer_commit or train_cfg.get(route["host_key"] + "_commit") or None

    name_base = subject[1] if subject is not None else (manifest.get("dataset") or folder.name)
    output_name = slug(name_base) + "-lora"
    stamp = stamp or datetime.now().strftime("%Y%m%d-%H%M%S")
    runs = folder.parent / (folder.name + ".runs")
    run_folder = runs / stamp
    suffix = 2
    while run_folder.exists():
        run_folder = runs / f"{stamp}-{suffix}"
        suffix += 1
    run_folder.mkdir(parents=True)

    dataset_config = run_folder / KOHYA_CONFIG
    source_config = (folder / KOHYA_CONFIG).read_text(encoding="utf-8")
    dataset_config.write_text(
        musubi_dataset_config_text(source_config)
        if route["repo"] == "musubi-tuner" else source_config,
        encoding="utf-8")
    kohya = manifest.get("kohya") or {}
    record = {
        "schema": RUN_SCHEMA,
        "generated": "Generated by dd data train-lora — do not edit.",
        "status": "prepared",
        "subject": ({"type": subject[0], "id": subject[1]} if subject else None),
        "architecture": arch,
        "trainer": {"repo": route["repo"], "checkout": str(checkout), "commit": commit},
        "entry": route["entry"],
        "models": models,
        "weights": identities,
        "training": {"network_dim": cfg["network_dim"],
                     "network_alpha": cfg["network_alpha"],
                     "learning_rate": cfg["learning_rate"],
                     "epochs": cfg["epochs"], "seed": cfg["seed"],
                     "model_version": cfg.get("model_version"),
                     "flags": list(cfg.get("flags") or [])},
        "dataset": {"folder": str(folder), "name": manifest.get("dataset"),
                    "pictures": len(manifest.get("entries") or []),
                    "trigger": manifest.get("trigger"),
                    "repeats": kohya.get("repeats"),
                    "instances": kohya.get("instances")},
        "output_name": output_name,
        "job": None,
        "run_folder": str(run_folder),
    }
    problems = validate_schema(record, "train-run", "training run record")
    if problems:
        raise ValueError("the training run record does not fit its schema: "
                         + "; ".join(problems[:3]))
    steps = build_steps(arch, models=models, cfg=cfg,
                        dataset_config=dataset_config,
                        run_folder=run_folder, output_name=output_name)
    _write(run_folder / "args.json", {"steps": [
        {"name": s["name"], "launcher": s["launcher"], "script": s["script"],
         "args": s["args"]} for s in steps]})
    script = run_folder / "train.ps1"
    script.write_text(job_script_text(record, steps), encoding="utf-8")
    _write(run_folder / "run.json", record)
    if submit:
        title = f"train {output_name} ({arch}) — dd data train-lora"
        job = (submitter or submit_training_job)(script, title)
        record["job"] = job
        record["status"] = "submitted"
        _write(run_folder / "run.json", record)
    return run_folder, record
