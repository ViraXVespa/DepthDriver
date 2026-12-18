"""Studio server, the FastAPI shell (serving migration #712, slices 1–4).

The studio's serving layer: FastAPI + uvicorn, the studio's only shell
since the #756 cutover retired the hand-rolled stdlib handler. Vira
ruled the move in issue #710 (Option A: an established framework,
migrated gradually behind the existing API contract); it landed as:

- Slice 1 (#713): the static web files and the file/media routes
  (/api/studio/file, /api/studio/smoke-file, /api/studio/bench-file, and
  /api/studio/smoke-preview — #708) are served here, byte-for-byte what
  the stdlib handler answered for them: same bodies, same content types
  (including the .glb registration server.py makes), same Cache-Control,
  the same PIN gate (static open, /api/studio/* behind the cookie).
  (bench-file was missed in slice 1 and joined in slice 2.)
- Slice 2 (#754): the JSON API moved. Every entry in Api.routes is a
  FastAPI route of its own here, calling the same route function (and
  through it the same Backend) Api.handle calls, with Api's own error
  mapping — the route table stays the single source of truth.
  Api.handle remains only as the fallback for paths and methods the
  table has no entry for, where its own "no route" 404 is the answer.
- Slice 3 (#755): live push. A websocket at /api/studio/live streams the
  jobs list, per-job views and the smoke watcher's state as they change
  — every payload produced by Api's own reads, so the pushed state is
  the polling state. info's `live_push` capability word says the
  channel is offered: the page attempts the socket only where it is,
  and polls whenever the socket is down.
- Slice 4 (#756): the cutover. The stdlib handler, its make_server and
  the --server stdlib rollback flag are removed, and the cross-shell
  parity suites became this shell's standing contract suite
  (tests/unit/test_studio.py's ShellContract). Two behaviours that were
  divergences under the twin shells are simply this shell's contract
  now: the SPA fallback (#714) — a path that is nothing on disk answers
  with the SPA entry page instead of the 404 page, because client-side
  routing needs it — and the /app/ tree (SPA step 0, #757), the new
  app's committed bundle, served with its own fallback inside the app.

Byte-compatibility with the retired handler is deliberate, not
aspirational: files are read whole and sent as one response, exactly
like the stdlib handler read them — no range or streaming yet. Those
are later slices' unlocks, landed on purpose, not smuggled into a
substitution that promises identical answers.

One deliberate break with the retired handler (#1841): the shell now
refuses requests that do not come from the studio itself — a Host
header outside the machine's served names, a POST whose Origin is
another site's, an API post not sent as application/json (the
_OwnOrigin middleware). The retired handler checked none of these, so
any web page on the machine could write to a PIN-less studio and a
DNS-rebinding page could read it; byte-parity never covered answers
to requests the studio should never have taken.

Run story: `dd studio` starts this shell (uvicorn, ONE worker — the
jobs registry lives in this process, exactly as it did under the stdlib
server; several workers would split it in two). The StudioServer task
on the laptop launches the same `dd studio` command it always has.
Route functions that touch the Backend are plain blocking calls, so
they run in Starlette's thread pool (via run_in_threadpool) and never
stall uvicorn's event loop.
"""
from __future__ import annotations

import asyncio
import email.utils
import hashlib
import hmac
import html
import json
import logging
import mimetypes
import os
import posixpath
import re
import secrets
import socket
import sys
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

import uvicorn
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool
from starlette.convertors import CONVERTOR_TYPES, Convertor
from starlette.datastructures import MutableHeaders

from depthdriver.config.load import Game

from .api import Api
from .backend import ApiError
from .server import APP_DIST_DIR, COOKIE, MAX_BODY, WEB_DIR, make_api


# ---- replies, in the serving contract's exact shapes ----------------------------

def _raw(status: int, ctype: str, data: bytes) -> Response:
    # An explicit Content-Type header (never media_type=): Starlette appends
    # "; charset=..." to text/* media types, and the contract sends the
    # bare guessed type. Byte-parity starts at the headers we control.
    return Response(content=data, status_code=status, headers={"Content-Type": ctype})


def _json(status: int, payload: dict) -> Response:
    # json.dumps with the defaults, exactly like server.py's _json (Starlette's
    # JSONResponse would compact the separators and stop escaping non-ASCII).
    return _raw(status, "application/json", json.dumps(payload).encode("utf-8"))


def _error_page(code: int, message: str | None = None) -> Response:
    """BaseHTTPRequestHandler.send_error's page, byte for byte — built from
    http.server's own format and phrases, so it tracks the running
    interpreter's stdlib exactly instead of freezing one version's text."""
    short, explain = BaseHTTPRequestHandler.responses.get(code, ("???", "???"))
    body = BaseHTTPRequestHandler.error_message_format % {
        "code": code,
        "message": html.escape(message if message is not None else short, quote=False),
        "explain": html.escape(explain, quote=False),
    }
    return _raw(code, BaseHTTPRequestHandler.error_content_type, body.encode("utf-8"))


