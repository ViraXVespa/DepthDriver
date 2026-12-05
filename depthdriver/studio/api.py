"""Studio JSON routes. One function per route; the HTTP handler maps method + path here."""
from __future__ import annotations

import re
import threading
from urllib.parse import parse_qs, urlparse

from depthdriver.core import flow
from depthdriver.core.jobs import Job, Registry

from .backend import ApiError, Backend, NotWired

PREFIX = "/api/studio"
# Actions that build on earlier work: if something earlier changed, the page asks first.
SOFT_CMDS = {"review", "correct", "tune", "frame", "smooth", "body", "edit"}


class Api:
    def __init__(self, backend: Backend, registry: Registry) -> None:
        self.b = backend
        self.jobs = registry
        self._start_lock = threading.Lock()
        sid = r"(?P<sid>[a-z0-9_-]+)"
        self.routes = [
            ("GET", r"/info", self.info),
            ("GET", r"/prompts", lambda q, body: self.b.prompts()),
            ("GET", r"/coverage", lambda q, body: self.b.coverage()),
            ("GET", r"/subjects", lambda q, body: {"subjects": self.b.list_subjects()}),
            ("POST", r"/subjects", lambda q, body: {"subject": self.b.create(body)}),
            ("GET", rf"/subjects/{sid}", lambda q, body, sid: self.show(sid)),
            ("POST", rf"/subjects/{sid}/steps/(?P<step>[a-z0-9_-]+)", lambda q, body, sid, step: self.b.set_step(sid, step, body)),
            ("POST", rf"/subjects/{sid}/overrides", lambda q, body, sid: self.b.set_overrides(sid, body)),
            ("POST", rf"/subjects/{sid}/sections/(?P<sec>[a-z0-9_-]+)", lambda q, body, sid, sec: self.b.save_section(sid, sec, body)),
            ("POST", rf"/subjects/{sid}/links", lambda q, body, sid: {"subject": self.b.link(sid, body)}),
            ("POST", rf"/subjects/{sid}/mark", lambda q, body, sid: {"subject": self.b.mark(sid, body)}),
            ("POST", rf"/subjects/{sid}/clear", lambda q, body, sid: {"subject": self.b.clear_flag(sid, body)}),
            ("POST", rf"/subjects/{sid}/reference", lambda q, body, sid: {"reference": self.b.set_reference(sid, body)}),
            ("POST", rf"/subjects/{sid}/stills", lambda q, body, sid: self.b.set_still_state(sid, body)),
            ("GET", r"/jobs", lambda q, body: {"jobs": self.jobs.rows()}),
            ("POST", r"/jobs", self.start_job),
            ("GET", r"/jobs/(?P<jid>[a-f0-9]+)", self.job),
            ("POST", r"/jobs/(?P<jid>[a-f0-9]+)/cancel", self.cancel_job),
        ]

    def handle(self, method: str, raw_path: str, body: dict) -> tuple[int, dict]:
        url = urlparse(raw_path)
        path = url.path[len(PREFIX):] or "/"
        query = {k: v[-1] for k, v in parse_qs(url.query).items()}
        for m, pattern, fn in self.routes:
            match = re.fullmatch(pattern, path)
            if match and m == method:
                try:
                    return 200, fn(query, body, **match.groupdict())
                except ApiError as exc:
                    return exc.status, {"error": exc.message, **exc.extra}
                except ValueError as exc:
                    return 400, {"error": str(exc)}
        return 404, {"error": f"no route {method} {url.path}"}

    def info(self, q: dict, body: dict) -> dict:
        busy = self.jobs.busy_gpu()
        return {**self.b.info(), "busy": busy.row() if busy else None}

    def job(self, q: dict, body: dict, jid: str) -> dict:
        job = self.jobs.get(jid)
        if job is None:
            raise ApiError(404, "no such job")
        try:
            since = int(q.get("since") or 0)
        except ValueError:
            since = 0
        return job.view(since)

    def cancel_job(self, q: dict, body: dict, jid: str) -> dict:
        job = self.jobs.get(jid)
        if job is None:
            raise ApiError(404, "no such job")
        if job.status not in ("queued", "running"):
            return job.row()
        self.b.cancel(job)
        job.emit("log", "cancel requested")
        return job.row()

    def show(self, sid: str) -> dict:
        busy = {j.step: j.id for j in self.jobs.jobs.values() if j.subject == sid and j.step and j.status in ("queued", "running")}
        return self.b.show(sid, busy)

    def start_job(self, q: dict, body: dict) -> dict:
        cmd = str(body.get("cmd") or "")
        sid = body.get("subject") or None
        args = body.get("args") or {}
        if not isinstance(args, dict):
            raise ApiError(400, "args must be an object")
        if cmd not in self.b.commands:
            raise ApiError(400, f"unknown command {cmd}")
        if self.b.game.protected(sid, cmd):
            raise ApiError(403, f"{flow.action_labels().get(cmd, cmd)} does not run on this subject from the studio.")
        step = self.b.check_step_job(cmd, sid, body.get("step"), args) if sid else None
        self.b.precheck(cmd, sid, args)
        if not sid and not self.b.simulated and not self.b.commands[cmd].get("wired"):
            raise NotWired(f"action:{cmd}", f"{flow.action_labels().get(cmd, cmd)} is not set up yet.")
        adjusted = self.b.check_overrides(cmd, sid, step) if sid and step else {}
        if cmd == "export":
            self.b.export_check(sid, args)
        if sid and cmd in SOFT_CMDS:
            soft = self.b.show(sid)["subject"]["dirty"]["soft"]
            if soft and not body.get("ack_soft"):
                raise ApiError(409, "Something earlier changed. Check these pictures still fit before making more.", soft=soft)
            if soft:
                self.b.clear_soft(sid)
        inner = self.b.body_for(cmd, sid, args)
        spec = self.b.commands[cmd]
        family = None

        def run(job: Job) -> dict:
            try:
                if adjusted:
                    keys = [k for k in ("prompt", "negative") if adjusted.get(k)] + sorted((adjusted.get("settings") or {}).keys())
                    job.emit("log", "Using your adjusted settings: " + ", ".join(keys))
                result = inner(job)
                if adjusted and isinstance(result, dict):
                    result["adjusted"] = adjusted
                return result
            finally:
                if family:
                    self.b.give_model(job.id)

        with self._start_lock:
            busy = self.jobs.busy_gpu()
            if spec["gpu"] and busy is not None:
                raise ApiError(409, f"{flow.action_labels().get(busy.cmd, busy.cmd)} is running. One model job runs at a time; try again when it finishes.", busy=busy.row())
            job = Job(cmd, sid, args, gpu=spec["gpu"], simulated=self.b.simulated)
            job.step = step
            family = self.b.take_model(cmd, job.id, args)
            try:
                job = self.jobs.start(job, run)
            except Exception:
                if family:
                    self.b.give_model(job.id)
                raise
        return job.row()
