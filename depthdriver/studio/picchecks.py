"""The picture checks family, split out of studio/backend.py (#680):
the M4 job bodies and the machinery they share — the review driver
(the asker, the prepared views, the review itself and its verdict
file), the correct / tune / reference actions that answer a check,
the body build and its result, and the picture-making jobs the
checks gate (edit, smooth, turnaround, keyframes, rig, sheet,
sound, the previews, animate / flatanim / i2v, cutout, overlay,
export), with the model-slot hold the GPU jobs share.

The methods live on PictureChecksMixin and Backend composes it,
so the routes and the practice backend meet exactly where they
always did. ApiError is imported inside the methods that raise
it, the way studio/hardware.py does it: backend imports this
module at its top level, so a module-level import back would be
a cycle. Two names that stay backend's are read the same way:
MAX_UPLOAD, the upload limit other surfaces share, inside
_fetch_reference; and mesh_layout, which sim.py imports from
backend, inside _body (the way jobs.py reads it). The refine
routes (REFINERS), the flatanim sentence helpers and
patch_workflow_prompt moved with the family — nothing else in
the tree read them. The clip-name rule (_CLIP_NAME) sat inside
this span and moved with it onto the mixin: Backend composes
the mixin, so it resolves through self on Backend and on
SimBackend, its subclass, exactly as before — the tiles
module's read rides the same self. The rest (the Job record
and its Cancelled, the Path, json, re, the catalog and the
comfy workflows module) come from their true homes.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from depthdriver.comfy import workflows as comfy_workflows
from depthdriver import shipcatalog as catalog
from depthdriver.jobs import Cancelled, Job


def _as_sentence(text: str) -> str:
    """One prompt part as a whole sentence: the words exactly as written, with a
    full stop added only when they carry no terminal punctuation of their own —
    never a second mark spliced after theirs (\"sparks.\" + \", drawn as\" gave
    \"sparks., drawn as\", issue #609)."""
    text = " ".join(str(text or "").split())
    return text if not text or text[-1] in ".!?" else text + "."


def _flatanim_body(description: str, count: int, loop: bool) -> str:
    """The flatanim ask as whole sentences, in order: the subject's look, once and
    with its punctuation intact, then the strip boilerplate, then the loop
    sentence when the clip loops. With no look the boilerplate stands alone."""
    parts = [_as_sentence(description)] if str(description or "").strip() else []
    parts.append(_as_sentence(
        f"Drawn as one horizontal strip of {count} animation frames of the same subject, "
        "side by side in order, evenly spaced, the subject the same size and in the same "
        "position in every frame, plain background"))
    if loop:
        parts.append("The last frame is identical to the first frame, so the strip loops.")
    return " ".join(parts)


# The refine routes the edit action picks from: the form's short name to the catalog workflow.
REFINERS = {"hi3d": "hi3d-int8", "direct3d": "direct3d-v3-1536"}


def patch_workflow_prompt(ui: dict, plan: dict) -> bool:
    """Patch a saved workflow's DD:prompt / DD:negative text with a correction plan, in place.

    The text goes where a run would fill it: every node that takes the
    DD:prompt (or DD:negative) input, in every widget that input maps to
    in the node's dd_inputs (``text`` when a titled node names none). One
    node may carry both texts, and an encoder may take the negative in
    two widgets — all of them are patched, so the patched workflow says
    the same thing everywhere the filler would write it. False when no
    node takes either input — there is nothing to patch."""
    from depthdriver.drivers.review import patch_prompt

    spots: dict[str, list[tuple[dict, int]]] = {"DD:prompt": [], "DD:negative": []}
    for node in ui.get("nodes") or []:
        wanted: dict[str, list[str]] = {}
        for key, widgets in ((node.get("properties") or {}).get("dd_inputs") or {}).items():
            if str(key) in spots:
                wanted[str(key)] = [widgets] if isinstance(widgets, str) else [str(w) for w in widgets]
        title = str(node.get("title") or "")
        if title in spots and title not in wanted:
            wanted[title] = ["text"]
        if not wanted:
            continue
        try:
            names = comfy_workflows.widget_names(node)
        except comfy_workflows.WorkflowError:
            continue
        values = node.get("widgets_values") or []
        for key, widgets in wanted.items():
            for widget in widgets:
                if widget in names and names.index(widget) < len(values):
                    spots[key].append((node, names.index(widget)))
    if not spots["DD:prompt"] and not spots["DD:negative"]:
        return False

    def _current(places: list[tuple[dict, int]]) -> str:
        if not places:
            return ""
        node, idx = places[0]
        return str((node.get("widgets_values") or [])[idx])

    new_prompt, new_negative = patch_prompt(_current(spots["DD:prompt"]), _current(spots["DD:negative"]),
                                            plan.get("adds") or [], plan.get("negatives") or [])
    for key, text in (("DD:prompt", new_prompt), ("DD:negative", new_negative)):
        for node, idx in spots[key]:
            node["widgets_values"][idx] = text
    return True


class PictureChecksMixin:
    """The picture checks surface of the studio backend, held as
    a mixin so backend.py stays the one façade (Backend,
    ApiError, NotWired) while this surface's methods live in
    their own module, unchanged."""

    def _asker(self, job: Job, workflow: str | None = None, key: str = "checks"):
        """The review driver over this backend's ComfyUI client. The job's cancel flag rides
        into every wait, so a cancel interrupts the run at the server (as with _picture).
        `key` is the reply extraction the asker applies: "checks" for checklist replies,
        "" for a raw reply (the reference describe reads the whole text)."""
        from depthdriver.drivers import review as vision

        return vision.comfy_asker(self.game, client=self.comfy_client, workflow=workflow or None, key=key,
                                  cancelled=lambda: job.cancel_requested)

    def _review_views(self, job: Job, image: Path, role: str, type_id: str | None, folder: Path) -> list[Path]:
        """The prepared views a check sends beside the picture: the role's or recipe's prepare
        filters, made by the ops chains and saved in the review's folder. A broken prepare
        list is logged and skipped — it must not sink the check itself."""
        from PIL import Image

        from depthdriver.ops import chains

        with Image.open(image) as im:
            picture = im.convert("RGBA")
            picture.load()
        try:
            packed = chains.prepare_for_review(self.game, [picture], role=role, type_id=type_id, step=job.step)
        except Exception as exc:
            job.emit("log", f"review: prepare views skipped ({exc})")
            return []
        out: list[Path] = []
        folder.mkdir(parents=True, exist_ok=True)
        for i, view in enumerate(packed.get("views") or []):
            dest = folder / f"{image.stem}-{view.name}-{i}.png"
            view.image.save(dest)
            out.append(dest)
        return out

    def _run_review(self, job: Job, src: Path, role: str, workflow: str | None = None,
                    type_id: str | None = None, folder: Path | None = None) -> dict:
        """One real review of a picture through the vision driver (prepare views, region crops
        in the review folder). A server cancel becomes the job system's Cancelled."""
        from depthdriver.studio.backend import ApiError
        from depthdriver.comfy.client import ComfyCancelled
        from depthdriver.drivers import review as vision

        folder = folder or (self.wip() / "review" / f"{src.stem}-views")
        views = self._review_views(job, src, role, type_id, folder)
        try:
            return vision.review_image(self.game.checks, src, role, self._asker(job, workflow),
                                       views=views, folder=folder,
                                       log=lambda msg: job.emit("log", msg))
        except ComfyCancelled:
            raise Cancelled() from None
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None

    def _write_review(self, image: str, role: str, doc: dict) -> Path:
        """The review file the subject page and the job view read, in the practice layout."""
        dest = self.wip() / "review" / f"{Path(image).stem}-{role}.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps({**doc, "role": role, "image": image}, indent=2) + "\n", encoding="utf-8")
        return dest

    def _review(self, job: Job, subject_id: str, args: dict) -> dict:
        """Check a picture against a checklist role with the vision model. A check makes no picture."""
        from depthdriver.studio.backend import ApiError
        job.emit("stage", "Checking the picture", 30)
        if not args.get("image"):
            raise ApiError(400, "pick a picture to check first")
        src = self.resolve_file(str(args["image"]))
        role = str(args.get("role") or "")
        doc = self._load(subject_id) if subject_id else None
        reviewed = self._run_review(job, src, role, args.get("workflow") or None,
                                    type_id=doc["type"] if doc else None)
        job.check_cancel()  # a cancel asked during the asks keeps the review unwritten
        path = self._write_review(self.rel(src), role, reviewed)
        job.emit("log", f"review {src.name}: {reviewed['verdict']} failed={','.join(reviewed['failed']) or 'none'}")
        return {"ok": reviewed["verdict"] == "pass", "verdict": reviewed["verdict"],
                "failed": reviewed["failed"], "review": self.rel(path)}

    def _correct(self, job: Job, subject_id: str, args: dict) -> dict:
        """Turn what a check missed into prompt changes, patched into a copy of the still workflow.

        Reads the review it is given (`from`), or runs one on the still first. Makes no picture:
        the patched workflow is the result, ready for the next generation to use."""
        from depthdriver.studio.backend import ApiError
        from depthdriver.drivers import review as vision

        job.emit("stage", "Reading the review", 20)
        reviewed = None
        if args.get("from"):
            try:
                reviewed = json.loads(self.resolve_file(str(args["from"])).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                raise ApiError(400, "that review file cannot be read") from None
            if not isinstance(reviewed, dict) or not isinstance(reviewed.get("failed"), list):
                raise ApiError(400, "that file is not a review")
        role = str(args.get("role") or (reviewed or {}).get("role") or "")
        if not role:
            raise ApiError(400, "correct needs a checklist role")
        if reviewed is None:
            if not args.get("image"):
                raise ApiError(400, "correct needs a review or a still")
            src = self.resolve_file(str(args["image"]))
            doc = self._load(subject_id) if subject_id else None
            reviewed = self._run_review(job, src, role, args.get("workflow") or None,
                                        type_id=doc["type"] if doc else None)
            self._write_review(self.rel(src), role, reviewed)
        try:
            spec = vision.role_spec(self.game.checks, role)
            plan = vision.correction_plan(self.game.checks, spec, [str(f) for f in reviewed["failed"]],
                                          clauses=reviewed.get("clauses"))
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        if plan["action"] != "prompt":
            job.emit("log", f"correct: {plan['action']} — no prompt change to write")
            return {"ok": plan["action"] == "pass", "action": plan["action"], "failed": plan["failed"],
                    **({"unfixed": plan["unfixed"]} if "unfixed" in plan else {})}
        if not args.get("workflow"):
            raise ApiError(400, "correct needs the still workflow to patch")
        job.emit("stage", "Patching the workflow prompt", 70)
        path = self.resolve_file(str(args["workflow"]))
        try:
            ui = comfy_workflows.load(path)
        except comfy_workflows.WorkflowError as exc:
            raise ApiError(400, str(exc)) from None
        if not patch_workflow_prompt(ui, plan):
            raise ApiError(400, "that workflow has no DD:prompt or DD:negative to patch")
        out = Path(str(args["out"])) if args.get("out") else self.wip() / "gen" / f"{path.stem}-corrected.json"
        if not out.is_absolute():
            out = self.root / out
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(ui, indent=2) + "\n", encoding="utf-8")
        job.emit("log", f"correct: patched {path.name} -> {out.name}")
        return {"ok": True, "action": "prompt", "failed": plan["failed"], "out": self.rel(out)}

    def _tune_seed(self, subject_id: str | None, args: dict, step: str) -> int | None:
        """The seed a tune re-runs from: the seed recorded on the still being tuned, else the
        step's saved seed. None when neither exists (the editor then starts from its own)."""
        if subject_id and args.get("image"):
            for s in self.stills(self._load(subject_id)):
                if s["path"] == args["image"] and isinstance(s.get("seed"), int):
                    return s["seed"]
        if subject_id:
            saved = (self.overrides_for(subject_id, step).get("settings") or {}).get("seed")
            if saved is not None:
                return int(saved)
        return None

    def _tune(self, job: Job, subject_id: str, args: dict) -> dict:
        """Auto-tune: review a still and edit it until the checklist passes, a fix is unknown,
        or the turn limit hits. Every turn's picture is kept and registered, and each turn is
        compared with the starting picture's silhouette (source match)."""
        from depthdriver.studio.backend import ApiError
        from depthdriver.comfy.client import ComfyCancelled
        from depthdriver.drivers import proportion, tune as tune_driver

        if not args.get("image"):
            raise ApiError(400, "pick a picture to tune first")
        src = self.resolve_file(str(args["image"]))
        role = str(args.get("role") or "")
        try:
            turns = max(1, int(args.get("turns") or tune_driver.DEFAULT_TURNS))
        except (TypeError, ValueError):
            raise ApiError(400, "How many tries must be a whole number") from None
        doc = self._load(subject_id) if subject_id else None
        step = job.step or ""
        panel = self._panel_of(doc, str(args["image"])) if doc else None
        layer = self._panel_layer_of(doc, str(args["image"])) if doc else None
        seed = self._tune_seed(subject_id, args, step)
        gates = self._measure_gates(subject_id, step) if subject_id else None
        ask = self._asker(job, args.get("workflow") or None)
        dest = self.wip() / "tune" / f"{subject_id or 'still'}-{src.stem}-{job.id[:6]}"
        calls = {"n": 0}

        def review(path: Path) -> dict:
            reviewed = self._run_review(job, Path(path), role, args.get("workflow") or None,
                                        type_id=doc["type"] if doc else None, folder=dest / "views")
            if gates is not None:
                try:
                    measure = proportion.measure_image(Path(path), gates,
                                                       view=proportion.still_view(
                                                           (self.game.checks.get("roles") or {}).get(role)))
                    reviewed = proportion.merge_review(reviewed, measure)
                except (OSError, ValueError):
                    pass  # an unmeasurable still is judged by the vision pass alone
            turn = calls["n"]
            calls["n"] += 1
            name = f"{subject_id or 'tune'}-{src.stem}-turn{turn}-{role}.json"
            file = self.wip() / "review" / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(json.dumps({**reviewed, "role": role, "image": self.rel(Path(path))},
                                       indent=2) + "\n", encoding="utf-8")
            return reviewed

        editor = tune_driver.comfy_editor(self.game, type_id=doc["type"] if doc else "", step=step,
                                          subject=subject_id, seed=seed if seed is not None else 1,
                                          workflow=args.get("workflow") or None, client=self.comfy_client,
                                          cancelled=lambda: job.cancel_requested)
        try:
            report = tune_driver.run_tune(self.game.checks, src, role, dest, review, editor,
                                          turns=turns, seed=seed, source=src,
                                          cancelled=lambda: job.cancel_requested)
        except ComfyCancelled:
            raise Cancelled() from None
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        job.check_cancel()
        made = [dest / step_row["image"] for step_row in report["steps"]
                if step_row["turn"] > 0 and (dest / step_row["image"]).is_file()]
        match = [line for step_row in report["steps"] for line in step_row.get("match") or []]
        job.emit("log", f"tune {src.name}: {report['status']} after {report['turns']} edit(s)")
        return {"ok": report["status"] == "pass", "verdict": "pass" if report["status"] == "pass" else "fail",
                "status": report["status"], "turns": report["turns"],
                "review": self.rel(dest / "report.json"), "match": match,
                "seed": seed,
                "added": self.register(subject_id, made, job,
                                       extra={**({"panel": panel} if panel else {}),
                                              **({"layer": layer} if layer else {})} or None,
                                       extras=[{"seed": seed + step_row["turn"]} if seed is not None and "seed" in step_row
                                               else {} for step_row in report["steps"] if step_row["turn"] > 0])}

    def _reference(self, job: Job, subject_id: str, args: dict) -> dict:
        """Read the subject's reference picture with the vision model and keep what it shows
        (description, body notes, traits) on the subject's reference record."""
        from depthdriver.studio.backend import ApiError
        from depthdriver.drivers import review as vision

        doc = self._load(subject_id)
        ref = (doc.get("studio") or {}).get("reference")
        if not ref:
            raise ApiError(400, "Add a reference first.")
        job.emit("stage", "Reading the reference picture", 30)
        if ref.get("path"):
            image = self.root / ref["path"]
        elif ref.get("url"):
            image = self._fetch_reference(job, subject_id, str(ref["url"]))
        else:
            raise ApiError(400, "a post link cannot be read directly — upload the picture instead")
        if not image.is_file():
            raise ApiError(400, "the reference picture is missing")
        from depthdriver.comfy.client import ComfyCancelled

        try:
            got = vision.describe(self._asker(job, key=""), image)
        except ComfyCancelled:
            raise Cancelled() from None
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        job.check_cancel()
        ingest = {"image": self.rel(image), "description": got["description"],
                  "base": got["body"], "traits": got["traits"]}
        doc = self._load(subject_id)
        doc.setdefault("studio", {}).setdefault("reference", ref)["ingest"] = ingest
        self.store.save(doc, propagate=False)
        job.emit("log", f"reference {image.name}: {got['description']}")
        return {"ok": True, **ingest, "added": self.register(subject_id, [image], job)}

    def _fetch_reference(self, job: Job, subject_id: str, url: str) -> Path:
        """Download a direct reference link into the subject's ref folder. The bytes must
        open as a picture; anything else is refused in plain words."""
        from depthdriver.studio.backend import ApiError, MAX_UPLOAD
        import urllib.request

        from PIL import Image

        dest_dir = self.wip() / "ref" / subject_id
        dest_dir.mkdir(parents=True, exist_ok=True)
        raw = dest_dir / f"fetched-{job.id[:6]}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "DepthDriver"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = resp.read(MAX_UPLOAD + 1)
        except OSError as exc:
            raise ApiError(400, f"that link could not be fetched ({exc})") from None
        if not data or len(data) > MAX_UPLOAD:
            raise ApiError(400, "that link is empty or over 25 MB")
        raw.write_bytes(data)
        try:
            with Image.open(raw) as im:
                ext = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}.get(im.format or "")
                if ext is None:
                    raise ValueError("not a picture")
                im.verify()
        except (OSError, ValueError):
            raw.unlink(missing_ok=True)
            raise ApiError(400, "that link is not a picture DepthDriver can open") from None
        dest = raw.with_suffix(ext)
        raw.rename(dest)
        return dest

    def _declared_view(self, doc: dict, step: str, view_id: object) -> dict:
        """One row of a step's declared `views` table (a building's linked view
        set), named by id. Refuses in plain words when the step declares no
        views, or none with that id — a run for a view the set does not hold
        would tag its pictures with a name nothing can check or export."""
        from depthdriver.studio.backend import ApiError
        data = ((doc.get("sections") or {}).get(step) or {}).get("data") or {}
        rows = [v for v in data.get("views") or [] if isinstance(v, dict)]
        want = str(view_id or "").strip()
        for v in rows:
            if str(v.get("id") or "").strip() == want:
                return v
        if not rows:
            raise ApiError(400, f"This step declares no views, so there is no {want} view to make. "
                                "List the views on the step first.")
        known = ", ".join(str(v.get("id")) for v in rows)
        raise ApiError(400, f"There is no view called {want} on this step. The views are: {known}.")

    def _approved_view_row(self, doc: dict, step: str, view_id: str) -> dict | None:
        """The newest approved picture on a step that was made for one declared
        view (tagged `view_for` when it was generated), or None."""
        for s in self.stills(doc):
            if (s.get("step") == step and s.get("kind") == "still" and s.get("state") == "approved"
                    and s.get("view_for") == view_id):
                return s
        return None

    def _approved_row(self, doc: dict, kind: str, view: str | None = None) -> dict | None:
        """The subject's newest approved file of one kind (still, mesh, clip), optionally of one view."""
        # stills() comes back newest first (it sorts by file time, descending),
        # so the newest approved file is the first match — taking the last one
        # here handed callers the OLDEST approved file instead (the cast feed
        # kept lending a subject's first approved picture, never their current
        # one; issue #229's live proof caught it).
        rows = [s for s in self.stills(doc) if s.get("kind") == kind and s.get("state") == "approved"
                and (view is None or self._still_view(s) == view)]
        return rows[0] if rows else None

    def _run_body(self, job: Job, subject_id: str, step: str, pictures: list[Path], workflow: str,
                  gates: dict | None) -> tuple[dict, Path | None]:
        """Plate the pictures and build the body through the mesh driver, until one try passes.

        Returns (report, kept mesh or None). The job's cancel flag rides into the driver's
        wait, so a cancel interrupts the run and keeps nothing."""
        from depthdriver.studio.backend import ApiError
        from PIL import Image

        from depthdriver.comfy.client import ComfyCancelled
        from depthdriver.drivers import mesh as mesh_driver

        folder = self.wip() / "review" / f"{subject_id}-{step}"
        plates: list[Path] = []
        for i, pic in enumerate(pictures):
            try:
                with Image.open(pic) as im:
                    plated, _height = mesh_driver.plate(im.convert("RGBA"))
            except (OSError, ValueError) as exc:
                raise ApiError(400, str(exc)) from None
            dest = folder / "plates" / f"plate-{i}.png"
            dest.parent.mkdir(parents=True, exist_ok=True)
            plated.save(dest)
            plates.append(dest)
        try:
            report = mesh_driver.run_mesh(self.game, subject=subject_id, type_id=self._load(subject_id)["type"],
                                          step=step, gates=gates, workflow=workflow, images=plates,
                                          client=self.comfy_client, dest=folder,
                                          cancelled=lambda: job.cancel_requested)
        except ComfyCancelled:
            raise Cancelled() from None
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        kept = Path(report["glb"]) if report.get("glb") else None
        return report, kept

    @staticmethod
    def _unkept_mesh(report: dict) -> Path | None:
        """The mesh a body build's verdict was based on when no try was
        kept: the last try the mesh driver actually judged (a try that
        died before judging names no mesh). The build results name it
        as `failed_glb` — it is not registered on the subject and never
        reads as kept, but a reader of the failed job (the smoke sweep
        above all) can still reach the very mesh the machine gates
        condemned, instead of the run leaving nothing to look at
        (issue #781)."""
        for row in reversed(report.get("steps") or []):
            if row.get("mesh"):
                return Path(row["mesh"])
        return None

    def _body_result(self, job: Job, subject_id: str, report: dict, kept: Path | None) -> dict:
        last = (report.get("steps") or [{}])[-1]
        reason = "" if kept else str(last.get("reason") or last.get("error") or "")
        unkept = None if kept else self._unkept_mesh(report)
        return {"ok": kept is not None, "glb": self.rel(kept) if kept else None,
                "failed_glb": self.rel(unkept) if unkept else None, "turns": report.get("turns"),
                "reason": reason, "added": self.register(subject_id, [kept], job) if kept else []}

    def _body(self, job: Job, subject_id: str, args: dict) -> dict:
        """Build the 3D body from approved pictures: the front alone, or the four views for
        the multi-view layouts. The mesh driver judges each try (one body, then the
        subject's proportion measures when it lists any) and keeps the first that passes."""
        from depthdriver.studio.backend import ApiError, mesh_layout
        try:
            spec = mesh_layout(args.get("mesh"))
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        doc = self._load(subject_id)
        step = job.step or ""
        if spec["views"] == ("front",):
            row = self._approved_row(doc, "still", "front")
            if row is None:
                raise ApiError(409, "Approve a front picture first.", gate="approvals",
                               needed=["front"], missing=["front"], cmd="body")
            pictures = [self.resolve_file(row["path"])]
        else:
            missing = [v for v in spec["views"] if not str(args.get(v) or "").strip()]
            if missing:
                raise ApiError(409, f"{spec['label']} needs {', '.join(missing)}.", gate="views",
                               needed=list(spec["views"]), missing=missing, cmd="body")
            pictures = [self.resolve_file(str(args[v])) for v in spec["views"]]
        job.emit("stage", f"Building the 3D body ({spec['label']})", 40)
        gates = self._measure_gates(subject_id, step)
        report, kept = self._run_body(job, subject_id, step, pictures, spec["workflow"], gates)
        job.emit("log", f"body: {'kept ' + report['glb'] if kept else 'no try passed'}")
        return self._body_result(job, subject_id, report, kept)

    def _edit(self, job: Job, subject_id: str, args: dict) -> dict:
        """Draw the change on a whole-body picture, then refine a copy of the kept 3D model
        to match. The refine driver judges the copy the same way the body build is judged;
        the source mesh is never touched."""
        from depthdriver.studio.backend import ApiError
        from depthdriver.comfy.client import ComfyCancelled
        from depthdriver.drivers import mesh as mesh_driver
        from depthdriver.drivers import run as runner

        exclude = self._exclude_streams(args)
        doc = self._load_for_run(subject_id, exclude)
        step = job.step or ""
        text = str(args.get("text") or "").strip()
        if args.get("glb"):
            source = self.resolve_file(str(args["glb"]))
        else:
            row = self._approved_row(doc, "mesh")
            if row is None:
                raise ApiError(400, "no 3D model to change yet — build the body first")
            source = self.resolve_file(row["path"])
        if args.get("image"):
            picture = self.resolve_file(str(args["image"]))
        else:
            row = self._approved_row(doc, "still", "front")
            if row is None:
                raise ApiError(400, "no whole-body picture to draw the change on — approve a front picture first")
            picture = self.resolve_file(row["path"])
        refiner = str(args.get("refiner") or "hi3d")
        if refiner not in REFINERS:
            raise ApiError(400, f"unknown refiner {refiner}")
        fields = ((doc.get("sections") or {}).get(step) or {}).get("data") or {}
        over = self.overrides_for(subject_id, step)
        run_prompt, run_negative, _own = self.run_words(subject_id, step, args)
        folder = self.wip() / "gen" / f"{subject_id}-{step}"
        job.emit("stage", "Drawing the change on a whole-body picture", 25)
        try:
            plan = runner.run(self.game, "edit", host=self.host, client=self.comfy_client, dest=folder,
                              type_id=doc["type"], step=step, subject=subject_id, fields=fields,
                              images=[picture], adjust=text, prompt=run_prompt,
                              negative=run_negative, settings=over.get("settings"),
                              store=self.store, exclude_streams=exclude or None,
                              cancelled=lambda: job.cancel_requested)
        except ComfyCancelled:
            raise Cancelled() from None
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        edited = Path(plan.dest)
        passes = None
        if refiner == "hi3d":
            passes = tuple(p.strip() for p in str(args.get("passes") or "512,1024,1536").split(",") if p.strip())
        job.emit("stage", "Updating a copy of the 3D model to match", 60)
        gates = self._measure_gates(subject_id, step)
        try:
            report = mesh_driver.run_refine(self.game, subject=subject_id, mesh=source, image=edited,
                                            type_id=doc["type"], step=step, gates=gates, passes=passes,
                                            workflow=REFINERS[refiner], client=self.comfy_client,
                                            cancelled=lambda: job.cancel_requested)
        except ComfyCancelled:
            raise Cancelled() from None
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        kept = Path(report["glb"]) if report.get("glb") else None
        last = (report.get("steps") or [{}])[-1]
        made = [edited] + ([kept] if kept else [])
        unkept = None if kept else self._unkept_mesh(report)
        job.emit("log", f"edit: drew {edited.name}; refine {'kept ' + report['glb'] if kept else 'did not pass'}")
        return {"ok": kept is not None, "still": self.rel(edited), "glb": self.rel(kept) if kept else None,
                "source": self.rel(source),
                "failed_glb": self.rel(unkept) if unkept else None,
                "text": text, "reason": "" if kept else str(last.get("reason") or last.get("error") or ""),
                # The drawn picture's own used entry, as the sibling
                # handlers return theirs: it carries the prompt the
                # edit plan actually sent — the composed words whose
                # final component is the requested change — so the
                # smoke runner records it as the run's request and the
                # review can see the change it is judging (issue #2050).
                "used": [self._used_entry(plan, edited)],
                "added": self.register(subject_id, made, job)}

    def _smooth(self, job: Job, subject_id: str, args: dict) -> dict:
        """Make the body pictures from the recipe's views (one per view its set names —
        the four, or five with the three-quarter), tune each against its checklist role
        (the subject's measures ride along as proportion gates), then build
        the 3D body from the front picture."""
        from depthdriver.studio.backend import ApiError
        from depthdriver.comfy.client import ComfyCancelled
        from depthdriver.drivers import review as vision
        from depthdriver.drivers import run as runner
        from depthdriver.drivers import tune as tune_driver
        from depthdriver.drivers import views

        doc = self._load(subject_id)
        step = job.step or ""
        recipe = self.game.recipe(doc["type"], step) or {}
        try:
            rows = views.view_rows(recipe)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        try:
            turns = max(1, int(args.get("turns") or 4))
        except (TypeError, ValueError):
            raise ApiError(400, "Turns per still must be a whole number") from None
        fields = ((doc.get("sections") or {}).get(step) or {}).get("data") or {}
        over = self.overrides_for(subject_id, step)
        gates = self._measure_gates(subject_id, step)
        roles = (self.game.checks.get("roles") or {}) if isinstance(self.game.checks, dict) else {}
        folder = self.wip() / "gen" / f"{subject_id}-{step}"
        made: list[Path] = []
        used: list[dict] = []
        tuned: dict[str, str] = {}
        front: Path | None = None
        for i, row in enumerate(rows):
            job.check_cancel()
            job.emit("stage", f"{row['slot']} picture: make and tune", 5 + i * 18)
            try:
                plan = runner.run(self.game, "still", host=self.host, client=self.comfy_client, dest=folder,
                                  type_id=doc["type"], step=step, subject=subject_id, fields=fields,
                                  prompt=row["prompt"], negative=row["negative"], seed=row["seed"],
                                  settings=over.get("settings"), store=self.store,
                                  cancelled=lambda: job.cancel_requested)
            except ComfyCancelled:
                raise Cancelled() from None
            except ValueError as exc:
                raise ApiError(400, str(exc)) from None
            start = Path(plan.dest)
            final = start
            role = row.get("role")
            if role and role in roles:
                ask = vision.comfy_asker(self.game, client=self.comfy_client,
                                         cancelled=lambda: job.cancel_requested)

                def review(path: Path, _role: str = role, _ask=ask,
                           _facing=views.direction_for(row["slot"])) -> dict:
                    # The view row states the direction its picture
                    # was made to face; the facing check charges against
                    # it, or stands aside where the view names none
                    # (the three-quarter) — issue #2150.
                    return vision.review_image(self.game.checks, path, _role, _ask,
                                               facing=_facing, log=lambda _m: None)

                editor = tune_driver.comfy_editor(self.game, type_id=doc["type"], step=step, subject=subject_id,
                                                  seed=row["seed"], client=self.comfy_client,
                                                  cancelled=lambda: job.cancel_requested)
                try:
                    report = tune_driver.run_tune(self.game.checks, start, role,
                                                  self.wip() / "review" / f"{subject_id}-{step}-{row['slot']}",
                                                  review, editor, turns=turns, gates=gates, seed=row["seed"],
                                                  cancelled=lambda: job.cancel_requested)
                except ComfyCancelled:
                    raise Cancelled() from None
                except ValueError as exc:
                    raise ApiError(400, str(exc)) from None
                tuned[row["slot"]] = report["status"]
                final = self.wip() / "review" / f"{subject_id}-{step}-{row['slot']}" / report["image"]
            made.append(final)
            used.append(self._used_entry(plan, final))
            if row["slot"] == "front":
                front = final
            job.emit("log", f"smooth {row['slot']}: {final.name} ({tuned.get(row['slot'], 'no checklist role')})")
        if front is None:
            raise ApiError(400, "the recipe's views name no front picture to build the body from")
        job.emit("stage", "3D body from the front", 80)
        report, kept = self._run_body(job, subject_id, step, [front], "hunyuan-2.1", gates)
        last = (report.get("steps") or [{}])[-1]
        paths = made + ([kept] if kept else [])
        unkept = None if kept else self._unkept_mesh(report)
        return {"ok": kept is not None, "glb": self.rel(kept) if kept else None,
                "failed_glb": self.rel(unkept) if unkept else None, "turns": report.get("turns"),
                "reason": "" if kept else str(last.get("reason") or last.get("error") or ""),
                # The front picture, named on its own: it is the one input
                # the body was built from, so a reader of the run (the
                # smoke review above all) can judge the body against the
                # very picture the build read (issue #2049).
                "front": self.rel(front),
                "tuned": tuned, "used": used, "added": self.register(subject_id, paths, job)}

    def _turnaround(self, job: Job, subject_id: str, args: dict) -> dict:
        """Make the body pictures in one request: the recipe's sheet prompt
        asks for a single 2x2 turnaround sheet, the sheet is split into its
        four views, and each cell is registered as the subject's picture
        for that view. The sheet machinery's production caller (issue
        #924); smooth makes the same pictures as separate stills."""
        from depthdriver.studio.backend import ApiError
        from PIL import Image

        from depthdriver.comfy.client import ComfyCancelled
        from depthdriver.drivers import run as runner
        from depthdriver.drivers import views

        doc = self._load(subject_id)
        step = job.step or ""
        recipe = self.game.recipe(doc["type"], step) or {}
        try:
            prompt = views.sheet_prompt(recipe, 0)
            rows = views.view_rows(recipe)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        fields = ((doc.get("sections") or {}).get(step) or {}).get("data") or {}
        over = self.overrides_for(subject_id, step)
        folder = self.wip() / "gen" / f"{subject_id}-{step}"
        job.emit("stage", "Making the turnaround sheet", 20)
        try:
            plan = runner.run(self.game, "still", host=self.host, client=self.comfy_client, dest=folder,
                              type_id=doc["type"], step=step, subject=subject_id, fields=fields,
                              prompt=prompt, negative=str(recipe.get("negative") or ""),
                              seed=rows[0]["seed"], size=(1024, 1024),
                              settings=over.get("settings"), store=self.store,
                              cancelled=lambda: job.cancel_requested)
        except ComfyCancelled:
            raise Cancelled() from None
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        sheet = Path(plan.dest)
        job.emit("stage", "Splitting the sheet into its views", 70)
        try:
            with Image.open(sheet) as im:
                cells = views.split_sheet(im.convert("RGB"))
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        made: list[Path] = []
        extras: list[dict] = []
        for slot, cell in cells.items():
            path = folder / f"{sheet.stem}-{slot}.png"
            cell.save(path)
            made.append(path)
            extras.append({"view": slot})
        job.emit("log", f"turnaround: the sheet split into {', '.join(cells)}")
        return {"ok": True, "sheet": self.rel(sheet),
                "views": {slot: self.rel(path) for slot, path in zip(cells, made)},
                "used": [self._used_entry(plan, sheet)],
                "added": self.register(subject_id, made, job, extras=extras)}

    def _clip_frames(self, subject_id: str, clip: str) -> list[Path]:
        """A clip's rendered frames on disk: <wip>/review/<subject>-<clip>/down-<nn>.png,
        the layout `drivers/animate.render_clip` writes, one strip per facing. The down facing
        is the clip's main facing; every facing holds the same frames. Only the numbered
        frame files count: render_clip also leaves the packed down-sheet.png in this folder,
        and a sheet is not a frame."""
        folder = self.wip() / "review" / f"{subject_id}-{clip}"
        if not folder.is_dir():
            return []
        return sorted(p for p in folder.glob("down-*.png")
                      if p.is_file() and p.stem.rsplit("-", 1)[-1].isdigit())

    def _keyframes(self, job: Job, subject_id: str, args: dict) -> dict:
        """Pick three reference frames of a clip: the first, the median and the most different."""
        from depthdriver.studio.backend import ApiError
        from PIL import Image

        from depthdriver.drivers import animate as animate_driver

        job.emit("stage", "Picking key frames", 30)
        clip = str(args.get("clip") or "")
        frames = self._clip_frames(subject_id, clip) if subject_id else []
        if len(frames) < 3:
            raise ApiError(400, "no clip frames yet — run an animation first")
        images = []
        for p in frames:
            with Image.open(p) as im:
                images.append(im.convert("RGBA"))
        try:
            picked = animate_driver.pick_keyframes(images)
        except animate_driver.AnimateError as exc:
            raise ApiError(400, str(exc)) from None
        made = []
        for i, index in enumerate(picked):
            dest = self.wip() / "gen" / f"{subject_id}-{job.step}-key-{clip}-{i + 1}.png"
            dest.parent.mkdir(parents=True, exist_ok=True)
            images[index].save(dest)
            made.append(dest)
        job.emit("log", f"keyframes for {clip}: frames {', '.join(str(i + 1) for i in picked)} of {len(frames)}")
        job.check_cancel()  # a cancel asked during the work keeps the picks unregistered
        return {"ok": True, "clip": clip, "picked": picked, "added": self.register(subject_id, made, job)}

    def _rig(self, job: Job, subject_id: str | None, args: dict) -> dict:
        """Rig the subject's kept 3D body into the posed blend animate renders from, and
        report on the external auto-riggers.

        The build is the action's job: with a kept body (or a mesh named in the args) the
        built-in bridge (drivers.rig.build_blend) runs, the blend and its rig report are
        registered, and the result carries the rig's own measurements — the weights method
        it used (a proximity fallback is named as one, with the failed automatic attempt's
        coverage beside it), the vertex coverage, the skeleton fit, the motion proof. A rig
        the bridge refuses (an existing blend, weights that do not cover, a mesh that does
        not follow its bones) fails the run with the driver's plain-words reason: the blend
        is a person's call once it exists, never silently replaced. With no body to rig,
        the build leg of the result says so and names the body step — a report, not an
        error, and never a substitution. The external probe rides along either way:
        whether an outside auto-rigger could run on this machine, a blocked one included,
        is a fact about the machine, not about this subject's rig."""
        from depthdriver.studio.backend import ApiError
        from depthdriver.drivers import rig as rig_driver

        job.emit("stage", "Looking for the riggers", 20)
        probe = rig_driver.probe_host(self.host)
        job.emit("log", f"rigger: {probe['reason']}")
        build: dict = {"status": "no subject",
                       "reason": "rigging builds one subject's body — pick a subject to rig"}
        added: list[dict] = []
        if subject_id:
            named = str(args.get("glb") or "").strip()
            kept = self.wip() / "gen" / f"{subject_id}-{rig_driver.BODY_STEP}.glb"
            if not named and not kept.is_file():
                build = {"status": "no body",
                         "reason": f"no kept 3D body for {subject_id} yet — nothing to rig. "
                                   "Build the 3D body first (the body step keeps it); "
                                   "the posed blend animate renders from is rigged from it."}
                job.emit("log", f"rig: {build['reason']}")
            else:
                job.emit("stage", "Rigging the 3D body", 45)
                try:
                    report = rig_driver.build_blend(
                        self.game, subject_id, host=self.host,
                        glb=self.resolve_file(named) if named else None)
                except ValueError as exc:  # RigError is one: the bridge refuses in plain words
                    raise ApiError(400, str(exc)) from None
                blend = Path(report["blend"])
                build = {"status": report["status"], "weights": report["weights"],
                         "verts": report["verts"], "fit": report["fit"],
                         "coverage": report["coverage"], "motion": report["motion"],
                         "blend": self.rel(blend), "glb": self.rel(Path(report["glb"])),
                         "report": self.rel(blend.parent / f"{subject_id}-rig-report.json")}
                for key in ("auto_coverage", "auto_error"):
                    if key in report:
                        build[key] = report[key]
                if report["weights"] == "proximity":
                    auto = report.get("auto_coverage") or {}
                    why = f" — {report['auto_error']}" if report.get("auto_error") else ""
                    job.emit("log", f"rig: proximity weights — automatic weights left "
                                    f"{auto.get('unweighted')} of {auto.get('verts')} vertices "
                                    f"uncovered{why}")
                job.emit("log", f"rig: {report['weights']} weights, "
                                f"{report['coverage']['unweighted']} of {report['coverage']['verts']} "
                                f"vertices uncovered, motion max {report['motion']['max']}")
                job.check_cancel()  # a cancel asked during the build keeps the blend unregistered
                added = self.register(subject_id, [blend, blend.parent / f"{subject_id}-rig-report.json"],
                                      job, extra={"weights": report["weights"]})
        job.check_cancel()  # a probe adopts nothing, but a cancel still ends the job cancelled
        return {"ok": True, "status": probe["status"], "reason": probe["reason"], "mia": probe["mia"],
                "skin": probe["skin"], "bones": probe["bones"], "build": build,
                "blend": build.get("blend"), "added": added}

    def _sheet(self, job: Job, subject_id: str, args: dict) -> dict:
        """Pack each approved clip's frames into one sheet for the game."""
        from depthdriver.studio.backend import ApiError
        from depthdriver.imaging import stack

        job.emit("stage", "Packing approved clips", 30)
        doc = self._load(subject_id)
        clips = sorted({s.get("clip") for s in self.stills(doc)
                        if s.get("clip") and s.get("state") == "approved"})
        if not clips:
            raise ApiError(400, "no approved animations yet — approve a clip first")
        sheets, frames_meta, made, skipped = {}, {}, [], []
        for clip in clips:
            paths = self._clip_frames(subject_id, clip)
            if not paths:
                skipped.append(clip)
                continue
            from PIL import Image

            images = []
            for p in paths:
                with Image.open(p) as im:
                    images.append(im.convert("RGBA"))
            sheet, meta = stack.pack_sheet(images)
            dest = self.wip() / "gen" / f"{subject_id}-sheet-{clip}.png"
            dest.parent.mkdir(parents=True, exist_ok=True)
            sheet.save(dest)
            made.append(dest)
            sheets[clip] = self.rel(dest)
            frames_meta[clip] = {"count": meta["frames"], "columns": meta["cols"], "w": meta["cell"][0],
                                 "h": meta["cell"][1], "origin": [0, 0]}
        if not made:
            raise ApiError(400, "the approved clips have no frames on disk yet — run an animation first")
        if skipped:
            job.emit("log", "skipped clips with no frames: " + ", ".join(skipped))
        job.emit("log", f"packed {len(made)} sheet(s): " + ", ".join(sorted(sheets)))
        job.check_cancel()  # a cancel asked during the work keeps the sheets unregistered
        added = self.register(subject_id, made, job)
        self._keep_sheets(job, subject_id, sheets, frames_meta)
        return {"ok": True, "sheets": sheets, "frames": frames_meta,
                "added": [dict(row, state="approved") for row in added]}

    def _sound(self, job: Job, subject_id: str, args: dict) -> dict:
        """Make one cue's sound through the audio workflow and register what comes back.

        The words that reach the workflow are the sheet's own description when it
        gives one; with none, the step's sounds table speaks for the cue — that
        table is where a cue's description lives. With neither there is nothing
        honest to ask for, and the run refuses in plain words rather than sending
        the style lock's picture words to a sound model. The adjust panel's own
        prompt and settings ride the way they do for a picture run, and the job's
        cancel flag reaches the driver's wait the same way.

        The run's length is the action's own business, not the workflow's saved
        default: a cue is a short sound effect, so the run carries the length
        the job asked for, or the sound action's declared default (2 seconds —
        the length the workflow case proves) when it asked for none. Without
        that, the saved graph's default decided and a two-event cue came back
        as an ~8-second file that was mostly silence (issue #610).

        The cue's sound class rides the run (issue #2702): the class its row
        in the sounds table names, or the class the job asked for, or the
        table's stated default — and the made sound's own record, built by
        `_sound_record`, states the class and names any defect it carries."""
        from depthdriver.studio.backend import ApiError
        from depthdriver.comfy.client import ComfyCancelled
        from depthdriver.drivers import run as runner
        from depthdriver import sound_classes

        exclude = self._exclude_streams(args)
        doc = self._load_for_run(subject_id, exclude)
        step = job.step or ""
        cue = str(args.get("cue") or "").strip()
        text = str(args.get("text") or "").strip()
        raw_seconds = args.get("seconds")
        if raw_seconds in (None, ""):
            field = next((f for f in catalog.actions()["sound"].get("fields") or []
                          if f.get("name") == "seconds"), {})
            raw_seconds = field.get("default")
        try:
            seconds = float(raw_seconds)
        except (TypeError, ValueError):
            raise ApiError(400, "the sound's length must be a number of seconds") from None
        if seconds <= 0:
            raise ApiError(400, "the sound's length must be more than zero seconds")
        fields = ((doc.get("sections") or {}).get(step) or {}).get("data") or {}
        row = next((r for r in fields.get("sounds") or []
                    if isinstance(r, dict) and str(r.get("cue") or "").strip() == cue), None)
        if not text and row is not None:
            text = str(row.get("describe") or "").strip()
        if not text:
            raise ApiError(400, "say what it sounds like: write the description on the sheet, "
                                "or give this cue one in the step's sounds table")
        try:
            class_key, class_rec = sound_classes.resolve(row, args.get("class"))
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        over = self.overrides_for(subject_id, step)
        run_prompt, run_negative, for_this_run = self.run_words(subject_id, step, args)
        folder = self.wip() / "gen" / f"{subject_id}-{step}"
        job.emit("stage", "Making the sound", 30)
        try:
            plan = runner.run(self.game, "audio", host=self.host, client=self.comfy_client, dest=folder,
                              type_id=doc["type"], step=step, subject=subject_id, fields=fields,
                              adjust=text, prompt=run_prompt, seconds=seconds,
                              negative=run_negative, settings=over.get("settings"),
                              store=self.store, exclude_streams=exclude or None,
                              cancelled=lambda: job.cancel_requested)
        except ComfyCancelled:
            raise Cancelled() from None
        for warning in plan.warnings:
            job.emit("log", warning)
        made = Path(plan.dest)
        used = self._used_entry(plan, made, words="run" if for_this_run else None)
        sound_rec = self._sound_record(job, made, cue, class_key, class_rec)
        used["sound"] = sound_rec
        job.emit("log", f"sound: saved {made.name} for the {cue} cue")
        return {"ok": True, "cue": cue, "outs": [self.rel(made)],
                "added": self.register(subject_id, [made], job,
                                       extras=[{"seed": used["seed"], "settings": used["settings"],
                                                "sound": sound_rec,
                                                **({"words": used["words"]} if used.get("words") else {})}]),
                "used": [used]}

    def _sound_record(self, job: Job, made: Path, cue: str, class_key: str, class_rec: dict) -> dict:
        """The made sound's own record (issues #2702, #2703): the class
        it ran under, its measured length read against the class's
        length range, and its finishing — the ingest side's loudness
        instruments pointed at what was made, leveled to the class's
        target under the true-peak cap, the delivered measures standing
        on the record. A defect the record names is never silent: a
        length outside the class's range (the shape issue #610 shipped
        silently), a sound that cannot be leveled inside the cap, or a
        measuring pass that could not run at all each stand on the
        record in plain words and on the job's log."""
        from depthdriver import audio_measures, sound_finish

        record: dict = {"cue": cue, "class": class_key, "defects": []}
        try:
            seconds = audio_measures.audio_facts(made)["sec"]
        except (ValueError, RuntimeError, OSError) as exc:
            record["defects"].append(f"the made sound could not be measured ({exc})")
            seconds = None
        if seconds is not None:
            record["seconds"] = seconds
            span = class_rec.get("seconds") or {}
            low, high = span.get("min"), span.get("max")
            if (low is not None and seconds < low) or (high is not None and seconds > high):
                record["defects"].append(
                    f"the sound runs {seconds:g} seconds, outside the {class_key} class's "
                    f"length range of {low:g}–{high:g} seconds")
        try:
            fin = sound_finish.finish(made, target_lufs=float(class_rec["loudness_lufs"]))
        except (ValueError, RuntimeError, OSError) as exc:
            record["defects"].append(f"the finishing pass could not run ({exc})")
            fin = None
        if fin is not None:
            record.update({"loudness_lufs": fin["loudness_lufs"],
                           "true_peak_dbtp": fin["true_peak_dbtp"],
                           "target_lufs": fin["target_lufs"],
                           "cap_dbtp": fin["cap_dbtp"],
                           "gain_db": fin["gain_db"]})
            if fin.get("dynamics") is not None:
                # The dynamics stage ran on this sound (issue #3212):
                # its settings and effect stand on the sound's record
                # beside the delivered measures.
                record["dynamics"] = fin["dynamics"]
            if fin["defect"]:
                record["defects"].append(fin["defect"])
        for defect in record["defects"]:
            job.emit("log", f"sound defect: {defect}")
        return record

    def _row_picture(self, row: dict):
        """A still row's picture, loaded: the read both previews (real and
        practice) share — refused in plain words when the file is not a
        picture DepthDriver can open."""
        from depthdriver.studio.backend import ApiError
        from PIL import Image

        try:
            with Image.open(self.root / row["path"]) as im:
                pic = im.convert("RGBA")
                pic.load()
            return pic
        except (OSError, ValueError):
            raise ApiError(400, f"{Path(row['path']).name} is not a picture DepthDriver can open") from None

    def _pick_changed(self, doc: dict, args: dict, rows: list[dict], pool: list[dict]) -> dict:
        """The picture a preview is about, picked the one way both previews
        pick it: the sheet's chosen picture when one is named (refused in
        plain words when it is not this subject's), else the subject's
        newest picture still waiting for an OK, else its newest picture at
        all — a preview is always reachable, so a subject with pictures
        never refuses for want of a pending one. `pool` is `rows` without
        the previews' own results, so a preview never previews a preview."""
        from depthdriver.studio.backend import ApiError
        if args.get("image"):
            want = self.rel(self.resolve_file(str(args["image"])))
            picked = next((r for r in rows if r["path"] == want), None)
            if picked is None:
                raise ApiError(400, "that picture is not one of this subject's pictures")
            return picked
        if not pool:
            raise ApiError(400, "this subject has no pictures yet — make one first, then preview it")
        return next((r for r in pool if r.get("state") == "pending"), pool[0])

    def _preview(self, job: Job, subject_id: str, args: dict) -> dict:
        """Compose one before/after shot: the changed picture beside what was
        approved for its slot before it.

        The changed picture is picked the shared way (_pick_changed). The
        before side is the newest approved picture for the same step and
        view, leaving the picked one out; with none approved for the slot yet,
        the before side is an empty panel and the log says so. The pair is
        composed with the compare montage (Before/After captions) and the
        sheet is registered on the subject; a preview's own sheets are never
        picked as a side, so previewing twice never previews a preview."""
        from PIL import Image

        from depthdriver.imaging import compare

        doc = self._load(subject_id)
        rows = [r for r in self.stills(doc) if r.get("kind") == "still"]
        pool = [r for r in rows if r.get("cmd") != "preview"]
        picked = self._pick_changed(doc, args, rows, pool)
        slot = (picked.get("step"), self._still_view(picked))
        before = next((r for r in pool if r["path"] != picked["path"]
                       and r.get("state") == "approved"
                       and (r.get("step"), self._still_view(r)) == slot), None)

        job.emit("stage", "Composing the before and after", 50)
        after_im = self._row_picture(picked)
        if before is not None:
            before_im = self._row_picture(before)
            before_rel: str | None = before["path"]
        else:
            before_im = Image.new("RGBA", after_im.size, (0, 0, 0, 0))
            before_rel = None
            job.emit("log", "preview: nothing approved for this slot yet — the before side is empty")
        sheet = compare.montage([before_im, after_im], labels=["Before", "After"])
        dest = self.wip() / "gen" / f"{subject_id}-preview-{job.id[:6]}.png"
        dest.parent.mkdir(parents=True, exist_ok=True)
        sheet.save(dest)
        job.check_cancel()  # a cancel asked while composing keeps the sheet unregistered
        job.emit("log", f"preview: {Path(before['path']).name if before else 'empty before'}"
                        f" → {Path(picked['path']).name}")
        return {"ok": True, "before": before_rel, "after": picked["path"], "out": self.rel(dest),
                "added": self.register(subject_id, [dest], job)}

    def _preview_run(self, job: Job, subject_id: str, args: dict) -> dict:
        """Film the changed picture in the game: pack it into a separate
        copy of the game, run the copy, and capture video of it on stage.

        The changed picture is picked the shared way (_pick_changed) — the
        same picture the Preview sheet would show as its after side. The
        driver (drivers/preview_run.py) does the packing, running and
        filming; the project's real files are never written to, the copy is
        deleted whatever happens, and a failed run refuses in plain words
        with nothing registered. The film is registered on the subject
        like the sheet is, and plays where it lands."""
        from depthdriver.studio.backend import ApiError
        from depthdriver.drivers import preview_run as preview_driver

        doc = self._load(subject_id)
        rows = [r for r in self.stills(doc) if r.get("kind") == "still"]
        pool = [r for r in rows if r.get("cmd") != "preview"]
        picked = self._pick_changed(doc, args, rows, pool)
        view = self._still_view(picked) or "front"
        dest = self.wip() / "gen" / f"{subject_id}-preview-run-{job.id[:6]}.mp4"
        dest.parent.mkdir(parents=True, exist_ok=True)
        job.emit("stage", "Packing a copy of the game and filming the change", 30)
        try:
            report = preview_driver.run_preview(
                self.game.root, subject_id, self.root / picked["path"], view, dest,
                host=self.host, note=lambda msg: job.emit("log", f"preview run: {msg}"))
        except preview_driver.PreviewRunError as exc:
            raise ApiError(400, str(exc)) from None
        job.check_cancel()  # a cancel asked while filming keeps the film unregistered
        job.emit("log", f"preview run: {Path(picked['path']).name} filmed in a copy of the game "
                        f"({report['seconds']:.1f} seconds); the game itself was not touched")
        return {"ok": True, "video": self.rel(dest), "after": picked["path"], "view": view,
                "seconds": report["seconds"],
                "added": self.register(subject_id, [dest], job)}

    _CLIP_NAME = re.compile(r"^[A-Za-z0-9_-]+$")

    def _animate(self, job: Job, subject_id: str, args: dict) -> dict:
        """Render one clip from the subject's posed blend through the animate driver (Blender).

        A talk clip whose caller passes a line's viseme track (the
        `track` arg, a dd.lipsync/1 record — issue #2545) is driven
        by that track: the jaw follows the line and stills at its
        end, and the answer names the jaw's standing. The step's directions choice (8, 4 or 1) sets how many facings are rendered. A subject
        with no posed blend is refused with a gate naming the missing blend and the step that
        provides it (rig the kept body, or make the body first) — the block mannequin is never
        substituted in silence. It renders only when the caller names it on purpose (the
        action's mannequin choice), and that run's result and registered sheets are labelled
        mannequin, where a run from the subject's own blend is labelled subject. The per-facing
        sheets the driver writes are registered as the clip; the frames stay on disk in the
        driver's layout, where keyframes and sheet read them."""
        from depthdriver.studio.backend import ApiError
        from depthdriver.drivers import animate as animate_driver

        clip = str(args.get("clip") or "").strip()
        if not self._CLIP_NAME.match(clip):
            raise ApiError(400, "clip name is required (letters, digits, - and _)")
        doc = self._load(subject_id)
        step = job.step or ""
        data = ((doc.get("sections") or {}).get(step) or {}).get("data") or {}
        dirs = data.get("directions")
        dirs = int(dirs) if str(dirs) in ("1", "4", "8") else 8
        blend_dir = self.wip() / "blend"
        posed = (blend_dir / f"{subject_id}.blend").is_file() \
            or (blend_dir / f"{subject_id}-idle.blend").is_file()
        if not posed and not args.get("mannequin") and self.sprite_subject(doc):
            return self._sprite_animate(job, subject_id, doc, clip)
        model = "subject"
        if not posed:
            if not args.get("mannequin"):
                gen_dir = self.wip() / "gen"
                kept_body = gen_dir.is_dir() and any(gen_dir.glob(f"{subject_id}-*.glb"))
                if kept_body:
                    raise ApiError(409, f"Animate needs a posed model of {subject_id}. None exists "
                                        "yet — the kept 3D body has not been rigged. Run 'Rig the 3D "
                                        "body' first, or choose the block mannequin to animate the "
                                        "stand-in instead.",
                                   gate="rig", needed=["posed blend"], missing=["posed blend"],
                                   cmd="animate")
                raise ApiError(409, f"Animate needs a posed model of {subject_id}. None exists "
                                    "yet — no 3D body has been kept for this subject. Make the 3D "
                                    "body first, or choose the block mannequin to animate the "
                                    "stand-in instead.",
                               gate="body", needed=["posed blend"], missing=["posed blend"],
                               cmd="animate")
            model = "mannequin"
            job.emit("stage", "Posing the block mannequin", 10)
            try:
                animate_driver.write_pose(self.game, subject_id, host=self.host)
            except animate_driver.AnimateError as exc:
                raise ApiError(400, str(exc)) from None
        job.emit("stage", f"Rendering {clip} in Blender", 30)
        # A talk clip may carry a line's viseme track (issue #2545,
        # style/lipsync.py): the caller's `track` arg is the line's
        # dd.lipsync/1 record, and the render drives the jaw from it
        # — the report says whether the blend's jaw carried it.
        track = args.get("track") if clip == "talk" else None
        try:
            report = animate_driver.render_clip(self.game, subject_id, clip=clip, dirs=dirs,
                                                stance=data.get("stance") or None, host=self.host,
                                                track=track)
        except animate_driver.AnimateError as exc:
            raise ApiError(400, str(exc)) from None
        folder = self.wip() / "review" / f"{subject_id}-{clip}"
        sheets = [folder / name for name in report.get("sheets") or []]
        sheets = [s for s in sheets if s.is_file()]
        job.emit("log", f"animate: {clip} — {report.get('frames')} frames, facings "
                        + ", ".join(sorted((report.get("facings") or {}).keys()))
                        + (", block mannequin stand-in" if model == "mannequin" else ""))
        job.check_cancel()  # a cancel asked during the render keeps the clip unregistered
        return {"ok": True, "clip": clip, "model": model, "frames": report.get("frames"),
                "facings": sorted((report.get("facings") or {}).keys()),
                "jaw": report.get("jaw"), "track": report.get("track"),
                "added": self.register(subject_id, sheets, job, {"clip": clip, "model": model})}

    def _flatanim(self, job: Job, subject_id: str, args: dict) -> dict:
        """Make flat animation frames from the subject's one key picture.

        The frames-2d workflow draws a whole strip of frames in one run, conditioned on the
        key picture (the caller's picture, else the subject's newest approved still). The
        strip is measured against the frame grid it will be sliced by (issue #1014) and
        refused in plain words when its figures do not sit on that grid; a strip that
        passes is sliced into frames, the frames are lined up on their baseline so the loop
        does not wobble, and they land in the same review layout the animate driver writes,
        with a down-sheet packed from them — so keyframes and sheet read flat clips too."""
        from depthdriver.studio.backend import ApiError
        from PIL import Image

        from depthdriver.comfy.client import ComfyCancelled
        from depthdriver.drivers import finish, run as runner
        from depthdriver.imaging import stack

        clip = str(args.get("clip") or "play").strip()
        if not self._CLIP_NAME.match(clip):
            raise ApiError(400, "clip name is required (letters, digits, - and _)")
        try:
            count = int(args.get("frames") or 6)
        except (TypeError, ValueError):
            raise ApiError(400, "Frames must be a whole number") from None
        if not 2 <= count <= 12:
            raise ApiError(400, "Frames must be between 2 and 12")
        exclude = self._exclude_streams(args)
        doc = self._load_for_run(subject_id, exclude)
        step = job.step or ""
        fields = ((doc.get("sections") or {}).get(step) or {}).get("data") or {}
        over = self.overrides_for(subject_id, step)
        if args.get("image"):
            key_path = self.resolve_file(str(args["image"]))
        else:
            row = (self._approved_row(doc, "still", "front") or self._approved_row(doc, "still", "side")
                   or self._approved_row(doc, "still", "back") or self._approved_row(doc, "still"))
            if row is None:
                raise ApiError(409, "Approve the key picture first.", gate="approvals",
                               needed=["still"], missing=["picture"], cmd="flatanim")
            key_path = self.resolve_file(row["path"])
        try:
            with Image.open(key_path) as im:
                kw, kh = im.size
        except (OSError, ValueError):
            raise ApiError(400, f"{key_path.name} is not a picture DepthDriver can open") from None
        scale = min(1.0, 512 / max(kw, kh))
        fw = max(64, (round(kw * scale) // 8) * 8)
        fh = max(64, (round(kh * scale) // 8) * 8)
        if fw * count > 4096:  # keep the whole strip inside the workflow's reach
            shrunk = max(64, (4096 // count // 8) * 8)
            fh = max(64, (round(fh * shrunk / fw) // 8) * 8)
            fw = shrunk
        # The prompt body names the subject first, in the step's own long/text words,
        # then asks for the strip, each part a whole sentence (issue #609: the old
        # splice joined the look to the strip words with ", drawn as" — garbling a
        # look that ended in its own full stop into "sparks.," — and compose then
        # appended the subject's raw fields a second time, blend choice and all).
        # Two plainer shapes were tried live and failed: the step's recipe body (one
        # still, "at its brightest frame") filled the strip with pictograms, and the
        # strip words alone let the model invent a character as the subject. A prompt
        # the user wrote wins outright, with the strip sentences appended as adjust
        # so the strip shape is still asked for.
        try:
            spec_fields = self.game.step_spec(doc["type"], step).get("fields") or []
        except (KeyError, TypeError):
            spec_fields = []
        description = " ".join(str(fields.get(f["key"]) or "").strip() for f in spec_fields
                               if f.get("kind") in ("long", "text")
                               and isinstance(fields.get(f.get("key")), str)).strip()
        loop = bool(fields.get("loop"))
        body = _flatanim_body(description, count, loop)
        strip_words = _flatanim_body("", count, loop)
        user_prompt, run_negative, _own = self.run_words(subject_id, step, args)
        folder = self.wip() / "gen" / f"{subject_id}-{step}"
        job.emit("stage", f"Drawing {count} frames from the key picture", 20)
        before = {p.name for p in folder.iterdir()} if folder.is_dir() else set()
        try:
            frames_workflow = runner.choose(self.game, "frames")["id"]
            if frames_workflow == "sd15-pose-frames":
                # One pose frame is not a strip. The strip sentence asks for
                # a row of figures, and the step recipe asks for a stand.
                pose_prompt = user_prompt or (
                    f"{description} {clip}, facing forward, full body, mid-stride".strip())
                return self._pose_frames(job, subject_id, doc, key_path, clip, count, folder, fw, fh,
                                         pose_prompt, run_negative)
            plan = runner.run(self.game, "frames", workflow=frames_workflow, client=self.comfy_client,
                              dest=folder, type_id=doc["type"], step=step, subject=subject_id,
                              # field_keys=[]: the body above already carries the
                              # subject's words, so compose must not append the
                              # step's own words behind it a second time.
                              fields=fields, field_keys=[], images=[key_path],
                              adjust=strip_words if user_prompt else "",
                              prompt=user_prompt or body,
                              negative=run_negative,
                              size=(fw * count, fh), settings=over.get("settings"), store=self.store,
                              exclude_streams=exclude or None,
                              cancelled=lambda: job.cancel_requested)
        except ComfyCancelled:
            raise Cancelled() from None
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        for warning in plan.warnings:
            job.emit("log", warning)
        strip_path = plan.dest
        if strip_path is None or not strip_path.is_file():
            new = sorted(p for p in folder.iterdir() if p.is_file() and p.name not in before)
            if not new:
                raise ApiError(502, "the frames workflow finished without saving a picture")
            strip_path = new[-1]
        job.emit("stage", "Measuring the strip against the frame grid", 76)
        with Image.open(strip_path) as im:
            strip = im.convert("RGBA")
            strip.load()
        # The grid is a request the model only approximately honours
        # (issue #1014: live strips came back with figures off the grid,
        # spaced wrong, one short, one extra — and equal-cell slicing
        # registered the wreck as success). The strip is measured
        # before it is sliced; a strip that fails the measurement is
        # refused in plain words, never sliced silently.
        from depthdriver.imaging import stripgrid

        grid = stripgrid.check_strip_grid(strip, count)
        if grid["fail"]:
            raise ApiError(502, grid["message"])
        job.emit("log", f"flatanim: {grid['message']}")
        job.emit("stage", "Slicing the strip into frames", 80)
        cell = strip.width // count
        frames = [strip.crop((i * cell, 0, (i + 1) * cell, strip.height)) for i in range(count)]
        aligned, align_report = stack.align(frames, mode="baseline")
        if align_report["problems"]:
            # The frames are used either way, but a strip whose frames could not be
            # measured (an opaque strip holds no silhouettes to line up) must not
            # pass as aligned in silence — the state is named in the job's log.
            job.emit("log", f"flatanim: align — {align_report['message']}: " + "; ".join(align_report["problems"]))
        out_folder = self.wip() / "review" / f"{subject_id}-{clip}"
        out_folder.mkdir(parents=True, exist_ok=True)
        for i, frame in enumerate(aligned):
            frame.save(out_folder / f"down-{i:02d}.png")
        sheet, spec = finish.strip(aligned)
        sheet_path = out_folder / "down-sheet.png"
        sheet.save(sheet_path)
        job.emit("log", f"flatanim: {clip} — {count} frames of {cell}x{strip.height} from {strip_path.name}")
        job.check_cancel()
        used = self._used_entry(plan, strip_path)
        # The strip spec rides in the result: it is the handler's own
        # record of what it packed (how many frames, at what cell size),
        # and the smoke sheet judge checks the registered sheet against
        # it — without it the sheet could only be picture-judged.
        return {"ok": True, "clip": clip, "frames": count, "sheet_spec": spec,
                "added": self.register(subject_id, [sheet_path], job, {"clip": clip},
                                       extras=[{"seed": used["seed"], "settings": used["settings"]}]),
                "used": [used]}

    def _pose_frames(self, job: Job, subject_id: str, doc: dict, key_path: Path, clip: str,
                     count: int, folder: Path, fw: int, fh: int, prompt: str,
                     negative: str | None) -> dict:
        """Draw one pose-locked frame per walk pose, then pack the sheet.

        Each frame gets its own OpenPose map from pose-draw. The frame is
        read back with sdpose. A read that misses the map is drawn again,
        up to three times. The frames that held are packed the way flatanim
        packs a strip."""
        from PIL import Image

        from depthdriver.studio.backend import ApiError
        from depthdriver.drivers import finish, poseframes
        from depthdriver.imaging import stack

        side_w, side_h = max(fw, 512), max(fh, 512)
        frames = []
        work = folder / "pose"
        work.mkdir(parents=True, exist_ok=True)
        # The plate's own pose places the upper arms the garment check reads.
        plate = poseframes.prepare_reference(
            key_path, work / "plate.png", width=side_w, height=side_h)
        plate_pose = poseframes.read_pose(
            self.game, plate, work / "plate-pose", client=self.comfy_client)
        for i in range(count):
            job.check_cancel()
            job.emit("stage", f"Drawing frame {i + 1} of {count}", 20 + int(50 * i / count))
            control = poseframes.draw_walk_map(
                self.game, work, i, width=side_w, height=side_h, client=self.comfy_client)
            held = None
            last_overlap = 0.0
            for attempt in range(poseframes.POSE_TRIES):
                drawn = poseframes.draw_frame(
                    self.game, key_path, control, work, prompt=prompt,
                    negative=negative,
                    seed=1000 + i * 17 + attempt, width=side_w, height=side_h,
                    client=self.comfy_client)
                read = poseframes.read_pose(self.game, drawn, work, client=self.comfy_client)
                last_overlap = poseframes.pose_overlap(control, read)
                lifted = poseframes.lift_holds(control, read)
                faced = poseframes.facing_holds(control, read)
                clothed = poseframes.garment_holds(plate, plate_pose, drawn, control)
                job.emit("log", f"flatanim: frame {i + 1} pose overlap {last_overlap:.2f}"
                                f"{'' if lifted else ', foot not lifted'}"
                                f"{'' if faced else ', turned from the map'}"
                                f"{'' if clothed else ', clothes left the plate'}")
                if poseframes.pose_holds(control, read) and clothed:
                    held = drawn
                    break
            if held is None:
                raise ApiError(502, f"frame {i + 1} missed its pose map or left the plate's clothes "
                                    f"after {poseframes.POSE_TRIES} draws (overlap {last_overlap:.2f})")
            try:
                held = poseframes.cut_to_plain(
                    self.game, held, work / f"plain-{i}", client=self.comfy_client)
            except RuntimeError as exc:
                raise ApiError(502, str(exc)) from None
            with Image.open(held) as im:
                frames.append(im.convert("RGBA"))
        aligned, align_report = stack.align(frames, mode="baseline")
        if align_report["problems"]:
            job.emit("log", f"flatanim: align — {align_report['message']}: " + "; ".join(align_report["problems"]))
        out_folder = self.wip() / "review" / f"{subject_id}-{clip}"
        out_folder.mkdir(parents=True, exist_ok=True)
        for i, frame in enumerate(aligned):
            frame.save(out_folder / f"down-{i:02d}.png")
        sheet, spec = finish.strip(aligned)
        sheet_path = out_folder / "down-sheet.png"
        sheet.save(sheet_path)
        job.emit("log", f"flatanim: {clip} — {count} pose frames")
        return {"ok": True, "clip": clip, "frames": count, "sheet_spec": spec,
                "added": self.register(subject_id, [sheet_path], job, {"clip": clip}),
                "used": []}

    def _i2v(self, job: Job, subject_id: str, args: dict) -> dict:
        """Prepare a video seed: fit the picture to the project's source size and write the clip's prompt.

        The seed is the subject's picture for the facing (the caller's picture, else the approved
        still of that view) fitted square on its bottom edge — the fit op — and the description
        is the step's recipe composed for a video, with the clip's action in the adjust words.
        The seed and the prompt are written and registered; making the video stays a separate
        run (dd run video, or the studio's video workflow when one is wired to a step)."""
        from depthdriver.studio.backend import ApiError
        from PIL import Image

        from depthdriver.imaging import crop
        from depthdriver.style import compose

        facing = str(args.get("facing") or "down")
        clip = str(args.get("clip") or "walk")
        view = {"down": "front", "up": "back", "left": "left", "right": "right"}.get(facing, "front")
        exclude = self._exclude_streams(args)
        doc = self._load_for_run(subject_id, exclude)
        step = job.step or ""
        fields = ((doc.get("sections") or {}).get(step) or {}).get("data") or {}
        if args.get("image"):
            src = self.resolve_file(str(args["image"]))
        else:
            row = (self._approved_row(doc, "still", view) or self._approved_row(doc, "still", "front")
                   or self._approved_row(doc, "still"))
            if row is None:
                raise ApiError(409, "Approve a picture first.", gate="approvals",
                               needed=["still"], missing=["picture"], cmd="i2v")
            src = self.resolve_file(row["path"])
        try:
            with Image.open(src) as im:
                picture = im.convert("RGBA")
                picture.load()
        except (OSError, ValueError):
            raise ApiError(400, f"{src.name} is not a picture DepthDriver can open") from None
        side = int(self.game.export.get("source_px") or 512)
        job.emit("stage", f"Fitting the {facing} picture to {side}x{side}", 30)
        seed = crop.fit(picture, (side, side), anchor="bottom")
        composed = compose.compose(self.game, doc["type"], step, kind="video", fields=fields,
                                   adjust=f"a short video clip, the {clip} action, in place, locked camera")
        prompt_text = str(composed.get("prompt") or "")
        folder = self.wip() / "gen" / f"{subject_id}-{step}"
        folder.mkdir(parents=True, exist_ok=True)
        seed_path = folder / f"{subject_id}-{step}-seed-{clip}-{facing}.png"
        seed.save(seed_path)
        prompt_path = folder / f"{subject_id}-{step}-seed-{clip}-{facing}-prompt.txt"
        prompt_path.write_text(prompt_text + "\n", encoding="utf-8")
        job.emit("log", f"i2v: seed for {clip} ({facing}) written; the video itself is not made yet")
        if exclude:
            job.emit("log", f"i2v: this seed was composed with the {', '.join(exclude)} "
                            "stream(s) left out of the subject, and its record says so.")
        job.check_cancel()
        return {"ok": True, "clip": clip, "facing": facing, "seed": self.rel(seed_path),
                "prompt": prompt_text,
                **({"streams_excluded": exclude} if exclude else {}),
                "added": self.register(subject_id, [seed_path], job,
                                       {"clip": clip, "facing": facing, "prompt": prompt_text,
                                        **({"streams_excluded": exclude} if exclude else {})})}

    def _cutout(self, job: Job, subject_id: str, args: dict) -> dict:
        """Cut the character's picture into a 2D cutout rig (drivers/cutout.py).

        The parts are named in the job's `parts` words, back to front. The picture is
        the caller's, else the subject's approved still (front first, the same
        fallback order i2v uses). The rig lands in the step's gen folder under
        `cutout/`: the stack picture first in the registered outputs (it is the
        layer set composited back into the original), then the part layers and
        the rest layer; the parts data file rides in the result, not the register."""
        from depthdriver.studio.backend import ApiError
        from depthdriver.comfy.client import ComfyCancelled
        from depthdriver.drivers import cutout as cutout_driver

        parts = cutout_driver.parse_parts(args.get("parts"))
        if not parts:
            raise ApiError(400, "Name the parts first, in back-to-front draw order (comma separated).")
        doc = self._load(subject_id)
        step = job.step or ""
        if args.get("image"):
            src = self.resolve_file(str(args["image"]))
        else:
            row = (self._body_picture(doc) or self._approved_row(doc, "still", "front")
                   or self._approved_row(doc, "still", "side")
                   or self._approved_row(doc, "still", "back") or self._approved_row(doc, "still"))
            if row is None:
                raise ApiError(409, "Approve a picture first.", gate="approvals",
                               needed=["still"], missing=["picture"], cmd="cutout")
            src = self.resolve_file(row["path"])
        folder = self.wip() / "gen" / f"{subject_id}-{step}" / "cutout"
        job.emit("stage", "Cutting the picture into parts", 5)
        try:
            report = cutout_driver.build_rig(
                self.game, src, parts, dest=folder, type_id=doc["type"], step=step,
                subject=subject_id, client=self.comfy_client,
                cancelled=lambda: job.cancel_requested,
                progress=lambda text, pct: job.emit("stage", text, pct))
        except ComfyCancelled:
            raise Cancelled() from None
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        for problem in report["problems"]:
            job.emit("log", problem)
        job.emit("log", f"cutout: {len(report['parts'])} part layer(s) plus the rest layer; stacked back, "
                        f"the character differs from the original by at most "
                        f"{report['stack_max_diff']} per channel")
        job.check_cancel()
        layers = ([Path(report["files"]["stack"])] + [Path(p) for p in report["files"]["parts"]]
                  + [Path(report["files"]["rest"])])
        used = [self._used_entry(plan, path) for plan, path in report["runs"]]
        return {"ok": True, "parts": report["parts"], "rest": report["rest"],
                "data": self.rel(Path(report["files"]["data"])),
                "added": self.register(subject_id, layers, job,
                                       {"parts": [p["name"] for p in report["parts"]]}),
                "used": used}

    def _overlay(self, job: Job, subject_id: str, args: dict) -> dict:
        """Make the worn pictures for the four facings, for one body type.

        Two ways in, per the catalog: a character with captured sheets — one sheet per piece
        from an animate render, in <wip>/review/<subject>-<clip>/<piece>/ — is restacked piece
        over piece (body first, then the stand-in piece order, then the rest by name). Anything
        else uses the subject's one picture: keyed off its plate first (the cutout driver's
        standing treatment of a generated picture, so the fit that follows seats the subject
        itself — whole, centred on the canvas's bottom edge — and not the generation's framing
        of it: an opaque plate picture's only box is its whole frame, so unkeyed the subject
        keeps whatever size and seat the generation happened to give it, issue #1694), then
        fitted to the project's canvas and placed by the offsets table's row for this body and
        facing (x, y, scale) where the subject lists one."""
        from depthdriver.studio.backend import ApiError
        from PIL import Image

        from depthdriver.drivers.animate import STAND_PIECES
        from depthdriver.imaging import crop, stack

        body = str(args.get("body") or "")
        facings = ("down", "left", "up", "right")
        doc = self._load(subject_id)
        step = job.step or ""
        folder = self.wip() / "gen" / f"{subject_id}-{step}"
        folder.mkdir(parents=True, exist_ok=True)
        made: list[Path] = []
        review = self.wip() / "review"
        candidates: list[tuple[float, dict]] = []
        if review.is_dir():
            for clip_folder in review.glob(f"{subject_id}-*"):
                if not clip_folder.is_dir():
                    continue
                pieces: dict[str, dict[str, Path]] = {}
                for piece_dir in sorted(p for p in clip_folder.iterdir() if p.is_dir()):
                    sheets = {f: piece_dir / f"{f}-sheet.png" for f in facings
                              if (piece_dir / f"{f}-sheet.png").is_file()}
                    if sheets:
                        pieces[piece_dir.name] = sheets
                if pieces:
                    candidates.append((clip_folder.stat().st_mtime, pieces))
        if candidates:
            candidates.sort(key=lambda c: c[0], reverse=True)
            pieces = candidates[0][1]
            order = [p for p in STAND_PIECES if p in pieces] + sorted(p for p in pieces if p not in STAND_PIECES)
            job.emit("stage", f"Restacking the captured pieces ({', '.join(order)})", 30)
            for facing in facings:
                layers = []
                for piece in order:
                    sheet_path = pieces[piece].get(facing)
                    if sheet_path is not None:
                        with Image.open(sheet_path) as im:
                            layer = im.convert("RGBA")
                            layer.load()
                        layers.append(layer)
                if not layers:
                    continue
                dest = folder / f"{subject_id}-{step}-overlay-{body}-{facing}.png"
                stack.restack(layers).save(dest)
                made.append(dest)
            if not made:
                raise ApiError(400, "the captured sheets hold none of the four facings")
            job.emit("log", f"overlay: restacked {len(made)} worn sheet(s) for body {body}")
            job.check_cancel()
            return {"ok": True, "body": body, "added": self.register(subject_id, made, job, {"body": body})}
        row = self._approved_row(doc, "still")
        if row is None:
            raise ApiError(409, "Approve a picture first.", gate="approvals",
                           needed=["still"], missing=["picture"], cmd="overlay")
        pic_path = self.resolve_file(row["path"])
        try:
            with Image.open(pic_path) as im:
                picture = im.convert("RGBA")
                picture.load()
        except (OSError, ValueError):
            raise ApiError(400, f"{pic_path.name} is not a picture DepthDriver can open") from None
        from depthdriver.drivers.cutout import keyed

        picture = keyed(picture)
        rows: list[dict] = []
        for section in (doc.get("sections") or {}).values():
            for r in ((section.get("data") or {}).get("offsets") or []):
                if isinstance(r, dict):
                    rows.append(r)
        canvas = int(self.game.export.get("canvas_px") or 128)
        job.emit("stage", f"Placing the picture on the {body} body", 30)
        fitted = crop.fit(picture, (canvas, canvas), anchor="bottom")
        placements: list[dict] = []
        for facing in facings:
            match = next((r for r in rows if str(r.get("body") or "") == body
                          and str(r.get("facing") or "") == facing), None)
            layer, ox, oy = fitted, 0, 0
            scale = 1.0
            if match is not None:
                try:
                    scale = float(match.get("scale") or 1)
                except (TypeError, ValueError):
                    scale = 1.0
                if scale and scale != 1.0:
                    layer = fitted.resize((max(1, round(canvas * scale)), max(1, round(canvas * scale))))
                try:
                    ox = int(match.get("x") or 0) + (canvas - layer.width) // 2
                    oy = int(match.get("y") or 0) + (canvas - layer.height)
                except (TypeError, ValueError):
                    ox, oy = (canvas - layer.width) // 2, canvas - layer.height
            dest = folder / f"{subject_id}-{step}-overlay-{body}-{facing}.png"
            stack.restack([layer], offsets=[(ox, oy)], size=(canvas, canvas)).save(dest)
            made.append(dest)
            # The placement this facing was given, and the seat it puts
            # the subject in (issue #2357, slice 3): the layer's own
            # silhouette — alpha over the guide checker's line, the
            # basis its seat read stands on — set at the offset the
            # placement applied, clipped to the canvas. Recorded in
            # the facings' own order, parallel to the kept pictures,
            # so the smoke runner can fold the seat read into the
            # entry and a placement claim can settle against it. The
            # restacked-sheets path above applies no placement and
            # records none.
            import numpy as np

            alpha = np.asarray(layer)[:, :, 3] > 127
            ys, xs = np.nonzero(alpha)
            if len(xs):
                seat_box = [max(0, int(xs.min()) + ox), max(0, int(ys.min()) + oy),
                            min(canvas, int(xs.max()) + 1 + ox), min(canvas, int(ys.max()) + 1 + oy)]
                seat_centre = [round(float(xs.mean()) + ox, 2), round(float(ys.mean()) + oy, 2)]
            else:
                seat_box, seat_centre = None, None
            placements.append({"facing": facing, "scale": scale, "x": ox, "y": oy,
                               "layer": [layer.width, layer.height], "canvas": canvas,
                               "box": seat_box, "centroid": seat_centre})
        job.emit("log", f"overlay: {len(made)} worn picture(s) for body {body} at {canvas}px")
        job.check_cancel()
        return {"ok": True, "body": body, "placements": placements,
                "added": self.register(subject_id, made, job, {"body": body})}

    def _export(self, job: Job, subject_id: str, args: dict) -> dict:
        from depthdriver.studio.backend import ApiError
        if job.cancel_requested:
            raise Cancelled()
        job.emit("stage", "Writing the export", 30)
        areas = [a for a in (args.get("areas") or []) if a] or None
        try:
            doc = self.store.export(subject_id, areas, bypass_hard=bool(args.get("bypass")))
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        job.check_cancel()  # a cancel asked during the write keeps the subject unmarked as exported
        job.emit("log", f"exported {doc['type']} {doc['id']} areas={len(doc['areas'])}")
        self.mark_exported(subject_id)
        return {"ok": True, "export": self.rel(self.store.export_path(doc)), "areas": doc["areas"],
                "exported_at": doc["exported_at"], "bypassed": doc.get("bypassed") or []}

    def take_model(self, cmd: str, holder: str, args: dict | None = None) -> str | None:
        """Hold the shared model slot. None when the command loads no model family, or in practice mode."""
        from depthdriver.studio.backend import ApiError
        family = self.commands.get(cmd, {}).get("family")
        gpu = self.commands[cmd].get("gpu")
        if cmd == "frame" and (args or {}).get("remove_background"):
            family, gpu = "birefnet", True  # background removal runs BiRefNet (#3087)
        if self.simulated or not family or not gpu:
            return None
        try:
            self.store.acquire_lock(family, holder)
        except ValueError as exc:
            raise ApiError(409, str(exc)) from None
        return family

    def give_model(self, holder: str) -> None:
        self.store.release_lock(holder)

    def cancel(self, job: Job) -> None:
        self.store.request_cancel(job.id)
        job.cancel_requested = True
        if job.cancel_hook:
            job.cancel_hook()
