"""The Subjects page's backend family, split out of studio/backend.py
(#680): the subject list and one subject's full page payload, the
record helpers a generation run reads through (the stream exclusion,
the per-request reference pick, the ablated load), the chain-edits and
per-step-preview saves from the steps editor, and the lore upload.

The methods live on SubjectsMixin and Backend composes it, so the
routes and the practice backend meet exactly where they always did.
ApiError and UI_KEY are imported inside the methods that use them, the
way studio/hardware.py does it: backend imports this module at its top
level, so a module-level import back would be a cycle. The family's
other names come from their true homes — the data layer's lore and
graph helpers, the core chain module, the host's `who`.
"""

from __future__ import annotations

import base64
import copy
from pathlib import Path

from depthdriver.config.host import who
from depthdriver.core import chain
from depthdriver.data import LORE_EXTS, MAX_LORE_BYTES, load_relations, project_record
from depthdriver.data import graph as data_graph
from depthdriver.data import upload_lore as data_upload_lore


class SubjectsMixin:
    """The subjects surface of the studio backend, held as a mixin so
    backend.py stays the one façade (Backend, ApiError, NotWired) while
    this surface's methods live in their own module, unchanged."""

    def list_subjects(self) -> list[dict]:
        # One picture scan serves every subject's pending count
        # (#1961); without it each subject's stills rescan the whole
        # scratch folders and the list is quadratic in store size.
        with self._one_scan():
            return self._list_subjects()

    def _list_subjects(self) -> list[dict]:
        rows = []
        for row in self.store.list_subjects():
            try:
                doc = self.store.load(row["id"])
            except ValueError:
                rows.append({**row, "broken": True})
                continue
            rows.append({**row, "hard": len(doc["dirty"]["hard"]), "soft": len(doc["dirty"]["soft"]),
                         "exported_at": doc.get("exported_at"), "pending": self._pending(doc)})
        return rows

    def _load(self, subject_id: str) -> dict:
        from depthdriver.studio.backend import ApiError
        try:
            return self.store.load(subject_id)
        except ValueError as exc:
            raise ApiError(404, str(exc)) from None

    def holds_a_body(self) -> bool:
        """Whether any subject in the store holds a 3D body (issue #2504):
        a mesh-family file standing on its record in a state that stands.
        A held body is work the project has already called for, whatever
        its [uses] say. A store that will not read answers True — the fix
        stands rather than hide behind a failed read; the doctor's game
        half names store problems on its own lines. The doctor asks this
        here, through the Studio, since the layout moves (issue #1794)
        took its own direct store read out of the handler."""
        from depthdriver.core import pictures as picreg

        try:
            for row in self.store.list_subjects():
                doc = self.store.load(row["id"])
                for entry in picreg.registry(doc).values():
                    if not isinstance(entry, dict):
                        continue
                    if entry.get("state") not in ("pending", "approved"):
                        continue
                    standing = picreg.picture_file(entry)
                    if standing and Path(str(standing)).suffix.lower() in (".glb", ".gltf", ".obj"):
                        return True
        except Exception:
            return True
        return False

    def _exclude_streams(self, args: dict) -> list[str]:
        """The stream names a job's args leave out of its run (`exclude_streams`:
        a list of names, or one comma-joined string), or [] when the job names
        none. A malformed ask refuses in plain words — a run that meant to
        ablate must never silently run whole (issue #744)."""
        from depthdriver.studio.backend import ApiError
        raw = (args or {}).get("exclude_streams")
        if raw is None or raw == "" or raw == []:
            return []
        if isinstance(raw, str):
            names = [part.strip() for part in raw.split(",")]
        elif isinstance(raw, (list, tuple)):
            names = [str(part).strip() for part in raw]
        else:
            raise ApiError(400, "exclude_streams must be a list of stream names")
        names = [name for name in names if name]
        if not names:
            raise ApiError(400, "exclude_streams names no streams")
        return names

    def _ref_pick(self, args: dict) -> tuple[list[str], list[str]]:
        """The per-request reference pick a job's args carry (`pick_refs`:
        pool entries the user chose for this run, leading its references;
        `drop_refs`: refs the user left out of this run), each a list of
        names in the user's order, or [] when the job names none. The pick
        is spent with the run — the pool and the defaults underneath are
        untouched (issue #766, design Job 7). A malformed ask refuses in
        plain words, like the stream exclusion beside it."""
        from depthdriver.studio.backend import ApiError
        out: list[list[str]] = []
        for key in ("pick_refs", "drop_refs"):
            raw = (args or {}).get(key)
            if raw is None or raw == "" or raw == []:
                out.append([])
                continue
            if isinstance(raw, str):
                names = [part.strip() for part in raw.split(",")]
            elif isinstance(raw, (list, tuple)):
                names = [str(part).strip() for part in raw]
            else:
                raise ApiError(400, f"{key} must be a list of reference names")
            out.append([name for name in names if name])
        return out[0], out[1]

    def _load_for_run(self, subject_id: str, exclude: list[str]) -> dict:
        """The record a generation run reads: whole, or — when the job leaves
        streams out — the projection (see data.project_record), so the fields
        the run picks come from the ablated copy. The stored record is never
        altered, and a projection can never be saved, so a handler running
        from it cannot write an ablated record back."""
        from depthdriver.studio.backend import ApiError
        doc = self._load(subject_id)
        if not exclude:
            return doc
        try:
            return project_record(self.game, doc, exclude)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None

    def _ui(self, doc: dict) -> dict:
        from depthdriver.studio.backend import UI_KEY
        ui = doc.setdefault(UI_KEY, {})
        ui.setdefault("schema", "dd.studio/1")
        for key, empty in (("history", []), ("steps", {}), ("overrides", {})):
            ui.setdefault(key, copy.deepcopy(empty))
        return ui

    def _pending(self, doc: dict) -> int:
        return sum(1 for s in self.stills(doc) if s["state"] == "pending")

    def show(self, subject_id: str, busy: dict[str, str] | None = None) -> dict:
        # The page's stills read rides the one-scan scope (#1961), so
        # its candidate ownership is settled in one pass over the
        # store instead of a fresh subject-search.
        with self._one_scan():
            return self._show(subject_id, busy)

    def _show(self, subject_id: str, busy: dict[str, str] | None = None) -> dict:
        from depthdriver.studio.backend import UI_KEY
        doc = self._load(subject_id)
        # Links are stored once, on the record that made them; the page shows
        # both directions, with links in named by the inverse relation.
        subject_graph = data_graph(self.store, doc["type"], subject_id)
        links = [{"rel": n["rel"], "id": n["id"], **n["props"], "about": n["about"],
                  "phase": n["phase"], "direction": n["direction"],
                  "from_kind": n["from_kind"], "to_kind": n["to_kind"],
                  "participation": n["participation"],
                  "type": n["type"], "name": n["name"], "missing": n["type"] is None}
                 for n in subject_graph["neighbours"]]
        stills = self.stills(doc)
        # An image field's value names a picture relative to the content
        # root; the field editor's preview needs that root in the file
        # route's game-relative form, so it rides on the field spec here
        # (a copy — the type's own declaration is never annotated).
        content_root = self.layout.subjects.parent.resolve()
        try:
            content_rel = content_root.relative_to(self.root.resolve()).as_posix()
        except ValueError:
            content_rel = ""
        if content_rel == ".":
            content_rel = ""
        facets = [{"id": fid, "label": (spec.get("label") or fid), "kind": spec.get("kind") or "object",
                   "fields": [{**f, **({"file_base": content_rel} if f.get("kind") == "image" else {})}
                              for f in spec.get("fields") or []]}
                  for fid in self.game.facets(doc["type"])
                  for spec in [self.game.facet_spec(doc["type"], fid)] if spec is not None]
        try:
            relations = [r for r in load_relations(self.game)["relations"]
                         if doc["type"] in (r.get("from") or [])]
        except ValueError:
            relations = []  # a broken relations.yaml is dd check's job; the page still opens
        source = self.layout.subjects / doc["type"] / f"{doc['id']}.md"
        steps = self.step_states(doc, stills, busy)
        try:
            inst_marks = self.status.load().get("instances") or {}
        except ValueError:
            inst_marks = {}  # damaged marks are the Build page's problem; the subject still opens
        chain_info = {
            "edits": copy.deepcopy((doc.get("chain") or {}).get("edits") or []),
            "base": chain.base_instances(self.game, doc["type"]),
            "kinds": [{"id": k, "label": v["label"], "takes": v["takes"], "gives": v["gives"],
                       "actions": v["actions"]}
                      for k, v in sorted(chain.kinds().items())],
            "marked": [r["id"] for r in steps if f"{doc['type']}/{r['id']}" in inst_marks],
            "preview": bool((doc.get(UI_KEY) or {}).get("preview")),
        }
        scenario_label = ""
        if doc.get("scenario"):
            from depthdriver.catalog import scenarios as scenarios_mod
            scenario = scenarios_mod.get_scenario(self.game.root, str(doc["scenario"]).rpartition("@")[0])
            scenario_label = (scenario or {}).get("label") or ""
        return {"subject": doc, "links": links, "pair_records": subject_graph["pair_records"],
                "subject_of": subject_graph["subject_of"],
                "stills": stills, "reviews": self.reviews(doc),
                "gates": self.gates(doc, stills), "steps": steps,
                "facets": facets, "relations": relations, "chain_info": chain_info,
                "scenario_label": scenario_label, "refs": self.refs_payload(doc, stills),
                "source_file": self.rel(source) if source.is_file() else None,
                "overrides": (doc.get(UI_KEY) or {}).get("overrides") or {}}

    def set_chain(self, subject_id: str, body: dict) -> dict:
        """Replace a subject's chain edits from the steps editor (the same edits
        `dd data set ... chain.edits` writes). The data layer's chain-edits
        body is the one writer (DD #2872): it validates the edits against
        the chain and signs; this operation only loads, saves and answers."""
        from depthdriver import data as data_mod
        from depthdriver.studio.backend import ApiError
        doc = self._load(subject_id)
        try:
            data_mod._apply_chain_edits(self.store, doc, doc["type"], body.get("edits"),
                                        by=body.get("by"))
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        self.store.save(doc, propagate=False)
        return self.show(subject_id)

    def set_preview(self, subject_id: str, body: dict) -> dict:
        """S9: per-step previews on or off for this subject. A debug view, off by
        default: each step row then names the picture the chain holds after it."""
        doc = self._load(subject_id)
        ui = self._ui(doc)
        if body.get("on"):
            ui["preview"] = True
        else:
            ui.pop("preview", None)
        self.store.save(doc, propagate=False)
        return self.show(subject_id)

    def upload_lore(self, body: dict) -> dict:
        """A markdown file upload becomes a lore subject (data layer); anything else is refused in plain words."""
        from depthdriver.studio.backend import ApiError
        filename = str(body.get("filename") or "")
        if Path(filename).suffix.lower() not in LORE_EXTS:
            raise ApiError(400, "upload a markdown file (.md)")
        try:
            raw = base64.b64decode(str(body.get("data") or ""), validate=True)
        except ValueError:
            raise ApiError(400, "upload data is not base64") from None
        if not raw or len(raw) > MAX_LORE_BYTES:
            raise ApiError(400, "upload is empty or over 1 MB")
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise ApiError(400, "the file is not text") from None
        try:
            return data_upload_lore(self.store, filename, text,
                                    name=(str(body.get("name") or "") or None), by=who())
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
