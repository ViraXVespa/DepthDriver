"""The per-machine host file: where ComfyUI, its outputs and Blender live, GPU size, studio network.

Machine paths never go in a game repo. Location: DD_HOST_FILE, else %APPDATA%\\DepthDriver\\host.toml on
Windows, else $XDG_CONFIG_HOME/depthdriver/host.toml (~/.config/depthdriver/host.toml).
Env vars override single values (see ENV).
"""
from __future__ import annotations

import copy
import json
import os
import struct
import sys
import tomllib
from datetime import datetime
from pathlib import Path

DEFAULTS: dict = {
    "comfy": {"url": "http://127.0.0.1:8188", "root": "", "output": "", "models": ""},
    "blender": {"path": "", "timeout_seconds": 1800},
    "godot": {"path": ""},
    "rig": {"make_it_animatable": "", "skintokens": ""},
    "train": {"sd_scripts": "", "sd_scripts_commit": "", "musubi": "", "musubi_commit": "",
              "sdxl_base": "", "flux1_base": "", "flux1_clip_l": "", "flux1_t5xxl": "",
              "flux1_ae": "", "flux2_dit": "", "flux2_vae": "", "flux2_text_encoder": ""},
    "ollama": {"url": "http://127.0.0.1:11434"},
    "whisper": {"command": ""},
    "embedder": {"command": ""},
    "diarizer": {"command": ""},
    # No vram_gb default (issue #1849): a written 16 passed every fit
    # check on any card, or none. `dd setup` fills it from its GPU poll;
    # until then the doctor compares the profile with the card it can
    # detect, and says so when it cannot detect one.
    "gpu": {"profile": "16gb"},
    "studio": {"host": "0.0.0.0", "port": 8189, "pin": ""},
    "me": {"name": ""},
    "telemetry": {"enabled": False, "endpoint": "https://depthdriver-telemetry.viraxvespa.workers.dev"},
    "github": {"repo": ""},
    "ops": {"allow": [], "folder": False},
    # How `dd setup` treats downloads (issue #1820): "ask" shows what is
    # missing and asks before downloading, and asks before opening a
    # license link in the browser; "always" is what answering yes-and-
    # stop-asking writes here. License acceptance itself is never
    # governed by this section — it is always the user's own act,
    # confirmed in the act.
    "setup": {"downloads": "ask", "license_links": "ask"},
}

ENV = {
    "DD_COMFY_URL": ("comfy", "url"), "DD_COMFY_ROOT": ("comfy", "root"), "DD_COMFY_OUTPUT": ("comfy", "output"),
    "DD_COMFY_MODELS": ("comfy", "models"), "DD_BLENDER": ("blender", "path"), "DD_GODOT": ("godot", "path"),
    "DD_GPU_PROFILE": ("gpu", "profile"),
    "DD_WHISPER_CMD": ("whisper", "command"),
    "DD_EMBEDDER_CMD": ("embedder", "command"),
    "DD_DIARIZER_CMD": ("diarizer", "command"),
    "DD_STUDIO_HOST": ("studio", "host"), "DD_STUDIO_PORT": ("studio", "port"), "DD_STUDIO_PIN": ("studio", "pin"),
    "DD_ME_NAME": ("me", "name"),
    "DD_GITHUB_REPO": ("github", "repo"),
}

