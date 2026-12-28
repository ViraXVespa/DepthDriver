"""`dd mcp` as a resident service (issue #2033).

The stdio server (`depthdriver.mcp.server`) is spawned per client
session: a cold start every session, no supervision, one private
server per worker against a shared store, and code only as fresh as
the spawning checkout. This module serves the same `Server` as one
long-lived process — one canonical instance per (repo, game store) —
on two unix sockets under the user's runtime directory:

    <runtime>/dd-mcp/<store-key>-ro.sock   the read-only server
    <runtime>/dd-mcp/<store-key>-rw.sock   the write server

The split is the client's gate, kept exactly as the spawn shape keeps
it: a read-only session connects to the ro endpoint and the server
itself refuses its writes; the write endpoint is only ever used by a
client started with `--write --by muse`, and the write server is
started with that same signature. Both servers sit on one Backend —
one canonical instance — and every call, read or write, passes
through one lock, so the service serializes store writes the way
the stdio loop serializes one session's calls: by construction,
not by timing. (The price is stdio's own price: one slow call holds
the line for the others. A resident service can pay it; sessions
are short and the store is one writer's at a time in any case.)

The wire is the stdio wire — newline-delimited JSON-RPC, one message
per line — carried over the socket unchanged, so a client session is
the same conversation it would have had with a spawned child. The
stdio↔endpoint bridge therefore needs no proxy process and no
request-id rewriting: each connection is its own channel into
`Server.handle`, which is a pure line-in/line-out function.

Supervision and freshness are systemd's side of the shape (the unit
files ship in tools/systemd/): the user service restarts on failure,
and a path unit watching the served checkout's HEAD restarts the
service when the checkout moves — a resident server never reloads
its code, so the restart is what keeps the served surface current.

Run it as:

    python -m depthdriver.mcp.service --game <DIR> [--by NAME]
                                      [--socket-dir DIR]
"""
from __future__ import annotations

import argparse
import hashlib
import os
import signal
import socket
import sys
import threading
from pathlib import Path

from depthdriver import NAME, __version__
from depthdriver.config.find import GameNotFound, find_game
from depthdriver.config.load import load_game
from depthdriver.mcp.server import Server
from depthdriver.studio.backend import Backend


def store_key(game_root: Path) -> str:
    """The endpoint name for one store: a short hash of its canonical
    path. The connector client derives the same key the same way —
    the derivation is one line and lives in both places on purpose,
    so the client needs no DepthDriver import to find the service."""
    digest = hashlib.sha1(str(game_root.resolve()).encode("utf-8")).hexdigest()
    return digest[:16]


def runtime_dir() -> Path:
    """The per-user runtime directory the sockets live under: the
    systemd user manager's own ground (%t), recreated at every login,
    which is what makes the sockets replacement-proof — the unit asks
    for the directory (RuntimeDirectory=dd-mcp) and this process finds
    it the same way the client does."""
    xdg = os.environ.get("XDG_RUNTIME_DIR")
    if xdg:
        return Path(xdg)
    if sys.platform == "darwin":
        # macOS has no /run, and its $TMPDIR is too long for a socket path.
        return Path(f"/tmp/dd-{os.getuid()}")
    return Path(f"/run/user/{os.getuid()}")


def socket_paths(game_root: Path, socket_dir: Path | None = None) -> dict[str, Path]:
    base = (socket_dir or runtime_dir() / "dd-mcp")
    key = store_key(game_root)
    return {"ro": base / f"{key}-ro.sock", "rw": base / f"{key}-rw.sock"}


def _log(message: str) -> None:
    print(f"dd mcp service: {message}", file=sys.stderr, flush=True)


class McpService:
    """One Backend, two Servers (read-only and write), two sockets,
    one lock. See the module docstring for the shape and its reasons."""

    def __init__(self, game_root: Path, by: str | None = None,
                 socket_dir: Path | None = None,
                 backend: Backend | None = None) -> None:
        # `backend` is the tests' seam: production leaves it None and
        # the service builds the store's one Backend itself.
        self.backend = backend if backend is not None else Backend(load_game(game_root))
        self.servers = {
            "ro": Server(self.backend, write=False),
            "rw": Server(self.backend, write=True, by=by),
        }
        self.paths = socket_paths(game_root, socket_dir)
        self.lock = threading.Lock()
        self._listeners: list[socket.socket] = []
        self._stopping = threading.Event()

    # ---- one connection -------------------------------------------------

    def _serve_connection(self, conn: socket.socket, mode: str) -> None:
        server = self.servers[mode]
        answered = 0
        with conn:
            stream = conn.makefile("rw", encoding="utf-8", newline="\n")
            try:
                for line in stream:
                    if not line.strip():
                        continue
                    # One lock around every call: the store has one
                    # writer at a time because the service is one
                    # serialized conversation with it, exactly as the
                    # stdio loop is for a spawned session.
                    with self.lock:
                        response = server.handle(line)
                    if response is not None:
                        stream.write(response + "\n")
                        stream.flush()
                        answered += 1
            except (OSError, ValueError) as exc:
                _log(f"{mode} connection ended abnormally: {exc}")
            finally:
                _log(f"{mode} connection closed ({answered} answered)")

    # ---- the accept loops ------------------------------------------------

    def _accept(self, listener: socket.socket, mode: str) -> None:
        while not self._stopping.is_set():
            try:
                conn, _ = listener.accept()
            except OSError:
                return  # listener closed by stop()
            _log(f"{mode} connection opened")
            threading.Thread(target=self._serve_connection, args=(conn, mode),
                             daemon=True).start()

    def serve_forever(self) -> int:
        for mode, path in self.paths.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists():
                path.unlink()  # a dead predecessor's socket file
            listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            listener.bind(str(path))
            listener.listen(16)
            self._listeners.append(listener)
            threading.Thread(target=self._accept, args=(listener, mode),
                             daemon=True).start()
        loaded = self.servers["ro"].loaded_stamp
        where = f"checkout {loaded[:12]}" if loaded else "code with no readable checkout"
        _log(f"DepthDriver {__version__} from {where} "
             f"(interpreter {sys.executable}); "
             f"ro on {self.paths['ro']}, rw on {self.paths['rw']}")
        try:
            self._stopping.wait()
        except KeyboardInterrupt:
            pass
        return 0

    def stop(self) -> None:
        self._stopping.set()
        for listener in self._listeners:
            try:
                listener.close()
            except OSError:
                pass
        for path in self.paths.values():
            try:
                path.unlink()
            except OSError:
                pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="dd-mcp-service",
        description="Serve dd mcp as one long-lived process on local unix "
                    "sockets (issue #2033): a read-only endpoint and a write "
                    "endpoint over one Backend, calls serialized.")
    parser.add_argument("--project", "--game", dest="game", help="the project folder (default: this folder or its parents)")
    parser.add_argument("--by", help="who writes through the write endpoint are "
                                     "signed as (the connector client's gate passes muse)")
    parser.add_argument("--socket-dir", type=Path,
                        help="where the sockets live (default: <runtime>/dd-mcp)")
    args = parser.parse_args(argv)
    try:
        root, _how = find_game(args.game)
    except GameNotFound as exc:
        print(f"{NAME}: {exc}", file=sys.stderr)
        return 1
    service = McpService(root, by=args.by, socket_dir=args.socket_dir)

    def _shutdown(signum, frame):  # noqa: ANN001 - signal hook shape
        service.stop()

    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)
    return service.serve_forever()


if __name__ == "__main__":
    raise SystemExit(main())
