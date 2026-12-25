"""Walk every subject type from Start to Send to the project through the studio API, in practice mode.

Used by the unit tests (in process, no socket) and usable against any game: it reads the steps,
fields and actions from /info, so it needs no knowledge of the game's types.
"""
from __future__ import annotations

import time

STAND_IN = {"still": "x.png", "path": "w.json", "glb": "x.glb", "text": "x"}


def sample(fd: dict):
    """A value that satisfies one field."""
    kind, opts = fd["kind"], fd.get("options") or []
    if kind in ("text", "long"):
        return f"{fd['label']} sample"
    if kind == "number":
        for k in ("default", "min"):
            if fd.get(k) is not None:
                return fd[k]
        return 1
    if kind == "choice":
        return fd.get("default") or (opts[0] if opts else "x")
    if kind == "multi":
        return sorted(set(fd.get("default") or opts[:1]) | set(fd.get("must") or []))
    if kind == "subject":
        return ""
    if kind == "bool":
        return True
    if kind == "color":
        return "#a0b0c0"
    if kind == "list":
        return ["one"]
    if kind == "table":
        return [{c["key"]: sample(c) for c in fd["columns"]}]
    if kind == "group":
        return {c["key"]: sample(c) for c in fd["fields"]}
    return "x"


class Walk:
    def __init__(self, api, tag: str = "walk") -> None:
        self.api, self.tag, self.bad = api, tag, []
        self.info = self.call("GET", "/info")[1]
        self.commands = self.info["commands"]

    def call(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        return self.api.handle(method, "/api/studio" + path, body or {})

    def miss(self, msg: str) -> None:
        self.bad.append(f"{self.tag}: {msg}")

    def subject(self, sid: str) -> dict:
        return self.call("GET", f"/subjects/{sid}")[1]

    def row(self, sid: str, step: str) -> dict:
        return next(s for s in self.subject(sid)["steps"] if s["id"] == step)

    def pics(self, sid: str, step: str) -> list[dict]:
        return [s for s in self.subject(sid)["stills"] if s.get("step") == step]

    def judge(self, sid: str, path: str, state: str) -> int:
        return self.call("POST", f"/subjects/{sid}/stills", {"path": path, "state": state})[0]

    def finish(self, sid: str, step: str, want: int = 200) -> dict:
        code, out = self.call("POST", f"/subjects/{sid}/steps/{step}", {"action": "finish"})
        if code != want:
            self.miss(f"{sid} finish {step} gave {code} {out.get('error')} {out.get('missing') or ''}")
        return out

    def args(self, cmd: str) -> dict:
        out = {}
        for fd in self.commands[cmd].get("fields", []):
            if fd.get("required"):
                if fd["kind"] == "clip":
                    out[fd["name"]] = "walk"
                elif fd["kind"] == "role":
                    out[fd["name"]] = (self.info.get("roles") or ["isolated"])[0]
                else:
                    out[fd["name"]] = (fd.get("options") or [None])[0] or STAND_IN.get(fd["kind"], "x")
        return out

    def run(self, sid: str, cmd: str, step: str, args: dict | None = None, want: int = 200) -> dict:
        code, job = self.call("POST", "/jobs", {"cmd": cmd, "subject": sid, "step": step, "args": self.args(cmd) if args is None else args, "ack_soft": True})
        if code != want:
            self.miss(f"{sid} {cmd} on {step} gave {code} {job.get('error')}")
        if code != 200:
            return job
        end = time.time() + 30
        while time.time() < end:
            job = self.call("GET", f"/jobs/{job['id']}")[1]
            if job.get("status") not in ("queued", "running"):
                break
            time.sleep(0.02)
        if job.get("status") != "done":
            self.miss(f"{sid} {cmd} on {step} ended {job.get('status')} {job.get('error')}")
        return job

    def fill(self, sid: str, row: dict) -> dict:
        data = {fd["key"]: sample(fd) for fd in row["fields"]}
        code, out = self.call("POST", f"/subjects/{sid}/sections/{row['id']}", {"data": data})
        if code != 200:
            self.miss(f"{sid} save {row['id']} gave {code} {out.get('error')}")
        return data

    def make(self, sid: str, row: dict, data: dict) -> None:
        """Produce what the step needs, approve it all, finish."""
        acts, step = row["actions"], row["id"]
        if "mesh" in row["needs"]:
            self.run(sid, "smooth", step)
        elif "pictures" in row["needs"]:
            cmd = next(a for a in ("generate", "variant", "tile", "icon", "overlay") if a in acts)
            self.run(sid, cmd, step)
        if "clips" in row["needs"]:
            for clip in data.get("clips") or []:
                self.run(sid, "animate", step, {"clip": clip})
        if "panels" in row["needs"]:
            for prow in data.get("panels") or []:
                self.run(sid, "generate", step, {"panel": prow["id"], "count": 1})
            if any(prow.get("clip") for prow in data.get("panels") or []):
                # A panel whose row asks for a clip is filmed too, and the
                # step is not finished until an approved clip stands against
                # it (issue #2542): the pictures are approved first — a clip
                # starts from its panel's approved picture — then the film
                # act runs; the approve-all loop below approves the takes.
                for s in self.pics(sid, step):
                    if s["state"] == "pending":
                        self.judge(sid, s["path"], "approved")
                self.run(sid, "film", step, {})
        if "views" in row["needs"]:
            for view in data.get("views") or []:
                self.run(sid, "generate", step, {"view": view["id"]})
        for s in self.pics(sid, step):
            if s["state"] == "pending":
                self.judge(sid, s["path"], "approved")
        self.finish(sid, step)

    def through(self, sid: str) -> None:
        """Every step in order (a group's members back to front), then Send to the project."""
        rows = self.subject(sid)["steps"]
        seen: set[str] = set()
        for row in rows:
            if row["id"] in seen or row["status"] == "done":
                continue
            members = [r for r in rows if row.get("group") and r.get("group") == row["group"]] or [row]
            for m in reversed(members) if len(members) > 1 else members:
                seen.add(m["id"])
                if m["id"] == "export":
                    out = self.run(sid, "export", "export", {})
                    if self.row(sid, "export")["status"] != "done":
                        self.miss(f"{sid} export did not finish ({out.get('error')})")
                    continue
                fresh = self.row(sid, m["id"])
                data = self.fill(sid, fresh) if fresh["fields"] else {}
                self.make(sid, self.row(sid, m["id"]), data)

    def every_type(self) -> list[str]:
        made = []
        for t in self.info["types"]:
            sid = f"walk-{t}"
            code, out = self.call("POST", "/subjects", {"type": t, "name": f"Walk {t}", "id": sid})
            if code != 200:
                self.miss(f"create {t} gave {code} {out.get('error')}")
                continue
            self.through(sid)
            made.append(sid)
        return made