# ---- the static files, with SimpleHTTPRequestHandler's semantics -----------------

def _translate_path(raw_path: str, base: Path = WEB_DIR) -> Path:
    """http.server's translate_path: strip query/fragment, unquote, normalise,
    and drop every part that could climb out of the base directory."""
    path = raw_path.split("?", 1)[0].split("#", 1)[0]
    try:
        path = unquote(path, errors="surrogateescape")
    except UnicodeDecodeError:
        path = unquote(path)
    trailing_slash = path.rstrip().endswith("/")
    words = [w for w in posixpath.normpath(path).split("/")
             if w and not os.path.dirname(w) and w not in (os.curdir, os.pardir)]
    out = base.joinpath(*words) if words else base
    return Path(str(out) + "/") if trailing_slash and words else out


def _guess_type(path: Path) -> str:
    if str(path).endswith("/"):
        return "text/html"
    return mimetypes.guess_type(path.name)[0] or "application/octet-stream"


def _serve_file(request: Request, path: Path) -> Response:
    """SimpleHTTPRequestHandler.send_head's file branch: the whole file, its
    guessed type, Last-Modified, and the If-Modified-Since shortcut."""
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return _error_page(404, "File not found")
    ims = request.headers.get("If-Modified-Since")
    if ims and "If-None-Match" not in request.headers:
        try:
            when = email.utils.parsedate_to_datetime(ims)
        except (TypeError, IndexError, OverflowError, ValueError):
            when = None  # ill-formed values are ignored, like http.server
        if when is not None:
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            if datetime.fromtimestamp(mtime, timezone.utc) <= when:
                return Response(status_code=304)
    try:
        data = path.read_bytes()
    except OSError:
        return _error_page(404, "File not found")
    headers = {"Content-Type": _guess_type(path),
               "Last-Modified": email.utils.formatdate(mtime, usegmt=True)}
    if request.method == "HEAD":
        headers["Content-Length"] = str(len(data))
        return Response(content=b"", status_code=200, headers=headers)
    return Response(content=data, status_code=200, headers=headers)


def _list_directory(request: Request, path: Path) -> Response:
    """http.server's directory listing page, byte for byte (its exact row
    shapes, including the newlines inside the joined rows)."""
    try:
        names = os.listdir(path)
    except OSError:
        return _error_page(404, "No permission to list directory")
    names.sort(key=lambda a: a.lower())
    try:
        display = unquote(request.url.path, errors="surrogatepass")
    except UnicodeDecodeError:
        display = unquote(request.url.path)
    display = html.escape(display, quote=False)
    enc = sys.getfilesystemencoding()
    title = f"Directory listing for {display}"
    rows = ["<!DOCTYPE HTML>", '<html lang="en">', "<head>", f'<meta charset="{enc}">',
            f"<title>{title}</title>\n</head>", f"<body>\n<h1>{title}</h1>", "<hr>\n<ul>"]
    for name in names:
        fullname = path / name
        shown = label = name
        if fullname.is_dir():
            shown = label = name + "/"
        if fullname.is_symlink():
            shown = name + "@"
        rows.append('<li><a href="%s">%s</a></li>'
                    % (quote(label, errors="surrogatepass"), html.escape(shown, quote=False)))
    rows.append("</ul>\n<hr>\n</body>\n</html>\n")
    body = "\n".join(rows).encode(enc, "surrogateescape")
    return _raw(200, f"text/html; charset={enc}", body)


def _static(request: Request) -> Response:
    raw = request.scope["path"]
    path = _translate_path(raw)
    if path.is_dir():
        if not raw.endswith(("/", "%2f", "%2F")):
            parts = urlparse(raw)
            location = parts.path + "/"
            if parts.query:
                location += "?" + parts.query
            return Response(status_code=301, headers={"Location": location})
        for index in ("index.html", "index.htm"):
            candidate = path / index
            if candidate.exists():
                return _serve_file(request, candidate)
        return _list_directory(request, path)
    if not path.exists():
        # The SPA fallback (umbrella #714): a path that is nothing on disk is
        # a page the client-side router owns, so answer with the entry page
        # instead of the 404 page. Every existing file, directory, redirect
        # and /api answer is untouched by it; the contract tests pin it.
        index = WEB_DIR / "index.html"
        if index.exists():
            return _serve_file(request, index)
        return _error_page(404, "File not found")
    return _serve_file(request, path)