# The template written for a new host file is generated from DEFAULTS, so the
# two can never drift (the hand-written template once lost the [ollama]
# section entirely, and nothing noticed). Only the wording lives here; every
# value comes from DEFAULTS above.
_COMMENTS = {
    ("comfy", "root"): "ComfyUI folder that holds models/ and custom_nodes/ (Comfy Desktop: its ComfyUI folder)",
    ("comfy", "output"): "ComfyUI output folder, if it is not the models folder's sibling output/ (Comfy Desktop: the shared folder's output/)",
    ("comfy", "models"): "Only if models live outside <root>/models",
    ("blender", "path"): "blender executable; empty means look on PATH and in the usual install folders",
    ("blender", "timeout_seconds"): "a Blender run's ceiling in seconds; a run that overruns it is killed and refused in plain words",
    ("godot", "path"): "godot executable (4.x); empty means look on PATH and in the usual install folders",
    ("rig", "make_it_animatable"): "optional: a Make-It-Animatable v2 checkout (dd checks it can run; it is not shipped)",
    ("rig", "skintokens"): "optional: a SkinTokens checkout",
    ("train", "sd_scripts"): "optional: a kohya sd-scripts checkout, for `dd data train-lora` (the SDXL and FLUX.1 routes); a run can name its own instead",
    ("train", "sd_scripts_commit"): "optional: the commit the sd-scripts checkout must stand at for a training run; a named pin is verified by the job, and a moved checkout refuses",
    ("train", "musubi"): "optional: a kohya musubi-tuner checkout, for `dd data train-lora` (the FLUX.2 route); a run can name its own instead",
    ("train", "musubi_commit"): "optional: the commit the musubi-tuner checkout must stand at for a training run; a named pin is verified by the job, and a moved checkout refuses",
    ("train", "sdxl_base"): "optional: the SDXL base model a training run trains from, when the run does not name one",
    ("train", "flux1_base"): "optional: the FLUX.1 base model (the DiT) a training run trains from, when the run does not name one",
    ("train", "flux1_clip_l"): "optional: the FLUX.1 CLIP-L text encoder, when the run does not name one",
    ("train", "flux1_t5xxl"): "optional: the FLUX.1 T5-XXL text encoder, when the run does not name one",
    ("train", "flux1_ae"): "optional: the FLUX.1 autoencoder (ae), when the run does not name one",
    ("train", "flux2_dit"): "optional: the FLUX.2 DiT model a training run trains from, when the run does not name one",
    ("train", "flux2_vae"): "optional: the FLUX.2 autoencoder (ae.safetensors), when the run does not name one",
    ("train", "flux2_text_encoder"): "optional: the FLUX.2 text encoder's first split file (Qwen3 for Klein, Mistral 3 for dev), when the run does not name one",
    ("gpu", "profile"): "a file in DepthDriver's profiles/: 8gb, 12gb, 16gb (reference), 24gb, macos-6gb. `dd profiles` lists them.",
    ("whisper", "command"): "optional: the transcription command for video ingest — a template whose {audio} is the extracted audio file and {out} the JSON segments file the command must write (whisper-class tool; on the reference laptop this is the large-Whisper route, run there through the job queue)",
    ("embedder", "command"): "optional: the speaker-embedding command for the voice steps — a template whose {audio} is a 16 kHz mono WAV and {out} the JSON file the command must write, naming the embedding and the embedder that produced it (on the reference laptop this is the SpeechBrain ECAPA route, run there through the job queue)",
    ("diarizer", "command"): "optional: the diarization command for the voice steps — a template whose {audio} is a 16 kHz mono WAV and {out} the JSON file the command must write, naming the speaker turns and the diarizer that produced them (on the reference laptop this is the pyannote route, run there through the job queue)",
    ("studio", "host"): "LAN; use 127.0.0.1 for this PC only",
    ("studio", "pin"): "optional: phones must enter this once before the studio opens",
    ("me", "name"): "your name, written on marks and notes you set in the studio",
    ("telemetry", "enabled"): "share anonymous usage numbers (models run, VRAM, speed, pass/fail) — see docs/TELEMETRY.md",
    ("telemetry", "endpoint"): "where reports are posted; the default is DepthDriver's own collector",
    ("github", "repo"): "owner/name of the GitHub repo whose issues Smoke review items attach to; the studio reads an attached issue's state from it, so a case parked as a known issue comes back for a fresh look when its issue closes",
    ("ops", "allow"): "\"pkg:op\" entries: the ops an installed package (entry point group depthdriver.ops) may add, keyed by the package's distribution name; a package no entry names is not imported",
    ("ops", "folder"): "load this game's <content>/ops/*.py",
    ("setup", "downloads"): "ask before downloading missing model files, or always download them (ask / always)",
    ("setup", "license_links"): "ask before opening a license link in your browser, or always open it (ask / always)",
}

_SECTION_NOTES = {
    "ops": ("# Ops from outside DepthDriver are off. Both switches are here (not in a game repo), so a cloned\n"
            "# repo cannot enable its own code. An op is Python that runs with your permissions."),
    "telemetry": ("# Telemetry is off unless you turn it on here. Reports are anonymous numbers only,\n"
                  "# wait in a readable spool file beside this one, and `dd telemetry` shows, sends or drops them."),
}


