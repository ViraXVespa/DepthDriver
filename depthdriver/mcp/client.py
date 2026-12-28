"""Call the DepthDriver MCP server from a shell (issue #3051).

    python -m depthdriver.mcp.client --project DIR server server_info
    python -m depthdriver.mcp.client --project DIR --write jobs job_start '{"cmd": "generate", ...}' --wait
    python -m depthdriver.mcp.client --project DIR --stop

The first call starts the resident service (depthdriver.mcp.service) for
the project in the background, and later calls reuse it, so a job keeps
running after the call that started it returns. The service restarts
itself between calls when the project's config files or the checkout
changed and no job is running.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

from depthdriver import NAME, REPO_DIR
from depthdriver.config.find import GameNotFound, find_game
from depthdriver.mcp.service import runtime_dir, socket_paths, store_key

RUNNING = ("queued", "running")


class ClientError(Exception):
    """A refusal or failure, in the server's own words."""


def socket_dir() -> Path:
    base = runtime_dir()
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder = base / "dd-mcp"
    folder.mkdir(mode=0o700, exist_ok=True)
    if folder.stat().st_uid != os.getuid():
        raise ClientError(f"{folder} belongs to another user")
    return folder


class Connection:
    def __init__(self, path: Path):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(str(path))
        self.stream = self.sock.makefile("rw", encoding="utf-8", newline="\n")
        self.seq = 0
        self.rpc("initialize", {"protocolVersion": "2024-11-05", "capabilities": {},
                                "clientInfo": {"name": "depthdriver.mcp.client", "version": "1"}})

    def rpc(self, method: str, params: dict) -> dict:
        self.seq += 1
        self.stream.write(json.dumps({"jsonrpc": "2.0", "id": self.seq, "method": method,
                                      "params": params}) + "\n")
        self.stream.flush()
        while True:
            line = self.stream.readline()
            if not line:
                raise ClientError("the MCP service closed the connection")
            row = json.loads(line)
            if row.get("id") == self.seq:
                break
        if "error" in row:
            raise ClientError(row["error"].get("message", str(row["error"])))
        return row["result"]

    def call(self, root: str, op: str, args: dict | None = None) -> dict:
        result = self.rpc("tools/call", {"name": root, "arguments": {**(args or {}), "op": op}})
        text = "".join(c.get("text", "") for c in result.get("content") or [])
        if result.get("isError"):
            raise ClientError(text)
        return result.get("structuredContent") or json.loads(text)

    def close(self) -> None:
        self.stream.close()
        self.sock.close()


def config_stamp(root: Path) -> str:
    """A digest of the project's config files: depthdriver.toml and the
    type, recipe and style files beside it."""
    digest = hashlib.sha1()
    content = root / "depthdriver"
    files = [root / "depthdriver.toml"]
    for sub in ("types", "recipes", "style"):
        files += sorted(p for p in (content / sub).rglob("*") if p.is_file())
    files += sorted(p for p in content.glob("*.yaml") if p.is_file())
    for path in files:
        try:
            digest.update(str(path.relative_to(root)).encode() + b"\0" + path.read_bytes())
        except OSError:
            continue
    return digest.hexdigest()


