"""One subject's reference, split out of studio/backend.py (#680):
the setter behind POST /subjects/{id}/reference — an uploaded picture
kept under the subject's wip folder, a plain link, or a post link
whose host and shape are checked against POST_HOSTS.

The method lives on ReferenceMixin and Backend composes it, so the
route meets it exactly where it always did. ApiError and the upload
limits (STILL_EXT, MAX_UPLOAD) are imported inside the method that
uses them, the way studio/hardware.py does it: backend imports this
module at its top level, so a module-level import back would be a
cycle, and the limits are shared with sections that stayed in
backend.py. POST_HOSTS was read only by this section, so it moved
with it; the clock comes from depthdriver.core.store, its true home.
"""

from __future__ import annotations

import base64
import re
from pathlib import Path
from urllib.parse import urlparse

from depthdriver.core.store import now

POST_HOSTS = {"x.com", "www.x.com", "twitter.com", "www.twitter.com", "mobile.twitter.com"}


class ReferenceMixin:
    """The reference surface of the studio backend, held as a mixin so
    backend.py stays the one façade (Backend, ApiError, NotWired)
    while this surface's method lives in its own module, unchanged."""

    def set_reference(self, subject_id: str, body: dict) -> dict:
        from depthdriver.studio.backend import ApiError, MAX_UPLOAD, STILL_EXT

        doc = self._load(subject_id)
        kind = body.get("kind")
        ref: dict = {"kind": kind, "at": now()}
        if kind == "upload":
            name = re.sub(r"[^A-Za-z0-9._-]+", "-", str(body.get("filename") or "reference.png")).strip("-.") or "reference.png"
            if Path(name).suffix.lower() not in STILL_EXT:
                raise ApiError(400, "upload a png, jpg or webp")
            try:
                raw = base64.b64decode(str(body.get("data") or ""), validate=True)
            except ValueError:
                raise ApiError(400, "upload data is not base64") from None
            if not raw or len(raw) > MAX_UPLOAD:
                raise ApiError(400, "upload is empty or over 25 MB")
            dest = self.wip() / "ref" / subject_id / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(raw)
            ref["path"] = self.rel(dest)
        elif kind in ("url", "post"):
            value = str(body.get("value") or "").strip()
            url = urlparse(value)
            if url.scheme not in ("http", "https") or not url.netloc:
                raise ApiError(400, "enter a full http(s) link")
            if kind == "post" and (url.netloc.lower() not in POST_HOSTS or "/status/" not in url.path):
                raise ApiError(400, "a post link looks like https://x.com/NAME/status/ID")
            ref["url"] = value
        else:
            raise ApiError(400, "kind is upload, url or post")
        self._ui(doc)["reference"] = ref
        self.store.save(doc, propagate=False)
        return ref
