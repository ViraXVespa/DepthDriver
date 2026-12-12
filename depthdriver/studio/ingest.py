"""The ingest (outside art) family, split out of studio/backend.py
(#680): storing an uploaded sprite sheet (or single picture) in a
subject's ingest folder, uncommitted, and the slicing preview that
shows the declared grid's frames before anything is registered. This
is the studio backend's ingest surface only — the slicing engine it
previews with is depthdriver/ingest.py, the CLI-level module the
preview calls, which is a different thing that happens to share the
name.

The methods live on IngestMixin and Backend composes it, so the
routes and the practice backend meet exactly where they always did.
ApiError and the upload limits (STILL_EXT, MAX_UPLOAD) are imported
inside the methods that use them, the way studio/hardware.py does it:
backend imports this module at its top level, so a module-level
import back would be a cycle — and the limits stay backend's, shared
with the reference span that remains there.
"""

from __future__ import annotations

import base64
import re
from pathlib import Path


class IngestMixin:
    """The ingest (outside art) surface of the studio backend, held
    as a mixin so backend.py stays the one façade (Backend, ApiError,
    NotWired) while this surface's methods live in their own module,
    unchanged."""

    def ingest_source(self, subject_id: str, body: dict) -> dict:
        """Store an uploaded sprite sheet (or single picture) in the subject's
        ingest folder, uncommitted: nothing is registered until the ingest job
        runs. Returns where it landed and its size, so the page can ask for the
        slicing preview. The stored name is the upload's own name, sanitised —
        it is the name the provenance record will carry."""
        from depthdriver.studio.backend import ApiError, MAX_UPLOAD, STILL_EXT
        self._load(subject_id)
        name = re.sub(r"[^A-Za-z0-9._-]+", "-", str(body.get("filename") or "sheet.png")).strip("-.") or "sheet.png"
        if Path(name).suffix.lower() not in STILL_EXT:
            raise ApiError(400, "upload a png, jpg or webp")
        try:
            raw = base64.b64decode(str(body.get("data") or ""), validate=True)
        except ValueError:
            raise ApiError(400, "upload data is not base64") from None
        if not raw or len(raw) > MAX_UPLOAD:
            raise ApiError(400, "upload is empty or over 25 MB")
        dest = self.wip() / "ingest" / subject_id / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw)
        try:
            from PIL import Image

            with Image.open(dest) as im:
                width, height = im.size
        except (OSError, ValueError):
            dest.unlink(missing_ok=True)
            raise ApiError(400, f"{name} is not a picture DepthDriver can open") from None
        return {"source": self.rel(dest), "name": name, "width": width, "height": height}

    def ingest_preview(self, subject_id: str, body: dict) -> dict:
        """Slice a stored sheet by the declared grid and write the slices where
        the page can show them — the slicing is shown before it is committed.
        Preview files are scratch only: they are never registered, and the
        ingest job re-slices from the sheet itself when it runs."""
        from depthdriver.studio.backend import ApiError

        from PIL import Image

        from depthdriver import ingest as ingest_mod

        self._load(subject_id)
        src = self.resolve_file(str(body.get("source") or ""))
        try:
            cols, rows = int(body.get("cols") or 1), int(body.get("rows") or 1)
        except (TypeError, ValueError):
            raise ApiError(400, "columns and rows must be whole numbers") from None
        try:
            with Image.open(src) as im:
                picture = im.convert("RGBA")
                picture.load()
            out = ingest_mod.slice_grid(picture, cols, rows)
        except (OSError, ValueError) as exc:
            raise ApiError(400, str(exc)) from None
        folder = self.wip() / "ingest" / subject_id / "preview"
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.glob("frame-*.png"):
            old.unlink()
        frames = []
        for i, frame in enumerate(out["frames"]):
            path = folder / f"frame-{i:02d}.png"
            frame.save(path)
            frames.append(self.rel(path))
        return {"source": self.rel(src), "width": picture.width, "height": picture.height,
                "cell": list(out["cell"]), "frames": frames, "skipped": out["skipped"]}
