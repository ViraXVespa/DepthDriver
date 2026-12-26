"""The References door's pool family, split out of studio/backend.py
(#680): one subject's reference pool against its plan — the payload
that shows the pool tree with a display path per kept entry and the
pictures in the subject's own folder that no entry names yet, and the
actions that grow and arrange the pool (an upload joining it, a kept
picture joining where it sits, placing, removing and seeding an
entry). The door's other families already live in their own modules
(ref_rules.py for the Situations payload, ref_fills.py for the gap
fills, ref_families.py for the Families editor); this module holds
only the pool span backend.py's banner held, and is named for the
surface the way the other split modules are.

The methods live on ReferencesMixin and Backend composes it, so the
routes and the practice backend meet exactly where they always did.
ApiError and the upload limits (STILL_EXT, MAX_UPLOAD) are imported
inside the methods that use them, the way studio/hardware.py does it:
backend imports this module at its top level, so a module-level import
back would be a cycle — and the limits stay backend's, shared with the
reference and ingest spans that remain there. The family's other names
come from their true homes — the data layer's reference-pool functions
and tree, and the door's own sibling modules under the same aliases
backend used.
"""

from __future__ import annotations

import base64
import re
from pathlib import Path

from depthdriver.data import add_ref as data_add_ref
from depthdriver.data import place_ref as data_place_ref
from depthdriver.data import ref_tree
from depthdriver.data import remove_ref as data_remove_ref
from depthdriver.data import seed_ref as data_seed_ref
from depthdriver.studio import ref_families as studio_ref_families
from depthdriver.studio import ref_fills as studio_ref_fills
from depthdriver.studio import ref_rules as studio_ref_rules


class ReferencesMixin:
    """The references (pool) surface of the studio backend, held as a
    mixin so backend.py stays the one façade (Backend, ApiError,
    NotWired) while this surface's methods live in their own module,
    unchanged."""

    def refs_payload(self, doc: dict, stills: list[dict] | None = None) -> dict:
        """The References door's payload: the subject's pool against its plan.

        The tree comes from the data layer (computed from the families, never
        stored); this adds what the page needs to show it — a display path per
        entry whose file is there (the file route's project-relative form), and
        the pictures in the subject's own folder that no entry names yet, so
        one can be added where it sits instead of uploaded a second time.
        (The stills list is the page's scratch pictures, not the committed
        folder, so the folder is read directly.)
        """
        from depthdriver.data import REF_EXTS

        tree = ref_tree(self.store, doc["type"], doc["id"])
        # Entry paths are relative to the content root of THIS layout (the
        # real content folder, or practice mode's simulated one) — the same
        # root the data layer resolves them against.
        content_root = self.layout.subjects.parent
        pooled = set()
        for entry in tree["pool"]:
            pooled.add((content_root / entry["path"]).resolve())
            entry["name"] = Path(entry["path"]).name
            entry["file"] = self.rel(content_root / entry["path"]) if entry["exists"] else None
        folder = self.layout.subjects / doc["type"] / doc["id"]
        addable = []
        if folder.is_dir():
            for path in sorted(folder.rglob("*")):
                if (path.is_file() and path.suffix.lower() in REF_EXTS
                        and not self.hidden(path.name) and path.resolve() not in pooled):
                    addable.append({"path": self.rel(path), "name": path.name})
        tree["addable"] = addable
        tree["situations"] = studio_ref_rules.rules_payload(self, doc)
        tree["fills"] = studio_ref_fills.fills_payload(self, doc)
        tree["families_editor"] = studio_ref_families.families_payload(self)
        tree["facet_note"] = studio_ref_families.facet_note(self, doc)
        return tree

    def refs_add_upload(self, subject_id: str, body: dict) -> dict:
        """An uploaded picture joins the pool: the upload is scratch, the pool
        copy the data layer makes is the keeper — placed automatically, which
        is the common case Vira named (uploaded via the studio)."""
        from depthdriver.studio.backend import ApiError, MAX_UPLOAD, STILL_EXT
        doc = self._load(subject_id)
        name = re.sub(r"[^A-Za-z0-9._-]+", "-", str(body.get("filename") or "reference.png")).strip("-.") or "reference.png"
        if Path(name).suffix.lower() not in STILL_EXT:
            raise ApiError(400, "upload a png, jpg or webp")
        try:
            raw = base64.b64decode(str(body.get("data") or ""), validate=True)
        except ValueError:
            raise ApiError(400, "upload data is not base64") from None
        if not raw or len(raw) > MAX_UPLOAD:
            raise ApiError(400, "upload is empty or over 25 MB")
        scratch = self.wip() / "ref-upload" / subject_id / name
        scratch.parent.mkdir(parents=True, exist_ok=True)
        scratch.write_bytes(raw)
        try:
            data_add_ref(self.store, doc["type"], subject_id, scratch,
                         family=body.get("family") or None, slot=body.get("slot") or None,
                         source_kind="provided")
        finally:
            scratch.unlink(missing_ok=True)
        return self.show(subject_id)

    def refs_add_kept(self, subject_id: str, body: dict) -> dict:
        """One of the subject's own kept pictures joins the pool where it sits."""
        from depthdriver.studio.backend import ApiError
        doc = self._load(subject_id)
        src = self.resolve_file(str(body.get("path") or ""))
        folder = (self.layout.subjects / doc["type"] / subject_id).resolve()
        if src.parent != folder and folder not in src.parents:
            raise ApiError(400, "that picture is not in this subject's folder")
        data_add_ref(self.store, doc["type"], subject_id, src,
                     family=body.get("family") or None, slot=body.get("slot") or None,
                     source_kind="kept")
        return self.show(subject_id)

    def refs_place(self, subject_id: str, body: dict) -> dict:
        doc = self._load(subject_id)
        data_place_ref(self.store, doc["type"], subject_id, str(body.get("name") or ""),
                       family=body.get("family") or None, slot=body.get("slot") or None)
        return self.show(subject_id)

    def refs_remove(self, subject_id: str, body: dict) -> dict:
        doc = self._load(subject_id)
        data_remove_ref(self.store, doc["type"], subject_id, str(body.get("name") or ""))
        return self.show(subject_id)

    def refs_seed(self, subject_id: str, body: dict) -> dict:
        doc = self._load(subject_id)
        data_seed_ref(self.store, doc["type"], subject_id, str(body.get("name") or ""),
                      slot=str(body.get("slot") or "front"))
        return self.show(subject_id)
