"""The Studio's 2D body route (issue #3044): which actions a sprite-route
subject is offered, and the clips made from its approved picture."""
from __future__ import annotations

import numpy as np

from depthdriver.core import bodyroute, flow
from depthdriver.core.jobs import Job


class SpritesMixin:
    def offered_actions(self, row: dict, hidden: dict[str, str], type_id: str | None = None) -> list[str]:
        """A step's actions as the Studio offers them. Where bodies are 2D only,
        an animation step also offers the cutout rig, and an isolated picture
        step also offers frame, so its background can be removed (#3067)."""
        actions = list(row["actions"])
        needs = row.get("needs") or []
        if "clips" in needs and "cutout" not in actions and bodyroute.sprite_only(self.game):
            actions.append("cutout")
        if type_id and "pictures" in needs and ("generate" in actions or "variant" in actions) \
                and "frame" not in actions and bodyroute.sprite_only(self.game) \
                and (self.game.recipe(type_id, row["id"]) or {}).get("role") == "isolated":
            actions.append("frame")
        return [a for a in actions if a not in hidden]

    def _body_steps(self, doc: dict) -> list[tuple[str, str]]:
        """(step, route) for each of the subject's body steps, in step order."""
        out = []
        for row in flow.plan(self.game, doc["type"], (doc.get("chain") or {}).get("edits")):
            if "mesh" not in row["needs"] or row.get("bypassed"):
                continue
            data = ((doc.get("sections") or {}).get(row["id"]) or {}).get("data")
            out.append((row["id"], bodyroute.step_route(self.game, row, data) or "mesh"))
        return out

    def sprite_subject(self, doc: dict) -> bool:
        bodies = self._body_steps(doc)
        return bool(bodies) and all(route == "sprite" for _s, route in bodies)

    def _body_picture(self, doc: dict) -> dict | None:
        """The approved picture of the subject's body: the latest body step's
        front view, else its newest picture. None when no body step holds one."""
        stills = [s for s in self.stills(doc) if s.get("kind") == "still" and s.get("state") == "approved"]
        for step, _route in reversed(self._body_steps(doc)):
            mine = [s for s in stills if s.get("step") == step]
            if mine:
                return next((s for s in mine if self._still_view(s) == "front"), mine[0])
        return None

    def _sprite_animate(self, job: Job, subject_id: str, doc: dict, clip: str) -> dict:
        from PIL import Image

        from depthdriver.drivers import cutout, finish, spriteanim
        from depthdriver.studio.backend import ApiError

        step = job.step or ""
        row = self._body_picture(doc)
        if row is None:
            raise ApiError(409, "Approve a body picture first.", gate="approvals",
                           needed=["still"], missing=["picture"], cmd="animate")
        src = self.resolve_file(row.get("kept") or row["path"])
        rig = spriteanim.load_rig(self.wip() / "gen" / f"{subject_id}-{step}" / "cutout")
        job.emit("stage", f"Moving the picture for {clip}", 30)
        with Image.open(src) as im:
            picture = cutout.keyed(im)
        size = int(self.game.export.get("canvas_px") or 128)
        try:
            frames = spriteanim.render(picture, clip, size=size, rig=rig)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        folder = self.wip() / "review" / f"{subject_id}-{clip}"
        folder.mkdir(parents=True, exist_ok=True)
        for old in self._clip_frames(subject_id, clip):
            old.unlink()
        for i, frame in enumerate(frames):
            frame.save(folder / f"down-{i:02d}.png")
        sheet, spec = finish.strip(frames)
        path = folder / f"{subject_id}-{clip}-{job.id[:6]}.png"
        sheet.save(path)
        model = "cutout" if rig else "sprite"
        job.emit("log", f"animate: {clip} — {len(frames)} 2D frames from {src.name}"
                        + (", with the cutout rig's parts" if rig else ""))
        job.check_cancel()
        return {"ok": True, "clip": clip, "model": model, "frames": len(frames), "facings": ["down"],
                "sheet_spec": spec, "added": self.register(subject_id, [path], job, {"clip": clip, "model": model})}

    def _keep_sheets(self, job: Job, subject_id: str, sheets: dict, frames: dict) -> None:
        """Record each packed sheet's clip and layout and keep it approved (#3049):
        a sheet is the approved clip's own frames laid out again, so it stands
        on that clip's approval."""
        from depthdriver.core import pictures as picreg

        doc = self._load(subject_id)
        approvers = {e.get("clip"): e.get("state_by") for e in picreg.registry(doc).values()
                     if isinstance(e, dict) and e.get("clip") and e.get("state") == "approved"}
        for clip, rel in sheets.items():
            entry = picreg.find_by_file(doc, rel)
            if entry is None:
                continue
            entry["sheet_of"], entry["layout"] = clip, frames[clip]
            picreg.judge(doc, entry, "approved", step=job.step or entry.get("step"),
                         kept=self._keep(doc, rel, entry.get("kept")), by=approvers.get(clip))
        self.store.save(doc, propagate=False)

    def _without_background(self, job: Job, subject_id: str | None, src, picture):
        """`picture` with its background removed by the BiRefNet mask (#3067), and the run's record."""
        import numpy as np
        from PIL import Image

        from depthdriver.comfy.client import ComfyCancelled
        from depthdriver.core.jobs import Cancelled
        from depthdriver.drivers import run as runner
        from depthdriver.studio.backend import ApiError

        doc = self._load(subject_id) if subject_id else {}
        folder = self.wip() / "masks" / job.id
        folder.mkdir(parents=True, exist_ok=True)
        flat = folder / "input.png"
        picture.convert("RGB").save(flat)
        job.emit("stage", "Removing the background", 15)
        try:
            plan = runner.run(self.game, "segment", workflow="birefnet-v2", client=self.comfy_client,
                              dest=folder / "mask", type_id=doc.get("type") or "item",
                              step=job.step or "art", subject=subject_id, images=[flat],
                              cancelled=lambda: job.cancel_requested)
        except ComfyCancelled:
            raise Cancelled() from None
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        with Image.open(plan.dest) as im:
            mask = im.convert("L").resize(picture.size, Image.BILINEAR)
        alpha = np.asarray(mask, dtype=np.float32)
        # The mask's body sits just under full white; stretch it so the subject is solid.
        alpha = ((alpha - 16) * 255 / 200).clip(0, 255)
        alpha = np.minimum(alpha, np.asarray(picture.getchannel("A"), dtype=np.float32))
        alpha = _clean_matte(np.asarray(picture.convert("RGB")), alpha)
        if not (alpha >= 128).any():
            raise ApiError(400, "No subject was found in the picture to keep.")
        out = picture.copy()
        out.putalpha(Image.fromarray(alpha.astype(np.uint8), "L"))
        return out, self._used_entry(plan, plan.dest)


def _from_border(open_):
    """The open pixels connected to the picture's border."""
    seen = np.zeros(open_.shape, dtype=bool)
    seen[0, :] = open_[0, :]
    seen[-1, :] = open_[-1, :]
    seen[:, 0] = open_[:, 0]
    seen[:, -1] = open_[:, -1]
    while True:
        grown = seen.copy()
        grown[1:, :] |= seen[:-1, :]
        grown[:-1, :] |= seen[1:, :]
        grown[:, 1:] |= seen[:, :-1]
        grown[:, :-1] |= seen[:, 1:]
        grown &= open_
        if np.array_equal(grown, seen):
            return seen
        seen = grown


def _clean_matte(rgb, alpha):
    """Clear plate colour the mask left, and restore a plate-coloured face the mask dropped
    when that face is enclosed by the subject (#3087)."""
    border = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]]).astype(np.float32)
    plate = np.median(border, axis=0)
    similar = np.sqrt(((rgb.astype(np.float32) - plate) ** 2).sum(axis=2)) < 48
    alpha = alpha.copy()
    alpha[similar & _from_border(similar | (alpha < 128))] = 0
    holes = (alpha < 128) & ~_from_border(alpha < 128)
    alpha[holes] = 255
    return alpha
