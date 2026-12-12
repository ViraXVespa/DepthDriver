"""Real backend: the studio's adapter over the subject store and (as milestones land) the drivers.

Store work is real: subjects, steps, approvals (approved files are copied into the committed store),
links, flags, export, and the Working / Broken marks in the game's store with the generated Build list.
Every action DepthDriver has not ported yet raises NotWired; the page says "Not set up yet" and the
Build list shows it. UI-owned fields live under `studio` on the record.
"""
from __future__ import annotations

import base64
import copy
import json
import re
import secrets
import shutil
import time
from pathlib import Path
from urllib.parse import urlparse

from depthdriver import shared
from depthdriver.config.host import host_path, load_host, update_host, who
from depthdriver.config.load import Game
from depthdriver.core import buildlist, catalog, chain, flow, profiles, roadmap
from depthdriver.core.backends import db_path_for
from depthdriver.core.status import Status, now_minute
from depthdriver.core.store import Layout, Store, now
from depthdriver.data.suggest import ollama_ask, suggest_tags as data_suggest_tags
from depthdriver.studio import hardware as studio_hardware
from depthdriver.studio.benchmarks import BenchmarksMixin
from depthdriver.studio.feedback import FeedbackMixin
from depthdriver.studio.recipes import RecipesMixin
from depthdriver.studio.scenarios import ScenariosMixin
from depthdriver.studio.subjects import SubjectsMixin
from depthdriver.studio.marks import MarksMixin
from depthdriver.studio.steps import StepsMixin
from depthdriver.studio.references import ReferencesMixin
from depthdriver.studio.ingest import IngestMixin
from depthdriver.studio.jobs import JobsMixin
from depthdriver.studio.stills import StillsMixin
from depthdriver.studio.panels import PanelsMixin
from depthdriver.studio.tiles import TilesMixin
from depthdriver.studio.picchecks import PictureChecksMixin
from depthdriver.style import packs as packs_mod

UI_KEY = "studio"

_BRIGHTNESS_MEAN_CACHE: dict[tuple[str, int, int], float] = {}


def _kept_picture_brightness_mean(path: Path) -> float | None:
    """A kept smoke picture's measured mean brightness (issue #1055), or
    None when the file does not decode — a corrupt kept file is a note
    on the page, never a failed payload. Cached on the file's own stamp
    (path, mtime, size): a kept slot is replaced wholesale when a new
    run lands, so a changed picture is a changed key and a stale number
    is never served for its successor."""
    try:
        stamp = path.stat()
    except OSError:
        return None
    key = (str(path), stamp.st_mtime_ns, stamp.st_size)
    if key in _BRIGHTNESS_MEAN_CACHE:
        return _BRIGHTNESS_MEAN_CACHE[key]
    from depthdriver.smoke.verdicts import picture_stats

    try:
        mean = float(picture_stats(path)["brightness_mean"])
    except (OSError, ValueError, KeyError):
        return None
    _BRIGHTNESS_MEAN_CACHE[key] = mean
    return mean


STILL_EXT = {".png", ".jpg", ".jpeg", ".webp"}
MAX_UPLOAD = 25 * 1024 * 1024
SETTING_KEYS = catalog.setting_keys()
FLOAT_SETTING_KEYS = frozenset(f["name"] for f in catalog.adjust_fields() if f.get("float"))
POST_HOSTS = {"x.com", "www.x.com", "twitter.com", "www.twitter.com", "mobile.twitter.com"}
VIEWS = ("front", "side", "back", "other")
TOKEN_VIEWS = {"front": "front", "side": "side", "left": "side", "right": "side", "back": "back"}
# How the 3D body is built: which approved pictures each layout needs.
MESH_LAYOUTS = {
    "hunyuan": {"label": "Hunyuan3D 2.1, front", "views": ("front",), "workflow": "hunyuan-2.1"},
    "hunyuan-mv": {"label": "Hunyuan3D 2.0 multi-view", "views": ("front", "left", "back", "right"),
                   "workflow": "hunyuan-2.0-mv"},
    "hunyuan-mv-turbo": {"label": "Hunyuan3D 2.0 multi-view turbo", "views": ("front", "left", "back", "right"),
                         "workflow": "hunyuan-2.0-mv-turbo"},
    "pixal": {"label": "Pixal3D multiview", "views": ("front", "left", "back", "right"),
              "workflow": "pixal3d-mv"},
}


def infer_view(path: str, role: str | None = None) -> str | None:
    """front, side or back from a checklist role (…-front) or a file name token. None if unclear."""
    found: set[str] = set()
    text = (role or "").lower().replace("_", "-")
    for tok in re.split(r"-+", text):
        if tok in TOKEN_VIEWS:
            found.add(TOKEN_VIEWS[tok])
    stem = Path(path or "").stem.lower().replace("_", "-")
    for tok in re.split(r"-+", stem):
        if tok in TOKEN_VIEWS:
            found.add(TOKEN_VIEWS[tok])
    return next(iter(found)) if len(found) == 1 else None


def normalize_view(value: str | None) -> str | None:
    if not value:
        return None
    v = str(value).lower().strip()
    return TOKEN_VIEWS.get(v) or (v if v in VIEWS else None)


