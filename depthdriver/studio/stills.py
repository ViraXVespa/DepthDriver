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

import contextlib
import re
import shutil
from pathlib import Path

from depthdriver.core.jobs import Job
from depthdriver.core.notproven import REVIEW_NOT_PROVEN, not_proven
from depthdriver.grammar import now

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

    def _name_owner(self, name: str, subject_ids: list[str]) -> str | None:
        """The subject a scratch file's name settles on, for the files
        no registry entry covers: the longest subject id the name
        carries as its first segment (`<id>-...` or `<id>_...`). A name
        that continues a longer existing id belongs to that id, never
        to its prefix — `mara-vell-front.png` is mara-vell's, though it
        starts with `mara-` (#1953)."""
        best = None
        for sid in subject_ids:
            if name.startswith((sid + "-", sid + "_")) and (best is None or len(sid) > len(best)):
                best = sid
        return best

    @contextlib.contextmanager
    def _one_scan(self):
        """One picture scan shared by every stills read inside the
        block (#1961): the scratch folders are listed once and
        bucketed by owner, and the registry's owners are read in one
        pass over the store, so a page that reads every subject's
        stills costs one scan instead of one per subject. Outside the
        block every read scans for itself, exactly as before; a nested
        block rides the outer one's scan. The memo holds reads only —
        nothing inside a block writes the store or the folders — so a
        memo shared or dropped early under concurrent requests can
        cost time, never a different answer."""
        if getattr(self, "_scan_memo", None) is not None:
            yield
            return
        self._scan_memo = {"buckets": None, "owners": None}
        try:
            yield
        finally:
            self._scan_memo = None

    def _scan_buckets(self) -> dict[str, list[Path]]:
        """Every scratch picture, bucketed by the subject it belongs
        to, from one listing of each folder (#1961): a gen/review file
        settles on the longest subject id it carries as its first
        segment — the rule `_name_owner` reads one file at a time,
        taken here from the name's own `-`/`_` boundaries so a file
        costs its boundaries, not the whole subject list — and a ref
        file belongs to the subject whose folder holds it. Each
        subject's bucket keeps the standing scan's order: gen files,
        then review files, then its ref files, each in folder order."""
        from depthdriver.studio.backend import STILL_EXT
        exts = STILL_EXT | MESH_EXT | SOUND_EXT | VIDEO_EXT
        ids = {row["id"] for row in self.store.list_subjects()}
        buckets: dict[str, list[Path]] = {}
        for folder in ("gen", "review"):
            base = self.wip() / folder
            if not base.is_dir():
                continue
            for p in base.iterdir():
                if not (p.is_file() and p.suffix.lower() in exts and not self.hidden(p.name)):
                    continue
                owner = None
                for i, ch in enumerate(p.name):
                    if ch in "-_" and p.name[:i] in ids:
                        owner = p.name[:i]  # boundaries grow, so the last hit is the longest id
                if owner is not None:
                    buckets.setdefault(owner, []).append(p)
        ref = self.wip() / "ref"
        if ref.is_dir():
            for sub in ref.iterdir():
                if not sub.is_dir():
                    continue
                for p in sub.iterdir():
                    if p.is_file() and p.suffix.lower() in exts and not self.hidden(p.name):
                        buckets.setdefault(sub.name, []).append(p)
        return buckets

    def _owners_map(self) -> dict[str, str]:
        """Every registered picture's owner, read in one pass over
        the store (#1961): the first subject in list order whose
        registry holds the file, by its registered file or its kept
        copy — `find_by_file`'s rule, answered for every file at
        once instead of one subject-search per candidate list."""
        from depthdriver.core import pictures as picreg
        out: dict[str, str] = {}
        for row in self.store.list_subjects():
            sid = row["id"]
            try:
                doc = self.store.load(sid)
            except ValueError:
                continue
            for entry in picreg.registry(doc).values():
                if not isinstance(entry, dict):
                    continue
                for key in ("file", "kept"):
                    if entry.get(key):
                        out.setdefault(str(entry[key]), sid)
        return out

    def _picture_owners(self, rels: list[str]) -> dict[str, str]:
        """Which subject's picture registry holds each of these files,
        in one pass over the store. Registration is the record of who
        a picture was made for (#1951), so it outranks any reading of
        a file's name: a file registered to one subject is never
        another's candidate, however it is named (#1953)."""
        memo = getattr(self, "_scan_memo", None)
        if memo is not None:
            if memo["owners"] is None:
                memo["owners"] = self._owners_map()
            owners = memo["owners"]
            return {rel: owners[rel] for rel in rels if rel in owners}
        from depthdriver.core import pictures as picreg
        wanted = set(rels)
        out: dict[str, str] = {}
        for row in self.store.list_subjects():
            if not wanted:
                break
            sid = row["id"]
            try:
                doc = self.store.load(sid)
            except ValueError:
                continue
            for rel in list(wanted):
                if picreg.find_by_file(doc, rel) is not None:
                    out[rel] = sid
                    wanted.discard(rel)
        return out

    def _picture_owner(self, rel: str) -> str | None:
        return self._picture_owners([rel]).get(rel)

    def _scan(self, subject_id: str) -> list[Path]:
        memo = getattr(self, "_scan_memo", None)
        if memo is not None:
            if memo["buckets"] is None:
                memo["buckets"] = self._scan_buckets()
            return list(memo["buckets"].get(subject_id, ()))
        from depthdriver.studio.backend import STILL_EXT
        ids = [row["id"] for row in self.store.list_subjects()]
        out = []
        for folder in ("gen", "review", "ref/" + subject_id):
            base = self.wip() / folder
            if not base.is_dir():
                continue
            for p in base.iterdir():
                if p.is_file() and p.suffix.lower() in STILL_EXT | MESH_EXT | SOUND_EXT | VIDEO_EXT and not self.hidden(p.name):
                    if folder.startswith("ref/") or self._name_owner(p.name, ids) == subject_id:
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
        """The subject's pictures as the page lists them, from the one
        registry (#1951): each registered picture with its standing,
        plus the scratch scan's unregistered files as candidates — the
        scan is a candidate list now, not a registry of its own."""
        from depthdriver.core import pictures as picreg
        from depthdriver.studio.backend import infer_view, normalize_view
        rows: dict[str, dict] = {}
        registered: set[str] = set()
        for entry in picreg.registry(doc).values():
            if not isinstance(entry, dict) or not entry.get("file"):
                continue
            rel = str(entry["file"])
            registered.add(rel)
            if entry.get("kept"):
                registered.add(str(entry["kept"]))
            row = {k: v for k, v in entry.items() if k not in ("file", "subject")}
            if (self.root / rel).is_file() and not self.hidden(Path(rel).name):
                row["path"] = rel
                rows[rel] = row
            elif entry.get("state") == "approved" and entry.get("kept") \
                    and (self.root / str(entry["kept"])).is_file() \
                    and not self.hidden(Path(str(entry["kept"])).name):
                # An approved file whose scratch copy is gone still shows,
                # from the committed store.
                row["path"] = str(entry["kept"])
                row["kept_from"] = rel
                rows[str(entry["kept"])] = row
        candidates = [self.rel(p) for p in self._scan(doc["id"])]
        candidates = [rel for rel in candidates if rel not in registered]
        if candidates:
            owners = self._picture_owners(candidates)
            for rel in candidates:
                owner = owners.get(rel)
                if owner is not None and owner != doc["id"]:
                    # Registered to another subject: it is that
                    # subject's picture, never this one's candidate,
                    # however the file is named (#1953).
                    continue
                rows.setdefault(rel, {"path": rel})
        out = []
        for rel, row in rows.items():
            p = self.root / rel
            suffix = p.suffix.lower()
            row["kind"] = "mesh" if suffix in MESH_EXT else "sound" if suffix in SOUND_EXT else "video" if suffix in VIDEO_EXT else "clip" if row.get("clip") else "still"
            row["mtime"] = p.stat().st_mtime
            row["size"] = p.stat().st_size
            row["state"] = row.get("state") or "pending"
            row["kept"] = row.get("kept") if row["state"] == "approved" else None
            role = (row.get("args") or {}).get("role") if isinstance(row.get("args"), dict) else None
            own_view = row.get("view")
            row["view"] = normalize_view(own_view) or infer_view(rel, role)
            row["view_set"] = bool(normalize_view(own_view))
            row["step"] = row.get("step") or self.auto_step(doc["type"], rel, row["kind"], row["view"])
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
        """Plain-words label for every checklist id, from the project's own checklist file:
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

    def set_still_state(self, subject_id: str, body: dict, by: str | None = None) -> dict:
        from depthdriver.core import pictures as picreg
        from depthdriver.studio.backend import ApiError, infer_view, normalize_view, who
        doc = self._load(subject_id)
        rel, state = str(body.get("path") or ""), body.get("state")
        if state not in picreg.STATES:
            raise ApiError(400, "state is approved, rejected, pending or hidden")
        owner = subject_id if picreg.find_by_file(doc, rel) is not None \
            else self._picture_owner(rel)
        if owner is not None and owner != subject_id:
            # A picture is judged on the subject it was made for; the
            # registry names that subject, and no reading of the file's
            # name moves it (#1953).
            raise ApiError(400, f"that picture belongs to {owner}, not to {subject_id}")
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
        key = current.get("kept_from") or rel
        entry = picreg.find_by_file(doc, key)
        if entry is None:
            # A file the scan found can be judged before it is registered;
            # judging it registers it, the way an approval used to stand
            # for a file that was never registered.
            entry = picreg.add_picture(doc, {"file": key})
        old_kept = entry.get("kept")
        if state == "approved":
            kept = self._keep(doc, key, old_kept)
        elif old_kept:
            self._unkeep(doc, old_kept)
            kept = None
        else:
            kept = old_kept
        picreg.judge(doc, entry, state,
                     view=view if has_view else entry.get("view"),
                     step=step or entry.get("step"),
                     kept=kept, by=by or who())
        self.store.save(doc, propagate=False)
        return {"path": rel, "state": state, "view": entry.get("view") or infer_view(rel),
                "kept": entry.get("kept") if state == "approved" else None,
                "state_by": entry.get("state_by")}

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
        """Record a job's pictures on the subject, in the picture registry
        (#1951). `extra` goes on every entry; `extras` is one dict per path,
        for things that differ per picture — the seed and settings each
        picture was made with. The returned rows are the new entries in
        the presentation shape the job record has always carried."""
        from depthdriver.core import pictures as picreg
        if not subject_id or not paths or not self.store.exists(subject_id):
            return []
        doc = self.store.load(subject_id)
        added = []
        for i, p in enumerate(paths):
            rel = self.rel(p)
            if picreg.find_by_file(doc, rel) is not None or self.hidden(p.name):
                continue
            per = extras[i] if extras and i < len(extras) else {}
            entry = picreg.add_picture(doc, {"file": rel, "cmd": job.cmd, "job": job.id,
                                             "args": job.args, "at": now(),
                                             "simulated": job.simulated,
                                             "step": getattr(job, "step", None),
                                             **(extra or {}), **per})
            row = {k: v for k, v in entry.items() if k not in ("file", "subject")}
            row["path"] = rel
            added.append(row)
        ui = self._ui(doc)
        ui["history"] = (ui["history"] + [{"job": job.id, "cmd": job.cmd, "at": now(), "status": "done"}])[-30:]
        self.store.save(doc, propagate=False)
        return added