def _app_static(request: Request) -> Response:
    """The SPA's own tree (SPA step 0, #757): the committed bundle under
    /app/, with the fallback inside the app — an address under /app/ that
    is not a file on disk is a route the client-side router owns, so it
    answers with the app's entry page. The entry page itself stays
    no-cache (it is what names the current hashed assets); the assets
    are served immutable, their names being their content hashes."""
    raw = request.scope["path"]
    sub = raw[len("/app"):] or "/"
    path = _translate_path(sub, APP_DIST_DIR)
    if path.is_dir():
        if not sub.endswith("/"):
            return Response(status_code=301, headers={"Location": raw + "/"})
        candidate = path / "index.html"
        if candidate.exists():
            return _serve_file(request, candidate)
    elif path.exists():
        response = _serve_file(request, path)
        if sub.startswith("/assets/") and response.status_code == 200:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response
    index = APP_DIST_DIR / "index.html"
    if index.exists():
        return _serve_file(request, index)
    return _error_page(404, "File not found")


# ---- the JSON API surfaces (slice 2, #754) -----------------------------------------
#
# Api.routes is the API's single source of truth: (method, regex, function)
# entries Api.handle's dispatcher scans in table order. This shell turns
# each entry into a FastAPI route of its own — same order, same path
# shapes, the path groups constrained by convertors carrying the entry's own
# group regexes, so the router claims exactly the requests Api.handle would
# claim and in the same order. Each handler calls the entry's function (and
# through it the same Backend) with Api's own error mapping, in the
# contract's order: a POST's body is parsed before the PIN is checked, the
# PIN before the call.

class _Group(Convertor):
    """A path convertor carrying one Api route group's regex; the value
    passes through as the string the regex matched — exactly what
    Api.handle's groupdict hands the route function."""

    def convert(self, value: str) -> str:
        return value

    def to_string(self, value: str) -> str:
        return str(value)


# The group shapes Api.routes uses today, by the regex in the pattern. A new
# shape in the table fails _template loudly at startup rather than silently
# widening or narrowing a route.
_GROUPS = {
    r"[a-z0-9_-]+": "slug",
    r"[a-z0-9_.-]+": "step",
    r"[0-9a-f]+": "hex",
    r"[0-9a-f]{8}": "hex8",
    r"[a-f0-9]+": "job",
}

for _regex, _name in _GROUPS.items():
    _existing = CONVERTOR_TYPES.get(_name)
    if _existing is None:
        CONVERTOR_TYPES[_name] = type(f"Group_{_name}", (_Group,), {"regex": _regex})()
    elif getattr(_existing, "regex", None) != _regex:
        raise ValueError(f"convertor {_name!r} already carries a different regex")

_GROUP_RE = re.compile(r"\(\?P<(\w+)>((?:[^()\\]|\\.)*)\)")


def _template(pattern: str) -> str:
    """An Api route pattern as a FastAPI path: /api/studio + the pattern,
    each named group replaced by its convertor-carrying path parameter."""
    def swap(match: re.Match) -> str:
        name, regex = match.group(1), match.group(2)
        if regex not in _GROUPS:
            raise ValueError(f"no convertor for route group {regex!r} in {pattern!r}")
        return "{%s:%s}" % (name, _GROUPS[regex])

    return "/api/studio" + _GROUP_RE.sub(swap, pattern)


# ---- live push (slice 3, #755) ------------------------------------------------------
#
# The studio's live state — job progress and the smoke watcher's activity —
# reaches the page by polling today: jobs.js re-reads each running job about
# once a second, and the open page re-reads its whole payload on a slow beat
# to catch the watcher's writes. This shell adds the push channel the
# migration planned: a websocket at /api/studio/live. On connect it sends
# one snapshot (the jobs list and the watcher state, exactly what the
# polling reads return); afterwards it sends only what changed — a "jobs"
# message when the list changes, a "job" message carrying a job's view with
# the events since the last push for that job, a "watcher" message when the
# watcher's state changes.
#
# Parity is by construction, not by re-implementation: every payload is
# produced by Api.handle itself (the very reads the polling page makes),
# and the watcher state is Api.watcher's read — the same read the Smoke
# payload carries. A pushed job view is therefore the polling view, sliced
# by `since` exactly the way the poll loop slices it; the client merges
# the slices with the same merge it already applies to poll answers.
#
# Polling remains the page's fallback whenever the socket is down
# (jobs.js: the poll loops run unless the socket is live), and surfaces
# that never offer the channel (the static demo, whose info answers
# live_push False) poll as they always have.

_LIVE_TICK = 0.5  # seconds between change checks on one connection