def mesh_layout(name: str | None) -> dict:
    key = name or "hunyuan"
    if key not in MESH_LAYOUTS:
        raise ValueError(f"unknown mesh layout {key}")
    return {"id": key, **MESH_LAYOUTS[key]}


class ApiError(Exception):
    def __init__(self, status: int, message: str, **extra: object) -> None:
        super().__init__(message)
        self.status, self.message, self.extra = status, message, extra


class NotWired(ApiError):
    """DepthDriver has not ported this yet. `seam` names the gap on the Build list."""

    def __init__(self, seam: str, message: str) -> None:
        super().__init__(501, f"Not set up yet: {message}", not_wired=seam)


def commands(game: Game) -> dict[str, dict]:
    """The action catalog as the page reads it, with option lists resolved from the game's lists."""
    out = {}
    for a, spec in catalog.actions().items():
        row = copy.deepcopy(spec)
        for f in row.get("fields") or []:
            f.setdefault("required", False)
            f.setdefault("default", None)
            opts = f.get("options")
            if isinstance(opts, dict):
                value = game.lists.get(opts["list"], opts.get("fallback") or [])
                if isinstance(value, dict):
                    f.setdefault("labels", {str(k): str(v) for k, v in value.items()})
                    value = list(value)
                f["options"] = list(value)
            f.setdefault("options", None)
        row["id"] = row["subject"]
        out[a] = row
    return out