class Service:
    def __init__(self, root: Path, *, by: str | None = None):
        self.root, self.by = root.resolve(), by
        self.dir = socket_dir()
        self.paths = socket_paths(self.root, self.dir)
        key = store_key(self.root)
        self.state = self.dir / f"{key}.json"
        self.log = self.dir / f"{key}.log"

    def connect(self, write: bool) -> Connection | None:
        try:
            return Connection(self.paths["rw" if write else "ro"])
        except OSError:
            return None

    def read_state(self) -> dict:
        try:
            return json.loads(self.state.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def start(self) -> None:
        cmd = [sys.executable, "-m", "depthdriver.mcp.service", "--project", str(self.root),
               "--socket-dir", str(self.dir)]
        if self.by:
            cmd += ["--by", self.by]
        stamp = config_stamp(self.root)
        with open(self.log, "ab") as fh:
            proc = subprocess.Popen(cmd, cwd=REPO_DIR if (REPO_DIR / "dd.py").is_file() else self.root,
                                    stdin=subprocess.DEVNULL, stdout=fh, stderr=fh,
                                    start_new_session=True)
        end = time.monotonic() + 60
        while time.monotonic() < end:
            if proc.poll() is not None:
                tail = self.log.read_text(encoding="utf-8", errors="replace")[-1500:]
                raise ClientError(f"the MCP service did not start:\n{tail}")
            conn = self.connect(False)
            if conn is not None:
                conn.close()
                self.state.write_text(json.dumps({"pid": proc.pid, "stamp": stamp, "by": self.by}),
                                      encoding="utf-8")
                return
            time.sleep(0.1)
        raise ClientError(f"the MCP service did not answer within 60 s; see {self.log}")

    def stop(self) -> bool:
        state = self.read_state()
        conn = self.connect(False)
        if conn is None:
            return False
        conn.close()
        if not state.get("pid"):
            raise ClientError("this project's MCP service was not started by this client; stop it where it runs")
        os.kill(state["pid"], signal.SIGTERM)
        end = time.monotonic() + 15
        while time.monotonic() < end and self.paths["ro"].exists():
            time.sleep(0.05)
        self.state.unlink(missing_ok=True)
        return True

    def open(self, write: bool) -> Connection:
        conn = self.connect(write)
        if conn is None:
            self.start()
            return self.connect(write)  # type: ignore[return-value]
        state = self.read_state()
        if not state:
            return conn
        stale = state.get("stamp") != config_stamp(self.root) or conn.call("server", "server_info").get("moved")
        if self.by and state.get("by") != self.by:
            stale = True
        if not stale:
            return conn
        jobs = conn.call("jobs", "jobs", {"limit": 200}).get("jobs") or []
        if any(j.get("status") in RUNNING for j in jobs):
            print(f"{NAME}: the project or checkout changed; the MCP service reloads once its running jobs end",
                  file=sys.stderr)
            return conn
        conn.close()
        self.by = self.by or state.get("by")
        self.stop()
        self.start()
        return self.connect(write)  # type: ignore[return-value]


def wait_for(conn: Connection, answer: dict, timeout: float) -> dict:
    job = answer.get("job")
    if not isinstance(job, dict) or not job.get("id"):
        raise ClientError("--wait needs a call that starts a job, such as jobs job_start")
    end = time.monotonic() + timeout
    while True:
        answer = conn.call("jobs", "job", {"id": job["id"]})
        if answer["job"].get("status") not in RUNNING:
            return answer
        if time.monotonic() > end:
            raise ClientError(f"job {job['id']} is still running after {timeout:g} s")
        time.sleep(1)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m depthdriver.mcp.client", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("root", nargs="?", help="the root tool, such as server, subjects or jobs")
    ap.add_argument("op", nargs="?", help="the operation, such as server_info")
    ap.add_argument("args", nargs="?", default="{}", help="the operation's arguments as a JSON object")
    ap.add_argument("--project", "--game", dest="game", help="the project folder (default: DD_PROJECT or DD_GAME, then this folder or its parents)")
    ap.add_argument("--write", action="store_true", help="allow writes (default: read-only)")
    ap.add_argument("--by", help="who writes are signed as")
    ap.add_argument("--wait", action="store_true", help="wait for the job this call starts and print its end")
    ap.add_argument("--timeout", type=float, default=3600, help="seconds --wait waits (default 3600)")
    ap.add_argument("--stop", action="store_true", help="stop this project's MCP service")
    a = ap.parse_args(argv)
    try:
        root, _how = find_game(a.game)
        service = Service(root, by=a.by)
        if a.stop:
            print("stopped" if service.stop() else "no MCP service is running for this project")
            return 0
        if not a.root or not a.op:
            ap.error("name a root tool and an operation, such as: server orient")
        args = json.loads(a.args)
        if not isinstance(args, dict):
            raise ClientError("the arguments must be a JSON object")
        conn = service.open(a.write)
        try:
            answer = conn.call(a.root, a.op, args)
            if a.wait:
                answer = wait_for(conn, answer, a.timeout)
        finally:
            conn.close()
        print(json.dumps(answer, indent=1))
        return 1 if a.wait and answer["job"].get("status") != "done" else 0
    except (ClientError, GameNotFound, json.JSONDecodeError) as exc:
        print(f"{NAME}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
