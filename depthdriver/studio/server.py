"""Studio server: the phone page and its JSON API on the LAN.

- Static files from depthdriver/studio/web; the JSON API under /api/studio/
- --simulate (or DD_SIMULATE=1) swaps in practice mode: a separate store, fake long jobs
- With a PIN set (host file [studio].pin, DD_STUDIO_PIN or --pin), every /api/studio/ call needs the
  cookie that POST /api/studio/login {"pin": ...} sets; without it the API answers 401 {"pin_required": true}.
  The static page itself stays open so it can show the PIN box.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import mimetypes
import os
import secrets
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from depthdriver.config.load import Game
from depthdriver.core.jobs import Registry

from .api import Api
from .backend import ApiError, Backend
from .sim import SimBackend

WEB_DIR = Path(__file__).resolve().parent / "web"
# The SPA's committed build output (issue #714; step 0 is #757). Only
# the FastAPI shell serves it — the stdlib handler predates the app and
# keeps answering its 404 there (the parity tests name the divergence).
APP_DIST_DIR = Path(__file__).resolve().parent / "app" / "dist"
MAX_BODY = 40 * 1024 * 1024
COOKIE = "dd_pin"
SIM_ENVS = ("DD_SIMULATE", "WDB_PIPELINE_SIMULATE")  # old name kept as an alias until the switch (M9). release-check: allow

mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("model/gltf-binary", ".glb")
mimetypes.add_type("application/manifest+json", ".webmanifest")


def simulate_on(env: dict | None = None) -> bool:
    env = os.environ if env is None else env
    return any(str(env.get(k, "")).strip().lower() in ("1", "true", "yes", "on") for k in SIM_ENVS)


def make_api(game: Game, simulate: bool) -> Api:
    backend = SimBackend(game) if simulate else Backend(game)
    registry = Registry(backend.layout.wip / "_studio" / "jobs.json")
    return Api(backend, registry)


class Handler(SimpleHTTPRequestHandler):
    api: Api = None  # type: ignore[assignment]  # set by make_server
    pin: str = ""
    token: str = ""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(WEB_DIR), **kwargs)

    def log_message(self, fmt: str, *args) -> None:  # quiet: the phone polls every second
        if os.environ.get("DD_STUDIO_VERBOSE"):
            super().log_message(fmt, *args)

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    # ---- PIN -----------------------------------------------------------------------
    def _authed(self) -> bool:
        if not self.pin:
            return True
        for part in (self.headers.get("Cookie") or "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == COOKIE and hmac.compare_digest(value, self.token):
                return True
        return False

    def _login(self, body: dict) -> None:
        if not self.pin:
            self._json(200, {"ok": True, "pin_required": False})
            return
        if not hmac.compare_digest(str(body.get("pin") or ""), self.pin):
            self._json(401, {"error": "That PIN is not right.", "pin_required": True})
            return
        data = json.dumps({"ok": True}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Set-Cookie", f"{COOKIE}={self.token}; Path=/; HttpOnly; SameSite=Strict; Max-Age=2592000")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    # ---- studio ----------------------------------------------------------------------
    def _body(self) -> dict | None:
        length = int(self.headers.get("Content-Length", 0) or 0)
        if length > MAX_BODY:
            self._json(413, {"error": "request too large"})
            return None
        raw = self.rfile.read(length) if length else b""
        try:
            body = json.loads(raw.decode("utf-8") or "{}")
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._json(400, {"error": "body is not JSON"})
            return None
        if not isinstance(body, dict):
            self._json(400, {"error": "body must be an object"})
            return None
        return body

    def _file(self) -> None:
        rel = (parse_qs(urlparse(self.path).query).get("path") or [""])[-1]
        try:
            path = self.api.b.resolve_file(rel)
        except ApiError as exc:
            self._json(exc.status, {"error": exc.message})
            return
        self._raw(200, mimetypes.guess_type(path.name)[0] or "application/octet-stream", path.read_bytes())

    def _smoke_file(self) -> None:
        q = parse_qs(urlparse(self.path).query)
        try:
            path = self.api.b.resolve_smoke_file((q.get("case") or [""])[-1],
                                                 (q.get("slot") or [""])[-1],
                                                 (q.get("name") or [""])[-1])
        except ApiError as exc:
            self._json(exc.status, {"error": exc.message})
            return
        self._raw(200, mimetypes.guess_type(path.name)[0] or "application/octet-stream", path.read_bytes())

    def _smoke_preview(self) -> None:
        q = parse_qs(urlparse(self.path).query)
        try:
            path = self.api.b.resolve_smoke_preview((q.get("case") or [""])[-1],
                                                    (q.get("slot") or [""])[-1],
                                                    (q.get("name") or [""])[-1])
        except ApiError as exc:
            self._json(exc.status, {"error": exc.message})
            return
        self._raw(200, "model/gltf-binary", path.read_bytes())

    def _bench_file(self) -> None:
        q = parse_qs(urlparse(self.path).query)
        try:
            path = self.api.b.resolve_bench_file((q.get("batch") or [""])[-1],
                                                 (q.get("setup") or [""])[-1],
                                                 (q.get("task") or [""])[-1],
                                                 (q.get("name") or [""])[-1])
        except ApiError as exc:
            self._json(exc.status, {"error": exc.message})
            return
        self._raw(200, mimetypes.guess_type(path.name)[0] or "application/octet-stream", path.read_bytes())

    def do_GET(self) -> None:
        route = urlparse(self.path).path
        if route.startswith("/api/studio/"):
            if route == "/api/studio/pin":
                self._json(200, {"pin_required": bool(self.pin), "ok": self._authed()})
            elif not self._authed():
                self._json(401, {"error": "Enter the studio PIN.", "pin_required": True})
            elif route == "/api/studio/file":
                self._file()
            elif route == "/api/studio/smoke-file":
                self._smoke_file()
            elif route == "/api/studio/smoke-preview":
                self._smoke_preview()
            elif route == "/api/studio/bench-file":
                self._bench_file()
            else:
                status, payload = self.api.handle("GET", self.path, {})
                self._json(status, payload)
            return
        super().do_GET()

    def do_POST(self) -> None:
        route = urlparse(self.path).path
        if not route.startswith("/api/studio/"):
            self.send_error(404)
            return
        body = self._body()
        if body is None:
            return
        if route == "/api/studio/login":
            self._login(body)
        elif not self._authed():
            self._json(401, {"error": "Enter the studio PIN.", "pin_required": True})
        else:
            status, payload = self.api.handle("POST", self.path, body)
            self._json(status, payload)

    # ---- replies -----------------------------------------------------------------------
    def _raw(self, status: int, ctype: str, data: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _json(self, status: int, payload: dict) -> None:
        self._raw(status, "application/json", json.dumps(payload).encode("utf-8"))


def make_server(game: Game, *, host: str, port: int, simulate: bool, pin: str = "") -> ThreadingHTTPServer:
    pin = str(pin or "")
    token = hashlib.sha256((pin + secrets.token_hex(16)).encode()).hexdigest() if pin else ""
    handler = type("StudioHandler", (Handler,), {"api": make_api(game, simulate), "pin": pin, "token": token})
    server = ThreadingHTTPServer((host, port), handler)
    server.daemon_threads = True
    return server


def start_background(server: ThreadingHTTPServer) -> threading.Thread:
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    return t