class Backend(BenchmarksMixin, FeedbackMixin, RecipesMixin, ScenariosMixin, SubjectsMixin, MarksMixin, StepsMixin, ReferencesMixin, IngestMixin, JobsMixin, StillsMixin, PanelsMixin, TilesMixin, PictureChecksMixin):
    simulated = False

    def __init__(self, game: Game) -> None:
        self.game = game
        self.layout = self._layout()
        self.store = Store(game, self.layout)
        self.status = Status(game, self.store)
        self.root = game.root
        self.commands = commands(game)
        self.host = load_host()
        self.profile = profiles.active(self.host)
        self.comfy_client = None  # tests inject a fake ComfyUI client here; None runs against the real server
        self._comfy_cache: tuple[float, dict] | None = None  # (monotonic time, last queue read) for the header ticker
        self._issue_cache: dict[int, tuple[float, float, dict | None]] = {}  # issue number -> (read at, ttl, {state, title} or None)
        self._smoke_cases_cache: tuple[tuple, list] | None = None  # (input signature, derived cases) — see _smoke_cases

    def _layout(self) -> Layout:
        return Layout.real(self.game)

    # ---- paths ---------------------------------------------------------------
    def wip(self) -> Path:
        return self.layout.wip

    def rel(self, path: Path) -> str:
        return path.resolve().relative_to(self.root.resolve()).as_posix()

    def hidden(self, name: str) -> bool:
        return self.game.hidden(name)

    def resolve_file(self, rel: str) -> Path:
        """A game-relative path the page may read: scratch, export and subject files only."""
        if not rel or rel.startswith(("/", "\\")) or ".." in Path(rel).parts:
            raise ApiError(400, "bad path")
        if self.hidden(Path(rel).name):
            raise ApiError(404, "not presented")
        path = (self.root / rel).resolve()
        for base in (self.layout.wip, self.layout.export, self.layout.subjects):
            base = base.resolve()
            if path.is_file() and (base == path.parent or base in path.parents):
                return path
        raise ApiError(404, f"no file {rel}")

    # ---- info ----------------------------------------------------------------
    def info(self) -> dict:
        types = self.game.type_ids()
        return {
            "simulated": self.simulated,
            "game": self.game.name,
            "types": types,
            "type_meta": {t: {"label": self.game.types[t]["label"], "note": self.game.types[t].get("note", ""),
                              "flag_linked": self.game.flag_linked(t)} for t in types},
            "commands": self.commands,
            "steps": {t: flow.plan(self.game, t) for t in types},
            "action_labels": flow.action_labels(),
            "registry": self.registry(),
            "setting_keys": list(SETTING_KEYS),
            "adjust_fields": catalog.adjust_fields(),
            "roles": sorted((self.game.checks.get("roles") or {})),
            "role_about": {r: str(role.get("about") or "") for r, role in
                           (self.game.checks.get("roles") or {}).items() if isinstance(role, dict)},
            "canvas": int(self.game.export["canvas_px"]),
            "views": list(VIEWS),
            "store_root": self.rel(self.layout.subjects),
            "status_file": self.rel(self.layout.status) if self.store.backend.kind == "files"
                           else self.rel(db_path_for(self.game, self.layout)),
            "build_file": self.rel(self.layout.build),
            "wip_root": self.rel(self.layout.wip),
            "protect": self.game.protect,
            "reserved": self.game.reserved,
            "me": who(),
            "profile": profiles.summary(self.profile, self.host),
        }

    # ---- the generation server, at a glance ----------------------------------
    def comfy_status(self) -> dict:
        """What ComfyUI is up to right now, for the header ticker: the server's
        own queue, read through the same client every run uses. One of
        practice (this studio never reaches a real server), down (the server
        did not answer), idle, or working — with how many prompts are waiting.
        The read is cached for a few seconds: the header polls on a beat, and
        the server should hear about it at most that often."""
        if self.simulated:
            return {"state": "practice"}
        now = time.monotonic()
        if self._comfy_cache and now - self._comfy_cache[0] < 4:
            return self._comfy_cache[1]
        client = self.comfy_client
        if client is None:
            from depthdriver.comfy.client import Client

            client = Client.from_host(self.host, None)
        ids = client.queue_ids()
        if ids is None:
            out: dict = {"state": "down"}
        else:
            running, pending = ids
            out = {"state": "working" if running else "idle", "waiting": len(pending)}
        self._comfy_cache = (now, out)
        return out

    def registry(self) -> dict:
        """What the Build page reads: workflows, actions, steps with gaps, game seams."""
        actions = {a: {"label": s["label"], "wired": bool(s.get("wired")), "recipe": bool(s.get("recipe")), "inputs": s.get("inputs", ""),
                       "setup": self.setup_for(s.get("workflow_kind")), "port": s.get("port")} for a, s in catalog.actions().items()}
        smoke = self.smoke_states()
        setups = {w["id"]: {"label": w["label"], "models": (w.get("models") or {}).get("plain", ""), "kind": w["kind"],
                            "file_state": catalog.workflow_file_state(w), "port": w.get("port"), "heavy": bool(w.get("heavy")),
                            "fit": profiles.fit(self.profile, w), "family": w["family"],
                            "smoke": smoke.get(w["id"]),
                            "lora": "DD:lora" in (w.get("inputs") or [])}
                  for w in catalog.workflows()}
        types = {}
        for t in self.game.type_ids():
            rows = []
            for st in flow.plan(self.game, t):
                acts = []
                for a in st["actions"]:
                    ok, seam = flow.available(self.game, a, t, st["id"], self.simulated)
                    acts.append({"id": a, "ok": ok, "seam": seam, "wired": actions[a]["wired"],
                                 "recipe": f"{t}/{st['id']}" if actions[a]["recipe"] else None})
                rows.append({"id": st["id"], "label": st["label"], "actions": acts, "open": st.get("open_question")})
            types[t] = {"label": self.game.types[t]["label"], "steps": rows}
        picks = {}
        for kind in profiles.KINDS:
            wid, by = profiles.pick(kind, self.model_picks(), self.profile)
            if wid:
                picks[kind] = {"id": wid, "by": by}
        pack = self.active_pack()
        return {"setups": setups, "actions": actions, "types": types, "seams": self.game.seams, "picks": picks,
                "recipes_ready": sorted(self.game.recipes), "loras": self.lock_loras(),
                "packs": packs_mod.list_packs(self.game.root),
                "pack": packs_mod.public_pack(pack) if pack else None}

    def model_picks(self) -> dict:
        """The game's [models] picks, with practice-mode picks overlaid (None clears one)."""
        picks = dict(self.game.models)
        for kind, wid in self._practice_models().items():
            if wid is None:
                picks.pop(kind, None)
            else:
                picks[kind] = wid
        return picks

    def _practice_models(self) -> dict:
        return {}

    def set_model(self, body: dict) -> dict:
        """Pick the workflow for one kind: the game's [models] pick in real mode, a practice pick otherwise."""
        kind = str(body.get("kind") or "")
        wid = str(body.get("workflow") or "") or None
        if kind not in profiles.KINDS:
            raise ApiError(400, f"unknown model kind {kind!r}")
        if wid is not None:
            w = catalog.workflow(wid)
            if w is None:
                raise ApiError(400, f"no model setup {wid!r}")
            if w["kind"] != kind:
                raise ApiError(400, f"{w['label']} makes {w['kind']}, not {kind}")
        if self.simulated:
            self._set_practice_model(kind, wid)
        else:
            from depthdriver.config.load import set_model_pick

            set_model_pick(self.game.root, kind, wid)
            models = self.game.config.setdefault("models", {})
            if wid is None:
                models.pop(kind, None)
            else:
                models[kind] = wid
        return {"registry": self.registry()}

    def _set_practice_model(self, kind: str, wid: str | None) -> None:
        raise ApiError(400, "model picks are not set up here")

    def setup_for(self, kind: str | None) -> str | None:
        """The workflow an action of this kind uses: the game's [models] pick, else this machine's profile, else the first of that kind."""
        return profiles.pick(kind, self.model_picks(), self.profile)[0]

    # ---- who is recording -----------------------------------------------------------
    def set_me(self, body: dict) -> dict:
        """Record the person's name in the host file's [me] name, through the
        shared writer (`host.update_host`, the one `dd setup` uses), so the
        studio, the CLI and the MCP server all read the same name. The studio
        asks for this at the first action that would otherwise record a mark,
        note or report with no name on it — never silently."""
        name = str(body.get("name") or "").strip()
        if not name:
            raise ApiError(400, "A name is needed — even a short one will do.")
        if len(name) > 60:
            raise ApiError(400, "That name is too long — 60 characters at most.")
        update_host(host_path(), {("me", "name"): name})
        self.host = load_host()
        return {"me": who(self.host)}

    # ---- smoke ------------------------------------------------------------------
    def _smoke_doc(self) -> dict:
        """The smoke ledger document. One source for every surface that reads
        it (the Smoke page, the Build page's setup annotations)."""
        from depthdriver.smoke import ledger as smoke_ledger

        return smoke_ledger.load()

    # ---- smoke notes: a person's comments and flags on smoke results ---------
    def _smoke_notes_doc(self) -> dict:
        """The smoke notes document: comments and flags a person left on
        smoke results. A store of its own beside the ledger — the ledger is
        machine proof and stays machine-written; this is human judgment in
        its own words (see depthdriver/smoke/notes.py)."""
        from depthdriver.smoke import notes as smoke_notes

        try:
            return smoke_notes.load()
        except ValueError as exc:
            raise ApiError(500, f"The smoke notes file is damaged: {exc}") from None

    def _save_smoke_notes_doc(self, doc: dict) -> dict:
        from depthdriver.smoke import notes as smoke_notes

        return smoke_notes.save(doc)

    # ---- smoke case definitions: derived once, re-derived on change -------
    # Deriving the smoke cases is the expensive part of every smoke
    # read — it re-reads the declarations, re-renders the fixture
    # drawings and re-hashes every workflow file — and a derivation
    # only changes when the files that define the cases change: the
    # declarations file (catalog/smoke.yaml) and the workflow files
    # under shared/workflows. The derivation is therefore cached on
    # the backend against a signature of those files (name, size and
    # mtime of each); an edit, an addition or a removal changes the
    # signature and the next read re-derives. The ledger and the
    # notes are NOT cached — other processes write them (the watcher,
    # the CLI) and they are re-read on every payload, so the numbers
    # a page shows stay live-true (issue #647).
    def _smoke_case_signature(self) -> tuple:
        from depthdriver.smoke import cases as smoke_cases

        def stamp(path: Path) -> tuple:
            try:
                st = path.stat()
            except OSError:
                return (str(path), 0, 0)
            return (str(path), st.st_size, st.st_mtime_ns)

        files = [stamp(smoke_cases.DECL_FILE)]
        wf_dir = shared("workflows")
        if wf_dir.is_dir():
            files += [stamp(p) for p in sorted(wf_dir.rglob("*")) if p.is_file()]
        return tuple(files)

    def _smoke_cases(self) -> list:
        from depthdriver.smoke import cases as smoke_cases

        signature = self._smoke_case_signature()
        cached = self._smoke_cases_cache
        if cached is not None and cached[0] == signature:
            return cached[1]
        derived = smoke_cases.derive_cases()
        self._smoke_cases_cache = (signature, derived)
        return derived

    def _smoke_case(self, case_id: str) -> None:
        if not any(c.id == case_id for c in self._smoke_cases()):
            raise ApiError(404, f"no smoke case called {case_id}")

    def _smoke_note(self, doc: dict, case_id: str, note_id: str) -> dict:
        from depthdriver.smoke import notes as smoke_notes

        note = next((n for n in smoke_notes.for_case(doc, case_id)
                     if n.get("id") == note_id), None)
        if note is None:
            raise ApiError(404, "no such note on this case")
        return note

    def smoke_note_add(self, case_id: str, body: dict) -> dict:
        """Leave a comment on one case's current result, optionally flagged
        ("this needs a look"). The note snapshots the run it was made on,
        so it stays about that run when the case runs again."""
        from depthdriver.smoke import notes as smoke_notes

        self._smoke_case(case_id)
        doc = self._smoke_notes_doc()
        entry = (self._smoke_doc().get("cases") or {}).get(case_id)
        try:
            note = smoke_notes.add(doc, case_id, str(body.get("text") or ""),
                                   flagged=bool(body.get("flagged")),
                                   by=str(body.get("by") or who() or "") or None,
                                   entry=entry)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        self._save_smoke_notes_doc(doc)
        return {"note": note, "notes": smoke_notes.for_case(doc, case_id)}

    def smoke_note_edit(self, case_id: str, note_id: str, body: dict) -> dict:
        """Change a note's words or lift/set its flag. What run it was made
        on, and when, never change."""
        from depthdriver.smoke import notes as smoke_notes

        self._smoke_case(case_id)
        doc = self._smoke_notes_doc()
        self._smoke_note(doc, case_id, note_id)
        try:
            note = smoke_notes.edit(doc, case_id, note_id,
                                    text=(str(body["text"]) if body.get("text") is not None else None),
                                    flagged=(bool(body["flagged"]) if body.get("flagged") is not None else None))
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        self._save_smoke_notes_doc(doc)
        return {"note": note, "notes": smoke_notes.for_case(doc, case_id)}

    def smoke_note_resolve(self, case_id: str, note_id: str, body: dict) -> dict:
        """Mark a note done: what it pointed at has been addressed. The
        resolution — what was done — is required, and rides on the note
        as history from then on; the note itself is never removed."""
        from depthdriver.smoke import notes as smoke_notes

        self._smoke_case(case_id)
        doc = self._smoke_notes_doc()
        self._smoke_note(doc, case_id, note_id)
        try:
            note = smoke_notes.resolve(doc, case_id, note_id,
                                       resolution=str(body.get("resolution") or ""),
                                       by=str(body.get("by") or who() or "") or None)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        self._save_smoke_notes_doc(doc)
        return {"note": note, "notes": smoke_notes.for_case(doc, case_id)}

    def smoke_note_delete(self, case_id: str, note_id: str) -> dict:
        from depthdriver.smoke import notes as smoke_notes

        self._smoke_case(case_id)
        doc = self._smoke_notes_doc()
        self._smoke_note(doc, case_id, note_id)
        smoke_notes.remove(doc, case_id, note_id)
        self._save_smoke_notes_doc(doc)
        return {"notes": smoke_notes.for_case(doc, case_id)}

    def smoke_review(self, case_id: str, body: dict) -> dict:
        """Mark a case reviewed: a person has given its current run
        their eyes, so it leaves the needs-eyes queue for the Reviewed
        pool (issue #561). The record snapshots the run showing now —
        a later run queues for eyes afresh — and it lives in the notes
        store, beside the flags it sits alongside: human judgment in
        its own store, never in the ledger."""
        from depthdriver.smoke import notes as smoke_notes

        self._smoke_case(case_id)
        doc = self._smoke_notes_doc()
        entry = (self._smoke_doc().get("cases") or {}).get(case_id)
        record = smoke_notes.record_review(
            doc, case_id, by=str(body.get("by") or who() or "") or None, entry=entry)
        self._save_smoke_notes_doc(doc)
        return {"review": record}

    def smoke_skip(self, case_id: str, body: dict) -> dict:
        """Send a case to the back of the review queue without judging
        it (issue #561): the skip stamps the queue position and records
        no verdict — the case stays in Needs your eyes, last in line,
        until it is reviewed or runs again."""
        from depthdriver.smoke import notes as smoke_notes

        self._smoke_case(case_id)
        doc = self._smoke_notes_doc()
        entry = (self._smoke_doc().get("cases") or {}).get(case_id)
        try:
            record = smoke_notes.record_skip(
                doc, case_id, by=str(body.get("by") or who() or "") or None, entry=entry)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        self._save_smoke_notes_doc(doc)
        return {"skip": record}

    # ---- smoke known issues: attached GitHub issues + the parked state ------
    # A review item's problem is sometimes already understood and filed:
    # the person attaches the GitHub issue that tracks its fix and parks
    # the case as a known issue (issue #622), so the queue stops asking
    # for eyes on it. The records live in the notes store beside the
    # reviews and skips; the issue *states* are not stored — they are
    # read from GitHub where this payload is built (see _issue_lookup),
    # so a parked case whose issue has closed reads as resurfaced and
    # the page puts it back in the queue for a fresh look at the fix.

    def smoke_known_attach(self, case_id: str, body: dict) -> dict:
        """Attach a GitHub issue to a case's current run. The attach is
        by number; where the issue's state can be read (see
        _issue_lookup) and no title was given, the issue's own title is
        recorded with it, so the record names what was attached."""
        from depthdriver.smoke import notes as smoke_notes

        self._smoke_case(case_id)
        doc = self._smoke_notes_doc()
        entry = (self._smoke_doc().get("cases") or {}).get(case_id)
        title = str(body.get("title") or "").strip() or None
        try:
            number = smoke_notes.clean_issue_number(body.get("number"))
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        if title is None:
            found = self._issue_lookup(number)
            if found:
                title = found.get("title")
        try:
            record = smoke_notes.attach_issue(
                doc, case_id, number, title=title,
                by=str(body.get("by") or who() or "") or None, entry=entry)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        self._save_smoke_notes_doc(doc)
        return {"known": record}

    def smoke_known_detach(self, case_id: str, body: dict) -> dict:
        """Detach one issue from a case. Detaching the last one removes
        the known-issue record whole — park and all — and the case is a
        queue case again."""
        from depthdriver.smoke import notes as smoke_notes

        self._smoke_case(case_id)
        doc = self._smoke_notes_doc()
        try:
            record = smoke_notes.detach_issue(doc, case_id, body.get("number"))
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        self._save_smoke_notes_doc(doc)
        return {"known": record}

    def smoke_known_park(self, case_id: str, body: dict) -> dict:
        """Park a case as a known issue: out of the active review queue
        while its attached issue(s) track the fix."""
        from depthdriver.smoke import notes as smoke_notes

        self._smoke_case(case_id)
        doc = self._smoke_notes_doc()
        entry = (self._smoke_doc().get("cases") or {}).get(case_id)
        try:
            record = smoke_notes.park_known(
                doc, case_id, by=str(body.get("by") or who() or "") or None, entry=entry)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        self._save_smoke_notes_doc(doc)
        return {"known": record}

    def smoke_known_unpark(self, case_id: str, body: dict) -> dict:
        """Return a parked case to the active review queue; its issues
        stay attached."""
        from depthdriver.smoke import notes as smoke_notes

        self._smoke_case(case_id)
        doc = self._smoke_notes_doc()
        entry = (self._smoke_doc().get("cases") or {}).get(case_id)
        try:
            record = smoke_notes.unpark_known(doc, case_id, entry=entry)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        self._save_smoke_notes_doc(doc)
        return {"known": record}

    def _github_repo(self) -> str:
        """The GitHub repo review items attach issues from — the host
        file's [github] repo, as owner/name. Empty when unset or not in
        that shape: attaching still works by number, but no issue state
        can be read, so nothing resurfaces on its own (the limit is
        stated where the setting is documented, docs/CONFIG.md)."""
        repo = str((self.host.get("github") or {}).get("repo") or "").strip()
        parts = repo.split("/")
        if len(parts) != 2 or not all(parts) or any(c.isspace() for c in repo):
            return ""
        return repo

    def _issue_lookup(self, number: int) -> dict | None:
        """An attached issue's live state and title — {"state", "title"}
        — read from GitHub's API for the configured repo, or None when
        no state can be read: no repo configured, practice mode (which
        never touches the network), an unreachable or refusing API, or
        no such issue. None means *unknown*, and unknown never
        resurfaces a parked case: only a read that says "closed" does.
        Reads are cached on the backend — hits for ten minutes, misses
        for one — because the payload that consumes them is rebuilt on
        the page's live beat, and the set of attached issues is small."""
        repo = self._github_repo()
        if not repo or self.simulated:
            return None
        now_mono = time.monotonic()
        cached = self._issue_cache.get(number)
        if cached and now_mono - cached[0] < cached[1]:
            return cached[2]
        found = self._fetch_issue(repo, number)
        self._issue_cache[number] = (now_mono, 600.0 if found else 60.0, found)
        return found

    def _fetch_issue(self, repo: str, number: int) -> dict | None:
        """One issue read against GitHub's API. Any failure — network,
        status, shape — reads as None (unknown); this runs inside the
        Smoke payload's build, where a GitHub problem must never become
        a page problem."""
        import urllib.request
        from urllib.error import URLError

        url = f"https://api.github.com/repos/{repo}/issues/{number}"
        req = urllib.request.Request(url, headers={
            "User-Agent": "DepthDriver", "Accept": "application/vnd.github+json"})
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                doc = json.loads(resp.read().decode("utf-8"))
        except (OSError, URLError, ValueError):
            return None
        if not isinstance(doc, dict) or doc.get("state") not in ("open", "closed"):
            return None
        return {"state": doc["state"],
                "title": str(doc.get("title") or "").strip() or None}

    def _known_with_states(self, record: dict) -> dict:
        """A known-issue record as the page reads it: the stored record,
        copied, with each attached issue's live state beside it (None
        where no state can be read) and the record's resurfaced flag —
        parked, with at least one attached issue read as closed, so
        the case is back in the queue for a fresh look at the fix."""
        out = {**record,
               "issues": [{**issue,
                           "state": (self._issue_lookup(issue["number"]) or {}).get("state")}
                          for issue in record.get("issues") or []]}
        out["resurfaced"] = bool(record.get("parked")) and any(
            issue["state"] == "closed" for issue in out["issues"])
        return out

    def smoke(self) -> dict:
        """The Smoke page: this machine's live smoke ledger read as coverage —
        the same record `dd smoke` writes and the MCP smoke_coverage tool
        reads — with each entry's kept outputs attached, so what a verdict
        was based on can be looked at from the page. Machine-level, not
        game-level: the rigging being checked is this PC's, whichever game
        the studio happens to have open."""
        try:
            doc = self._smoke_doc()
        except ValueError as exc:
            raise ApiError(500, f"The smoke ledger is damaged: {exc}") from None
        return self._smoke_payload(doc)

    def smoke_states(self) -> dict:
        """Each workflow's smoke state, read from the ledger for surfaces
        that annotate setups (the Build page's model picker):
        {workflow id: {"state", "at", "verdict"}}. The ledger stays the only
        record of what was tested — this reads it live and stores nothing.
        A damaged ledger degrades to "never run" here rather than breaking
        every page; the Smoke page itself reports the damage."""
        from depthdriver.smoke import coverage as smoke_coverage

        try:
            doc = self._smoke_doc()
        except ValueError:
            doc = {"schema": "dd.smoke/1", "cases": {}}
        cov = smoke_coverage.coverage(doc, cases=self._smoke_cases())
        return {r["id"]: {"state": r["state"],
                          "at": (r.get("entry") or {}).get("at"),
                          "verdict": (r.get("entry") or {}).get("verdict")}
                for r in cov["workflows"]}

    def _watcher_state(self) -> dict | None:
        """The smoke watch's own record of what it is doing, read from
        its lock beside the ledger (depthdriver/smoke/watch.py's
        status()): {"started", "activity"} for a live watch — the
        activity naming the case being run or reviewed right now, or
        that the watch is waiting — and None when no watch is running.
        A live watch from before activity recording holds a lock with
        no activity; the page words that absence as it stands rather
        than guessing. Practice mode has no watch to report: the banner
        owns that fact, and the page hides the line."""
        if self.simulated:
            return None
        from depthdriver.smoke import watch as smoke_watch

        doc = smoke_watch.status()
        if doc is None:
            return None
        return {"started": doc.get("started"), "activity": doc.get("activity"),
                "code": doc.get("code")}

    def _smoke_payload(self, doc: dict) -> dict:
        from depthdriver.smoke import coverage as smoke_coverage
        from depthdriver.smoke import ledger as smoke_ledger

        cases = self._smoke_cases()
        # Practice claims no checkout stamp (#833): snapshots rebuild identically.
        cov = smoke_coverage.coverage(doc, self._smoke_notes_doc(), cases=cases,
                                      stamp=(lambda: None) if self.simulated else None)
        # Which cases are fed media at all — a workflow case's fixture
        # pictures/mask/mesh, an action case's setup jobs — so the page can
        # tell a run that was fed nothing (recorded, empty) from a run
        # whose inputs were never recorded (an entry from before input
        # recording landed) and say the second in plain words.
        expects = {c.id: bool((c.run.get("pictures") or []) or c.run.get("mask")
                              or c.run.get("mesh") or c.run.get("setup"))
                   for c in cases}

        def rows(rs: list[dict]) -> list[dict]:
            out = []
            for r in rs:
                row = {**r, "expects_inputs": expects.get(r.get("case") or "", False),
                       "entry": self._smoke_entry(r.get("entry"))}
                # A known-issue record rides with its issues' live
                # states read in (and the resurfaced flag they decide):
                # the stored record itself never carries a state, so a
                # closed issue is seen the next time the page is built.
                if row.get("known"):
                    row["known"] = self._known_with_states(row["known"])
                out.append(row)
            return out

        counts = cov["counts"]
        return {"simulated": self.simulated, "watcher": self._watcher_state(),
                # Ledger sections this build's schema does not know —
                # a newer build (the watcher) wrote them and this
                # studio predates them (issue #1517). The page names
                # them rather than refusing the whole ledger.
                "unknown_sections": smoke_ledger.unknown_sections(doc),
                "code": cov["code"], "counts": counts, "reviews": cov["reviews"],
                "flagged": cov["flagged"],
                "vl_flagged": cov["vl_flagged"],
                "reviewers": smoke_coverage.reviewer_reliability(doc),
                "covered": counts.get("pass", 0),
                "total": len(cov["workflows"]) + len(cov["actions"]),
                "workflows": rows(cov["workflows"]), "actions": rows(cov["actions"]),
                "territory": rows(cov["territory"]), "ops": rows(cov["ops"]),
                "models": cov["models"], "cases": cov["cases"],
                "skip_reasons": {c.id: c.skip for c in cases if c.skip},
                # The watcher's run order (issue #861). A row does not
                # carry the case's model footprint, so the page cannot
                # sort owed cases the way the watcher runs them.
                "owed_next": self._owed_next(doc, cases)}

    def _owed_next(self, doc: dict, cases: list) -> list[dict]:
        """The cases a smoke watch will run, in the order it will run
        them. The same selection and schedule as the watch's own
        owed_cases, minus the set-asides a live watch keeps only in
        memory: the page cannot see those, and it does not pretend to."""
        from depthdriver.smoke import cli as smoke_cli
        from depthdriver.smoke import coverage as smoke_coverage
        from depthdriver.smoke import schedule as smoke_schedule

        picked = [c for c in (smoke_cli.select(cases, doc) or []) if not c.skip]
        states = {c.id: smoke_coverage.case_state(c, doc) for c in picked}
        ordered = smoke_schedule.schedule(picked, states=states)
        return [{"case": c.id, "label": c.label} for c in ordered]

    def _smoke_entry(self, entry: dict | None) -> dict | None:
        if not entry:
            return None
        out = dict(entry)
        for key in ("artifacts", "fail_artifacts"):
            out[key] = [self._smoke_artifact(r) for r in entry.get(key) or []]
        # The input records stay absent when the ledger entry has none:
        # absence is the signal that the run predates input recording,
        # and the page words it as such — an empty list would claim the
        # run was fed nothing, which is a different (recorded) fact.
        for key in ("inputs", "fail_inputs"):
            if key in entry:
                out[key] = [self._smoke_artifact(r) for r in entry.get(key) or []]
        return out

    def _smoke_artifact(self, ref: dict) -> dict:
        """One kept-output reference, enriched for the page: where it is
        served from, and whether the file is still there. A file a person
        removed by hand is a note on the page, never a broken picture."""
        from depthdriver.smoke import artifacts as smoke_artifacts

        path = smoke_artifacts.locate(ref)
        out = {**ref, "exists": path is not None,
               "url": smoke_artifacts.file_url(ref)}
        # A picture also carries its measured mean brightness (issue
        # #1055). A judged output's number already rides its entry's
        # measurements, but a run's GIVEN pictures are judged by nobody,
        # and the payload builder is the one place that holds every kept
        # picture's file — so it takes the same measurement here, on the
        # same instrument (smoke verdicts' picture_stats), and the page's
        # near-black label reads one field on any picture block, given
        # or made. A file that does not decode carries no number: the
        # page words the file itself, never a guessed brightness.
        if path is not None and ref.get("kind") == "image":
            mean = _kept_picture_brightness_mean(path)
            if mean is not None:
                out["brightness_mean"] = mean
        # A mesh also names its preview-grade copy: the viewer judges
        # shape from the light derivative, and the true file stays one
        # tap away at `url` (issue #708).
        preview_url = smoke_artifacts.preview_file_url(ref)
        if preview_url and out["exists"]:
            out["preview_url"] = preview_url
        return out

    def resolve_smoke_file(self, key: str, slot: str, name: str) -> Path:
        """A kept smoke output the page may read, named by its case, slot and
        file name; anything outside the kept store is refused."""
        from depthdriver.smoke import artifacts as smoke_artifacts

        try:
            return smoke_artifacts.resolve(key, slot, name)
        except ValueError as exc:
            raise ApiError(404, str(exc)) from None

    def resolve_smoke_preview(self, key: str, slot: str, name: str) -> Path:
        """A kept mesh's preview-grade copy, generated and cached on first
        ask (see depthdriver.mesh.preview). The kept file is only read.
        A mesh no preview can be made from serves as itself — the review
        must never break because a derivative failed."""
        import hashlib

        from depthdriver.mesh import preview as mesh_preview
        from depthdriver.smoke import artifacts as smoke_artifacts

        try:
            src = smoke_artifacts.resolve(key, slot, name)
        except ValueError as exc:
            raise ApiError(404, str(exc)) from None
        stat = src.stat()
        fingerprint = hashlib.sha256(
            f"{stat.st_size}:{stat.st_mtime_ns}".encode()).hexdigest()[:12]
        dest = smoke_artifacts.preview_cache_path(key, slot, name, fingerprint)
        if not dest.is_file():
            try:
                mesh_preview.build_preview(src, dest)
            except Exception:
                return src
            for stale in dest.parent.glob(f"{src.stem}.*.glb"):
                if stale != dest:
                    stale.unlink(missing_ok=True)
        return dest

    # ---- hardware: profiles and models for this PC --------------------------------
    # The hardware family lives in studio/hardware.py (#847, the run_refs /
    # ref_rules pattern); these delegating methods keep the same names, so
    # the routes and the practice backend's overrides meet exactly where
    # they always did.

    def hw_profiles_dir(self) -> Path | None:
        return studio_hardware.hw_profiles_dir(self)

    def _hw_extra_dir(self) -> Path | None:
        return studio_hardware._hw_extra_dir(self)

    def _hw_machine(self) -> dict | None:
        return studio_hardware._hw_machine(self)

    def _hw_models_dir(self) -> Path | None:
        return studio_hardware._hw_models_dir(self)

    def _hw_active_id(self) -> str:
        return studio_hardware._hw_active_id(self)

    def _hw_apply_active(self, pid: str) -> None:
        studio_hardware._hw_apply_active(self, pid)

    def _hw_profile_row(self, doc: dict, active_id: str) -> dict:
        return studio_hardware._hw_profile_row(self, doc, active_id)

    def _hw_setup_rows(self, docs: list[dict], active_id: str, models_dir: Path | None) -> list[dict]:
        return studio_hardware._hw_setup_rows(self, docs, active_id, models_dir)

    def _hw_form_kinds(self) -> list[dict]:
        return studio_hardware._hw_form_kinds(self)

    def _hw_download_state(self) -> dict:
        return studio_hardware._hw_download_state(self)

    def _hw_download_view(self) -> dict:
        return studio_hardware._hw_download_view(self)

    def hardware(self) -> dict:
        return studio_hardware.hardware(self)

    def hardware_create_profile(self, body: dict) -> dict:
        return studio_hardware.hardware_create_profile(self, body)

    def hardware_set_active(self, body: dict) -> dict:
        return studio_hardware.hardware_set_active(self, body)

    def hardware_download(self, body: dict) -> dict:
        return studio_hardware.hardware_download(self, body)

    # ---- tag suggestions (question 42) ------------------------------------------
    def tag_ask(self):
        """The suggester for this backend: the machine's local model (Ollama).
        Practice mode overrides this with the deterministic fake — no model runs."""
        return ollama_ask(self.host)

    def suggest_tags(self, type_id: str, sid: str) -> dict:
        """Tags the local model proposes for one subject, for a person to accept.
        Nothing is written; accepting saves through the data layer like any edit."""
        return data_suggest_tags(self.store, type_id, sid, self.tag_ask())

    # ---- reference -----------------------------------------------------------
    def set_reference(self, subject_id: str, body: dict) -> dict:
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


    # ---- coverage --------------------------------------------------------------
    def coverage(self) -> dict:
        doc = self.store.coverage()
        subjects = {r["id"] for r in self.store.list_subjects()}

        def view(s: dict) -> dict:
            # The state the Coverage page renders (§7.9): Sent once one
            # made here has gone to the game; In progress while a subject
            # stands in the slot; Empty until then.
            state = "sent" if s["exported"] else "in_progress" if s["id"] in subjects else "empty"
            return {**s, "subject": s["id"] in subjects, "state": state}

        return {"slots": doc["slots"], "open": doc["open"], "simulated": self.simulated,
                "missing": [view(s) for s in doc["missing"]],
                "all": [view(s) for s in doc["all"]]}
