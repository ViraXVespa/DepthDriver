"""The jobs family, split out of studio/backend.py (#680): the
checks a studio command passes before a job is queued (the precheck
and the body, mesh and export gates), and the dispatch that hands
each command its job body. The bodies themselves (the per-command
runners further down backend.py) stay where they live; this module
holds only the span the jobs banner held. Not the job store either:
depthdriver/core/jobs.py is the queue and the Job record, a
different thing that happens to share the name.

The methods live on JobsMixin and Backend composes it, so the
routes and the practice backend meet exactly where they always did.
ApiError and NotWired are imported inside the methods that use
them, the way studio/hardware.py does it: backend imports this
module at its top level, so a module-level import back would be a
cycle. The same goes for backend's own module-level helpers
(normalize_view, infer_view, mesh_layout), which stay backend's,
shared with the stills and tiles spans that remain there. The
family's other names (flow, now) come from their true homes.
"""

from __future__ import annotations

from depthdriver import flow
from depthdriver.core import pictures as picreg
from depthdriver.grammar import now


class JobsMixin:
    """The jobs surface of the studio backend, held as a mixin so
    backend.py stays the one façade (Backend, ApiError, NotWired)
    while this surface's methods live in their own module,
    unchanged."""

    def precheck(self, cmd: str, subject_id: str | None, args: dict) -> None:
        from depthdriver.studio.backend import ApiError
        spec = self.commands.get(cmd)
        if spec is None:
            raise ApiError(400, f"unknown command {cmd}")
        if spec["subject"] == "required" and not subject_id:
            raise ApiError(400, f"{cmd} needs a subject")
        if self.game.protected(subject_id, cmd):
            raise ApiError(403, f"{flow.action_labels().get(cmd, cmd)} does not run on this subject from the studio.")
        if subject_id:
            self._load(subject_id)
        for f in spec["fields"]:
            if f["required"] and args.get(f["name"]) in (None, "", []):
                raise ApiError(400, f"{f['label']} is required")
        if cmd == "proportion" and not (args.get("image") or args.get("glb")):
            raise ApiError(400, "proportion needs a still or a mesh")
        if cmd == "correct" and not (args.get("from") or args.get("image")):
            raise ApiError(400, "correct needs a review or a still")

    def clear_soft(self, subject_id: str) -> None:
        self.store.clear_flag(subject_id, kind="soft", all_soft=True)

    def _still_view(self, row: dict) -> str | None:
        from depthdriver.studio.backend import infer_view, normalize_view
        args = row.get("args") if isinstance(row.get("args"), dict) else {}
        return normalize_view(row.get("view")) or infer_view(row.get("path") or "", (args or {}).get("role"))

    def _missing_front(self, stills: list[dict]) -> list[str]:
        for row in stills:
            if row.get("kind") == "still" and row.get("state") == "approved" and self._still_view(row) == "front":
                return []
        return ["front"]

    def _missing_mesh(self, stills: list[dict]) -> list[str]:
        for row in stills:
            if row.get("kind") == "mesh" and row.get("state") == "approved":
                return []
        return ["mesh"]

    def gates(self, doc: dict, stills: list[dict] | None = None) -> dict:
        stills = stills if stills is not None else self.stills(doc)
        front = self._missing_front(stills)
        mesh = self._missing_mesh(stills)
        open_steps = [s["label"] for s in flow.states(self.game, doc, stills, pictures=picreg)
                      if s["id"] != "export" and s["status"] != "done" and not s.get("bypassed")]
        return {"body": {"ok": not front, "needed": ["front"], "missing": front},
                "mesh": {"ok": not mesh, "needed": ["mesh"], "missing": mesh},
                "export": {"ok": not open_steps, "missing": open_steps}}

    def _require_body_pictures(self, subject_id: str, args: dict) -> None:
        from depthdriver.studio.backend import ApiError, mesh_layout
        try:
            spec = mesh_layout(args.get("mesh"))
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        if spec["views"] == ("front",):
            missing = self._missing_front(self.stills(self._load(subject_id)))
            if missing:
                raise ApiError(409, "Approve a front picture first.", gate="approvals", needed=["front"], missing=missing, cmd="body")
            return
        missing = [slot for slot in spec["views"] if not str(args.get(slot) or "").strip()]
        if missing:
            raise ApiError(409, f"{spec['label']} needs {', '.join(missing)}.", gate="views", needed=list(spec["views"]), missing=missing, cmd="body")

    def mark_exported(self, subject_id: str) -> None:
        doc = self._load(subject_id)
        self._ui(doc)["steps"].setdefault("export", {})["done_at"] = now()
        self.store.save(doc, propagate=False)

    def export_check(self, subject_id: str, args: dict) -> None:
        from depthdriver.studio.backend import ApiError
        doc = self._load(subject_id)
        if doc["dirty"]["hard"] and not args.get("bypass"):
            raise ApiError(409, "Something needs a redo. Redo it, or send anyway.", hard=doc["dirty"]["hard"])
        open_steps = [s["label"] for s in self.step_states(doc)
                      if s["id"] != "export" and s["status"] != "done" and not s.get("bypassed")]
        if open_steps:
            raise ApiError(409, "Approve every step before sending to the project. Still open: " + ", ".join(open_steps) + ".",
                           gate="steps", missing=open_steps, cmd="export")

    def body_for(self, cmd: str, subject_id: str | None, args: dict):
        from depthdriver.studio.backend import NotWired
        if cmd == "export":
            return lambda job: self._export(job, subject_id, args)
        if cmd == "pixel":
            return lambda job: self._pixel(job, subject_id, args)
        if cmd == "palette-snap":
            return lambda job: self._palette_snap(job, subject_id, args)
        if cmd == "normal-map":
            return lambda job: self._normal_map(job, subject_id, args)
        if cmd == "material-maps":
            return lambda job: self._material_maps(job, subject_id, args)
        if cmd == "unfake":
            return lambda job: self._unfake(job, subject_id, args)
        if cmd == "majority-vote":
            return lambda job: self._majority_vote(job, subject_id, args)
        if cmd == "lone-cleanup":
            return lambda job: self._lone_cleanup(job, subject_id, args)
        if cmd == "outline":
            return lambda job: self._outline(job, subject_id, args)
        if cmd == "shade-steps":
            return lambda job: self._shade_steps(job, subject_id, args)
        if cmd == "frame":
            return lambda job: self._frame(job, subject_id, args)
        if cmd == "ingest":
            return lambda job: self._ingest(job, subject_id, args)
        if cmd in ("generate", "variant", "icon"):
            return lambda job: self._picture(job, subject_id, args)
        if cmd == "composite":
            return lambda job: self._composite(job, subject_id, args)
        if cmd == "mesh":
            return lambda job: self._mesh(job, subject_id, args)
        if cmd == "proportion":
            return lambda job: self._proportion(job, subject_id, args)
        if cmd == "review":
            return lambda job: self._review(job, subject_id, args)
        if cmd == "correct":
            return lambda job: self._correct(job, subject_id, args)
        if cmd == "tune":
            return lambda job: self._tune(job, subject_id, args)
        if cmd == "reference":
            return lambda job: self._reference(job, subject_id, args)
        if cmd == "tile":
            return lambda job: self._tile(job, subject_id, args)
        if cmd == "wang":
            return lambda job: self._wang(job, subject_id, args)
        if cmd == "guide-redraw":
            return lambda job: self._guide_redraw(job, subject_id, args)
        if cmd == "animate":
            return lambda job: self._animate(job, subject_id, args)
        if cmd == "flatanim":
            return lambda job: self._flatanim(job, subject_id, args)
        if cmd == "i2v":
            return lambda job: self._i2v(job, subject_id, args)
        if cmd == "film":
            return lambda job: self._film(job, subject_id, args)
        if cmd == "overlay":
            return lambda job: self._overlay(job, subject_id, args)
        if cmd == "body":
            return lambda job: self._body(job, subject_id, args)
        if cmd == "edit":
            return lambda job: self._edit(job, subject_id, args)
        if cmd == "smooth":
            return lambda job: self._smooth(job, subject_id, args)
        if cmd == "turnaround":
            return lambda job: self._turnaround(job, subject_id, args)
        if cmd == "keyframes":
            return lambda job: self._keyframes(job, subject_id, args)
        if cmd == "rig":
            return lambda job: self._rig(job, subject_id, args)
        if cmd == "cutout":
            return lambda job: self._cutout(job, subject_id, args)
        if cmd == "sheet":
            return lambda job: self._sheet(job, subject_id, args)
        if cmd == "sound":
            return lambda job: self._sound(job, subject_id, args)
        if cmd == "preview":
            return lambda job: self._preview(job, subject_id, args)
        if cmd == "preview-run":
            return lambda job: self._preview_run(job, subject_id, args)
        raise NotWired(f"action:{cmd}", f"{flow.action_labels().get(cmd, cmd)} is not set up yet.")
