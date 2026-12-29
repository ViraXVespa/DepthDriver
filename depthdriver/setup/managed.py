"""A ComfyUI install a hardware profile carries whole (issue #3035).

A profile with a [comfy] table names the ComfyUI it was measured with:
the repo and pinned rev, the Python and packages, the launch flags and
environment, and the packs from this repo's comfy_nodes/ it needs.
`dd setup --profile <id>` installs that ComfyUI when the machine has
none, installs the node packs the profile's workflows declare, and
starts the server with the profile's settings. Every step is skipped
when its result already stands, so running it again is cheap.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

from depthdriver import REPO_DIR
from depthdriver import hwprofiles as profiles
from depthdriver.setup import core

STAMP = ".dd-comfy-ready"


class ManagedError(Exception):
    """A plain-words refusal from the managed ComfyUI install."""


def default_root(env: dict | None = None) -> Path:
    env = os.environ if env is None else env
    base = Path(env.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "depthdriver" / "ComfyUI"


def python_of(root: Path) -> Path:
    return root / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def _run(cmd: list[str], cwd: Path | None = None) -> None:
    done = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if done.returncode:
        tail = "\n".join((done.stdout + done.stderr).strip().splitlines()[-15:])
        raise ManagedError(f"{' '.join(cmd[:3])} failed:\n{tail}")


def _head(root: Path) -> str:
    done = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True)
    return done.stdout.strip() if done.returncode == 0 else ""


def install(profile: dict, root: Path, say=print, run=_run) -> Path:
    """Clone the pinned ComfyUI into `root` and build its Python."""
    spec = profile["comfy"]
    if not (root / "main.py").is_file():
        if root.exists() and any(root.iterdir()):
            raise ManagedError(f"{root} already holds files and is not a ComfyUI folder — "
                               "name another folder with --comfy-root")
        say(f"Installing ComfyUI into {root}")
        root.mkdir(parents=True, exist_ok=True)
        run(["git", "init", "-q", str(root)])
        run(["git", "-C", str(root), "remote", "add", "origin", spec["repo"]])
        run(["git", "-C", str(root), "fetch", "-q", "--depth", "1", "origin", spec["rev"]])
        run(["git", "-C", str(root), "checkout", "-q", "FETCH_HEAD"])
    elif _head(root) != spec["rev"]:
        say(f"Note: the ComfyUI in {root} is not the rev this profile was measured with "
            f"({spec['rev'][:12]}). Setup leaves it as it is.")
    python = python_of(root)
    stamp = root / ".venv" / STAMP
    want = " ".join([spec["rev"], *spec.get("packages", [])])
    if python.is_file() and stamp.is_file() and stamp.read_text(encoding="utf-8") == want:
        return python
    say("Installing ComfyUI's Python packages")
    uv = shutil.which("uv")
    version = spec.get("python") or "3.12"
    if not python.is_file():
        if uv:
            run([uv, "venv", "-q", "--python", version, str(root / ".venv")])
        else:
            base = shutil.which(f"python{version}") or sys.executable
            run([base, "-m", "venv", str(root / ".venv")])
    pip = [uv, "pip", "install", "-q", "--python", str(python)] if uv else [str(python), "-m", "pip", "install", "-q"]
    packages = list(spec.get("packages", []))
    if packages:
        run([*pip, *packages])
    run([*pip, *packages, "-r", str(root / "requirements.txt")])
    stamp.write_text(want, encoding="utf-8")
    return python


def install_packs(profile: dict, root: Path, say=print) -> None:
    """The profile's own packs from comfy_nodes/, and the registry's
    pinned packs its workflows declare."""
    from depthdriver.nodes import core as nodes

    custom = root / "custom_nodes"
    custom.mkdir(parents=True, exist_ok=True)
    for name in profile["comfy"].get("packs", []):
        source = REPO_DIR / "comfy_nodes" / name
        if not source.is_dir():
            raise ManagedError(f"the {name} pack ships with the DepthDriver repo (comfy_nodes/{name}), "
                               "which this install does not carry — run setup from a DepthDriver checkout")
        shutil.copytree(source, custom / name, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("__pycache__"))
        say(f"  {name}: copied into custom_nodes/")
    registry = nodes.load_registry()
    for wid in profiles.installs(profile):
        if not any(wid in e["workflows"] for e in registry.values()):
            continue
        steps = nodes.plan_install(registry, nodes.installed_packs(custom), custom, workflow=wid)
        steps = [s for s in steps if s["action"] != "skip"]
        problems = nodes.run_install(steps, custom, say=say)
        if problems:
            raise ManagedError("; ".join(problems))


def metal_available(root: Path) -> bool:
    """Whether the managed ComfyUI's PyTorch can use Metal.

    Asked of that install's own Python. A missing interpreter, a probe
    that fails, or a PyTorch that reports Metal unavailable all mean
    the device is not there (issue #3112)."""
    python = python_of(root)
    if not python.is_file():
        return False
    try:
        probe = subprocess.run(
            [str(python), "-c",
             "import torch; raise SystemExit(0 if torch.backends.mps.is_available() else 2)"],
            capture_output=True, text=True, timeout=90,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return probe.returncode == 0


def metal_unavailable(root: Path) -> str:
    """The start refusal when this Mac's Metal device is not answering.

    A GPU timeout can leave Metal unavailable until the machine restarts
    (issue #3127). The log names that timeout when it is the last failure."""
    log = root / "dd-comfy.log"
    if log.is_file():
        tail = log.read_text(errors="replace")[-4000:]
        if "GPU Timeout" in tail or "SubmissionsIgnored" in tail:
            return ("Metal stopped answering after a Metal GPU timeout, "
                    "so ComfyUI cannot start on this Mac. "
                    "A machine restart is what brought the device back. "
                    "The start does not fall through to CUDA.")
    return ("Metal is not available, so ComfyUI cannot start on this Mac. "
            "The start stops here and does not fall through to CUDA.")


def launch(profile: dict, root: Path, url: str) -> tuple[list[str], dict]:
    """The command and environment that start the profile's ComfyUI."""
    spec = profile["comfy"]
    parsed = urlparse(url)
    cmd = [str(python_of(root)), "main.py", "--listen", parsed.hostname or "127.0.0.1",
           "--port", str(parsed.port or 8188), "--disable-auto-launch", *spec.get("args", [])]
    return cmd, {**os.environ, **spec.get("env", {})}


def start(profile: dict, root: Path, url: str, say=print, wait: float = 180) -> None:
    """Start the profile's ComfyUI in the background, unless one answers."""
    if core.comfy_up(url):
        say(f"ComfyUI is already running at {url}")
        return
    # ComfyUI treats a missing Metal device as CUDA and dies inside
    # torch.cuda (issue #3112). Refuse before that start.
    if profile.get("vendor") == "apple" and not metal_available(root):
        raise ManagedError(metal_unavailable(root))
    cmd, env = launch(profile, root, url)
    log = root / "dd-comfy.log"
    with open(log, "ab") as fh:
        proc = subprocess.Popen(cmd, cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=fh,
                                stderr=subprocess.STDOUT, start_new_session=True)
    say(f"Starting ComfyUI at {url} (log: {log})")
    end = time.monotonic() + wait
    while time.monotonic() < end:
        if proc.poll() is not None:
            raise ManagedError(f"ComfyUI stopped while starting — see {log}")
        if core.comfy_up(url):
            return
        time.sleep(1)
    raise ManagedError(f"ComfyUI did not answer within {int(wait)} s — see {log}")
