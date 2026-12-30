"""Queue one saved workflow on a running ComfyUI and fetch what it saved.

DepthDriver never starts ComfyUI; the URL comes from the host file ([comfy] url, or DD_COMFY_URL).
Before a queue the client asks what is loaded and frees the card only when this workflow needs a
different weight file (one model family at a time, see docs/VRAM.md). An Ollama model counts as
loaded too: a Comfy run stops it, and an Ollama call frees Comfy first. The stop is an unload
request to Ollama's own HTTP API — client code never shells out to an external process.

The resident notes live in the game's scratch folder (<wip>/_comfy/). They are a cache: a live answer
from the server replaces them.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable

from depthdriver.config.host import DEFAULTS as _HOST_DEFAULTS
from depthdriver.config.host import output_dir as _host_output_dir

# Host-less call sites fall back to the host file's own defaults — the one
# definition in config/host.py, never a second copy of the address.
DEFAULT_URL = _HOST_DEFAULTS["comfy"]["url"]
# Ollama's address is the client's own default, not a host setting: the
# arbitration speaks to whatever Ollama a machine runs, at the standard
# local address, and DepthDriver carries no Ollama surface of its own.
DEFAULT_OLLAMA = "http://127.0.0.1:11434"
_WEIGHT_KEYS = ("unet_name", "ckpt_name", "clip_name", "model")
# An idle ComfyUI holds about 1 GiB of VRAM; a loaded weight sits above 2 GiB.
_OCCUPIED = 2 * 1024 * 1024 * 1024

# The wait's absolute ceiling, in seconds (issue #2928): twice the longest
# sound completion on record through this client — 1,861.6 s, DD #2763's
# Qwen run — rounded to the hour. The wait follows the server's word below
# it (a prompt standing in the queue is alive, however long it takes); the
# ceiling is what catches the one thing liveness cannot tell from slow: a
# deadlocked node, standing in the queue forever.
RUN_CEILING = 3600


def metal_run_failure(messages) -> str | None:
    """A plain Metal failure, or None when the run failed for another reason.

    A macos draw can die with an MPS GPU timeout, and the device can stay
    unavailable until the machine restarts (issue #3127). The raw status
    messages name the command-buffer error. The run reports the timeout
    in those words instead."""
    text = json.dumps(messages or [], ensure_ascii=True)
    if "GPU Timeout" in text or "kIOGPUCommandBufferCallbackErrorTimeout" in text:
        return ("The Metal GPU timed out. On this Mac the device can stay "
                "unavailable until the machine restarts.")
    if "SubmissionsIgnored" in text or "no supported Metal GPU" in text:
        return ("Metal stopped answering. On this Mac the device can stay "
                "unavailable until the machine restarts.")
    return None


class ComfyError(ValueError):
    """ComfyUI refused, failed or is not answering. The message is plain words for the studio."""


class ComfyCancelled(ComfyError):
    """A run's `cancelled` callback said stop: `wait` already removed the
    queued prompt, or interrupted that prompt alone, before raising this."""


class ComfyTimeout(ComfyError):
    """A run that still stood in the server's queue at the wait's ceiling:
    `wait` cancelled the prompt it abandoned before raising this, so no
    orphan holds the server against the next run. Nothing about the run
    was judged — this is a timeout, not a failure, and callers record it
    as one (issue #2928)."""


# ---- prompt rejections -----------------------------------------------------------------------------

# The ComfyUI models subfolder each loader input reads its file from, for
# naming where a missing file belongs. An input not listed here that names
# a model file is reported with the plain "models" folder rather than a
# guessed one.
_INPUT_FOLDERS = {"ckpt_name": "checkpoints", "unet_name": "diffusion_models",
                  "clip_name": "text_encoders", "clip_name1": "text_encoders",
                  "clip_name2": "text_encoders", "clip_name3": "text_encoders",
                  "vae_name": "vae",
                  "lora_name": "loras", "model_name": "upscale_models",
                  "control_net_name": "controlnet"}
_MODEL_SUFFIXES = (".safetensors", ".ckpt", ".pt", ".pth", ".bin", ".gguf", ".sft")
_NOT_IN_LIST = re.compile(r"^(?P<input>[^:]+): '(?P<value>.*)' not in ")


def _node_error_lines(node_id: str, node_error: object) -> list[str]:
    """One rejected node's errors as plain-words lines, every one of them."""
    class_type = node_error.get("class_type") if isinstance(node_error, dict) else None
    errors: list = []
    if isinstance(node_error, dict):
        raw = node_error.get("errors")
        errors = raw if isinstance(raw, list) else ([raw] if raw else [])
    elif node_error:
        errors = [node_error]
    where = f"node {node_id} ({class_type})" if class_type else f"node {node_id}"
    lines: list[str] = []
    for err in errors:
        if not isinstance(err, dict):
            lines.append(f"{where}: {err}")
            continue
        etype = str(err.get("type") or "")
        message = str(err.get("message") or "")
        details = str(err.get("details") or "")
        extra = err.get("extra_info") if isinstance(err.get("extra_info"), dict) else {}
        if etype == "value_not_in_list":
            match = _NOT_IN_LIST.match(details)
            input_name = str(extra.get("input_name") or (match.group("input") if match else ""))
            value = match.group("value") if match else ""
            if value.endswith(_MODEL_SUFFIXES) or input_name in _INPUT_FOLDERS:
                folder = _INPUT_FOLDERS.get(input_name, "models")
                lines.append(f"Missing model file: {value} (ComfyUI folder: {folder})")
            elif value:
                lines.append(f"{where}: {input_name} is set to {value!r}, which is not one of the available choices")
            else:
                lines.append(f"{where}: {message or 'a value is not available'} ({details})" if details else f"{where}: {message}")
        elif etype == "missing_node_type":
            cls = details if details and " " not in details else (class_type or message)
            lines.append(f"Node {cls} is not installed (custom node pack)")
        else:
            text = message or etype or "the prompt was rejected"
            if details and details not in text:
                text = f"{text}: {details}"
            lines.append(f"{where}: {text}")
    return lines


def format_prompt_rejection(body: dict) -> str:
    """A prompt rejection body (the HTTP 400 ComfyUI answers, or the same
    shape on a 200) as plain words: every node's every error, in node
    order, with nothing cut at a character count. A missing model file
    names the file and the folder it belongs in; a missing node class
    names the class and says a custom node pack provides it."""
    lines: list[str] = []
    node_errors = body.get("node_errors")
    if isinstance(node_errors, dict):
        def order(key: object) -> tuple:
            text = str(key)
            return (0, int(text), "") if text.isdigit() else (1, 0, text)

        for node_id in sorted(node_errors, key=order):
            lines += _node_error_lines(str(node_id), node_errors[node_id])
    if not lines:
        error = body.get("error")
        if isinstance(error, dict):
            text = str(error.get("message") or error.get("type") or "")
            details = str(error.get("details") or "")
            lines.append(f"{text}: {details}" if details and details not in text else (text or "ComfyUI rejected the workflow"))
        elif error:
            lines.append(str(error))
        else:
            lines.append("ComfyUI rejected the workflow")
    return "ComfyUI rejected the workflow:\n" + "\n".join(f"- {line}" for line in lines)


# ---- weights ---------------------------------------------------------------------------------------

def weights_of(graph: dict) -> str:
    """The weight file(s) an API-format graph loads, sorted and joined with '|'. '' when none."""
    found: list[str] = []
    for node in graph.values():
        inputs = node.get("inputs") if isinstance(node, dict) else None
        if not isinstance(inputs, dict):
            continue
        for key in _WEIGHT_KEYS:
            value = inputs.get(key)
            if not isinstance(value, str) or not value:
                continue
            if key == "model" and "/" not in value and not value.endswith(".safetensors"):
                continue  # a dtype or mode string, not a weight
            found.append(value)
    return "|".join(sorted(set(found)))


# ---- resident notes --------------------------------------------------------------------------------

class Notes:
    """Cache of what is loaded: <dir>/comfy-resident.txt and <dir>/ollama-resident.txt."""

    def __init__(self, folder: Path | None) -> None:
        self.folder = folder

    def _path(self, name: str) -> Path | None:
        return None if self.folder is None else self.folder / name

    @staticmethod
    def _write(path: Path | None, text: str) -> None:
        if path is None:
            return
        if not text:
            if path.is_file():
                path.unlink()
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + "\n", encoding="utf-8")

    def read(self) -> tuple[str, list[str]]:
        comfy, ollama = self._path("comfy-resident.txt"), self._path("ollama-resident.txt")
        name = comfy.read_text(encoding="utf-8").strip() if comfy and comfy.is_file() else ""
        names = []
        if ollama and ollama.is_file():
            names = [ln.strip() for ln in ollama.read_text(encoding="utf-8").splitlines() if ln.strip()]
        return name, names

    def write(self, comfy: str, ollama: list[str]) -> None:
        self._write(self._path("comfy-resident.txt"), "" if comfy == "?" else comfy)
        self._write(self._path("ollama-resident.txt"), "\n".join(ollama))


def prepare(notes: Notes, want: str, kind: str, *, comfy_query: Callable[[], str],
            ollama_query: Callable[[], list[str]], free_comfy: Callable[[], None],
            stop_ollama: Callable[[str], None]) -> list[str]:
    """Stop what is loaded only when it is not `want`. kind is "comfy" or "ollama". Returns what was stopped."""
    if kind not in ("comfy", "ollama"):
        raise ValueError(f"kind is comfy or ollama, not {kind}")
    if not want:
        raise ValueError("prepare needs the model this call loads")
    loaded = comfy_query()
    running = list(ollama_query())
    if not isinstance(loaded, str) or not isinstance(running, list):
        raise ValueError("model query returned the wrong shape")
    notes.write(loaded, running)
    stopped: list[str] = []
    if kind == "comfy":
        for name in running:
            stop_ollama(name)
            stopped.append(name)
        running = []
        if loaded and loaded != want:
            free_comfy()
            stopped.append(loaded)
            loaded = ""
    else:
        if loaded:
            free_comfy()
            stopped.append(loaded)
            loaded = ""
        kept = []
        for name in running:
            if name == want:
                kept.append(name)
            else:
                stop_ollama(name)
                stopped.append(name)
        running = kept
    notes.write(loaded, running)
    return stopped


# ---- HTTP ------------------------------------------------------------------------------------------

def _multipart(fields: dict[str, str], file_field: str, filename: str, raw: bytes, ctype: str) -> tuple[bytes, str]:
    boundary = "----depthdriver"
    parts = [(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{file_field}\"; filename=\"{filename}\"\r\n"
              f"Content-Type: {ctype}\r\n\r\n").encode("utf-8") + raw]
    for key, value in fields.items():
        parts.append((f"\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"{key}\"\r\n\r\n{value}").encode("utf-8"))
    parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


_COUNTER = re.compile(r"^(.*_)(\d{5})(_?)$")


def _free_name(path: Path) -> Path:
    """`path`, or the next free name beside it. Clearing a run's outputs
    restarts ComfyUI's counter, so a later run reuses an earlier name (#3041)."""
    if not path.exists():
        return path
    m = _COUNTER.match(path.stem)
    n = int(m.group(2)) if m else 1
    while True:
        n += 1
        stem = f"{m.group(1)}{n:05d}{m.group(3)}" if m else f"{path.stem}-{n}"
        free = path.with_name(stem + path.suffix)
        if not free.exists():
            return free


class Client:
    """One ComfyUI server. `notes_dir` (usually <wip>/_comfy) keeps the resident cache; None keeps none."""

    def __init__(self, url: str = DEFAULT_URL, *, notes_dir: Path | None = None, ollama: str = DEFAULT_OLLAMA,
                 opener: Callable | None = None, output_dir: Path | None = None) -> None:
        self.url = url.rstrip("/")
        self.ollama = ollama.rstrip("/")
        self.notes = Notes(notes_dir)
        self._open = opener or urllib.request.urlopen
        # The server's output folder as a path on this machine, when the
        # host file names one this process can aim at (issue #2916):
        # a run's close clears its own server-side outputs from it.
        # None — a client built from a bare URL — names no folder, and
        # its runs name their residue instead of clearing.
        self.output_dir = output_dir

    @classmethod
    def from_host(cls, host: dict, wip: Path | None = None) -> "Client":
        comfy = host.get("comfy") or {}
        return cls(str(comfy.get("url") or DEFAULT_URL), notes_dir=None if wip is None else Path(wip) / "_comfy",
                   output_dir=_host_output_dir(host))

    # -- raw requests
    def _request(self, path: str, payload: dict | None = None, timeout: float = 180) -> dict:
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(self.url + path, data=data, headers={"Content-Type": "application/json"})
        try:
            with self._open(req, timeout=timeout) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as exc:
            text = exc.read().decode("utf-8", "replace")
            if path == "/prompt":
                # A rejected prompt is answered with HTTP 400 and a JSON
                # body naming every problem; that body is the message, in
                # plain words and in full — never raw JSON cut short.
                try:
                    parsed = json.loads(text)
                except json.JSONDecodeError:
                    parsed = None
                if isinstance(parsed, dict):
                    raise ComfyError(format_prompt_rejection(parsed)) from exc
            raise ComfyError(f"ComfyUI {path} failed: {text[:400]}") from exc
        except urllib.error.URLError as exc:
            raise ComfyError(f"ComfyUI is not answering at {self.url} ({exc.reason})") from exc
        if not raw:
            return {}
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ComfyError(f"ComfyUI {path} did not return JSON") from exc
        if not isinstance(parsed, dict):
            raise ComfyError(f"ComfyUI {path} did not return an object")
        return parsed

    def _fetch(self, info: dict, timeout: float = 180) -> bytes:
        query = urllib.parse.urlencode({"filename": info["filename"], "subfolder": info.get("subfolder", ""),
                                        "type": info.get("type", "output")})
        try:
            with self._open(self.url + "/view?" + query, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.URLError as exc:
            raise ComfyError(f"ComfyUI file fetch failed ({exc})") from exc

    # -- what is loaded
    def loaded(self) -> str:
        """The weight in VRAM: a name, '' when idle, '?' when busy and history names nothing."""
        try:
            stats = self._request("/system_stats", timeout=8)
        except ComfyError:
            return ""
        devices = stats.get("devices")
        if not isinstance(devices, list) or not devices or not isinstance(devices[0], dict):
            raise ComfyError("ComfyUI system_stats has no device")
        total, free = devices[0].get("vram_total"), devices[0].get("vram_free")
        if not isinstance(total, int) or not isinstance(free, int):
            raise ComfyError("ComfyUI system_stats has no VRAM numbers")
        if total - free < _OCCUPIED:
            return ""
        try:
            history = self._request("/history?max_items=1", timeout=8)
        except ComfyError:
            return "?"
        for item in history.values():
            prompt = item.get("prompt") if isinstance(item, dict) else None
            graph = prompt[2] if isinstance(prompt, list) and len(prompt) >= 3 and isinstance(prompt[2], dict) else (
                prompt if isinstance(prompt, dict) else None)
            if graph and weights_of(graph):
                return weights_of(graph)
        return "?"

    def device_vram(self) -> tuple[int, int] | None:
        """(total, free) VRAM in bytes from /system_stats, or None when the
        server does not answer with usable numbers. For run monitors (the
        smoke runner's peak poll); `loaded` keeps its own stricter read."""
        try:
            stats = self._request("/system_stats", timeout=8)
        except ComfyError:
            return None
        devices = stats.get("devices")
        if not isinstance(devices, list) or not devices or not isinstance(devices[0], dict):
            return None
        total, free = devices[0].get("vram_total"), devices[0].get("vram_free")
        if not isinstance(total, int) or not isinstance(free, int):
            return None
        return total, free

    def device_name(self) -> str | None:
        """The GPU's model name from /system_stats (e.g. 'cuda:0 NVIDIA
        GeForce RTX 3080 Laptop GPU : cudaMallocAsync'), or None when the
        server does not answer with one. A model name is a hardware class
        shared by every machine with that card — never a serial or any
        per-machine identity."""
        try:
            stats = self._request("/system_stats", timeout=8)
        except ComfyError:
            return None
        devices = stats.get("devices")
        if not isinstance(devices, list) or not devices or not isinstance(devices[0], dict):
            return None
        name = devices[0].get("name")
        return name if isinstance(name, str) and name else None

    def server_version(self) -> str | None:
        """The ComfyUI version the server runs, from /system_stats'
        system block (e.g. '0.48.0'), or None when the server does
        not answer with one. A run record names the server build it
        ran against (the smoke ledger, issue #1754); a version the
        server never stated is recorded as unknown, never guessed."""
        try:
            stats = self._request("/system_stats", timeout=8)
        except ComfyError:
            return None
        system = stats.get("system")
        if not isinstance(system, dict):
            return None
        version = system.get("comfyui_version")
        return version if isinstance(version, str) and version else None

    def torch_version(self) -> str | None:
        """The torch build the server runs, from /system_stats'
        system block (e.g. '2.12.1+cu130'), or None when the server
        does not answer with one. A run record names the stack it
        ran against (issue #2828); a version the server never
        stated is recorded as unknown, never guessed."""
        try:
            stats = self._request("/system_stats", timeout=8)
        except ComfyError:
            return None
        system = stats.get("system")
        if not isinstance(system, dict):
            return None
        version = system.get("pytorch_version")
        return version if isinstance(version, str) and version else None

    def node_packs(self) -> list[str] | None:
        """The node packs the server has loaded, named by the module
        each node class came from (/object_info's python_module:
        'nodes' and 'comfy_extras.*' are ComfyUI itself,
        'custom_nodes.<pack>' the installed packs), sorted — or None
        when the server does not answer. The server states no pack
        revisions, so a record names the packs a run travelled with,
        never a revision it was not told (issue #1754)."""
        try:
            info = self.object_info()
        except ComfyError:
            return None
        packs = {str(row.get("python_module")) for row in info.values()
                 if isinstance(row, dict) and row.get("python_module")}
        return sorted(packs) or None

    def queue_depth(self) -> int | None:
        """How many prompts are running or waiting, or None when the server
        does not answer. A caller that must not disturb a busy server (the
        smoke runner) polls this before queueing its own work."""
        try:
            body = self._request("/queue", timeout=8)
        except ComfyError:
            return None
        running, pending = body.get("queue_running"), body.get("queue_pending")
        if not isinstance(running, list) or not isinstance(pending, list):
            return None
        return len(running) + len(pending)

    def queue_ids(self) -> tuple[list[str], list[str]] | None:
        """(running, pending) prompt ids in the queue, or None when the server
        does not answer with a usable queue. A watcher that must tell its own
        prompts from everyone else's (the smoke watch) reads this: an id it
        did not submit is foreign work, and /interrupt is only ever safe
        while one of its own ids is the running one."""
        try:
            body = self._request("/queue", timeout=8)
        except ComfyError:
            return None
        running, pending = body.get("queue_running"), body.get("queue_pending")
        if not isinstance(running, list) or not isinstance(pending, list):
            return None

        def ids(rows: list) -> list[str]:
            return [str(r[1]) for r in rows
                    if isinstance(r, list) and len(r) > 1 and isinstance(r[1], str)]

        return ids(running), ids(pending)

    def drop_history(self, prompt_id: str) -> None:
        """Forget one finished prompt, so the next identical graph runs again.

        A cached answer names the output file the earlier run saved. That
        run clears its own output at its close, so the cached name points
        at a file that is already gone (issue #3093)."""
        self._request("/history", {"delete": [prompt_id]})

    def history_ids(self, limit: int = 100) -> set[str] | None:
        """Prompt ids in recent history, or None when the server does not
        answer. A foreign job that arrived and finished between two queue
        polls still shows here, so an idle watcher can see that the quiet
        it measured was interrupted."""
        try:
            body = self._request(f"/history?max_items={int(limit)}", timeout=8)
        except ComfyError:
            return None
        return set(body.keys())

    def ollama_models(self) -> list[str]:
        try:
            with self._open(self.ollama + "/api/ps", timeout=8) as resp:
                payload = json.loads(resp.read() or b"{}")
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
            return []
        rows = payload.get("models") or []
        return [str(r.get("name") or r.get("model")) for r in rows if isinstance(r, dict) and (r.get("name") or r.get("model"))]

    def stop_ollama(self, name: str) -> None:
        """Unload one Ollama model: a generate request with keep_alive 0 is Ollama's own
        unload. A server that is not answering counts as already stopped."""
        req = urllib.request.Request(self.ollama + "/api/generate",
                                     data=json.dumps({"model": name, "keep_alive": 0}).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
        try:
            with self._open(req, timeout=30) as resp:
                resp.read()
        except (urllib.error.URLError, TimeoutError, OSError):
            return

    def prepare(self, want: str, kind: str = "comfy") -> list[str]:
        return prepare(self.notes, want, kind, comfy_query=self.loaded, ollama_query=self.ollama_models,
                       free_comfy=self.free, stop_ollama=self.stop_ollama)

    # -- queue and wait
    def queue(self, graph: dict) -> str:
        family = weights_of(graph)
        if family:
            self.prepare(family, "comfy")
        body = self._request("/prompt", {"prompt": graph})
        if body.get("node_errors") or body.get("error"):
            raise ComfyError(format_prompt_rejection(body))
        prompt_id = body.get("prompt_id")
        if not isinstance(prompt_id, str) or not prompt_id:
            raise ComfyError("ComfyUI did not return a prompt id")
        if family:
            self.notes.write(family, self.notes.read()[1])
        return prompt_id

    def wait(self, prompt_id: str, timeout: float = RUN_CEILING, poll: float = 5,
             cancelled: Callable[[], bool] | None = None) -> dict:
        """Wait for one prompt, following the server's word (issue #2928).

        `timeout` is a ceiling, not a judgement on a slow run: while the
        prompt stands in the server's queue — running or pending, read
        through `queue_ids()` — the run is alive and the wait continues,
        and the verdict, when the server completes, is the run's own. A
        prompt that vanishes from the queue while its history holds no
        finished run is dead on the server's own word, and the wait ends
        there, far under the ceiling. The ceiling (RUN_CEILING at the
        default) catches what liveness cannot: a deadlocked node stands
        in the queue forever — at the ceiling the wait cancels the prompt
        it abandons and raises ComfyTimeout, a timeout and not a failure.
        A queue the server does not answer with is no word either way:
        the wait keeps to the history poll, whose own read fails fast on
        a server that has stopped answering."""
        deadline = time.time() + timeout
        absent = 0
        while True:
            if cancelled and cancelled():
                self.cancel(prompt_id)
                raise ComfyCancelled("Cancelled")
            item = self._request(f"/history/{prompt_id}", timeout=60).get(prompt_id)
            if isinstance(item, dict):
                status = item.get("status") or {}
                if status.get("status_str") == "error":
                    plain = metal_run_failure(status.get("messages"))
                    if plain:
                        raise ComfyError(plain)
                    raise ComfyError(f"ComfyUI run failed: {json.dumps(status.get('messages') or [], ensure_ascii=True)[:500]}")
                if status.get("completed"):
                    # A cancel that landed while this poll was in flight still wins:
                    # the run is interrupted and its output is never handed back.
                    if cancelled and cancelled():
                        self.cancel(prompt_id)
                        raise ComfyCancelled("Cancelled")
                    return item
            if time.time() >= deadline:
                self.cancel(prompt_id)
                raise ComfyTimeout(
                    f"ComfyUI run {prompt_id} timed out at the {int(timeout)} s ceiling: "
                    "the server still held it in its queue, and the wait cancelled it there")
            state = self.queue_ids()
            if state is None:
                absent = 0
            else:
                running, pending = state
                if prompt_id in running or prompt_id in pending:
                    absent = 0
                else:
                    # Absent from the queue and (this poll) from history.
                    # One read could catch the server mid-move between the
                    # two; two in a row are the server's word that the run
                    # is gone.
                    absent += 1
                    if absent >= 2:
                        raise ComfyError(
                            f"ComfyUI run {prompt_id} is gone: the server's queue no "
                            "longer names it and its history holds no finished run")
            time.sleep(poll)

    def run(self, graph: dict, dest: Path, timeout: float = RUN_CEILING,
            cancelled: Callable[[], bool] | None = None) -> Path:
        """Queue, wait, save the first output (picture, audio or 3D) to dest."""
        return self.save_first(self.wait(self.queue(graph), timeout, cancelled=cancelled), dest)

    # -- outputs
    @staticmethod
    def outputs(item: dict, keys: tuple[str, ...] = ("images", "audio", "3d", "gifs")) -> list[dict]:
        rows: list[dict] = []
        for node_out in (item.get("outputs") or {}).values():
            if isinstance(node_out, dict):
                for key in keys:
                    rows += [r for r in node_out.get(key) or [] if isinstance(r, dict) and r.get("filename")]
        return rows

    def save_first(self, item: dict, dest: Path, keys: tuple[str, ...] = ("images", "audio", "3d", "gifs")) -> Path:
        rows = self.outputs(item, keys)
        if not rows:
            raise ComfyError("ComfyUI saved nothing")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(self._fetch(rows[0]))
        return dest

    def save_all(self, item: dict, folder: Path, keys: tuple[str, ...] = ("images",)) -> list[Path]:
        folder.mkdir(parents=True, exist_ok=True)
        out = []
        for row in self.outputs(item, keys):
            path = _free_name(folder / Path(row["filename"]).name)
            path.write_bytes(self._fetch(row))
            out.append(path)
        return out

    @staticmethod
    def output_rows(item: dict) -> list[dict]:
        """Every file one finished prompt saved, across every output
        key — images, audio, 3d, gifs, text, and any key a custom node
        names — where `outputs` reads only the keys a fetch asks for.
        This is the run's whole server-side account. Deduped by
        (subfolder, filename): two nodes naming one file are one file
        standing."""
        rows: list[dict] = []
        seen: set[tuple[str, str]] = set()
        for node_out in (item.get("outputs") or {}).values():
            if not isinstance(node_out, dict):
                continue
            for entries in node_out.values():
                if not isinstance(entries, list):
                    continue
                for row in entries:
                    if not isinstance(row, dict) or not row.get("filename"):
                        continue
                    key = (str(row.get("subfolder") or ""), str(row["filename"]))
                    if key in seen:
                        continue
                    seen.add(key)
                    rows.append(row)
        return rows

    def clear_outputs(self, item: dict) -> dict:
        """Clear one finished run's own server-side output files —
        the discipline of issue #2916: the fetch harvests a run's
        outputs to its record, and what the server's output folder
        still holds of the run is residue the run itself removes at
        its close, instead of leaving it to collect.

        Only this run's files are ever named: the history item's own
        rows of type "output" (a row carrying no type stands as
        output, the shape `_fetch` reads). Rows of type "temp" name
        the server's temp folder, not its output folder, and stand
        outside this act. Each target is resolved and must stand
        under the resolved output folder — a row naming a path
        outside it is refused and named in the account, never
        followed. No other run's file can be named: a history item
        carries its own prompt's rows alone, so an output another
        record still cites is never this act's to take.

        The folder is the host file's, carried from `from_host`
        ([comfy] output, else the models folder's sibling `output` —
        the derivation in `config.host`). When no folder is named,
        or the named folder is not a directory this process can
        reach (a run driven from another machine than the server's),
        nothing is deleted and the account names the residue instead
        — the run says so on its record; it does not clear at a
        guess.

        The account: {"folder": the folder aimed at, or None,
        "named": how many output files the run left server-side,
        "cleared": how many no longer stand (removed here, or
        already gone), "bytes": the bytes removed, "left": one
        {"file", "why"} for each file that still stands}."""
        rows = [r for r in self.output_rows(item)
                if str(r.get("type") or "output") == "output"]
        account: dict = {"folder": None if self.output_dir is None else str(self.output_dir),
                         "named": len(rows), "cleared": 0, "bytes": 0, "left": []}

        def leave(row: dict, why: str) -> None:
            name = str(row["filename"])
            sub = str(row.get("subfolder") or "").replace("\\", "/").strip("/")
            account["left"].append({"file": f"{sub}/{name}" if sub else name, "why": why})

        if self.output_dir is None:
            for row in rows:
                leave(row, "the host file names no ComfyUI output folder for this machine")
            return account
        if not self.output_dir.is_dir():
            for row in rows:
                leave(row, "the ComfyUI output folder is not reachable from this process")
            return account
        root = self.output_dir.resolve()
        for row in rows:
            target = root / str(row.get("subfolder") or "") / str(row["filename"])
            try:
                resolved = target.resolve()
            except OSError as exc:
                leave(row, f"its path could not be resolved ({exc})")
                continue
            if not resolved.is_relative_to(root):
                leave(row, "it names a path outside the output folder, so it was not followed")
                continue
            if not resolved.is_file():
                account["cleared"] += 1  # already gone: the folder carries no residue of it
                continue
            try:
                size = resolved.stat().st_size
                resolved.unlink()
            except OSError as exc:
                leave(row, f"it could not be removed ({exc})")
                continue
            account["cleared"] += 1
            account["bytes"] += size
        return account

    # -- inputs
    def upload(self, path: Path, *, subfolder: str = "dd", image: bool | None = None) -> str:
        """Put a file in ComfyUI's input folder, under a name minted from its bytes.

        The name is the content's hash, not the file's name (issue #1874):
        two different files that share a base name — tune turns in
        different folders, another process uploading while this one's
        prompt waits in the queue — land under different names, so the
        picture a queued prompt reads when it finally executes is the
        picture this upload sent. Identical bytes mint the same name, so
        the overwrite can only ever replace a file with itself.
        Returns the name LoadImage / Load3D use."""
        image = path.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") if image is None else image
        raw = path.read_bytes()
        minted = f"{hashlib.sha256(raw).hexdigest()[:16]}{path.suffix}"
        fields = {"overwrite": "true", "type": "input"}
        if subfolder:
            fields["subfolder"] = subfolder
        body, ctype = _multipart(fields, "image", minted, raw,
                                 "image/png" if image else "application/octet-stream")
        req = urllib.request.Request(self.url + "/upload/image", data=body, headers={"Content-Type": ctype})
        try:
            with self._open(req, timeout=180) as resp:
                raw = resp.read()
        except urllib.error.URLError as exc:
            raise ComfyError(f"ComfyUI upload failed ({exc})") from exc
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ComfyError("ComfyUI upload did not return JSON") from exc
        name = parsed.get("name") if isinstance(parsed, dict) else None
        if not isinstance(name, str) or not name:
            raise ComfyError(f"ComfyUI did not name {path.name}")
        folder = str(parsed.get("subfolder") or "").replace("\\", "/").strip("/")
        named = name.replace("\\", "/")
        return f"{folder}/{named}" if folder and not named.startswith(folder + "/") else named

    # -- stop
    def free(self) -> None:
        """Unload weights so a different model fits. A stopped server counts as free."""
        try:
            self._request("/free", {"unload_models": True, "free_memory": True}, timeout=60)
        except ComfyError as exc:
            if "not answering" not in str(exc):
                raise
        self.notes.write("", self.notes.read()[1])

    def cancel(self, prompt_id: str) -> None:
        """Stop one prompt, and only that prompt.

        A prompt still waiting in the queue is deleted from the queue: it
        never runs, and whatever is running — this client's later work or
        someone else's — is left alone. A prompt that is running is
        interrupted by id, and the card is freed because its weights are
        the ones being unloaded. A prompt the queue no longer names has
        already finished or gone, so there is nothing to stop. When the
        queue cannot be read, both stop requests still name this prompt
        alone; neither is ever the server-wide interrupt."""
        state = self.queue_ids()
        if state is None:
            for path, payload in (("/queue", {"delete": [prompt_id]}),
                                  ("/interrupt", {"prompt_id": prompt_id})):
                try:
                    self._request(path, payload, timeout=30)
                except ComfyError as exc:
                    if "not answering" not in str(exc):
                        raise
            return
        running, pending = state
        if prompt_id in pending:
            self._request("/queue", {"delete": [prompt_id]}, timeout=30)
        elif prompt_id in running:
            self.interrupt(prompt_id)

    def interrupt(self, prompt_id: str) -> None:
        """Interrupt one running prompt by id, then unload. A stopped server is a no-op; no process is killed."""
        try:
            self._request("/interrupt", {"prompt_id": prompt_id}, timeout=30)
        except ComfyError as exc:
            if "not answering" in str(exc):
                return
        self.free()

    def object_info(self) -> dict:
        """Every node class the server knows (for dd doctor: which custom nodes are missing)."""
        return self._request("/object_info", timeout=60)
