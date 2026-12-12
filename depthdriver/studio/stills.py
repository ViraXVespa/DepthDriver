"""The stills and reviews family, split out of studio/backend.py
(#680): one subject's pictures as the studio lists them (the scan of
the scratch folders, the rows the page shows, each with its judgement
state, view and step), the check reviews written for those pictures,
the judging action that keeps or unkeeps a file, and the register
that records a job's pictures on the subject.

The methods live on StillsMixin and Backend composes it, so the
routes and the practice backend meet exactly where they always did.
ApiError and the names backend shares with the spans that remain
there (STILL_EXT, UI_KEY, normalize_view, infer_view) are imported
inside the methods that use them, the way studio/hardware.py does
it: backend imports this module at its top level, so a module-level
import back would be a cycle. The family's own extension sets and
PLACE_TOKENS, which nothing else read, moved with it; the rest (the
not-proven words, the Job record, the store's clock) come from their
true homes.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from depthdriver.core.jobs import Job
from depthdriver.core.notproven import REVIEW_NOT_PROVEN, not_proven
from depthdriver.core.store import now

MESH_EXT = {".glb"}
SOUND_EXT = {".wav", ".ogg", ".flac"}
VIDEO_EXT = {".mp4", ".webm", ".mov"}
# Where a file with no step goes: by filename token, then by view. None leaves it for the user to place.
PLACE_TOKENS = (
    (("tpose", "body"), ("body", "model")),
    (("model", "mesh"), ("model", "body")),
    (("portrait", "bust"), ("portrait",)),
    (("anim", "clip", "walk", "idle", "atk", "spc"), ("animation",)),
    (("icon", "skin", "overlay"), ("skin", "art")),
    (("tile", "art", "design", "sheet"), ("art", "description", "overview")),
)


class StillsMixin:
    """The stills and reviews surface of the studio backend, held as
    a mixin so backend.py stays the one façade (Backend, ApiError,
    NotWired) while this surface's methods live in their own module,
    unchanged."""

    def _scan(self, subject_id: str) -> list[Path]:
        from depthdriver.studio.backend import STILL_EXT
        out = []
        for folder in ("gen", "review", "ref/" + subject_id):
            base = self.wip() / folder
            if not base.is_dir():
                continue
            for p in base.iterdir():
                if p.is_file() and p.suffix.lower() in STILL_EXT | MESH_EXT | SOUND_EXT | VIDEO_EXT and not self.hidden(p.name):
                    if folder.startswith("ref/") or p.name.startswith((subject_id + "-", subject_id + "_")):
                        out.append(p)
        return out

    def auto_step(self, type_id: str, path: str, kind: str, view: str | None) -> str | None:
        have = self.game.steps(type_id)
        toks = set(re.split(r"[-_.]+", Path(path).stem.lower()))
        if kind == "mesh":
            toks.add("mesh")
        for keys, targets in PLACE_TOKENS:
            if toks & set(keys):
                hit = next((t for t in targets if t in have), None)
                if hit:
                    return hit
        if view:
            return next((t for t in ("body", "description", "art", "overview", "model") if t in have), None)
        return None

    def stills(self, doc: dict) -> list[dict]:
        from depthdriver.studio.backend import UI_KEY, infer_view, normalize_view
        ui = doc.get(UI_KEY) or {}
        approvals = ui.get("approvals") or {}
        rows: dict[str, dict] = {}
        for row in ui.get("stills") or []:
            path = self.root / row.get("path", "")
            if row.get("path") and path.is_file() and not self.hidden(path.name):
                rows[row["path"]] = dict(row)
        for p in self._scan(doc["id"]):
            rows.setdefault(self.rel(p), {"path": self.rel(p)})
        # An approved file whose scratch copy is gone still shows, from the committed store.
        kept_of: dict[str, str] = {}
        for key, appr in approvals.items():
            kept = appr.get("kept")
            if appr.get("state") == "approved" and kept and key not in rows and (self.root / kept).is_file():
                old = next((r for r in ui.get("stills") or [] if r.get("path") == key), {})
                rows[kept] = {**old, "path": kept, "kept_from": key}
                kept_of[kept] = key
        out = []
        for rel, row in rows.items():
            p = self.root / rel
            suffix = p.suffix.lower()
            row["kind"] = "mesh" if suffix in MESH_EXT else "sound" if suffix in SOUND_EXT else "video" if suffix in VIDEO_EXT else "clip" if row.get("clip") else "still"
            row["mtime"] = p.stat().st_mtime
            row["size"] = p.stat().st_size
            appr = approvals.get(kept_of.get(rel, rel)) or {}
            row["state"] = appr.get("state", "pending")
            row["kept"] = appr.get("kept") if appr.get("state") == "approved" else None
            role = (row.get("args") or {}).get("role") if isinstance(row.get("args"), dict) else None
            row["view"] = normalize_view(appr.get("view")) or infer_view(rel, role)
            row["view_set"] = bool(normalize_view(appr.get("view")))
            row["step"] = appr.get("step") or row.get("step") or self.auto_step(doc["type"], rel, row["kind"], row["view"])
            row["simulated"] = bool(row.get("simulated"))
            out.append(row)
        by_path = {r["path"]: r for r in out}
        for row in out:
            if not row["view"] and row.get("cmd") in ("normal-map", "material-maps"):
                # A normal map (and each of its material-map companions) is made
                # from one picture and belongs to that picture's view — its own
                # file name carries no view, so without this the picture page
                # demands a label it has already.
                source = by_path.get((row.get("args") or {}).get("image"))
                if source is not None and source.get("view"):
                    row["view"] = source["view"]
        out.sort(key=lambda r: -r["mtime"])
        return out

    def check_labels(self) -> dict[str, str]:
        """Plain-words label for every checklist id, from the game's own checklist file:
        the fix library's wording for the trait (what a good picture has) when the game
        gives one, else the checklist row's own description of the failure. Surfaces that
        show check results use these, so a raw id like `no_text` never reaches the screen."""
        checks = self.game.checks or {}
        out: dict[str, str] = {}
        for role in (checks.get("roles") or {}).values():
            if not isinstance(role, dict):
                continue
            for row in (role.get("checks") or []) + (role.get("optional") or []):
                if isinstance(row, dict) and row.get("id") and row.get("fail_if"):
                    out.setdefault(str(row["id"]), str(row["fail_if"]))
        for cid, entry in (checks.get("fix_library") or {}).items():
            add = (entry or {}).get("add") if isinstance(entry, dict) else None
            if add:
                out[str(cid)] = str(add).rstrip(".")
        return out

    def reviews(self, doc: dict) -> list[dict]:
        import json
        base = self.wip() / "review"
        labels = self.check_labels()
        out = []
        if base.is_dir():
            for p in sorted(base.glob(f"{doc['id']}*.json"), key=lambda q: -q.stat().st_mtime)[:20]:
                if self.hidden(p.name):
                    continue
                try:
                    data = json.loads(p.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if isinstance(data, dict) and isinstance(data.get("checks"), list):
                    labeled = [{**c, "label": labels[str(c["id"])]} if isinstance(c, dict)
                               and str(c.get("id") or "") in labels else c for c in data["checks"]]
                    out.append({"path": self.rel(p), "mtime": p.stat().st_mtime, "verdict": data.get("verdict"),
                                "role": data.get("role") or p.stem.split("-", 1)[-1], "checks": labeled,
                                "clauses": data.get("clauses") or {},
                                # Reviews written before notProven existed still say what
                                # the review did not prove, from the review checker's list.
                                "notProven": data.get("notProven") or not_proven(REVIEW_NOT_PROVEN),
                                "image": data.get("image"), "simulated": bool(data.get("simulated"))})
        return out

    def job_pictures(self, job: Job) -> list[dict]:
        """Pictures the job made or acted on, each with its check review if one exists.

        The pictures come from the stills the job registered (`result.added`) and,
        for jobs that act on one picture, `args.image`. The checks come from the
        review files on disk (`reviews()`), matched by picture path. Nothing is
        generated here; a picture with no review yet simply has no checks.
        """
        from depthdriver.studio.backend import ApiError, STILL_EXT
        result = job.result or {}
        paths: list[str] = []
        for row in result.get("added") or []:
            path = row.get("path") if isinstance(row, dict) else None
            if path and Path(path).suffix.lower() in STILL_EXT and path not in paths:
                paths.append(path)
        acted = (job.args or {}).get("image")
        if acted and Path(str(acted)).suffix.lower() in STILL_EXT and str(acted) not in paths:
            paths.append(str(acted))
        by_image: dict[str, dict] = {}
        states: dict[str, str] = {}
        if job.subject:
            try:
                doc = self._load(job.subject)
                by_image = {r.get("image"): r for r in self.reviews(doc)}
                # Each picture's judgement state rides along (§7.13): the
                # job screen counts what is left to judge from this, and
                # asks its question only when the count reaches none.
                states = {r.get("path"): r.get("state") for r in self.stills(doc)}
            except ApiError:
                by_image = {}
        out = []
        for path in paths:
            review = by_image.get(path) or {}
            try:
                mtime = (self.root / path).stat().st_mtime
            except OSError:
                mtime = 0
            out.append({"path": path, "mtime": mtime, "state": states.get(path) or "pending",
                        "checks": review.get("checks") or [],
                        "notProven": review.get("notProven") or [],
                        "clauses": review.get("clauses") or {}})
        return out

    def set_still_state(self, subject_id: str, body: dict) -> dict:
        from depthdriver.studio.backend import ApiError, infer_view, normalize_view
        doc = self._load(subject_id)
        rel, state = str(body.get("path") or ""), body.get("state")
        if state not in ("approved", "rejected", "pending", "hidden"):
            raise ApiError(400, "state is approved, rejected, pending or hidden")
        current = next((s for s in self.stills(doc) if s["path"] == rel), None)
        if current is None:
            raise ApiError(404, "no such still on this subject")
        step = str(body.get("step") or "") or None
        if step:
            target = self._step_row(doc, step)
            # A picture step holds every medium. A sound also belongs on the
            # step that makes its sounds (a fields step: a sounds table and
            # the sound action) — refusing that step strands a sound with
            # nowhere to be placed.
            holds = target["kind"] == "pictures" or (
                current["kind"] == "sound" and "sound" in (target.get("actions") or []))
            if not holds:
                what = "sounds" if current["kind"] == "sound" else "pictures"
                raise ApiError(400, f"{target['label']} does not hold {what}.")
            self.require_open(doc, step)
        if current.get("step"):
            self.require_open(doc, current["step"])
        has_view = "view" in body and body.get("view") not in (None, "")
        view = normalize_view(body["view"]) if has_view else None
        if has_view and view is None:
            raise ApiError(400, "view is front, side, back or other")
        ui = self._ui(doc)
        key = current.get("kept_from") or rel
        old = ui["approvals"].get(key) or {}
        entry = {"state": state, "at": now()}
        if view or old.get("view"):
            entry["view"] = view or old["view"]
        if step or old.get("step"):
            entry["step"] = step or old["step"]
        if state == "approved":
            entry["kept"] = self._keep(doc, key, old.get("kept"))
        elif old.get("kept"):
            self._unkeep(doc, old["kept"])
        ui["approvals"][key] = entry
        self.store.save(doc, propagate=False)
        return {"path": rel, "state": state, "view": entry.get("view") or infer_view(rel), "kept": entry.get("kept")}

    def kept_dir(self, doc: dict) -> Path:
        """Approved files live next to the record: subjects/<type>/<id>/ (committed; scratch is not)."""
        return self.layout.subjects / doc["type"] / doc["id"]

    def _keep(self, doc: dict, key: str, already: str | None) -> str:
        from depthdriver.studio.backend import ApiError
        src = self.root / key
        if not src.is_file():
            if already and (self.root / already).is_file():
                return already
            raise ApiError(404, "That file is gone from the scratch folder.")
        folder = self.kept_dir(doc)
        if src.resolve().parent == folder.resolve():
            return key
        dest = self.root / already if already else folder / src.name
        if not already and dest.exists():  # another file with the same name is already kept
            dest = folder / f"{src.parent.name}-{src.name}"
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        return self.rel(dest)

    def _unkeep(self, doc: dict, kept: str) -> None:
        """Un-approving removes the committed copy; only ever inside this subject's own folder."""
        path = (self.root / kept).resolve()
        folder = self.kept_dir(doc).resolve()
        if path.parent == folder and path.is_file():
            path.unlink()
            if not any(folder.iterdir()):
                folder.rmdir()

    def register(self, subject_id: str | None, paths: list[Path], job: Job, extra: dict | None = None,
                 extras: list[dict] | None = None) -> list[dict]:
        """Record stills on the subject. `extra` goes on every row; `extras` is one dict per path,
        for things that differ per picture — the seed and settings each picture was made with."""
        if not subject_id or not paths or not self.store.exists(subject_id):
            return []
        doc = self.store.load(subject_id)
        ui = self._ui(doc)
        known = {s["path"] for s in ui["stills"]}
        added = []
        for i, p in enumerate(paths):
            rel = self.rel(p)
            if rel in known or self.hidden(p.name):
                continue
            per = extras[i] if extras and i < len(extras) else {}
            row = {"path": rel, "cmd": job.cmd, "job": job.id, "args": job.args, "at": now(), "simulated": job.simulated,
                   "step": getattr(job, "step", None), **(extra or {}), **per}
            ui["stills"].append(row)
            added.append(row)
        ui["history"] = (ui["history"] + [{"job": job.id, "cmd": job.cmd, "at": now(), "status": "done"}])[-30:]
        self.store.save(doc, propagate=False)
        return added