# ---- the PIN login's attempt limit (#1842) --------------------------------
#
# The PIN is the studio's only access control when it is bound to the
# network for phone use, and in practice it is a short number: without a
# limit, every 10,000 four-digit PINs can be tried in minutes. So wrong
# PINs are counted per client address, and past the free count each
# further failure pauses login from that address for a wait that
# doubles per failure, capped. The count is per address on purpose: a
# guesser pauses only their own address, never the owner's — the
# owner's phone and the guesser's machine are different addresses, and
# a global pause would hand the guesser a way to lock the owner out.
# The state lives in this process, beside the session token; a server
# restart clears it, which is fine for a control whose job is to make
# guessing slow, not to keep a record.

LOGIN_FREE_FAILURES = 5    # wrong PINs answered as plain 401s before any pause
LOGIN_FIRST_WAIT = 30      # seconds the first pause lasts
LOGIN_MAX_WAIT = 900       # seconds no pause ever exceeds (15 minutes)


def _wait_words(seconds: int) -> str:
    """A wait in plain words, the way the login page will read it out."""
    if seconds < 60:
        return f"{seconds} second" if seconds == 1 else f"{seconds} seconds"
    minutes = -(-seconds // 60)
    return f"{minutes} minute" if minutes == 1 else f"{minutes} minutes"


class _LoginThrottle:
    """Failed-PIN counting and the pauses it imposes, per client
    address. Pure bookkeeping over an injectable clock, so the shape
    (when the pause engages, how it grows, when a success clears it)
    is testable without a server or a wait."""

    def __init__(self, *, free_failures: int | None = None,
                 first_wait: int | None = None,
                 max_wait: int | None = None, now=time.monotonic):
        # The limits default to the module constants, read here at
        # construction (not bound at def time) so a test or a future
        # config can restate them before the app is built.
        self._free = LOGIN_FREE_FAILURES if free_failures is None else free_failures
        self._first_wait = LOGIN_FIRST_WAIT if first_wait is None else first_wait
        self._max_wait = LOGIN_MAX_WAIT if max_wait is None else max_wait
        self._now = now
        self._state: dict[str, list] = {}  # address -> [failures, paused_until]

    def wait_for(self, source: str) -> int:
        """Seconds of pause left for this address, 0 when it may try."""
        entry = self._state.get(source)
        if not entry:
            return 0
        left = entry[1] - self._now()
        if left <= 0:
            return 0
        whole = int(left)
        return whole + (1 if left > whole else 0)  # round up: never understate a wait

    def failures(self, source: str) -> int:
        entry = self._state.get(source)
        return entry[0] if entry else 0

    def record_failure(self, source: str) -> int:
        """Count one wrong PIN from this address; returns the pause it
        imposes (0 while the address is still inside its free count).
        Attempts made during a pause never reach this — the login
        handler refuses them first — so a pause is never extended by
        knocking on it."""
        entry = self._state.setdefault(source, [0, 0.0])
        entry[0] += 1
        over = entry[0] - self._free
        if over <= 0:
            return 0
        wait = min(self._max_wait, self._first_wait * 2 ** (over - 1))
        entry[1] = self._now() + wait
        return wait

    def record_success(self, source: str) -> None:
        """A right PIN clears the address's count entirely."""
        self._state.pop(source, None)


def _fingerprint(payload) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=str).encode("utf-8")).hexdigest()


class _LiveFeed:
    """One connection's pushed state: what this client has already been
    told, so each tick sends only the difference. All reads run through
    Api.handle / Api.watcher, so nothing here can drift from the API."""

    def __init__(self, api: Api) -> None:
        self.api = api
        self._rows_fp = ""
        self._watcher_fp = ""
        self._sent: dict[str, tuple] = {}  # job id -> (last seq, status, answered)

    def _jobs(self) -> list:
        _, payload = self.api.handle("GET", "/api/studio/jobs", {})
        return payload["jobs"]

    def _job_view(self, jid: str, since: int) -> dict | None:
        status, payload = self.api.handle("GET", f"/api/studio/jobs/{jid}?since={since}", {})
        return payload if status == 200 else None

    def _job_key(self, job) -> tuple:
        last = job.events[-1]["seq"] if job.events else 0
        return (last, job.status, job.answer is not None)

    def snapshot(self) -> list[dict]:
        rows = self._jobs()
        self._rows_fp = _fingerprint(rows)
        watcher = self.api.watcher()
        self._watcher_fp = _fingerprint(watcher)
        messages = [{"type": "snapshot", "jobs": rows, "watcher": watcher}]
        for job in list(self.api.jobs.jobs.values()):
            self._sent[job.id] = self._job_key(job)
            if job.status in ("queued", "running"):
                view = self._job_view(job.id, 0)
                if view is not None:
                    messages.append({"type": "job", "job": view})
        return messages

    def diff(self) -> list[dict]:
        messages: list[dict] = []
        rows = self._jobs()
        fp = _fingerprint(rows)
        if fp != self._rows_fp:
            self._rows_fp = fp
            messages.append({"type": "jobs", "jobs": rows})
        watcher = self.api.watcher()
        fp = _fingerprint(watcher)
        if fp != self._watcher_fp:
            self._watcher_fp = fp
            messages.append({"type": "watcher", "watcher": watcher})
        live = set()
        for job in list(self.api.jobs.jobs.values()):
            live.add(job.id)
            key = self._job_key(job)
            if self._sent.get(job.id) == key:
                continue
            since = self._sent[job.id][0] if job.id in self._sent else 0
            view = self._job_view(job.id, since)
            if view is not None:
                messages.append({"type": "job", "job": view})
            self._sent[job.id] = key
        for jid in list(self._sent):
            if jid not in live:
                del self._sent[jid]
        return messages


