"""Real backend: the studio's adapter over the subject store and (as milestones land) the drivers.

Store work is real: subjects, steps, approvals (approved files are copied into the committed store),
links, flags, export, and the Working / Broken marks in the project's store with the generated Build list.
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
from depthdriver.config.host import load_host, who
from depthdriver.config.load import Game
from depthdriver import shipcatalog as catalog
from depthdriver import chain
from depthdriver.core import roadmap
from depthdriver import buildlist, flow, hwprofiles as profiles
from depthdriver.core.backends import db_path_for
from depthdriver.status import Status, now_minute
from depthdriver.core.store import Layout, Store
from depthdriver.grammar import now
from depthdriver.studio import hardware as studio_hardware
from depthdriver.studio.benchmarks import BenchmarksMixin
from depthdriver.studio.feedback import FeedbackMixin
from depthdriver.studio.recipes import RecipesMixin
from depthdriver.studio.scenarios import ScenariosMixin
from depthdriver.studio.subjects import SubjectsMixin
from depthdriver.studio.voice import VoiceMixin
from depthdriver.studio.marks import MarksMixin
from depthdriver.studio.steps import StepsMixin
from depthdriver.studio.references import ReferencesMixin
from depthdriver.studio.ingest import IngestMixin
from depthdriver.studio.jobs import JobsMixin
from depthdriver.studio.stills import StillsMixin
from depthdriver.studio.film import FilmMixin
from depthdriver.studio.panels import PanelsMixin
from depthdriver.studio.tiles import TilesMixin
from depthdriver.studio.picchecks import PictureChecksMixin
from depthdriver.studio.sprites import SpritesMixin
from depthdriver.studio.server_status import ServerStatusMixin
from depthdriver.studio.reference import ReferenceMixin
from depthdriver.studio.paths import PathsMixin
from depthdriver.studio.info import InfoMixin
from depthdriver.studio.recording import RecordingMixin
from depthdriver.studio.coverage import CoverageMixin
from depthdriver.studio.tag_suggestions import TagSuggestionsMixin
from depthdriver.studio.smoke import SmokeMixin, loaded_stamp

UI_KEY = "studio"

STILL_EXT = {".png", ".jpg", ".jpeg", ".webp"}
MAX_UPLOAD = 25 * 1024 * 1024
SETTING_KEYS = catalog.setting_keys()
FLOAT_SETTING_KEYS = frozenset(f["name"] for f in catalog.adjust_fields() if f.get("float"))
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
    """The action catalog as the page reads it, with option lists resolved from the project's lists."""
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


class Backend(BenchmarksMixin, FeedbackMixin, RecipesMixin, ScenariosMixin, SubjectsMixin, VoiceMixin, MarksMixin, StepsMixin, ReferencesMixin, IngestMixin, JobsMixin, StillsMixin, PanelsMixin, FilmMixin, TilesMixin, PictureChecksMixin, SpritesMixin, ServerStatusMixin, ReferenceMixin, PathsMixin, InfoMixin, RecordingMixin, CoverageMixin, TagSuggestionsMixin, SmokeMixin):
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
        self._smoke_cases_cache: tuple[tuple, str | None, tuple, list] | None = None  # (input signature, checkout head, the watch's code key, derived cases) — see _smoke_cases
        self._smoke_loaded_stamp: str | None = loaded_stamp()  # the checkout this process's code came from, captured at build — the smoke derivation's freshness clock reads it (issue #1978)
        self._smoke_derivation_stamp: str | None = None  # the code the latest smoke derivation was computed with — see _derive_smoke_cases
        self._smoke_derivation_lag: dict | None = None  # named when that code lags the checkout (issue #1978)
        self._smoke_fresh_failed_at: float = 0.0  # when the last fresh derivation failed; its retry window is the clock's

    def _layout(self) -> Layout:
        return Layout.real(self.game)

    # ---- use gating: what this project does not use (issue #1780) -------------
    def godot_import(self, into: Path, dest: str = "dd_content") -> dict:
        """Copy this project's export and approved files into a Godot project (#3068)."""
        from depthdriver.data import write_data_export
        from depthdriver.godot.importer import import_content

        write_data_export(self.store)
        return import_content(self.store.lay.export, self.store.lay.subjects, into, dest)

    def hidden_actions(self) -> dict[str, str]:
        """The actions the Studio does not show for this project, each with
        its plain-words reason: the project's [uses] gate for the action
        stands closed (the mapping's action half, depthdriver/catalog/
        uses.yaml), or the action's workflow kind is one the active
        hardware profile leaves out on purpose. Hidden means absent
        from the served listings — the step plans, the step states, the
        command catalog, the recipe sheets; a hidden action's run is
        not refused (what stays reachable by a direct ask is the
        card's undecided point, and hiding is the decided scope)."""
        from depthdriver.config.uses import effective_uses
        from depthdriver.core import bodyroute

        uses = effective_uses(self.game, self.profile)
        out: dict[str, str] = {}
        for name, spec in catalog.actions().items():
            why = uses.action_why(name)
            if why is None:
                kind = spec.get("workflow_kind")
                if kind:
                    why = profiles.left_out(kind, self.game.models, self.profile)
            if why is None and name in ("smooth", "mesh", "rig") and profiles.left_out("mesh", self.game.models, self.profile):
                # These build on a 3D model this profile cannot make (#3044).
                why = profiles.left_out("mesh", self.game.models, self.profile)
            if name == "animate" and why is not None and bodyroute.sprite_only(self.game) \
                    and set(uses.animation) & {"cutout", "frames"}:
                why = None  # animate makes 2D clips here (#3044)
            if why is not None:
                out[name] = why
        return out

    def hidden_destinations(self) -> list[str]:
        """The feature destinations the Studio does not show for this
        game (issue #1780): the destinations a [uses] line owns — the
        Smoke page and Benchmarks belong to testing, Verify to review —
        when that line stands off. The shell reads the list on /info
        and leaves those destinations out of its map."""
        from depthdriver.config.uses import effective_uses

        uses = effective_uses(self.game, self.profile)
        out: list[str] = []
        if not uses.testing:
            out += ["smoke", "bench"]
        if not uses.review:
            out.append("verify")
        return out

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
