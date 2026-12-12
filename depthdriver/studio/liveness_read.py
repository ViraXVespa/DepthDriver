"""The liveness read (issue #1241): is the studio answering, and
what does its record say?

The write half — the record itself, the log ring, the supervision
watch — is depthdriver/studio/liveness.py. This half is a pure read:
it probes the studio's /info (the same endpoint and stamp the
heartbeat's watcher read uses), joins the answer with the record,
and names one of four states in plain words — serving,
down-recorded (the exit and its cause are on the record),
down-unrecorded (the record still stands at running: the process
left without its exit being seen, and no cause is invented), or
no-record. It writes nothing and signals nothing; a process is
never identified by a port's say-so — the probe reads the studio's
own stamp, and the record names the process by its own command
line.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path

from .liveness import liveness_path, read_record


def _probe(host: str, port: int, pin: str, opener, timeout: float) -> dict:
    """The answering leg: GET /api/studio/info on the recorded (or
    configured) address. The substrate view it carries is the stamp
    leg. With a PIN set, a 401 is still an answer; the probe then
    logs in with the host file's own PIN — the programme reading its
    own studio with its own credentials — and asks again. Any
    transport failure is "not answering", never an exception."""
    bind = "127.0.0.1" if host in ("0.0.0.0", "::", "") else host
    base = f"http://{bind}:{port}"
    out = {"answering": False, "checkout": None, "checkout_now": None,
           "diverged": None, "words": ""}

    def ask(cookie: str | None):
        req = urllib.request.Request(base + "/api/studio/info")
        if cookie:
            req.add_header("Cookie", cookie)
        return opener(req, timeout=timeout)

    try:
        try:
            resp = ask(None)
        except urllib.error.HTTPError as err:
            if err.code != 401 or not pin:
                out["answering"] = True  # something answered, in refusal
                out["words"] = (f"the studio answered HTTP {err.code} — it is "
                                "up, but its /info could not be read")
                return out
            login = urllib.request.Request(
                base + "/api/studio/login",
                data=json.dumps({"pin": pin}).encode("utf-8"),
                headers={"Content-Type": "application/json"}, method="POST")
            try:
                resp = opener(login, timeout=timeout)
            except urllib.error.HTTPError as login_err:
                out["answering"] = True
                out["words"] = (f"the studio answered on {host}:{port} but "
                                f"the host file's PIN did not open it (HTTP "
                                f"{login_err.code}) — it is up; its stamp "
                                "could not be read")
                return out
            cookie = resp.headers.get("Set-Cookie", "").split(";")[0] or None
            try:
                resp = ask(cookie)
            except urllib.error.HTTPError as err:
                out["answering"] = True
                out["words"] = (f"the studio answered HTTP {err.code} even "
                                "after login — it is up, but its /info "
                                "could not be read")
                return out
        with resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return out
    out["answering"] = True
    substrate = payload.get("substrate") or {}
    out["checkout"] = substrate.get("checkout")
    out["checkout_now"] = substrate.get("checkout_now")
    out["diverged"] = substrate.get("diverged")
    out["words"] = substrate.get("words") or ""
    return out


def status(env: dict | None = None, *, path: Path | None = None,
           host: str | None = None, port: int | None = None,
           pin: str = "", opener=None, timeout: float = 3.0) -> dict:
    """The liveness read: the record and the probe, named as one
    state. Pure read — writes nothing, signals nothing.

    States: "serving" (answering; the stamp and its divergence ride
    along), "down-recorded" (not answering; the record carries the
    exit and its cause), "down-unrecorded" (not answering and the
    record still stands at running: the process left without its
    exit being seen — killed, power, a crash below Python; the read
    says so and invents nothing), "no-record" (not answering and no
    record stands)."""
    path = liveness_path(env) if path is None else path
    record = read_record(path)
    if host is None:
        host = (record or {}).get("host") or "127.0.0.1"
    if port is None:
        port = int((record or {}).get("port") or 8189)
    probe = _probe(host, port, pin, opener or urllib.request.urlopen, timeout)
    out = {"state": "", "answering": probe["answering"],
           "checkout": probe["checkout"], "diverged": probe["diverged"],
           "record": record, "words": ""}
    if probe["answering"]:
        out["state"] = "serving"
        stamp = (probe["checkout"] or "unreadable")[:12]
        out["words"] = (f"the studio is answering on {host}:{port}, "
                        f"serving checkout {stamp}"
                        + (f" — {probe['words']}" if probe["words"] else ""))
    elif record is None:
        out["state"] = "no-record"
        out["words"] = (f"nothing answers on {host}:{port}, and no liveness "
                        "record stands on this machine — no studio has "
                        "recorded a start, or the record is gone")
    elif record.get("state") == "exited":
        out["state"] = "down-recorded"
        detail = record.get("exit_detail") or ""
        out["words"] = (
            f"the studio is down: it exited at {record.get('exited_at')} "
            f"({record.get('exit_kind')}, exit code {record.get('exit_code')}"
            + (f" — {detail}" if detail else "") + ")"
            + (f"; its last words are in {path}"
               if record.get("last_lines") else ""))
    else:
        out["state"] = "down-unrecorded"
        out["words"] = (
            f"the studio is down and left no exit record: the record still "
            f"stands at running (pid {record.get('pid')}, started "
            f"{record.get('started_at')}, checkout "
            f"{(record.get('checkout') or 'unreadable')[:12]}), so the "
            "process left without its exit being seen — a hard kill, a "
            "power loss, or a crash below Python; no cause can be named "
            "from the record")
    return out


def status_report(host: str, port: int, pin: str, *, out=print) -> int:
    """The read as `dd studio --status` speaks it: the state's words,
    then the recorded exit's last log lines when there are any. 0
    when the studio is serving, else 1."""
    read = status(host=host, port=port, pin=pin)
    out(read["words"])
    record = read["record"]
    if record and record.get("state") == "exited" and record.get("last_lines"):
        out("last log lines before the exit:")
        for line in record["last_lines"]:
            out(f"  {line}")
    return 0 if read["answering"] else 1