# ---- the app ----------------------------------------------------------------------

class _NoCache:
    """Every response carries Cache-Control: no-cache (the serving
    contract's rule, carried over from the retired handler's end_headers,
    which added it unconditionally). The one exception
    is the SPA's hashed assets (/app/assets/): their names are their content
    hashes, so the app route serves them immutable and this middleware
    leaves them alone (SPA design §3.1)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("path", "").startswith("/app/assets/"):
            await self.app(scope, receive, send)
            return

        async def send_with_header(message):
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["Cache-Control"] = "no-cache"
            await send(message)

        await self.app(scope, receive, send_with_header)


def _served_hosts(bind_host: str = "") -> frozenset:
    """The names and addresses this machine's studio answers to (#1841):
    the loopback names, the bind address when it names one place, and the
    machine's own host names and interface addresses. A Host header
    outside this set is a DNS-rebinding page's, not a reader's."""
    hosts = {"localhost", "127.0.0.1", "::1"}
    bind = (bind_host or "").strip().lower()
    if bind and bind not in ("0.0.0.0", "::"):
        hosts.add(bind)
    try:
        name = socket.gethostname()
        hosts.add(name.lower())
        hosts.add(socket.getfqdn().lower())
        for info in socket.getaddrinfo(name, None):
            hosts.add(str(info[4][0]).lower())
    except OSError:
        pass  # a machine that cannot name itself still serves loopback
    return frozenset(hosts)


def _host_name(host_header: str) -> str:
    """A Host header's name part: the port dropped, an IPv6 literal's
    brackets dropped, case folded (host names are case-insensitive)."""
    host = (host_header or "").strip().lower()
    if host.startswith("["):
        return host[1:].split("]", 1)[0]
    return host.rsplit(":", 1)[0] if ":" in host else host


class _OwnOrigin:
    """The transport's boundary (#1841): the studio answers only requests
    that come from itself, whether or not a PIN is set — the PIN is an
    authentication control, not this boundary. Three refusals, all before
    any route runs:

    - a Host header outside the served set (see _served_hosts), on HTTP
      and on the live channel's handshake alike: a DNS-rebinding page
      arrives under its own name, and a reader of the studio never does;
    - a POST whose Origin (or Referer, when there is no Origin) is not
      the studio's own origin: any web page the user visits can send a
      cross-site POST, and this is the check that refuses it. A request
      carrying neither header is not a browser's and passes — the
      studio's own tools (curl, the house's reads) send neither;
    - a POST to the JSON API whose Content-Type is not application/json:
      a cross-site form post cannot set that type without a preflight,
      so requiring it makes the simple-request shape impossible.

    Refusals are plain-words JSON, in the contract's error shape."""

    def __init__(self, app, *, served_hosts: frozenset):
        self.app = app
        self.served_hosts = served_hosts

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        headers = MutableHeaders(scope=scope)
        host = headers.get("Host") or ""
        arrived = str((scope.get("server") or ("", 0))[0]).lower()
        if _host_name(host) not in self.served_hosts and _host_name(host) != arrived:
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 4403})
            else:
                await _json(403, {"error": "the studio does not answer to "
                                  f"{host or 'that name'} — open it at an "
                                  "address it is served on"})(scope, receive, send)
            return
        if scope["type"] == "http" and scope.get("method") == "POST":
            origin = headers.get("Origin") or headers.get("Referer") or ""
            if origin and urlparse(origin).netloc.lower() != host.lower():
                await _json(403, {"error": "that request did not come from "
                                  "this studio — cross-site posts are "
                                  "refused"})(scope, receive, send)
                return
            if scope.get("path", "").startswith("/api/"):
                ctype = (headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
                if ctype != "application/json":
                    await _json(415, {"error": "the studio API only accepts "
                                      "posts sent as application/json"})(scope, receive, send)
                    return
        await self.app(scope, receive, send)


def make_fastapi_app(game: Game, *, simulate: bool, pin: str = "",
                     bind_host: str = "", demo: bool = False,
                     demo_name: str = "") -> FastAPI:
    pin = str(pin or "")
    token = hashlib.sha256((pin + secrets.token_hex(16)).encode()).hexdigest() if pin else ""
    api: Api = make_api(game, simulate, demo=demo)
    api.live_push = True  # this shell serves /api/studio/live (#755); info says so

    # No docs/openapi routes: /docs is a static path here, and the retired
    # server 404'd it. The shell must not invent pages the studio never had.
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.state.api = api  # the handle FastAPIServer.api exposes (below)
    throttle = _LoginThrottle()
    app.state.login_throttle = throttle  # the login attempt limit (#1842)

    def authed(request: Request) -> bool:
        if not pin:
            return True
        for part in (request.headers.get("Cookie") or "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == COOKIE and hmac.compare_digest(value, token):
                return True
        return False

    async def body_of(request: Request) -> dict | Response:
        """The request body's read: the contract's size cap and its two
        400s, in its order (a malformed body is answered before the PIN
        is checked). The body is read however it arrives — a declared
        Content-Length or chunked (#1844) — and the cap is enforced on
        the bytes actually read, with a running total, so a streamed
        body is never dropped for lacking a length header and never
        slips past the cap for the same reason."""
        try:
            length = int(request.headers.get("Content-Length", 0) or 0)
        except ValueError:
            length = 0  # an unparseable length declares nothing; the read decides
        if length > MAX_BODY:
            return _json(413, {"error": "request too large"})
        chunks: list[bytes] = []
        total = 0
        try:
            async for chunk in request.stream():
                total += len(chunk)
                if total > MAX_BODY:
                    return _json(413, {"error": "request too large"})
                chunks.append(chunk)
        except Exception:
            return _json(400, {"error": "the request body could not be read"})
        raw = b"".join(chunks)
        try:
            body = json.loads(raw.decode("utf-8") or "{}")
        except (UnicodeDecodeError, json.JSONDecodeError):
            return _json(400, {"error": "body is not JSON"})
        if not isinstance(body, dict):
            return _json(400, {"error": "body must be an object"})
        return body

    def raw_path(request: Request) -> str:
        raw = request.scope["path"]
        query = request.scope.get("query_string") or b""
        return raw + ("?" + query.decode("ascii", "replace") if query else "")

    def serve_resolved(resolve, *args) -> Response:
        try:
            path = resolve(*args)
        except ApiError as exc:
            return _json(exc.status, {"error": exc.message})
        return _raw(200, mimetypes.guess_type(path.name)[0] or "application/octet-stream",
                    path.read_bytes())

    # -- the PIN endpoints --------------------------------------------------
    async def pin_state(request: Request) -> Response:
        return _json(200, {"pin_required": bool(pin), "ok": authed(request)})

    async def login(request: Request) -> Response:
        body = await body_of(request)
        if isinstance(body, Response):
            return body
        if not pin:
            return _json(200, {"ok": True, "pin_required": False})
        # The attempt limit (#1842): while this address is paused, the
        # PIN is not even compared — a right one is refused with the
        # wait, exactly like a wrong one, so the pause leaks nothing.
        # (proxy_headers is off in the server config, so client.host is
        # the real peer address, not a header a caller can spoof.)
        source = request.client.host if request.client else "unknown"
        wait = throttle.wait_for(source)
        if wait:
            response = _json(429, {
                "error": "Too many wrong PINs from this address. Login is "
                         f"paused — try again in {_wait_words(wait)}.",
                "pin_required": True, "retry_after": wait})
            response.headers["Retry-After"] = str(wait)
            return response
        if not hmac.compare_digest(str(body.get("pin") or ""), pin):
            imposed = throttle.record_failure(source)
            if imposed:
                logging.getLogger(__name__).warning(
                    "studio login: %d failed PIN attempts from %s; login "
                    "from that address is paused for %s",
                    throttle.failures(source), source, _wait_words(imposed))
            return _json(401, {"error": "That PIN is not right.", "pin_required": True})
        throttle.record_success(source)
        response = _json(200, {"ok": True})
        response.headers["Set-Cookie"] = (
            f"{COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age=2592000")
        return response

    # -- the file/media routes ------------------------------------------------
    async def file_route(request: Request) -> Response:
        if not authed(request):
            return _json(401, {"error": "Enter the studio PIN.", "pin_required": True})
        rel = (parse_qs(urlparse(raw_path(request)).query).get("path") or [""])[-1]
        return await run_in_threadpool(serve_resolved, api.b.resolve_file, rel)

    async def smoke_file_route(request: Request) -> Response:
        if not authed(request):
            return _json(401, {"error": "Enter the studio PIN.", "pin_required": True})
        q = parse_qs(urlparse(raw_path(request)).query)
        return await run_in_threadpool(
            serve_resolved, api.b.resolve_smoke_file,
            (q.get("case") or [""])[-1], (q.get("slot") or [""])[-1], (q.get("name") or [""])[-1])

    async def smoke_preview_route(request: Request) -> Response:
        if not authed(request):
            return _json(401, {"error": "Enter the studio PIN.", "pin_required": True})
        q = parse_qs(urlparse(raw_path(request)).query)
        return await run_in_threadpool(
            serve_resolved, api.b.resolve_smoke_preview,
            (q.get("case") or [""])[-1], (q.get("slot") or [""])[-1], (q.get("name") or [""])[-1])

    async def bench_file_route(request: Request) -> Response:
        if not authed(request):
            return _json(401, {"error": "Enter the studio PIN.", "pin_required": True})
        q = parse_qs(urlparse(raw_path(request)).query)
        return await run_in_threadpool(
            serve_resolved, api.b.resolve_bench_file,
            (q.get("batch") or [""])[-1], (q.get("setup") or [""])[-1],
            (q.get("task") or [""])[-1], (q.get("name") or [""])[-1])

    # -- the JSON API surfaces, one route per Api.routes entry -------------------
    def surface(method: str, fn):
        async def handler(request: Request) -> Response:
            if method == "POST":
                body = await body_of(request)
                if isinstance(body, Response):
                    return body
            else:
                body = {}
            if not authed(request):
                return _json(401, {"error": "Enter the studio PIN.", "pin_required": True})
            url = urlparse(raw_path(request))
            query = {k: v[-1] for k, v in parse_qs(url.query).items()}
            try:
                payload = await run_in_threadpool(fn, query, body, **request.path_params)
            except ApiError as exc:
                return _json(exc.status, {"error": exc.message, **exc.extra})
            except ValueError as exc:
                return _json(400, {"error": str(exc)})
            return _json(200, payload)

        return handler

    # -- the fallback: whatever Api.handle has left ------------------------------
    # Registered after every surface, so it only sees the requests no table
    # entry claims — a path the table has no shape for, or a method the path
    # has no entry for. For those, Api.handle's own scan finds nothing either:
    # its answer is its "no route" 404 (behind the same body and PIN order),
    # which is exactly what delegating to it produces.
    async def delegate(request: Request) -> Response:
        if request.method == "POST":
            body = await body_of(request)
            if isinstance(body, Response):
                return body
        else:
            body = {}
        if not authed(request):
            return _json(401, {"error": "Enter the studio PIN.", "pin_required": True})
        status, payload = await run_in_threadpool(
            api.handle, request.method, raw_path(request), body)
        return _json(status, payload)

    # -- live push (slice 3, #755) ------------------------------------------------
    async def live_ws(ws: WebSocket) -> None:
        await ws.accept()
        # The PIN gate, in websocket terms: no cookie, no channel — the
        # handshake completes and the channel is closed before any state
        # is sent, with private-use code 4401 (the HTTP gate's 401,
        # carried over). (Closing before accept would surface as a 403
        # handshake rejection instead — uvicorn's, not ours.)
        if not authed(ws):
            await ws.close(code=4401)
            return
        feed = _LiveFeed(api)
        try:
            for message in await run_in_threadpool(feed.snapshot):
                await ws.send_json(message)
            while True:
                # A short receive wait doubles as the tick: client pings
                # are drained (and answered), a close ends the loop, and
                # silence just means it is time to check for changes.
                try:
                    text = await asyncio.wait_for(ws.receive_text(), timeout=_LIVE_TICK)
                    if text == "ping":
                        await ws.send_json({"type": "pong"})
                except asyncio.TimeoutError:
                    pass
                for message in await run_in_threadpool(feed.diff):
                    await ws.send_json(message)
        except WebSocketDisconnect:
            pass

    # -- everything else is the static site --------------------------------------
    async def static_route(request: Request) -> Response:
        if request.method == "GET":
            return await run_in_threadpool(_static, request)
        if request.method == "HEAD":
            # do_HEAD: send_head's headers, never a body — reuse the GET
            # answer and keep its headers (Content-Length included) whole.
            got = await run_in_threadpool(_static, request)
            return Response(content=b"", status_code=got.status_code,
                            headers=dict(got.headers))
        if request.method == "POST":
            # The retired handler's do_POST answered every non-API POST
            # itself, with its 404 page; the contract keeps that answer.
            return _error_page(404)
        return _error_page(501, f"Unsupported method ({request.method!r})")

    app.add_api_route("/api/studio/pin", pin_state, methods=["GET"])
    app.add_api_route("/api/studio/login", login, methods=["POST"])
    app.add_api_route("/api/studio/file", file_route, methods=["GET"])
    app.add_api_route("/api/studio/smoke-file", smoke_file_route, methods=["GET"])
    app.add_api_route("/api/studio/bench-file", bench_file_route, methods=["GET"])
    if hasattr(api.b, "resolve_smoke_preview"):
        # #708's preview copies are a file/media route of exactly this shape.
        # The route stands ready the moment the backend grows the resolver;
        # until then the path delegates and 404s as it always has.
        app.add_api_route("/api/studio/smoke-preview", smoke_preview_route, methods=["GET"])
    for _method, _pattern, _fn in api.routes:
        app.add_api_route(_template(_pattern), surface(_method, _fn), methods=[_method])
    app.add_api_websocket_route("/api/studio/live", live_ws)
    app.add_api_route("/api/studio/{rest:path}", delegate, methods=["GET", "POST"])
    # -- the SPA's tree, before the catch-all (SPA step 0, #757) --------------
    async def app_root(request: Request) -> Response:
        return Response(status_code=301, headers={"Location": "/app/"})

    async def app_route(request: Request) -> Response:
        return await run_in_threadpool(_app_static, request)

    app.add_api_route("/app", app_root, methods=["GET", "HEAD"])
    app.add_api_route("/app/{path:path}", app_route, methods=["GET", "HEAD"])
    # -- retired legacy routes for surfaces the SPA has taken over ------------
    # Smoke landed in the app (#905), so the legacy shell's old server path
    # for it redirects to the SPA page instead of falling through to the
    # static catch-all, which would serve the legacy shell (#911). The
    # hash form of the same address (#/smoke) never reaches the server;
    # the legacy shell's own router redirects that one (web/js/app.js).
    # Surfaces the SPA has not taken over keep their legacy routes.
    async def legacy_smoke_redirect(request: Request) -> Response:
        return Response(status_code=301, headers={"Location": "/app/smoke"})

    app.add_api_route("/smoke", legacy_smoke_redirect, methods=["GET", "HEAD"])
    app.add_api_route("/smoke/", legacy_smoke_redirect, methods=["GET", "HEAD"])
    app.add_api_route("/{path:path}", static_route,
                      methods=["GET", "HEAD", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"])
    # _OwnOrigin inside _NoCache: the guard refuses first, and the
    # no-cache stamp still lands on its refusals (added later = outer).
    served = _served_hosts(bind_host)
    if demo and demo_name:
        # The demo's public name (issue #2456): a demo serve exists to be
        # read at a public address the machine does not call itself (its
        # funnel door), so the name is declared at serve time and joins
        # this serve's set. A non-demo serve never gains a name this way;
        # the boundary (#1841) is otherwise exactly as it stands.
        served = served | {_host_name(demo_name)}
    app.add_middleware(_OwnOrigin, served_hosts=served)
    app.add_middleware(_NoCache)
    return app


# ---- the server handle --------------------------------------------------------------

class FastAPIServer:
    """uvicorn behind the server handle the studio has always presented —
    serve_forever / shutdown / server_close / server_address, and the Api
    itself as `.api` — so `dd studio` and the test suite drive it the way
    they drove the stdlib server before the cutover. One worker, always:
    the jobs registry lives in this process (see the module docstring)."""

    def __init__(self, app: FastAPI, *, host: str, port: int):
        verbose = bool(os.environ.get("DD_STUDIO_VERBOSE"))
        config = uvicorn.Config(
            app, host=host, port=port, workers=1,
            access_log=verbose, log_level="info" if verbose else "warning",
            proxy_headers=False, server_header=False, date_header=False)
        self._uvicorn = uvicorn.Server(config)
        self._app = app

    @property
    def api(self) -> Api:
        return self._app.state.api

    def serve_forever(self) -> None:
        self._uvicorn.run()

    def shutdown(self) -> None:
        self._uvicorn.should_exit = True

    def server_close(self) -> None:
        pass  # uvicorn closes its sockets as run() exits

    @property
    def server_address(self) -> tuple:
        # The socket exists once uvicorn has started; tests read the address
        # right after starting the thread, so wait for the bind like they
        # implicitly could when the stdlib server bound in its constructor.
        deadline = time.time() + 15
        while not self._uvicorn.started:
            if time.time() > deadline:
                raise RuntimeError("the FastAPI studio server did not start")
            time.sleep(0.01)
        return self._uvicorn.servers[0].sockets[0].getsockname()[:2]


def make_fastapi_server(game: Game, *, host: str, port: int, simulate: bool,
                        pin: str = "", demo: bool = False,
                        demo_name: str = "") -> FastAPIServer:
    """The studio's server: the arguments and the handle the stdlib
    make_server presented, over the FastAPI shell."""
    return FastAPIServer(make_fastapi_app(game, simulate=simulate, pin=pin,
                                          bind_host=host, demo=demo,
                                          demo_name=demo_name),
                         host=host, port=port)