def _toml_value(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return json.dumps(value)
    if isinstance(value, list):
        return "[" + ", ".join(_toml_value(v) for v in value) + "]"
    return str(value)


def _render_template() -> str:
    lines = ["# DepthDriver host file: this machine only. Never commit it to a game repo."]
    for section, values in DEFAULTS.items():
        lines.append("")
        if section in _SECTION_NOTES:
            lines.append(_SECTION_NOTES[section])
        lines.append(f"[{section}]")
        rows = [(key, f"{key} = {_toml_value(value)}") for key, value in values.items()]
        width = max(len(text) for _, text in rows)
        for key, text in rows:
            comment = _COMMENTS.get((section, key))
            lines.append(text.ljust(width) + f"  # {comment}" if comment else text)
    return "\n".join(lines) + "\n"


TEMPLATE = _render_template()


def host_path(env: dict | None = None) -> Path:
    env = os.environ if env is None else env
    if env.get("DD_HOST_FILE"):
        return Path(env["DD_HOST_FILE"]).expanduser()
    if sys.platform == "win32" and env.get("APPDATA"):
        return Path(env["APPDATA"]) / "DepthDriver" / "host.toml"
    base = Path(env.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "depthdriver" / "host.toml"


def physical_file(env: dict | None = None) -> dict:
    """The physical file behind host_path()'s one path string (issue #2738).

    On a Windows host that also carries a packaged (Microsoft Store)
    Python, the packaged-app filesystem redirect makes the one string
    land on different physical files depending on the calling process's
    base-interpreter package identity — the path string alone does not
    name the file a process read. This read names it: the resolved
    path, the route that chose it, and, when the file stands, its size
    and changed time — two strata behind one string differ in those,
    so a doctor line carrying them shows which file a given
    interpreter actually read."""
    env = os.environ if env is None else env
    path = host_path(env)
    if env.get("DD_HOST_FILE"):
        via = "DD_HOST_FILE"
    elif sys.platform == "win32" and env.get("APPDATA"):
        via = "APPDATA"
    else:
        via = "XDG_CONFIG_HOME"
    out: dict = {"path": str(path), "resolved": str(path.resolve()), "via": via,
                 "exists": path.is_file(), "size": None, "changed": None}
    if out["exists"]:
        stat = path.stat()
        out["size"] = stat.st_size
        out["changed"] = datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds")
    return out


def weight_identity(path: str | Path) -> dict | None:
    """One weight file's identity, read from the file itself (issue #2738).

    None when the file does not stand on this machine — a run prepared
    here for a trainer elsewhere records the weight as unread, and the
    read happens where the file stands. A non-safetensors file's
    identity is its size alone. A safetensors file's identity is its
    size, its tensor count and its dtype census, read from the header
    the format carries at its head — the file's own self-description,
    costing one small read however large the weight stands. A file
    named .safetensors whose header does not read as one refuses,
    naming the file: it is not the weight its name claims."""
    p = Path(path).expanduser()
    if not p.is_file():
        return None
    size = p.stat().st_size
    if p.suffix.lower() != ".safetensors":
        return {"size": size}
    try:
        with p.open("rb") as fh:
            raw = fh.read(8)
            if len(raw) < 8:
                raise ValueError("the file ends before its header length stands")
            (length,) = struct.unpack("<Q", raw)
            if length > size - 8:
                raise ValueError("its header names a length longer than the "
                                 "file that carries it")
            header = json.loads(fh.read(length))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise ValueError(f"{p} names itself a safetensors file, but its header "
                         f"does not read as one ({exc}) — the file is not the "
                         "weight its name claims") from None
    if not isinstance(header, dict):
        raise ValueError(f"{p} names itself a safetensors file, but its header "
                         "is not the tensor table the format carries — the file "
                         "is not the weight its name claims")
    dtypes = sorted({str(entry["dtype"]) for name, entry in header.items()
                     if name != "__metadata__" and isinstance(entry, dict)
                     and entry.get("dtype")})
    tensors = sum(1 for name in header if name != "__metadata__")
    return {"size": size, "tensors": tensors, "dtypes": dtypes}


def load_host(env: dict | None = None) -> dict:
    env = os.environ if env is None else env
    out = copy.deepcopy(DEFAULTS)
    path = host_path(env)
    out["_path"] = str(path)
    out["_exists"] = path.is_file()
    out["_problems"] = []
    if path.is_file():
        # utf-8-sig: the host file is the user's own, and ordinary Windows
        # editors (Notepad, PowerShell's Set-Content) write a byte-order
        # mark into it. tomllib rejects a leading BOM ("Invalid statement
        # (at line 1, column 1)"), which once broke every studio save that
        # reads the name from this file (#579) — tolerate the mark.
        # A typo or a value that is not a table is a problem, never a
        # traceback and never a silent skip (issue #1275).
        try:
            doc = tomllib.loads(path.read_bytes().decode("utf-8-sig"))
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
            out["_problems"].append(f"host file: could not be read ({exc})")
            doc = None
        if isinstance(doc, dict):
            for section, values in doc.items():
                if isinstance(values, dict):
                    out.setdefault(section, {}).update(values)
                else:
                    out["_problems"].append(
                        f"host file: {section} is not a table, so it was left out")
    for var, (section, key) in ENV.items():
        if env.get(var) not in (None, ""):
            value: object = env[var]
            if isinstance(DEFAULTS[section].get(key), int):
                try:
                    value = int(value)  # type: ignore[arg-type]
                except ValueError:
                    raise ValueError(f"{var} wants a whole number, got {env[var]!r}") from None
            out[section][key] = value
    return out


def output_dir(host: dict) -> Path | None:
    """The ComfyUI server's output folder, as the host file names it:
    [comfy] output when it stands, else the models folder's sibling
    `output`, else None.

    The output folder stands beside the models folder in both
    layouts the house runs — a stock install's <root> (models/ and
    output/ under it) and Comfy Desktop's shared folder (the server
    launched at the shared models/ and output/ together, its install
    root's own output/ a fossil nothing writes to). So the
    derivation reads the models folder the standing way — [comfy]
    models when it stands, else <root>/models — and names its
    sibling; <root>/output alone would aim a Desktop host's
    clearing at the fossil. The one derivation of the output folder
    (the models folder's stands copied in the CLI and in setup; this
    one stands here alone). A run clearing its own server-side
    outputs at its close (issue #2916) aims by this — and where it
    returns None, no folder is named, so the run names its residue
    on its record instead of clearing at a guessed path."""
    comfy = host.get("comfy") or {}
    if comfy.get("output"):
        return Path(str(comfy["output"])).expanduser()
    if comfy.get("models"):
        return Path(str(comfy["models"])).expanduser().parent / "output"
    if comfy.get("root"):
        return Path(str(comfy["root"])).expanduser() / "output"
    return None


def write_template(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(TEMPLATE, encoding="utf-8")
    return path


def _trailing_comment(line: str) -> str:
    """The comment on a line, including the spaces before its #.

    A # inside quotes belongs to the value. The spaces before the mark
    stay, so one space and two spaces are both kept."""
    quote = ""
    escape = False
    for i, ch in enumerate(line):
        if quote:
            if quote == '"' and escape:
                escape = False
                continue
            if quote == '"' and ch == "\\":
                escape = True
                continue
            if ch == quote:
                quote = ""
            continue
        if ch in ("'", '"'):
            quote = ch
            continue
        if ch == "#":
            j = i
            while j > 0 and line[j - 1] == " ":
                j -= 1
            return line[j:]
    return ""


def _section_name(line: str) -> str | None:
    """The table name when this line is a header, comments included.

    `[studio]  # mine` is the studio table. A line that is not a header
    returns None."""
    stripped = line.strip()
    if not stripped.startswith("["):
        return None
    comment = _trailing_comment(stripped)
    head = stripped[:len(stripped) - len(comment)].strip() if comment else stripped
    if head.startswith("[") and head.endswith("]"):
        return head[1:-1].strip()
    return None


def update_host(path: Path, values: dict[tuple[str, str], object]) -> Path:
    """Set (section, key) values in the host file, keeping its comments and
    every other line. A missing file starts from the template; a missing key
    is added at the end of its section; a missing section is appended. This is
    the one writer `dd setup` (and later the Studio) uses to record a choice —
    the file stays the user's, so nothing but the named values changes."""
    if not path.exists():
        write_template(path)
    # utf-8-sig on the way in (see load_host): a BOM an outside editor left
    # is dropped here, and the write below goes out without one — an update
    # heals the file instead of carrying the mark forward (#579).
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    pending = dict(values)
    section: str | None = None
    out: list[str] = []

    def flush_section() -> None:
        for (sec, key), value in list(pending.items()):
            if sec == section:
                out.append(f"{key} = {_toml_value(value)}")
                del pending[(sec, key)]

    for line in lines:
        name = _section_name(line)
        if name is not None:
            flush_section()
            section = name
            out.append(line)
            continue
        stripped = line.strip()
        key = stripped.split("=", 1)[0].strip() if "=" in stripped and not stripped.startswith("#") else None
        if section is not None and key and (section, key) in pending:
            comment = _trailing_comment(line)
            out.append(f"{key} = {_toml_value(pending.pop((section, key)))}{comment}")
            continue
        out.append(line)
    flush_section()
    for sec, key in list(pending):
        if (sec, key) not in pending:
            continue  # already written with its section above
        out.append("")
        out.append(f"[{sec}]")
        section = sec
        flush_section()
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return path


def who(host: dict | None = None) -> str | None:
    """The name from [me] name (or DD_ME_NAME). None when it is unset, so marks omit `by`."""
    host = load_host() if host is None else host
    name = str((host.get("me") or {}).get("name") or "").strip()
    return name or None
