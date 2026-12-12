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
from depthdriver.comfy import workflows as comfy_workflows
from depthdriver.config.host import host_path, load_host, update_host, who
from depthdriver.config.load import Game
from depthdriver.core import buildlist, catalog, chain, flow, profiles, roadmap
from depthdriver.core.notproven import REVIEW_NOT_PROVEN, VERIFY_NOT_PROVEN, not_proven
from depthdriver.core.jobs import Cancelled, Job
from depthdriver.core.backends import db_path_for
from depthdriver.core.status import Status, now_minute
from depthdriver.core.store import Layout, Store, now
from depthdriver.data import LORE_EXTS, MAX_LORE_BYTES, linked_flags, load_relations, project_record
from depthdriver.data.suggest import ollama_ask, suggest_tags as data_suggest_tags
from depthdriver.data import graph as data_graph
from depthdriver.data import upload_lore as data_upload_lore
from depthdriver.data import add_ref as data_add_ref
from depthdriver.data import place_ref as data_place_ref
from depthdriver.data import ref_tree
from depthdriver.data import remove_ref as data_remove_ref
from depthdriver.data import seed_ref as data_seed_ref
from depthdriver.studio import hardware as studio_hardware
from depthdriver.studio import ref_families as studio_ref_families
from depthdriver.studio import ref_fills as studio_ref_fills
from depthdriver.studio import ref_rules as studio_ref_rules
from depthdriver.studio.run_refs import run_refs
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


# The guide-redraw action's words for each facing it can be asked for: the
# viewpoint named the way a prompt needs it (docs/design/guide-redraw.md).
_GUIDE_FACING_VIEWS = {
    "down": "seen from the front",
    "down_left": "seen from the front, turned three-quarters to the left",
    "left": "seen in profile, facing left",
    "up_left": "seen from behind, turned three-quarters to the left",
    "up": "seen from behind",
    "up_right": "seen from behind, turned three-quarters to the right",
    "right": "seen in profile, facing right",
    "down_right": "seen from the front, turned three-quarters to the right",
}
STILL_EXT = {".png", ".jpg", ".jpeg", ".webp"}
MESH_EXT = {".glb"}
SOUND_EXT = {".wav", ".ogg", ".flac"}
VIDEO_EXT = {".mp4", ".webm", ".mov"}
MAX_UPLOAD = 25 * 1024 * 1024
SETTING_KEYS = catalog.setting_keys()
FLOAT_SETTING_KEYS = frozenset(f["name"] for f in catalog.adjust_fields() if f.get("float"))
# In-studio gap/feedback reports: one JSON file per report, never a mark and never sent anywhere.
FEEDBACK_SCHEMA = "dd.feedback/1"
FEEDBACK_KINDS = {"gap": "Gap", "bug": "Bug", "feedback": "Feedback", "checker-miss": "Checker miss"}
FEEDBACK_WORDS_MAX = 2000
# A checker miss about a problem the checklist does not list has no trait of its own.
CHECKER_MISS_UNLISTED = "not listed"
CHECKER_MISS_TRAIT_MAX = 200
CHECKER_MISS_SAID_MAX = 500
# A checker-miss report is a findings log: the symptom is the report's own words,
# and these three optional fields carry the rest of the log's shape — the owning
# layer (where the fix belongs), the fix, and whether it was checked again after.
CHECKER_MISS_LAYER_MAX = 200
CHECKER_MISS_FIX_MAX = 500
# What one workflow kind makes, in the words the Verify screen uses (the one
# map lives with the catalog; the studio borrows it from there).
KIND_WORDS = catalog.KIND_WORDS
POST_HOSTS = {"x.com", "www.x.com", "twitter.com", "www.twitter.com", "mobile.twitter.com"}
VIEWS = ("front", "side", "back", "other")
TOKEN_VIEWS = {"front": "front", "side": "side", "left": "side", "right": "side", "back": "back"}
# How a story-scene panel's player-character framing is said in the panel's
# prompt (docs/design/story-scenes.md): the anonymous framings, in words a
# picture model can stage. "absent" says nothing; "slot" is not said at all —
# a slot panel is made in layers, and the layer being made has its own words
# instead (PANEL_LAYER_WORDS, below).
PANEL_PLAYER_WORDS = {
    "from-behind": "the newcomer is seen from behind, face hidden",
    "silhouette": "the newcomer is a silhouette against the light, features hidden",
    "hands": "only the newcomer's hands and arms are in frame",
    "over-shoulder": "the newcomer is seen over a cast member's shoulder, face turned away",
    "hooded": "the newcomer is a hooded figure, face in shadow",
}
# The layers a character-slot panel is made in (docs/design/story-scenes.md):
# the scene art behind the character, the art in front of them, and the mask
# that says where in the frame they may show. A slot panel's pictures are
# full-canvas and tagged with the layer they are; the game stacks behind,
# the player's character, front, clipped by the mask. The words say each
# layer's job in terms a picture model can stage — the mask's words ask for
# the mask itself, not for a scene.
PANEL_SLOT_LAYERS = ("behind", "front", "mask")
PANEL_LAYER_WORDS = {
    "behind": "the scene is drawn behind where the character will stand, and that place is left empty, with no person in it",
    "front": "only the foreground pieces that stand in front of where the character will stand, the rest of the frame empty",
    "mask": "a plain black and white mask of the scene: a solid white silhouette of a standing figure where the character will stand, solid black everywhere else",
}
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
# The refine routes the edit action picks from: the form's short name to the catalog workflow.
REFINERS = {"hi3d": "hi3d-int8", "direct3d": "direct3d-v3-1536"}
# Where a file with no step goes: by filename token, then by view. None leaves it for the user to place.
PLACE_TOKENS = (
    (("tpose", "body"), ("body", "model")),
    (("model", "mesh"), ("model", "body")),
    (("portrait", "bust"), ("portrait",)),
    (("anim", "clip", "walk", "idle", "atk", "spc"), ("animation",)),
    (("icon", "skin", "overlay"), ("skin", "art")),
    (("tile", "art", "design", "sheet"), ("art", "description", "overview")),
)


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


def finish_message(row: dict) -> str:
    lack = ", ".join(row.get("finish_missing") or [])
    word = row.get("media_word") or "pictures"
    return {
        "pending": f"Some {word} on {row['label']} still need your OK.",
        "rejected": f"Regenerate or hide the rejected {word} first.",
        "fields": f"Fill in: {lack}.",
        "empty": "Fill something in first.",
        "no_approved": "Approve at least one picture first.",
        "no_mesh": "Approve the 3D model first.",
        "no_clips": f"Approve an animation for: {lack}.",
        "no_panels": f"Approve a picture for: {lack}.",
        "no_slot_place": f"Fill in the slot placement (slot x and slot y) for: {lack}.",
        "no_slot_layers": f"Approve the behind picture and the mask for the slot panel: {lack}.",
        "no_views": f"Approve a picture for the view(s): {lack}.",
    }.get(row.get("finish_blocker") or "", "Not ready yet.")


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


class Backend:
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

    # ---- marks and the Build list -------------------------------------------------
    def marks(self) -> dict:
        try:
            return self.status.load()
        except ValueError as exc:
            raise ApiError(500, f"The marks are damaged: {exc}") from None

    def set_mark(self, body: dict) -> dict:
        scope, key = str(body.get("scope") or ""), str(body.get("key") or "")
        state = body.get("state") or None
        try:
            row = self.status.mark(scope, key, state=state, note=body.get("note"), by=(body.get("by") or who()))
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        self.write_build()
        return {"scope": scope, "key": key, "row": row, "marks": self.marks()}

    def delete_note(self, body: dict) -> dict:
        scope, key = str(body.get("scope") or ""), str(body.get("key") or "")
        try:
            row = self.status.delete_note(scope, key, int(body.get("index", -1)))
        except (TypeError, ValueError) as exc:
            raise ApiError(400, str(exc)) from None
        self.write_build()
        return {"scope": scope, "key": key, "row": row, "marks": self.marks()}

    def build_text(self) -> str:
        return buildlist.game_markdown(self.game, self.marks())

    def write_build(self) -> bool:
        """Keep BUILD.md in step with the marks (the practice store writes its own copy under _sim)."""
        return buildlist.write_if_changed(self.layout.build, self.build_text())

    def build(self) -> dict:
        marks = self.marks()
        text = buildlist.game_markdown(self.game, marks)
        on_disk = self.layout.build.read_text(encoding="utf-8") if self.layout.build.is_file() else None
        return {"path": self.rel(self.layout.build), "markdown": text, "current": on_disk == text,
                "marks": marks, **buildlist.game_rows(self.game, marks)}

    def verify(self) -> dict:
        """Pending checks for the Verify screen: saved workflows and this game's step actions nobody has
        marked Working or Broken yet, each in plain words (what it is, what to do, what to look for).
        Each row carries a `group` (the setup kind for workflows, the type and step for actions,
        "Step kinds" for kinds) so the screen can fold the long list into sections.
        `checked` counts the ones already marked, so the screen can say "X of Y marked".
        A workflow whose file is missing is not a check to run — there is nothing to run —
        but it is still counted in its group's total and named in `missing`, so the totals
        never claim a group fully marked while one of its setups is absent.
        `plan` holds the repo plan items waiting for someone with the hardware to confirm (status
        pending-verification in design/roadmap.yaml): the studio cannot mark those, they are confirmed by updating
        the plan, so they carry no mark buttons — only the words. Today that list is empty.
        `groups` carries each group's own marked/total for the screen's group summaries, counted
        here over the same sets the rows come from, and each pending row carries a `note`: the one
        special thing about it (a setup's LoRA note, an action's not-set-up note), or empty."""
        marks = self.marks()
        wf_marks, act_marks = marks.get("workflows", {}), marks.get("actions", {})
        pending, missing, checked = [], [], 0
        group_counts: dict = {}

        def count(group: str, marked: bool) -> None:
            g = group_counts.setdefault(group, {"marked": 0, "total": 0})
            g["total"] += 1
            if marked:
                g["marked"] += 1

        for w in catalog.workflows():
            group = KIND_WORDS.get(w["kind"], w["kind"])
            state = (wf_marks.get(w["id"]) or {}).get("state")
            if state in ("working", "broken"):
                checked += 1
                count(group, True)
                continue
            if catalog.workflow_file_state(w) == "missing":
                count(group, False)
                missing.append({"scope": "workflows", "key": w["id"], "kind": "workflow", "title": w["label"],
                                "group": group,
                                "about": "This setup has no saved workflow file, so there is nothing to run yet.",
                                "how": "Save the setup's workflow file, and it becomes a check to run here."})
                continue
            note = ("It takes a LoRA from the style lock, so run it with a LoRA the lock names "
                    "and check the look carries." if "DD:lora" in (w.get("inputs") or []) else "")
            count(group, False)
            pending.append({"scope": "workflows", "key": w["id"], "kind": "workflow", "title": w["label"],
                            "group": group,
                            "about": "",
                            "specs": (w.get("models") or {}).get("plain") or "",
                            "note": note,
                            "how": f"Run a step that uses {w['label']} once, look at what it makes, then say if it worked."
                            + (f" {note}" if note else "")})
        acts = catalog.actions()
        for t in self.game.type_ids():
            for st in flow.plan(self.game, t):
                where = f"{self.game.types[t]['label']} > {st['label']}"
                for a in st["actions"]:
                    key = f"{t}/{st['id']}/{a}"
                    state = (act_marks.get(key) or {}).get("state")
                    if state in ("working", "broken"):
                        checked += 1
                        count(where, True)
                        continue
                    spec = acts.get(a) or {}
                    if not spec.get("wired"):
                        base = ("Not set up yet in real mode, so it cannot be confirmed there. "
                                "In practice mode it runs with made-up results")
                        note = base + "."
                        how = base + ": run it from the step and check the result looks right."
                    elif spec.get("inputs"):
                        note = ""
                        how = f"Run it from the step ({spec['inputs']}) and check the result looks right."
                    else:
                        note = ""
                        how = "Run it from the step and check the result looks right."
                    count(where, False)
                    pending.append({"scope": "actions", "key": key, "kind": "action", "group": where,
                                    "title": f"{spec.get('label', a)} on {where}",
                                    "about": spec.get("about", ""), "note": note, "how": how})
        kind_marks = marks.get("kinds", {})
        all_kinds = chain.kinds()
        used, places = {}, {}
        for t in self.game.type_ids():
            for st in flow.plan(self.game, t):
                where = f"{self.game.types[t]['label']} > {st['label']}"
                for a in st["actions"]:
                    kind = chain.kind_of(a)
                    used.setdefault(kind, all_kinds[kind])
                    if where not in places.setdefault(kind, []):
                        places[kind].append(where)
        for kind, spec in sorted(used.items()):
            state = (kind_marks.get(kind) or {}).get("state")
            if state in ("working", "broken"):
                checked += 1
                count("Step kinds", True)
                continue
            named = places.get(kind, [])
            about = "Used on " + ", ".join(named[:3]) + (f" and {len(named) - 3} more" if len(named) > 3 else "")
            count("Step kinds", False)
            pending.append({"scope": "kinds", "key": kind, "kind": "kind", "group": "Step kinds",
                            "title": spec["label"],
                            "about": about, "note": "",
                            "how": f"Run a step that uses {spec['label']} once, look at what it makes, then say if it worked."})
        plan = [{"key": i["id"], "title": i["title"], "about": i["want"],
                 "how": "Needs the real hardware to run or confirm. Confirm it by updating the plan in the repo."}
                for i in roadmap.open_items() if i["status"] == "pending-verification"]
        return {"checked": checked, "pending": pending, "missing": missing,
                "total": checked + len(pending) + len(missing), "plan": plan,
                "groups": group_counts,
                "notProven": not_proven(VERIFY_NOT_PROVEN),
                "new_reports": self.feedback_new_count()}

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

    # ---- benchmarks -------------------------------------------------------------
    def _bench_doc(self) -> dict:
        """The benchmark store document. One source for every surface that
        reads it, the way _smoke_doc is for the ledger. Machine-level, not
        game-level: benchmarks measure this PC's model setups."""
        from depthdriver.bench import store as bench_store

        return bench_store.load()

    def _bench_state(self) -> dict:
        """The in-flight batch's state, held on the backend (never in the
        store — the store holds finished batches only)."""
        if not hasattr(self, "_bench_run_state"):
            self._bench_run_state = {"running": False, "lines": [], "error": None,
                                     "batch": None, "cancel": False}
        return self._bench_run_state

    def bench(self) -> dict:
        """The Benchmarks page: the latest batch's scores, fits and mark
        candidates with every kept picture attached, the setups a new batch
        can pick, and the in-flight batch's progress when one is running."""
        from depthdriver.bench import artifacts as bench_artifacts
        from depthdriver.bench import report as bench_report
        from depthdriver.bench import suite as bench_suite

        try:
            doc = self._bench_doc()
        except ValueError as exc:
            raise ApiError(500, f"The benchmark store is damaged: {exc}") from None
        from depthdriver.bench import store as bench_store

        batch = bench_store.latest(doc)
        payload_batch = None
        if batch is not None:
            payload_batch = dict(batch)
            setups_payload = {}
            for setup_id, tasks in (batch.get("setups") or {}).items():
                tasks_payload = {}
                for task, entry in (tasks or {}).items():
                    runs = []
                    for run in (entry or {}).get("runs") or []:
                        runs.append({**run, "artifacts": [
                            {**ref, "exists": bench_artifacts.locate(ref) is not None,
                             "url": bench_artifacts.file_url(ref)}
                            for ref in run.get("artifacts") or []]})
                    tasks_payload[task] = {"runs": runs, "scores": (entry or {}).get("scores") or {}}
                setups_payload[setup_id] = tasks_payload
            payload_batch["setups"] = setups_payload
        state = self._bench_state()
        # The Run sheet's smart default (§7.10) is computed from the same
        # sources the Build page reads: the pick for each kind (the game's
        # own pick, else this machine's profile) and the setups' marks.
        picks = {}
        for kind in profiles.KINDS:
            wid, _by = profiles.pick(kind, self.model_picks(), self.profile)
            if wid:
                picks[kind] = wid
        marks = self.marks()
        return {"batch": payload_batch,
                "rows": bench_report.rows(batch) if batch else [],
                "setups": [{"id": s.id, "label": s.label, "kind": s.kind,
                            "tasks": list(s.tasks), "excluded": s.excluded,
                            "pick": picks.get(s.kind) == s.id,
                            "mark": self.status.state("workflows", s.id, marks)}
                           for s in bench_suite.derive_setups()],
                "run": {"running": state["running"], "lines": state["lines"][-30:],
                        "error": state["error"], "batch": state["batch"]},
                "simulated": self.simulated}

    def bench_run(self, body: dict) -> dict:
        """Start a benchmark batch on a background thread. A batch in flight
        refuses a second start; the page follows progress through bench()."""
        import threading

        from depthdriver.bench import runner as bench_runner
        from depthdriver.bench import suite as bench_suite
        from depthdriver.comfy.client import ComfyCancelled

        state = self._bench_state()
        if state["running"]:
            raise ApiError(409, "A benchmark batch is already running — wait for it to finish.")
        setups = [str(s) for s in body.get("setups") or []]
        tasks = tuple(str(t) for t in body.get("tasks") or bench_suite.TASKS)
        bad = [t for t in tasks if t not in bench_suite.TASKS]
        if bad:
            raise ApiError(400, f"Unknown benchmark task(s): {', '.join(bad)}. "
                                f"Tasks are: {', '.join(bench_suite.TASKS)}.")
        state.update({"running": True, "lines": [], "error": None,
                      "batch": None, "cancel": False})

        def progress(line: str) -> None:
            state["lines"].append(str(line))

        def work() -> None:
            try:
                client = self.comfy_client
                if client is None:
                    from depthdriver.comfy.client import Client

                    client = Client.from_host(self.host, None)
                batch = bench_runner.run_batch(setups or None, tasks, bench_suite.SEEDS,
                                               client=client, progress=progress,
                                               cancelled=lambda: state["cancel"])
                state["batch"] = batch["id"]
            except ComfyCancelled:
                state["error"] = "The batch was cancelled; nothing was recorded."
            except Exception as exc:  # noqa: BLE001 — the page reports it in plain words
                state["error"] = f"{type(exc).__name__}: {exc}"
            finally:
                state["running"] = False

        threading.Thread(target=work, daemon=True).start()
        return {"started": True}

    def bench_cancel(self) -> dict:
        """Ask the in-flight batch to stop: the run in flight is interrupted
        at the server and nothing is recorded, the way a tune cancel works."""
        state = self._bench_state()
        if state["running"]:
            state["cancel"] = True
        return {"cancelling": state["running"]}

    def resolve_bench_file(self, batch: str, setup: str, task: str, name: str) -> Path:
        """A kept benchmark picture the page may read, named by its batch,
        setup, task and file name; anything outside the kept store is refused."""
        from depthdriver.bench import artifacts as bench_artifacts

        try:
            return bench_artifacts.resolve(batch, setup, task, name)
        except ValueError as exc:
            raise ApiError(404, str(exc)) from None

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

    # ---- feedback ------------------------------------------------------------
    def feedback_dir(self) -> Path:
        """Where reports live: the game content folder in real mode, the practice store in practice mode,
        in the same folder in both — so practice reports never pollute the real list."""
        return self.layout.status.parent / "feedback"

    def _read_feedback(self, path: Path) -> dict | None:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) and data.get("schema") == FEEDBACK_SCHEMA else None

    def feedback_list(self) -> list[dict]:
        """Every report, newest first. A damaged file is skipped rather than breaking the list.
        Two reports filed in the same minute order by the file's write time, so the newest is first."""
        rows = []
        folder = self.feedback_dir()
        if folder.is_dir():
            for p in folder.glob("*.json"):
                row = self._read_feedback(p)
                if row is not None:
                    rows.append((p.stat().st_mtime, row))
        rows.sort(key=lambda t: (t[1].get("at") or "", t[0], t[1].get("id") or ""), reverse=True)
        out = [row for _, row in rows]
        labels = self.check_labels()
        for row in out:
            if row.get("kind") == "checker-miss" and row.get("trait"):
                # Reports filed before traits carried plain words may hold a raw checklist
                # id; show the checklist's own words for it, never the id.
                row["trait_label"] = labels.get(str(row["trait"]), str(row["trait"]))
        return out

    def feedback_new_count(self) -> int:
        return sum(1 for r in self.feedback_list() if r.get("state") == "new")

    def checker_miss_counts(self) -> list[dict]:
        """Checker misses counted per trait, most-missed first. A miss about a problem
        the checklist does not list counts under \"not listed\", so it shows up as a gap
        of its own. Seen or not, a miss still counts: it says how often the checker was
        wrong, not whether someone has read the report."""
        counts: dict[str, int] = {}
        for r in self.feedback_list():
            if r.get("kind") != "checker-miss":
                continue
            trait = str(r.get("trait") or CHECKER_MISS_UNLISTED).strip() or CHECKER_MISS_UNLISTED
            counts[trait] = counts.get(trait, 0) + 1
        labels = self.check_labels()
        return [{"trait": t, **({"label": labels[t]} if t in labels else {}), "count": n}
                for t, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]

    def _feedback_where(self, loc: dict) -> str:
        """The location in plain words: subject name, step label, action — or the view name."""
        parts = []
        if loc.get("subject_id"):
            try:
                doc = self._load(str(loc["subject_id"]))
            except ApiError:
                doc = None
            if doc is not None:
                parts.append(doc.get("name") or str(loc["subject_id"]))
                if loc.get("step_id"):
                    row = next((s for s in flow.plan(self.game, doc["type"]) if s["id"] == loc["step_id"]), None)
                    if row:
                        parts.append(row["label"])
        if loc.get("action"):
            parts.append(flow.action_labels().get(str(loc["action"]), str(loc["action"])))
        if parts:
            return " › ".join(parts)
        return {"": "Home", "/": "Home", "/coverage": "Coverage", "/build": "Build", "/verify": "Verify", "/jobs": "Jobs",
                "/feedback": "Feedback"}.get(str(loc.get("route") or ""), "the studio")

    def file_feedback(self, body: dict) -> dict:
        kind = str(body.get("kind") or "")
        if kind not in FEEDBACK_KINDS:
            raise ApiError(400, "pick Gap, Bug, Feedback or Checker miss")
        words = str(body.get("words") or "").strip()
        if not words:
            raise ApiError(400, "write what is wrong first")
        if len(words) > FEEDBACK_WORDS_MAX:
            raise ApiError(400, f"keep it under {FEEDBACK_WORDS_MAX} characters")
        # A checker miss names the trait the checker got wrong, in plain words — or
        # "not listed" when the problem is one the checklist does not list. What the
        # checker said about that trait rides along when the sheet knows it.
        trait = str(body.get("trait") or "").strip()
        checker_said = str(body.get("checker_said") or "").strip()
        layer = str(body.get("layer") or "").strip()
        fix = str(body.get("fix") or "").strip()
        reverified = body.get("reverified")
        if kind == "checker-miss":
            if not trait:
                raise ApiError(400, "say which trait the checker got wrong first")
            if len(trait) > CHECKER_MISS_TRAIT_MAX:
                raise ApiError(400, f"keep the trait under {CHECKER_MISS_TRAIT_MAX} characters")
            if len(checker_said) > CHECKER_MISS_SAID_MAX:
                raise ApiError(400, f"keep what the checker said under {CHECKER_MISS_SAID_MAX} characters")
            if len(layer) > CHECKER_MISS_LAYER_MAX:
                raise ApiError(400, f"keep the owning layer under {CHECKER_MISS_LAYER_MAX} characters")
            if len(fix) > CHECKER_MISS_FIX_MAX:
                raise ApiError(400, f"keep the fix under {CHECKER_MISS_FIX_MAX} characters")
            if reverified not in (None, True, False):
                raise ApiError(400, "reverified is yes or no")
        else:
            trait = ""
            checker_said = ""
            layer = ""
            fix = ""
            reverified = None
        location = body.get("location") or {}
        if not isinstance(location, dict):
            raise ApiError(400, "location must be an object")
        loc = {k: str(v).strip() for k, v in location.items() if k in
               ("route", "view", "subject_id", "subject_type", "step_id", "action", "job_id", "image") and str(v or "").strip()}
        # A report about a subject or step that is not there is a mistake, not a report.
        if loc.get("subject_id") and not self.store.exists(loc["subject_id"]):
            raise ApiError(400, f"no subject {loc['subject_id']}")
        if loc.get("subject_id") and loc.get("step_id"):
            doc = self._load(loc["subject_id"])
            if not any(s["id"] == loc["step_id"] for s in flow.plan(self.game, doc["type"])):
                raise ApiError(400, f"no step {loc['step_id']} on a {doc['type']}")
        if loc.get("image") and loc.get("subject_id"):
            doc = self._load(loc["subject_id"])
            if not any(s["path"] == loc["image"] for s in self.stills(doc)):
                raise ApiError(400, f"no such picture on {doc.get('name') or loc['subject_id']}")
        folder = self.feedback_dir()
        folder.mkdir(parents=True, exist_ok=True)
        for _ in range(8):
            rid = secrets.token_hex(4)
            path = folder / f"{now_minute()[:10]}-{rid}.json"
            if not path.exists():
                break
        else:
            raise ApiError(500, "could not pick a report id")
        record = {"schema": FEEDBACK_SCHEMA, "id": rid, "kind": kind, "words": words,
                  "trait": trait or None, "checker_said": checker_said or None,
                  "layer": layer or None, "fix": fix or None, "reverified": reverified,
                  "where": self._feedback_where(loc), "location": loc,
                  "simulated": bool(self.simulated), "game": self.game.name,
                  "by": str(body.get("by") or who() or "") or None, "at": now_minute(), "state": "new",
                  "seen_by": None, "seen_at": None}
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        tmp.replace(path)
        return {"report": record}

    def feedback_seen(self, report_id: str, body: dict | None = None) -> dict:
        path = next((p for p in sorted(self.feedback_dir().glob(f"*-{report_id}.json"))), None) \
            if self.feedback_dir().is_dir() else None
        if path is None:
            raise ApiError(404, "no such report")
        record = self._read_feedback(path)
        if record is None:
            raise ApiError(500, "that report is damaged")
        if record.get("state") != "seen":
            record["state"] = "seen"
            record["seen_by"] = str((body or {}).get("by") or who() or "") or None
            record["seen_at"] = now_minute()
            tmp = path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
            tmp.replace(path)
        return {"report": record}

    def ask_about(self, cmd: str, subject_id: str | None, step: str | None) -> dict:
        """What one "Did that work?" answer marks: the action on this step, and the workflow it ran."""
        out: dict = {}
        if subject_id and step:
            out["action"] = f"{self._load(subject_id)['type']}/{step}/{cmd}"
        wid = self.setup_for((self.commands.get(cmd) or {}).get("workflow_kind"))
        if wid:
            out["workflow"] = wid
        return out

    def prompts(self) -> dict:
        """The standard description and avoid-list per type: the style lock (game-wide + per-type), over the active pack."""
        out: dict = {"types": {}, "negatives": {}, "loras": {}}
        pack = self.active_pack()
        for t in self.game.type_ids():
            style = self.game.style_for(t, pack=pack)
            out["types"][t], out["negatives"][t] = style["prompt"], style["negative"]
            out["loras"][t] = self.effective_loras(t)
        return out

    # ---- recipes (the Build page's "open the recipe" door, §7.7.4) ------------

    def _recipe_source(self, type_id: str, step: str) -> Path | None:
        """The file a recipe read comes from, or None when the step has none.
        Real mode reads the game's own recipe file; practice mode reads its
        own saved copy first and falls back to the game's file."""
        from depthdriver.config.load import recipe_file

        real = recipe_file(self.game, type_id, step)
        if self.simulated:
            mine = self._practice_recipe_file(type_id, step)
            if mine.is_file():
                return mine
        return real if real.is_file() else None

    def _practice_recipe_file(self, type_id: str, step: str) -> Path:
        """Practice mode's own recipe copies, under the practice store root —
        a practice save never touches the game's real recipe files (the
        _set_practice_model pattern)."""
        return self.layout.subjects.parent / "recipes" / type_id / f"{step}.yaml"

    def recipe(self, type_id: str, step: str) -> dict:
        """One step's default recipe, for the viewer/editor sheet: the file's
        contents in plain words (the words, the model pick, the counts of the
        parts the sheet does not edit), the raw YAML the editor works on, and
        the step's action labels — a missing recipe's sheet says what the
        step's actions would fill it with. A step or type the game does not
        have is a 404 in words."""
        from depthdriver import yamlio
        from depthdriver.config.load import recipe_file

        if type_id not in self.game.types:
            raise ApiError(404, f"This game has no type {type_id!r}.")
        if step not in self.game.steps(type_id):
            raise ApiError(404, f"{type_id} has no step {step!r}.")
        spec = self.game.step_spec(type_id, step)
        actions = [{"id": a, "label": (self.commands.get(a) or {}).get("label") or a}
                   for a in spec.get("actions") or []]
        source = self._recipe_source(type_id, step)
        out: dict = {"type": type_id, "step": step,
                     "type_label": self.game.types[type_id]["label"],
                     "step_label": flow.label(self.game, type_id, step),
                     "path": self.rel(recipe_file(self.game, type_id, step)),
                     "actions": actions, "exists": source is not None,
                     "simulated": self.simulated}
        if source is None:
            return out
        try:
            doc = yamlio.load(source)
            text = source.read_text(encoding="utf-8")
        except Exception as exc:  # a damaged file is read as words, not a crash
            raise ApiError(500, f"The recipe file cannot be read: {exc}") from None
        if not isinstance(doc, dict):
            raise ApiError(500, "The recipe file is not a recipe: it does not hold a set of named settings.")
        out.update({"text": text, "prompt": doc.get("prompt") or "",
                    "negative": doc.get("negative") or "",
                    "role": doc.get("role"), "model": doc.get("model"),
                    "ops": len(doc.get("ops") or []),
                    "views": sorted((doc.get("views") or {}).keys()),
                    "prepare": len(doc.get("prepare") or []),
                    "sheet": bool(doc.get("sheet"))})
        return out

    def save_recipe(self, type_id: str, step: str, body: dict) -> dict:
        """Save one recipe from the editor: the YAML text the sheet sends is
        parsed and written through the generation backend's recipe loading
        (config.load.save_recipe — the recipe schema plus the ops-chain
        checks). A recipe that would not load is refused with the reasons in
        words and the file is left exactly as it was."""
        import yaml

        from depthdriver import yamlio
        from depthdriver.config.load import save_recipe as write_recipe

        text = body.get("text")
        if not isinstance(text, str) or not text.strip():
            raise ApiError(400, "The recipe is empty — there is nothing to save.")
        try:
            doc = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            raise ApiError(400, f"The recipe cannot be saved: the YAML does not parse — {exc}") from None
        target = self._practice_recipe_file(type_id, step) if self.simulated else None
        try:
            write_recipe(self.game, type_id, step, doc, path=target)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        self.write_build()
        return {"recipe": self.recipe(type_id, step), "build": self.build(),
                "text": yamlio.dumps(doc)}

    def lock_loras(self) -> list[dict]:
        """The game-wide style lock's LoRAs, with the practice overlay in practice mode."""
        from depthdriver.config.load import normalize_loras

        practice = self._practice_loras()
        if practice is not None:
            return normalize_loras(practice)
        return normalize_loras((self.game.config.get("style") or {}).get("loras"))

    def _practice_loras(self) -> list[dict] | None:
        return None

    def effective_loras(self, type_id: str) -> list[dict]:
        """The style lock's LoRAs for one type: the game-wide lock plus the type's own (extend, or replace), plus the pack's."""
        from depthdriver.config.load import normalize_loras

        style = self.game.config.get("style") or {}
        over = (style.get("types") or {}).get(type_id) or {}
        replace = over.get("mode") == "replace"
        base = [] if replace and over.get("loras") else self.lock_loras()
        pack_loras = [] if replace and over.get("loras") else list((self.active_pack() or {}).get("loras") or [])
        return normalize_loras(list(base) + list(over.get("loras") or []) + pack_loras)

    def active_pack_ref(self) -> str | None:
        """The pack reference in force: the practice pick in practice mode, else the game's [style] pack."""
        practice = self._practice_pack()
        if practice is not None:
            return practice.get("pack")
        return (self.game.config.get("style") or {}).get("pack")

    def active_pack(self) -> dict | None:
        """The pack in force, resolved — None when the game names none, or when the named pack is gone."""
        ref = self.active_pack_ref()
        if not ref:
            return None
        try:
            return packs_mod.resolve_pack(self.game.root, ref)
        except ValueError:
            return None

    def _practice_pack(self) -> dict | None:
        return None

    def set_pack(self, body: dict) -> dict:
        """Set the game-wide style pack: the game's [style] pack in real mode, a practice pick otherwise."""
        from depthdriver.config.load import set_style_pack as write_pack

        ref = body.get("pack")
        if ref:
            try:
                pack = packs_mod.resolve_pack(self.game.root, ref)
            except ValueError as exc:
                raise ApiError(400, str(exc)) from None
            if pack is None:
                raise ApiError(400, f"no pack {ref!r} — see the packs DepthDriver can list")
        else:
            ref = None
        if self.simulated:
            self._set_practice_pack(ref)
        else:
            write_pack(self.game.root, ref)
            self.game.config.setdefault("style", {})["pack"] = ref
            self.game.pack = packs_mod.resolve_pack(self.game.root, ref) if ref else None
        return {"registry": self.registry()}

    def _set_practice_pack(self, ref: str | None) -> None:
        raise ApiError(400, "style packs are not set up here")

    # ---- scenarios ---------------------------------------------------------
    def _scenario_marks(self) -> dict:
        try:
            return self.marks()
        except ApiError:
            # marks() turns a damaged file into ApiError. The scenario
            # door degrades to no marks instead of answering 500.
            return {}

    def scenarios(self) -> dict:
        """The scenario catalog for the studio: summaries plus broken files."""
        from depthdriver.catalog import scenarios as scenarios_mod

        found = scenarios_mod.list_scenarios(self.game.root)
        return {"scenarios": [scenarios_mod.scenario_summary(s) for s in found["scenarios"]],
                "broken": found["broken"]}

    def _get_scenario(self, scenario_id: str):
        from depthdriver.catalog import scenarios as scenarios_mod

        scenario = scenarios_mod.get_scenario(self.game.root, scenario_id)
        if scenario is None:
            raise ApiError(404, f"no scenario {scenario_id!r} — see the scenarios DepthDriver can list")
        return scenarios_mod, scenario

    def scenario_report(self, scenario_id: str) -> dict:
        """One scenario with its resolve report, the same report every surface reads."""
        from depthdriver.catalog import scenarios as scenarios_mod

        _, scenario = self._get_scenario(scenario_id)
        report = scenarios_mod.resolve_scenario(self.game, scenario, profile=self.profile,
                                                 marks=self._scenario_marks(), active_pack=self.active_pack())
        return {**report, "scenario": scenarios_mod.public_scenario(scenario)}

    def find_scenarios(self, query: str) -> dict:
        """Up to three matches for the words, each with its resolve report."""
        from depthdriver.catalog import scenarios as scenarios_mod

        matches = scenarios_mod.find_scenarios(self.game, str(query or ""), profile=self.profile,
                                               marks=self._scenario_marks(), active_pack=self.active_pack())
        return {"matches": matches}

    def scenario_preview(self, scenario_id: str, body: dict) -> dict:
        """The Apply preview sheet's data: every file and subject, conflicts as choices."""
        scenarios_mod, scenario = self._get_scenario(scenario_id)
        name = str(body.get("name") or "").strip()
        if not name:
            raise ApiError(400, "Give the new subject a name first.")
        return scenarios_mod.plan_apply(self.game, scenario, name, keep_mine=bool(body.get("keep_mine")))

    def apply_scenario(self, scenario_id: str, body: dict) -> dict:
        """Apply a scenario through this backend's store (the practice store in practice mode)."""
        scenarios_mod, scenario = self._get_scenario(scenario_id)
        name = str(body.get("name") or "").strip()
        if not name:
            raise ApiError(400, "Give the new subject a name first.")
        try:
            return scenarios_mod.apply_scenario(self.game, self.store, scenario, name,
                                                keep_mine=bool(body.get("keep_mine")))
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None

    def set_style_loras(self, body: dict) -> dict:
        """Set the game-wide style lock's LoRAs: the game's [style] loras in real mode, a practice pick otherwise."""
        from depthdriver.config.load import set_style_loras as write_loras
        from depthdriver.config.load import validate_loras

        loras = validate_loras(body.get("loras"))
        if self.simulated:
            self._set_practice_loras(loras)
        else:
            write_loras(self.game.root, loras)
            self.game.config.setdefault("style", {})["loras"] = loras
        return {"registry": self.registry()}

    def _set_practice_loras(self, loras: list[dict]) -> None:
        raise ApiError(400, "style lock LoRAs are not set up here")

    # ---- subjects ------------------------------------------------------------
    def list_subjects(self) -> list[dict]:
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
        try:
            return self.store.load(subject_id)
        except ValueError as exc:
            raise ApiError(404, str(exc)) from None

    def _exclude_streams(self, args: dict) -> list[str]:
        """The stream names a job's args leave out of its run (`exclude_streams`:
        a list of names, or one comma-joined string), or [] when the job names
        none. A malformed ask refuses in plain words — a run that meant to
        ablate must never silently run whole (issue #744)."""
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
        doc = self._load(subject_id)
        if not exclude:
            return doc
        try:
            return project_record(self.game, doc, exclude)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None

    def _ui(self, doc: dict) -> dict:
        ui = doc.setdefault(UI_KEY, {})
        ui.setdefault("schema", "dd.studio/1")
        for key, empty in (("stills", []), ("approvals", {}), ("history", []), ("steps", {}), ("overrides", {})):
            ui.setdefault(key, copy.deepcopy(empty))
        return ui

    def _pending(self, doc: dict) -> int:
        return sum(1 for s in self.stills(doc) if s["state"] == "pending")

    def show(self, subject_id: str, busy: dict[str, str] | None = None) -> dict:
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
        `dd data set ... chain.edits` writes). They must fit the chain — the first
        problem is refused in plain words and nothing is saved."""
        doc = self._load(subject_id)
        edits = body.get("edits")
        if edits in (None, []):
            doc.pop("chain", None)
        else:
            if not isinstance(edits, list):
                raise ApiError(400, "chain edits must be a list of changes")
            _, problems = chain.apply_edits(self.game, doc["type"], edits)
            if problems:
                raise ApiError(400, problems[0])
            doc["chain"] = {"edits": copy.deepcopy(edits)}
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

    # ---- tag suggestions (question 42) ------------------------------------------
    def tag_ask(self):
        """The suggester for this backend: the machine's local model (Ollama).
        Practice mode overrides this with the deterministic fake — no model runs."""
        return ollama_ask(self.host)

    def suggest_tags(self, type_id: str, sid: str) -> dict:
        """Tags the local model proposes for one subject, for a person to accept.
        Nothing is written; accepting saves through the data layer like any edit."""
        return data_suggest_tags(self.store, type_id, sid, self.tag_ask())

    # ---- steps -----------------------------------------------------------------
    def step_states(self, doc: dict, stills: list[dict] | None = None, busy: dict | None = None) -> list[dict]:
        rows = flow.states(self.game, doc, self.stills(doc) if stills is None else stills, busy)
        for row in rows:
            row["not_ready"] = [a for a in row["actions"] if not flow.available(self.game, a, doc["type"], row["id"], self.simulated)[0]]
            row["finish_message"] = finish_message(row) if row.get("finish_blocker") else None
        if (doc.get(UI_KEY) or {}).get("preview"):
            # S9 previews: the picture the chain holds after each step — the newest
            # picture recorded on the step, or the one carried forward from before
            # it (a switched-off step passes its picture through unchanged).
            by_step: dict[str, list[dict]] = {}
            for s in (self.stills(doc) if stills is None else stills):
                if s.get("state") != "hidden" and s.get("kind", "still") == "still" and s.get("path"):
                    by_step.setdefault(s.get("step") or "", []).append(s)
            current: str | None = None
            for row in rows:
                mine = by_step.get(row["id"]) or []
                if mine:
                    current = mine[-1]["path"]
                row["preview"] = current
        return rows

    def _step_row(self, doc: dict, step: str) -> dict:
        row = next((s for s in self.step_states(doc) if s["id"] == step), None)
        if row is None:
            raise ApiError(404, f"no step {step} on a {doc['type']}")
        return row

    def require_open(self, doc: dict, step: str) -> dict:
        """A step can change only when every earlier step is Done and it is not Done itself."""
        row = self._step_row(doc, step)
        if row.get("bypassed"):
            raise ApiError(409, f"{row['label']} is switched off on this subject.", gate="bypassed", step=step)
        if not row["available"]:
            raise ApiError(409, f"Finish {row['blocked_by_label']} first.", gate="steps", step=step, blocked_by=row["blocked_by"])
        if row["status"] == "done":
            raise ApiError(409, f"{row['label']} is approved. Reopen it to change it.", gate="locked", step=step)
        return row

    def set_step(self, subject_id: str, step: str, body: dict) -> dict:
        doc = self._load(subject_id)
        action = body.get("action")
        row = self._step_row(doc, step)
        mark = self._ui(doc)["steps"].setdefault(step, {})
        if action == "finish":
            if step == "export":
                raise ApiError(400, "Send to the game finishes this step.")
            self.require_open(doc, step)
            if row["finish_blocker"]:
                raise ApiError(409, finish_message(row), gate="finish", reason=row["finish_blocker"], missing=row["finish_missing"], step=step)
            mark["done_at"] = now()
            mark.pop("reopened_at", None)
        elif action == "autotune":
            mark["autotune"] = bool(body.get("on"))
        elif action == "reopen":
            if row["status"] != "done":
                raise ApiError(400, f"{row['label']} is not approved.")
            if not row["available"]:
                raise ApiError(409, f"Finish {row['blocked_by_label']} first.", gate="steps", step=step, blocked_by=row["blocked_by"])
            mark.pop("done_at", None)
            mark["reopened_at"] = now()
        else:
            raise ApiError(400, "action is finish, reopen or autotune")
        self.store.save(doc, propagate=False)
        return {"steps": self.step_states(doc)}

    def set_overrides(self, subject_id: str, body: dict) -> dict:
        doc = self._load(subject_id)
        step = str(body.get("step") or "")
        row = self._step_row(doc, step)
        if not set(row.get("actions") or []) & flow.prompt_actions():
            raise ApiError(400, f"{row['label']} has no prompt settings.")
        self.require_open(doc, step)
        ui = self._ui(doc)
        if body.get("reset"):
            ui["overrides"].pop(step, None)
        else:
            entry: dict = {}
            for key in ("prompt", "negative"):
                value = body.get(key)
                if isinstance(value, str) and value.strip():
                    entry[key] = value.strip()
            settings = body.get("settings") or {}
            if not isinstance(settings, dict):
                raise ApiError(400, "settings must be an object")
            clean = {}
            for key in SETTING_KEYS:
                value = settings.get(key)
                if value in (None, ""):
                    continue
                try:
                    clean[key] = float(value) if key in FLOAT_SETTING_KEYS else int(value)
                except (TypeError, ValueError):
                    raise ApiError(400, f"{key} must be a number") from None
            if clean:
                entry["settings"] = clean
            if entry:
                entry["at"] = now()
                ui["overrides"][step] = entry
            else:
                ui["overrides"].pop(step, None)
        self.store.save(doc, propagate=False)
        return {"overrides": ui["overrides"]}

    def overrides_for(self, subject_id: str, step: str) -> dict:
        return ((self._load(subject_id).get(UI_KEY) or {}).get("overrides") or {}).get(step) or {}

    def run_words(self, subject_id: str, step: str, args: dict) -> tuple[str | None, str | None, bool]:
        """The words a run will use: (prompt, negative, for_this_run).

        A job may carry its own words — the run form's "For this run only"
        scope (§7.4): each of the job's prompt/negative wins over the step's
        saved adjustment for this run alone, the resolution guide-redraw's
        per-facing words first used (its job's prompt was once silently
        dropped for the composed words — issue #289). The step's saved
        adjustments are only read here, never written: a per-run change
        leaves them exactly as they were, so the next run speaks with the
        step's words again. `for_this_run` says either word came from the
        job, so the run's record can say the words were adjusted for this
        run."""
        over = self.overrides_for(subject_id, step)
        prompt = str(args.get("prompt") or "").strip() or (over.get("prompt") or None)
        negative = str(args.get("negative") or "").strip() or (over.get("negative") or None)
        own = bool(str(args.get("prompt") or "").strip() or str(args.get("negative") or "").strip())
        return prompt, negative, own

    def run_plan(self, subject_id: str, step: str, cmd: str,
                 pick: list[str] | None = None, drop: list[str] | None = None,
                 working: int = 0) -> dict:
        """The resolved run record for the pre-flight card (design §7.4): the
        setup a run of this action on this step would actually use — the
        workflow the driver's own choose() picks (a recipe may name its own
        model, which the registry alone cannot know) and the size the recipe
        declares, with the step's saved settings overriding per side. A pure
        read: nothing is queued and nothing is written. When no workflow can
        be chosen (not set up yet, no pick for the kind), the plan is null
        and the card falls back to the registry's words.

        The plan also carries the run's reference assembly (issue #766):
        what a run would be fed from the subject's pool and the style lock,
        and who chose each ref — computed by the same `assemble_refs` the
        driver's plan() runs, over the pick and drop the card sends, so the
        card cannot promise what the run will not do. `working` is how many
        of the workflow's picture slots the run's own pictures take (a
        variant's source picture is one); the assembly's room is what is
        left. A pick the assembly refuses is carried as the refs' `error`,
        in the assembly's own plain words, for the card to show — and so
        is a workflow whose file cannot be read, which is a different
        thing from a workflow that takes no references at all."""
        from depthdriver.drivers import run as runner

        doc = self._load(subject_id)
        kind = (self.commands.get(cmd) or {}).get("workflow_kind")
        if not kind:
            return {"plan": None}
        recipe = self.game.recipe(doc["type"], step) or {}
        try:
            w = runner.choose(self.game, kind, recipe_model=recipe.get("model"), host=self.host)
            size = runner.recipe_size(recipe)
        except Exception:
            return {"plan": None}
        settings = self.overrides_for(subject_id, step).get("settings") or {}
        width = settings.get("width") or (size[0] if size else None)
        height = settings.get("height") or (size[1] if size else None)
        plan = {"setup": w["label"], "model": (w.get("models") or {}).get("plain", ""),
                "workflow": w["id"], "width": width, "height": height,
                "refs": run_refs(self, doc, step, w, pick or [], drop or [], working)}
        return {"plan": plan}

    def compile_chain(self, subject_id: str) -> dict:
        """S2's other half: the subject's chain as ONE ComfyUI workflow.

        The steps stay separate saved workflows, run in sequence; this splices
        the same files into a single workflow for the subject, each generative
        step's saved picture feeding the next. Steps whose work is a
        DepthDriver operation (pixelate, palette-snap, framing) cannot splice —
        they stay operations between the generative steps and are named in the
        result, as are steps whose workflow is not saved yet. The combined
        file lands in the work-in-progress folder; practice mode does the same
        file work and runs nothing.
        """
        doc = self._load(subject_id)
        rows = flow.plan(self.game, doc["type"], (doc.get("chain") or {}).get("edits"))
        parts: list[tuple[str, dict]] = []
        spliced: list[dict] = []
        ops: list[dict] = []
        missing: list[dict] = []
        for row in rows:
            if row["id"] in ("start", "export") or row["bypassed"]:
                continue
            kind = next((catalog.actions()[a].get("workflow_kind") for a in row["actions"]
                         if catalog.actions()[a].get("workflow_kind")), None)
            if kind is None:
                if row["actions"]:
                    ops.append({"step": row["id"], "label": row["label"]})
                continue
            wid = self.setup_for(kind)
            w = catalog.workflow(wid) if wid else None
            if w is None or not w.get("file") or not (shared("workflows") / w["file"]).is_file():
                missing.append({"step": row["id"], "label": row["label"],
                                "setup": (w or {}).get("label") or wid or kind})
                continue
            try:
                ui = comfy_workflows.load(shared("workflows") / w["file"])
            except comfy_workflows.WorkflowError as exc:
                raise ApiError(400, str(exc)) from None
            parts.append((row["id"], ui))
            spliced.append({"step": row["id"], "label": row["label"], "setup": w["label"]})
        if not parts:
            raise ApiError(400, "Nothing to put together yet: no step of this chain has a saved workflow. "
                                "The steps still run one by one.")
        try:
            combined = comfy_workflows.splice(parts)
        except comfy_workflows.WorkflowError as exc:
            raise ApiError(400, str(exc)) from None
        folder = self.wip() / "compiled"
        folder.mkdir(parents=True, exist_ok=True)
        out = folder / f"{subject_id}.json"
        out.write_text(json.dumps(combined, indent=2) + "\n", encoding="utf-8")
        return {"file": self.rel(out), "steps": spliced, "ops": ops, "missing": missing,
                "simulated": self.simulated}

    def check_overrides(self, cmd: str, subject_id: str, step: str) -> dict:
        return self.overrides_for(subject_id, step) if cmd in flow.prompt_actions() else {}

    def check_step_job(self, cmd: str, subject_id: str, step: str | None, args: dict | None = None) -> str:
        doc = self._load(subject_id)
        step = step or ("export" if cmd == "export" else "")
        if not step:
            raise ApiError(400, "step is required")
        row = self.require_open(doc, step)
        if cmd not in row["actions"]:
            raise ApiError(400, f"{cmd} is not an action on {row['label']}")
        ok, seam = flow.available(self.game, cmd, doc["type"], step, self.simulated)
        if not ok:
            raise NotWired(seam or cmd, f"{flow.action_labels()[cmd]} on {row['label']} is not set up yet.")
        if cmd == "body":
            self._require_body_pictures(subject_id, args or {})
        if not self.simulated and cmd != "export":
            block = self._cable_block(doc, step, cmd, args or {})
            if block:
                raise ApiError(400, block)
        return step

    def _cable_block(self, doc: dict, step: str, cmd: str, args: dict, stills: list[dict] | None = None) -> str | None:
        """Why one action cannot run on one step (S4): what it takes is nowhere to be found —
        not in the job's own fields, not in the subject's approved pictures and models, and not
        in the reference picture. Practice mode never blocks: its jobs are made up. None when it can run."""
        takes = chain.takes_of(cmd)
        if not takes:
            return None
        have: set[str] = set()
        spec = catalog.actions()[cmd]
        for fd in spec.get("fields") or []:
            kind = {"still": "picture", "glb": "mesh", "clip": "clip"}.get(fd.get("kind") or "")
            if kind and (args.get(fd["name"]) not in (None, "", [], {})):
                have.add(kind)
        for s in self.stills(doc) if stills is None else stills:
            if s.get("state") == "approved" and s.get("kind") in ("still", "mesh", "clip"):
                have.add({"still": "picture", "mesh": "mesh", "clip": "clip"}[s["kind"]])
        if (doc.get("studio") or {}).get("reference"):
            have.add("picture")
        if any(t in have for t in takes):
            return None
        need = " or ".join(chain.CABLE_WORDS[t] for t in takes)
        text = f"{spec['label']} needs {need}, but this subject has none yet."
        have_words = ", ".join(chain.CABLE_WORDS[t] for t in ("picture", "mesh", "clip", "sound") if t in have)
        if have_words:
            text += f" What it has so far: {have_words}."
        return text

    def create(self, body: dict) -> dict:
        try:
            return self.store.create(str(body.get("type") or ""), str(body.get("name") or ""), body.get("id") or None, body.get("template") or None)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None

    def save_section(self, subject_id: str, section: str, body: dict) -> dict:
        doc = self._load(subject_id)
        if section not in doc["sections"]:
            raise ApiError(404, f"no section {section}")
        self.require_open(doc, section)
        data = body.get("data")
        if not isinstance(data, dict):
            raise ApiError(400, "data must be an object")
        doc["sections"][section]["data"] = data
        self._ui(doc).setdefault("edited", {})[section] = now()
        if section == "details" and body.get("name") is not None:
            if not str(body["name"]).strip():
                raise ApiError(400, "name is required")
            doc["name"] = str(body["name"]).strip()
        return self._save(doc)

    def _save(self, doc: dict) -> dict:
        try:
            saved = self.store.save(doc)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        return {"subject": saved, "flagged": linked_flags(self.store, saved["id"])}

    def link(self, subject_id: str, body: dict) -> dict:
        try:
            return self.store.link(subject_id, str(body.get("rel") or ""), str(body.get("to") or ""))
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None

    def mark(self, subject_id: str, body: dict) -> dict:
        reason = str(body.get("reason") or "").strip()
        if not reason:
            raise ApiError(400, "reason is required")
        return self.store.mark_hard(subject_id, reason)

    def clear_flag(self, subject_id: str, body: dict) -> dict:
        kind, reason = body.get("kind"), str(body.get("reason") or "")
        if kind not in ("hard", "soft"):
            raise ApiError(400, "kind is hard or soft")
        try:
            return self.store.clear_flag(subject_id, kind=kind, reason=reason, all_soft=bool(body.get("all")))
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None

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

    # ---- references (the pool) ---------------------------------------------------
    def refs_payload(self, doc: dict, stills: list[dict] | None = None) -> dict:
        """The References door's payload: the subject's pool against its plan.

        The tree comes from the data layer (computed from the families, never
        stored); this adds what the page needs to show it — a display path per
        entry whose file is there (the file route's game-relative form), and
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

    # ---- ingest (outside art) --------------------------------------------------
    def ingest_source(self, subject_id: str, body: dict) -> dict:
        """Store an uploaded sprite sheet (or single picture) in the subject's
        ingest folder, uncommitted: nothing is registered until the ingest job
        runs. Returns where it landed and its size, so the page can ask for the
        slicing preview. The stored name is the upload's own name, sanitised —
        it is the name the provenance record will carry."""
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

    # ---- stills and reviews ----------------------------------------------------
    def _scan(self, subject_id: str) -> list[Path]:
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

    # ---- jobs --------------------------------------------------------------------
    def precheck(self, cmd: str, subject_id: str | None, args: dict) -> None:
        spec = self.commands.get(cmd)
        if spec is None:
            raise ApiError(400, f"unknown command {cmd}")
        if spec["subject"] == "required" and not subject_id:
            raise ApiError(400, f"{cmd} needs a subject")
        if self.game.protected(subject_id, cmd):
            raise ApiError(403, f"{flow.action_labels().get(cmd, cmd)} does not run on this subject from the studio.")
        if subject_id:
            self._load(subject_id)
        for f in spec["fields"]:
            if f["required"] and args.get(f["name"]) in (None, "", []):
                raise ApiError(400, f"{f['label']} is required")
        if cmd == "proportion" and not (args.get("image") or args.get("glb")):
            raise ApiError(400, "proportion needs a still or a mesh")
        if cmd == "correct" and not (args.get("from") or args.get("image")):
            raise ApiError(400, "correct needs a review or a still")

    def clear_soft(self, subject_id: str) -> None:
        self.store.clear_flag(subject_id, kind="soft", all_soft=True)

    def _still_view(self, row: dict) -> str | None:
        args = row.get("args") if isinstance(row.get("args"), dict) else {}
        return normalize_view(row.get("view")) or infer_view(row.get("path") or "", (args or {}).get("role"))

    def _missing_front(self, stills: list[dict]) -> list[str]:
        for row in stills:
            if row.get("kind") == "still" and row.get("state") == "approved" and self._still_view(row) == "front":
                return []
        return ["front"]

    def _missing_mesh(self, stills: list[dict]) -> list[str]:
        for row in stills:
            if row.get("kind") == "mesh" and row.get("state") == "approved":
                return []
        return ["mesh"]

    def gates(self, doc: dict, stills: list[dict] | None = None) -> dict:
        stills = stills if stills is not None else self.stills(doc)
        front = self._missing_front(stills)
        mesh = self._missing_mesh(stills)
        open_steps = [s["label"] for s in flow.states(self.game, doc, stills) if s["id"] != "export" and s["status"] != "done"]
        return {"body": {"ok": not front, "needed": ["front"], "missing": front},
                "mesh": {"ok": not mesh, "needed": ["mesh"], "missing": mesh},
                "export": {"ok": not open_steps, "missing": open_steps}}

    def _require_body_pictures(self, subject_id: str, args: dict) -> None:
        try:
            spec = mesh_layout(args.get("mesh"))
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        if spec["views"] == ("front",):
            missing = self._missing_front(self.stills(self._load(subject_id)))
            if missing:
                raise ApiError(409, "Approve a front picture first.", gate="approvals", needed=["front"], missing=missing, cmd="body")
            return
        missing = [slot for slot in spec["views"] if not str(args.get(slot) or "").strip()]
        if missing:
            raise ApiError(409, f"{spec['label']} needs {', '.join(missing)}.", gate="views", needed=list(spec["views"]), missing=missing, cmd="body")

    def mark_exported(self, subject_id: str) -> None:
        doc = self._load(subject_id)
        self._ui(doc)["steps"].setdefault("export", {})["done_at"] = now()
        self.store.save(doc, propagate=False)

    def export_check(self, subject_id: str, args: dict) -> None:
        doc = self._load(subject_id)
        if doc["dirty"]["hard"] and not args.get("bypass"):
            raise ApiError(409, "Something needs a redo. Redo it, or send anyway.", hard=doc["dirty"]["hard"])
        open_steps = [s["label"] for s in self.step_states(doc) if s["id"] != "export" and s["status"] != "done"]
        if open_steps:
            raise ApiError(409, "Approve every step before sending to the game. Still open: " + ", ".join(open_steps) + ".",
                           gate="steps", missing=open_steps, cmd="export")

    def body_for(self, cmd: str, subject_id: str | None, args: dict):
        if cmd == "export":
            return lambda job: self._export(job, subject_id, args)
        if cmd == "pixel":
            return lambda job: self._pixel(job, subject_id, args)
        if cmd == "palette-snap":
            return lambda job: self._palette_snap(job, subject_id, args)
        if cmd == "normal-map":
            return lambda job: self._normal_map(job, subject_id, args)
        if cmd == "material-maps":
            return lambda job: self._material_maps(job, subject_id, args)
        if cmd == "unfake":
            return lambda job: self._unfake(job, subject_id, args)
        if cmd == "majority-vote":
            return lambda job: self._majority_vote(job, subject_id, args)
        if cmd == "lone-cleanup":
            return lambda job: self._lone_cleanup(job, subject_id, args)
        if cmd == "outline":
            return lambda job: self._outline(job, subject_id, args)
        if cmd == "shade-steps":
            return lambda job: self._shade_steps(job, subject_id, args)
        if cmd == "frame":
            return lambda job: self._frame(job, subject_id, args)
        if cmd == "ingest":
            return lambda job: self._ingest(job, subject_id, args)
        if cmd in ("generate", "variant", "icon"):
            return lambda job: self._picture(job, subject_id, args)
        if cmd == "mesh":
            return lambda job: self._mesh(job, subject_id, args)
        if cmd == "proportion":
            return lambda job: self._proportion(job, subject_id, args)
        if cmd == "review":
            return lambda job: self._review(job, subject_id, args)
        if cmd == "correct":
            return lambda job: self._correct(job, subject_id, args)
        if cmd == "tune":
            return lambda job: self._tune(job, subject_id, args)
        if cmd == "reference":
            return lambda job: self._reference(job, subject_id, args)
        if cmd == "tile":
            return lambda job: self._tile(job, subject_id, args)
        if cmd == "wang":
            return lambda job: self._wang(job, subject_id, args)
        if cmd == "guide-redraw":
            return lambda job: self._guide_redraw(job, subject_id, args)
        if cmd == "animate":
            return lambda job: self._animate(job, subject_id, args)
        if cmd == "flatanim":
            return lambda job: self._flatanim(job, subject_id, args)
        if cmd == "i2v":
            return lambda job: self._i2v(job, subject_id, args)
        if cmd == "overlay":
            return lambda job: self._overlay(job, subject_id, args)
        if cmd == "body":
            return lambda job: self._body(job, subject_id, args)
        if cmd == "edit":
            return lambda job: self._edit(job, subject_id, args)
        if cmd == "smooth":
            return lambda job: self._smooth(job, subject_id, args)
        if cmd == "turnaround":
            return lambda job: self._turnaround(job, subject_id, args)
        if cmd == "keyframes":
            return lambda job: self._keyframes(job, subject_id, args)
        if cmd == "rig":
            return lambda job: self._rig(job, subject_id, args)
        if cmd == "cutout":
            return lambda job: self._cutout(job, subject_id, args)
        if cmd == "sheet":
            return lambda job: self._sheet(job, subject_id, args)
        if cmd == "sound":
            return lambda job: self._sound(job, subject_id, args)
        if cmd == "preview":
            return lambda job: self._preview(job, subject_id, args)
        if cmd == "preview-run":
            return lambda job: self._preview_run(job, subject_id, args)
        raise NotWired(f"action:{cmd}", f"{flow.action_labels().get(cmd, cmd)} is not set up yet.")

    # ---- panels (story scenes: one picture per panel row) -------------------

    def _panel_of(self, doc: dict, path: str | None) -> str | None:
        """The panel a subject's picture belongs to, from its stills record."""
        if not path:
            return None
        row = next((s for s in self.stills(doc) if s["path"] == path), None)
        return (row or {}).get("panel") or None

    def _panel_layer_of(self, doc: dict, path: str | None) -> str | None:
        """The layer a subject's picture belongs to, from its stills record."""
        if not path:
            return None
        row = next((s for s in self.stills(doc) if s["path"] == path), None)
        return (row or {}).get("layer") or None

    def _step_needs(self, doc: dict, step: str) -> list:
        try:
            return list(self.game.step_spec(doc["type"], step).get("needs") or [])
        except (KeyError, TypeError):
            return []

    def _panel_row(self, fields: dict, panel: str) -> dict | None:
        rows = [r for r in (fields or {}).get("panels") or [] if isinstance(r, dict)]
        return next((r for r in rows if str(r.get("id") or "") == panel), None)

    def _panel_for(self, job: Job, doc: dict, step: str, fields: dict, args: dict) -> tuple[str | None, str | None, str | None]:
        """(panel id, prompt words, layer) for a picture run on a panels step.

        The panel comes from the run's own pick, or — for a variant of an
        existing picture — from the picture it changes, so the new picture
        stays the same panel. A step that declares `needs: panels` makes one
        picture per panel row, so a generate that names no panel is refused
        in plain words, as are a panel id the table does not hold and a cast
        id with no subject behind it.

        A character-slot panel is made in layers (behind, front, mask): the
        run names the layer it makes, and the picture is tagged with it —
        see _panel_layer_for for how the layer is picked. An ordinary panel
        has no layer, and its tag stays off the picture.

        The prompt words are the row's own: its framing, its description as
        the core, the player-character framing in words (or, for a slot
        panel, the layer's own words), and each cast subject's own
        description words, so the model draws the people the row names.
        They take the recipe text's place; the step's style lock still goes
        in front of them (a caller's prompt never replaces the lock —
        compose joins the lock first)."""
        panel = str(args.get("panel") or "").strip() or None
        if panel is None and job.cmd == "variant" and args.get("image"):
            panel = self._panel_of(doc, str(args["image"]))
        if panel is None:
            if job.cmd == "generate" and "panels" in self._step_needs(doc, step):
                raise ApiError(400, "Pick a panel first — this step makes one picture per panel row.")
            return None, None, None
        row = self._panel_row(fields, panel)
        if row is None:
            ids = ", ".join(str(r.get("id")) for r in (fields.get("panels") or [])
                            if isinstance(r, dict) and r.get("id")) or "none yet"
            raise ApiError(400, f"There is no panel called {panel} on this step. Its panels are: {ids}.")
        layer = self._panel_layer_for(job, doc, panel, row, args)
        bits: list[str] = []
        for key in ("framing", "description"):
            text = str(row.get(key) or "").strip().rstrip(".")
            if text:
                bits.append(text)
        if layer:
            bits.append(PANEL_LAYER_WORDS[layer])
        else:
            phrase = PANEL_PLAYER_WORDS.get(str(row.get("player") or "absent"))
            if phrase:
                bits.append(phrase)
        cast_words = self._panel_cast_words(panel, row)
        if cast_words:
            bits.append(cast_words)
        return panel, (". ".join(bits) + "." if bits else None), layer

    def _panel_layer_for(self, job: Job, doc: dict, panel: str, row: dict, args: dict) -> str | None:
        """The layer a panel run makes, or None for an ordinary panel.

        Only a character-slot panel has layers. The run's own pick names
        the layer; a variant that names none takes the layer of the picture
        it changes; a generate that names none makes the behind layer, the
        scene art the rest of the panel hangs on. A layer named for a panel
        that is not a slot panel, and a layer name the convention does not
        hold, are refused in plain words."""
        named = str(args.get("layer") or "").strip() or None
        if str(row.get("player") or "absent") != "slot":
            if named:
                raise ApiError(400, f"Panel {panel} is not a character-slot panel, so it has no layers "
                                    "to make. Clear the layer pick — or frame the character as a slot "
                                    "in the panel's row, if the character must be placed into the panel.")
            return None
        if named is None and job.cmd == "variant" and args.get("image"):
            named = self._panel_layer_of(doc, str(args["image"]))
        if named is None:
            named = "behind"
        if named not in PANEL_SLOT_LAYERS:
            raise ApiError(400, f"There is no layer called {named} on a slot panel. "
                                "Its layers are: behind, front and mask.")
        return named

    def _panel_cast_words(self, panel: str, row: dict) -> str:
        """The identity words of a panel's cast: each cast subject's own
        description (its details section's words), in cast order — the words
        a panel's prompt carries for its people, beside the reference
        pictures their approved art lends the run (_panel_cast_references).
        A cast id with no subject behind it is refused in plain words:
        silently dropping a named person would make a panel of the wrong
        people."""
        from depthdriver.style.compose import spoken_keys, subject_words

        bits = []
        for cid in row.get("cast") or []:
            cid = str(cid).strip()
            if not cid:
                continue
            if not self.store.exists(cid):
                raise ApiError(400, f"Panel {panel} names {cid} in its cast, but there is no subject "
                                    f"with that id. Fix the panel's cast list, or make the subject first.")
            cdoc = self.store.load(cid)
            details = ((cdoc.get("sections") or {}).get("details") or {}).get("data") or {}
            # Speak the details step's prose only. A choice such as role
            # ("quest giver") is data, and speaking it puts the pick into
            # the panel prompt as if the person had written it (issue #1024).
            keys = spoken_keys(self.game, str(cdoc.get("type") or ""), "details", details)
            words = subject_words(details, keys)
            if words:
                bits.append(words)
        return ". ".join(bits)

    def _panel_cast_references(self, job: Job, doc: dict, step: str, panel: str,
                               row: dict, fields: dict) -> tuple[list[Path], str | None]:
        """(reference pictures, a note for the run's record) for a panel
        generation: each cast subject's identity picture (their approved
        portrait when they have one, else their newest approved picture),
        in cast order — the designed route to a fixed cast member staying
        themselves across a scene's panels (docs/design/story-scenes.md,
        issue #229).

        The pictures go in ahead of the style lock's own references, as far
        as the workflow the run will use has picture slots for them; the
        lock's references keep the slots that are theirs. What cannot be
        fed is said — in the job log, and in the note when some were fed —
        never silently dropped: a cast member with no approved picture yet
        lends nothing (their words in the prompt still carry them), a
        workflow with no picture slots takes no references at all, and a
        panel naming more cast than the workflow has room for feeds the
        first in cast order and carries the rest by words. A workflow that
        cannot even be chosen lends nothing: the run below raises that
        refusal itself."""
        from depthdriver import shared
        from depthdriver.comfy import workflows as W
        from depthdriver.drivers import run as runner
        from depthdriver.style import compose as compose_mod
        from depthdriver.style.compose import PICTURE_KINDS

        cast = [str(c).strip() for c in row.get("cast") or [] if str(c).strip()]
        if not cast:
            return [], None
        lend: list[tuple[str, Path]] = []
        for cid in cast:
            crow = self._cast_picture(self.store.load(cid))
            if crow is None:
                job.emit("log", f"panel {panel}: {cid} has no approved picture yet, so no "
                                "reference picture goes in for them — their words in the "
                                "prompt carry them.")
            else:
                lend.append((cid, self.resolve_file(crow.get("kept") or crow["path"])))
        if not lend:
            return [], None
        recipe = self.game.recipe(doc["type"], step) or {}
        try:
            w = runner.choose(self.game, "still", recipe_model=recipe.get("model"))
            ui = W.load(shared("workflows") / w["file"])
            room = len(W.picture_slots(ui))
        except Exception:
            return [], None
        slots = room
        if w["kind"] in PICTURE_KINDS:
            try:
                lock_refs = [r for r in compose_mod.compose(
                    self.game, doc["type"], step, kind=w["kind"], fields=fields)["refs"]
                    if Path(r).is_file()]
            except Exception:
                lock_refs = []
            slots = max(0, slots - len(lock_refs))
        fed, unfed = lend[:slots], lend[slots:]
        for cid, _path in fed:
            job.emit("log", f"panel {panel}: {cid}'s approved picture goes in as a "
                            "reference picture.")
        if not fed:
            if room == 0:
                job.emit("log", f"panel {panel}: {w['label']} takes no reference pictures, "
                                "so the cast is carried by their words in the prompt alone.")
            else:
                job.emit("log", f"panel {panel}: the style lock's reference pictures fill "
                                f"the {room} picture slot(s) {w['label']} has, so the cast "
                                "is carried by their words in the prompt alone.")
            return [], None
        if unfed:
            names = ", ".join(cid for cid, _ in unfed)
            job.emit("log", f"panel {panel}: {w['label']} has room for {slots} reference "
                            f"picture(s) here, so {names} are carried by their words alone.")
        who = ", ".join(cid for cid, _ in fed)
        note = (f"Made with {who}'s approved picture as a reference picture."
                if len(fed) == 1 else
                f"Made with the approved pictures of {who} as reference pictures.")
        return [path for _cid, path in fed], note

    def _picture(self, job: Job, subject_id: str, args: dict) -> dict:
        """Queue the step's picture workflow through the driver and keep what comes back.

        The job's cancel flag rides into the driver's wait as its `cancelled` callback, so a
        cancel reaches ComfyUI's /interrupt while the run is waiting; the wait's ComfyCancelled
        becomes the job system's Cancelled, and nothing from the run is registered."""
        from depthdriver.comfy.client import ComfyCancelled
        from depthdriver.drivers import run as runner

        exclude = self._exclude_streams(args)
        pick, drop = self._ref_pick(args)
        doc = self._load_for_run(subject_id, exclude)
        step = job.step or ""
        fields = ((doc.get("sections") or {}).get(step) or {}).get("data") or {}
        over = self.overrides_for(subject_id, step)
        # The job's own words, when it carries any, win over the step's saved
        # adjustments for this run only (§7.4); the panel's words stay the
        # fallback behind both, as they were behind the step's.
        run_prompt, run_negative, for_this_run = self.run_words(subject_id, step, args)
        panel, panel_words, layer = self._panel_for(job, doc, step, fields, args)
        kind = "edit" if job.cmd == "variant" else "still"
        count = 1
        if job.cmd == "generate":
            try:
                count = max(1, min(int(args.get("count") or 2), 6))
            except (TypeError, ValueError):
                raise ApiError(400, "How many must be a whole number") from None
        images = [self.resolve_file(str(args["image"]))] if args.get("image") else []
        # A named view (a building's linked exterior/interior set): the run is
        # for that view — its own words join the prompt, a view it is made from
        # lends its approved picture as the reference, and what comes back is
        # tagged as that view's picture, so the set can be checked and exported.
        view_row = self._declared_view(doc, step, args.get("view")) if args.get("view") else None
        if view_row is not None:
            if str(view_row.get("shows") or "").strip():
                fields = {**fields, "shows": str(view_row["shows"]).strip()}
            base_id = str(view_row.get("based_on") or "").strip()
            if base_id and job.cmd == "generate":
                self._declared_view(doc, step, base_id)
                base = self._approved_view_row(doc, step, base_id)
                if base is None:
                    raise ApiError(409, f"Approve a picture for the {base_id} view first — "
                                        f"the {view_row['id']} view is made from it.",
                                   gate="approvals", needed=[base_id], missing=[base_id], cmd="generate")
                images = [self.resolve_file(base.get("kept") or base["path"])]
        # A story-scene panel's cast lend their approved pictures as
        # references, so a fixed cast member stays themselves across the
        # scene (issue #229). A view run keeps its own single base picture;
        # a variant starts from its source picture, which already carries
        # the panel's look.
        cast_note = None
        if panel is not None and job.cmd == "generate" and view_row is None:
            refs, cast_note = self._panel_cast_references(
                job, doc, step, panel, self._panel_row(fields, panel) or {}, fields)
            if refs:
                images = refs
        size = None
        if job.cmd == "icon":
            side = int(self.game.export.get("icon_px") or 128)
            size = (side, side)
        folder = self.wip() / "gen" / f"{subject_id}-{step}"
        # A generate run names the step's materials in its ask when the
        # step declares them (see _material_words): a material ask that
        # names no material draws a flat field (issue #683).
        material_words = self._material_words(fields) if job.cmd == "generate" else ""
        made: list[Path] = []
        used: list[dict] = []  # one entry per picture made, parallel to `made`
        for i in range(count):
            job.check_cancel()
            job.emit("stage", f"Making picture {i + 1} of {count}" if count > 1 else "Making the picture",
                     10 + 80 * i // count)
            if job.cmd == "variant" and images:
                # A pure colour change on an SD repaint never reaches the
                # model: the repaint cannot make it, so the action makes
                # it exactly instead (see _variant_colour_change).
                exact = self._variant_colour_change(job, subject_id, doc, step, images[0],
                                                    str(args.get("text") or ""), folder)
                if exact is not None:
                    made.append(exact[0])
                    used.append(exact[1])
                    continue
            before = {p.name for p in folder.iterdir()} if folder.is_dir() else set()
            try:
                plan = runner.run(self.game, kind, client=self.comfy_client, dest=folder,
                                  type_id=doc["type"], step=step, subject=subject_id, fields=fields, images=images,
                                  adjust=str(args.get("text") or "") if job.cmd == "variant" else material_words,
                                  prompt=run_prompt or panel_words or None, negative=run_negative, size=size,
                                  settings=over.get("settings"), store=self.store,
                                  exclude_streams=exclude or None,
                                  pick=pick or None, drop=drop or None,
                                  cancelled=lambda: job.cancel_requested)
            except ComfyCancelled:
                raise Cancelled() from None
            for warning in plan.warnings:
                job.emit("log", warning)
            new = sorted(p for p in folder.iterdir() if p.is_file() and p.name not in before)
            if plan.dest is not None and plan.dest.is_file() and plan.dest not in new:
                new.append(plan.dest)
            for p in new:
                made.append(p)
                note = None
                if job.cmd == "variant" and images and runner.is_sd_repaint(plan.workflow):
                    # The detection floor: a variant the model repainted
                    # whose described change does not show in its colours
                    # is said plainly, never silently succeeded.
                    note = self._palette_note(images[0], p, str(args.get("text") or ""))
                    if note:
                        job.emit("log", f"variant: {note}")
                used.append(self._used_entry(plan, p, note=note or cast_note,
                                             words="run" if for_this_run else None))
        job.check_cancel()
        job.emit("log", f"{job.cmd}: saved {len(made)} picture(s) to {self.rel(folder)}")
        return {"ok": True, "outs": [self.rel(p) for p in made],
                "added": self.register(subject_id, made, job,
                                       extra={**({"panel": panel} if panel else {}),
                                              **({"layer": layer} if layer else {}),
                                              **({"view_for": str(view_row["id"])} if view_row is not None else {})} or None,
                                       extras=[{"seed": u["seed"], "settings": u["settings"],
                                                **({"words": u["words"]} if u.get("words") else {})} for u in used]),
                "used": used}

    def _variant_colour_change(self, job: Job, subject_id: str, doc: dict, step: str,
                               start: Path, text: str, folder: Path) -> tuple[Path, dict] | None:
        """A variant whose words ask for one pure colour change, on a run
        the SD repaint workflow would serve: the change is made exactly,
        as a recolour of the start picture, and no model runs — an SD
        repaint cannot make a described colour change on flat content
        (imaging/recolour.py), so sending it to the model would silently
        return the picture unchanged. Returns (path, used entry), or None
        when the ask is not a pure colour change, the workflow is not an
        SD repaint, or the named colour is not in the picture — the model
        path then runs as it always has. A workflow that cannot be chosen
        also returns None: the run below raises that refusal itself."""
        from PIL import Image

        from depthdriver.drivers import run as runner
        from depthdriver.imaging import palette as palette_mod
        from depthdriver.imaging import recolour as recolour_mod

        change = recolour_mod.parse_colour_change(text)
        if change is None:
            return None
        source, target = change
        recipe = self.game.recipe(doc["type"], step) or {}
        try:
            w = runner.choose(self.game, "edit", recipe_model=recipe.get("model"))
        except runner.RunError:
            return None
        if not runner.is_sd_repaint(w):
            return None
        try:
            with Image.open(start) as im:
                picture = im.convert("RGBA")
                picture.load()
        except (OSError, ValueError):
            return None
        shares = palette_mod.colour_shares(picture)
        if shares.get(source, 0.0) < recolour_mod.SOURCE_PRESENT_SHARE:
            return None
        out = recolour_mod.recolour(picture, source, target)
        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / f"{subject_id}-{step}-recolour-{job.id[:6]}.png"
        out.save(dest)
        note = (f"the words asked to change {source} to {target}, and an SD repaint cannot "
                f"make that change itself, so the colour change was made exactly, pixel for "
                f"pixel, without a model run")
        job.emit("log", f"variant: {note}")
        entry = {"path": self.rel(dest), "seed": None, "settings": {},
                 "prompt": text, "negative": None, "workflow": w["id"], "note": note}
        return dest, entry

    def _palette_note(self, start: Path, made: Path, text: str) -> str | None:
        """The variant detection floor: when the words name colours but
        the repaint's palette is much the same as the picture it started
        from — no named colour grew, and no colour's share moved
        materially — the described change does not show in the colours,
        and that is said plainly. Pixel differences cannot detect this
        (an identity repaint redraws every pixel), so the comparison is
        of colour-word palettes. Anything unreadable, and any run whose
        colours did move, says nothing."""
        from PIL import Image

        from depthdriver.imaging import palette as palette_mod
        from depthdriver.imaging import recolour as recolour_mod

        named = recolour_mod.colour_words_in(text)
        if not named:
            return None
        try:
            with Image.open(start) as im:
                before = palette_mod.colour_shares(im.convert("RGBA"))
            with Image.open(made) as im:
                after = palette_mod.colour_shares(im.convert("RGBA"))
        except (OSError, ValueError):
            return None
        grew = any(after.get(word, 0.0) - before.get(word, 0.0) >= 0.02 for word in named)
        if grew or palette_mod.share_delta(before, after) >= 0.02:
            return None
        words = " and ".join(named) if len(named) <= 2 else ", ".join(named)
        return (f"the words named {words}, but the new picture's colours are much the same "
                f"as the picture it started from — the change does not show in its colours. "
                f"An SD repaint often cannot make a described colour change; naming the "
                f"colour to change from and to (\"change the blue circle to a yellow "
                f"circle\") lets DepthDriver make that change exactly")

    def _used_entry(self, plan, path: Path, note: str | None = None, words: str | None = None) -> dict:
        """One made thing's record in a job result: where it is, the seed and
        settings that actually reached the workflow — and the prompt the filled
        workflow actually held, read back from it at plan time, with the
        workflow that ran. The smoke runner keeps this as the run's request,
        so a kept result can be judged against what was actually asked, not
        what the recipe says. (A plan built by hand outside the run driver
        has no read-back; the composed words stand in for it there.)
        A `note` rides along when the run has something plain to say about
        how the picture was (or was not) made — the variant's exact colour
        change, or a change that does not show. `words` names where the
        run's words came from when that is worth saying on the picture's
        own record: "run" when the job carried its own words (§7.4's
        for-this-run scope), so provenance can say they were adjusted for
        this run rather than for the step."""
        entry = {"path": self.rel(path), "seed": plan.used.get("seed"),
                 "settings": {k: v for k, v in plan.used.items() if k != "seed"},
                 "prompt": plan.sent.get("prompt", plan.composed.get("prompt")),
                 "negative": plan.sent.get("negative", plan.composed.get("negative")),
                 "workflow": plan.workflow.get("id")}
        if getattr(plan, "streams_excluded", None):
            # The ablation's name, beside the prompt: a made thing whose run
            # left streams out of its subject says so on its own record.
            entry["streams_excluded"] = list(plan.streams_excluded)
        if getattr(plan, "refs_used", None):
            # What the run was fed, and who chose each ref (issue #766):
            # when a picture comes out wrong, the first diagnostic question
            # — was it even shown the right refs? — is answered here, not
            # from memory. Refs selected but not fed (the slots ran out)
            # stand beside them as dropped, never silently absent.
            entry["refs"] = [dict(r) for r in plan.refs_used]
        if getattr(plan, "refs_dropped", None):
            entry["refs_dropped"] = [dict(r) for r in plan.refs_dropped]
        if note:
            entry["note"] = note
        if words:
            entry["words"] = words
        return entry

    # ---- tiles (M6) -----------------------------------------------------------------

    def _material_words(self, fields: dict) -> str:
        """The material words a generate run's ask carries, from the step's
        tiles data — or "" when the step declares no materials.

        The tiles data comes in two shapes: a table whose rows name a
        material per piece (the area art step, the biome rooms step), and
        a pick of pieces (the biome art step's floor / wall / path /
        roof). Both declare what the step's materials ARE, and a run that
        makes one of them names them in its ask — the tile action's rule
        for its one material ("a floor and a path generated from one
        nameless ask could come out indistinguishable"), owed to generate
        too: the biome art step's fields carry no words of their own (no
        look, nothing compose speaks), so its generate ask was the style
        lock, the type line and "one seamless material" — framing with
        nothing named to draw — and the model returned a flat grey-green
        field at the correct size, run after run (issue #683). A step
        whose tiles data names nothing, and a step with no tiles data at
        all, gets no words here: their asks carry their content another
        way (a look, a view's own words, a panel's words). The fill
        recipes carry the other half of the #683 fix — the surface
        words that make the model draw a texture at all; the name
        alone only changed the flat field's colour on the live rig."""
        tiles = (fields or {}).get("tiles")
        names: list[str] = []
        if isinstance(tiles, list):
            for entry in tiles:
                if isinstance(entry, dict):
                    name = str(entry.get("name") or entry.get("piece") or "").strip()
                else:
                    name = str(entry or "").strip()
                if name and name not in names:
                    names.append(name)
        if not names:
            return ""
        if len(names) == 1:
            return f"The material is {names[0]}."
        return f"The materials are {', '.join(names)}."

    def _tile(self, job: Job, subject_id: str, args: dict) -> dict:
        """Make one seamless material tile through the tile workflow, then measure its seam.

        The workflow carries the seam pass (the dd_seamless_tile nodes); the check here only
        measures what came back — it reports the seam verdict in the log and the result and
        never remakes or alters the picture. The tile is registered with the material name
        the step's tiles table gives its piece, so a Wang run can find the material by name.

        The ask names that material too: the composed prompt carries "the material is
        <name>" as its adjust words, so two materials of one subject are made from
        different asks — a floor and a path generated from one nameless ask could come
        out indistinguishable, and nothing downstream could tell them apart."""
        from PIL import Image

        from depthdriver.comfy.client import ComfyCancelled
        from depthdriver.drivers import run as runner
        from depthdriver.imaging import tile as tile_img

        exclude = self._exclude_streams(args)
        doc = self._load_for_run(subject_id, exclude)
        step = job.step or ""
        fields = ((doc.get("sections") or {}).get(step) or {}).get("data") or {}
        over = self.overrides_for(subject_id, step)
        run_prompt, run_negative, for_this_run = self.run_words(subject_id, step, args)
        folder = self.wip() / "gen" / f"{subject_id}-{step}"
        job.emit("stage", f"Making the {args.get('kind') or 'seamless'} tile", 20)
        before = {p.name for p in folder.iterdir()} if folder.is_dir() else set()
        piece = str(args.get("kind") or "")
        material = next((str(r["name"]) for r in fields.get("tiles") or []
                         if isinstance(r, dict) and str(r.get("piece") or "") == piece and r.get("name")), None)
        try:
            plan = runner.run(self.game, "tile", client=self.comfy_client, dest=folder,
                              type_id=doc["type"], step=step, subject=subject_id, fields=fields,
                              prompt=run_prompt, negative=run_negative,
                              adjust=f"The material is {material}." if material else "",
                              settings=over.get("settings"), store=self.store,
                              exclude_streams=exclude or None,
                              cancelled=lambda: job.cancel_requested)
        except ComfyCancelled:
            raise Cancelled() from None
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        for warning in plan.warnings:
            job.emit("log", warning)
        new = sorted(p for p in folder.iterdir() if p.is_file() and p.name not in before)
        if plan.dest is not None and plan.dest.is_file() and plan.dest not in new:
            new.append(plan.dest)
        if not new:
            raise ApiError(502, "the tile workflow finished without saving a picture")
        job.check_cancel()
        made = plan.dest if plan.dest in new else new[-1]
        try:
            with Image.open(made) as im:
                seam = tile_img.seam_score(im.convert("RGB"))
        except (OSError, ValueError) as exc:
            raise ApiError(400, str(exc)) from None
        words = {"ok": "wraps cleanly", "soft": "a faint seam shows when it repeats",
                 "seam": "a visible seam shows when it repeats"}
        job.emit("log", f"tile: saved {made.name}; seam check: {words.get(seam['verdict'], seam['verdict'])} "
                        f"(edge step {seam['worst']}x the usual step inside the picture)")
        used = [self._used_entry(plan, p, words="run" if for_this_run else None) for p in new]
        return {"ok": True, "outs": [self.rel(p) for p in new], "seam": seam,
                "added": self.register(subject_id, new, job, extra={"material": material} if material else None,
                                       extras=[{"seed": u["seed"], "settings": u["settings"],
                                                **({"words": u["words"]} if u.get("words") else {})} for u in used]),
                "used": used}

    def _guide_redraw(self, job: Job, subject_id: str, args: dict) -> dict:
        """Redraw one facing or frame over its guide render, then check the drawing against the guide.

        The guide-redraw workflow restyles the guide picture itself — the conditioning holds
        the guide's geometry while the prompt decides the look, so the words matter: they are
        the job's own prompt when it carries one, else the step's stored panel words, and the
        facing the caller picked is always spoken in them — and the real guide checker
        scores each drawing. A drawing that does not keep its guide is redrawn with a new
        seed; the better drawing is kept and the worse one discarded, never warped. Up to
        three drawings are tried, and the kept one is registered with the seed that made it
        and its verify result (docs/design/guide-redraw.md)."""
        import random

        from PIL import Image

        from depthdriver.comfy.client import ComfyCancelled
        from depthdriver.drivers import run as runner
        from depthdriver.imaging import guidecheck

        if not args.get("image"):
            raise ApiError(400, "pick the guide render to redraw over first")
        guide_path = self.resolve_file(str(args["image"]))
        try:
            with Image.open(guide_path) as im:
                guide = im.convert("RGBA")
                guide.load()
        except (OSError, ValueError):
            raise ApiError(400, f"{guide_path.name} is not a picture DepthDriver can open") from None
        exclude = self._exclude_streams(args)
        doc = self._load_for_run(subject_id, exclude)
        step = job.step or ""
        fields = ((doc.get("sections") or {}).get(step) or {}).get("data") or {}
        over = self.overrides_for(subject_id, step)
        settings = dict(over.get("settings") or {})
        # One facing's words are per-run data, like the guide picture itself: a job
        # may carry its own prompt (a driver redrawing four facings sends four
        # different prompts), and those words win over the step's stored panel
        # words, which stay the fallback — the shared resolution in run_words.
        # Before this was honoured, a job's prompt was silently dropped and the
        # run fell back to the composed recipe words — no facing words, no
        # background instruction — which is what failed the real-guide proof
        # recorded on issue #289.
        prompt, negative, _own = self.run_words(subject_id, step, args)
        # The facing the caller picked is spoken in the run's words: the guide
        # holds the geometry loosely, and a prompt that never names the viewpoint
        # lets the model draw its own favourite angle inside the guide's massing.
        view = _GUIDE_FACING_VIEWS.get(str(args.get("facing") or ""))
        if prompt is not None:
            adjust = (f"Redraw the guide render as the finished subject, {view}, "
                      "keeping the guide's pose, proportions and silhouette."
                      if view else "")
        elif view:
            # No words of anyone's: the step recipe's still-words are for drawing
            # a fresh picture — the model step's say "front view, flat magenta
            # background" for every facing — and they fight the redraw (the plain
            # studio shape failed three of four facings on exactly that mix), so
            # the run's body is the redraw instruction itself. The subject's own
            # words still ride behind it from the step's fields when the prompt
            # is composed, and the style lock still leads.
            prompt = (f"Redraw the guide render as the finished subject, {view}, "
                      "keeping the guide's pose, proportions and silhouette, "
                      "on a plain light grey background.")
            adjust = ""
        else:
            adjust = ""
        folder = self.wip() / "gen" / f"{subject_id}-{step}"
        attempts = 3
        best: tuple[Path, dict, dict] | None = None
        tries = 0
        for n in range(attempts):
            job.check_cancel()
            tries = n + 1
            job.emit("stage", "Redrawing over the guide" + (f" — try {tries} of {attempts}" if n else ""), 15 + 25 * n)
            before = {p.name for p in folder.iterdir()} if folder.is_dir() else set()
            run_settings = dict(settings)
            if n:
                run_settings["seed"] = random.randint(1, 2**31 - 1)  # a redraw is a new seed on the same guide
            try:
                plan = runner.run(self.game, "frames", workflow="guide-redraw", client=self.comfy_client,
                                  dest=folder, type_id=doc["type"], step=step, subject=subject_id,
                                  fields=fields, images=[guide_path],
                                  prompt=prompt, negative=negative, adjust=adjust,
                                  settings=run_settings, store=self.store,
                                  exclude_streams=exclude or None,
                                  cancelled=lambda: job.cancel_requested)
            except ComfyCancelled:
                raise Cancelled() from None
            except ValueError as exc:
                raise ApiError(400, str(exc)) from None
            for warning in plan.warnings:
                job.emit("log", warning)
            made = plan.dest
            if made is None or not made.is_file():
                new = sorted(p for p in folder.iterdir() if p.is_file() and p.name not in before)
                if not new:
                    raise ApiError(502, "the guide-redraw workflow finished without saving a picture")
                made = new[-1]
            try:
                with Image.open(made) as im:
                    frame = im.convert("RGBA")
                    frame.load()
            except (OSError, ValueError) as exc:
                raise ApiError(400, str(exc)) from None
            check = guidecheck.check_guide(guide, frame)
            job.emit("log", f"guide check, try {tries}: {check['message']}")
            used = {"path": self.rel(made), "seed": plan.used.get("seed"),
                    "settings": {k: v for k, v in plan.used.items() if k != "seed"}}
            if plan.streams_excluded:
                used["streams_excluded"] = list(plan.streams_excluded)
            if plan.refs_used:
                used["refs"] = [dict(r) for r in plan.refs_used]
            if plan.refs_dropped:
                used["refs_dropped"] = [dict(r) for r in plan.refs_dropped]
            if best is None or check["iou"] > best[1]["iou"]:
                if best is not None:
                    best[0].unlink(missing_ok=True)  # the worse drawing is discarded, never kept or warped
                best = (made, check, used)
            else:
                made.unlink(missing_ok=True)
            if check["ok"]:
                break
        kept, check, used = best
        job.check_cancel()
        job.emit("log", f"guide-redraw: kept {kept.name} after {tries} {'try' if tries == 1 else 'tries'}")
        return {"ok": True, "outs": [self.rel(kept)], "guide": self.rel(guide_path),
                "verify": check, "next": check["next"], "attempts": tries,
                "added": self.register(subject_id, [kept], job,
                                       extras=[{"seed": used["seed"], "settings": used["settings"]}]),
                "used": [used]}

    def _material_picture(self, doc: dict, name: str) -> Path:
        """The subject's approved seamless tile for one material name.

        A tile run records the material name its step's tiles table gives the piece it made;
        a tile made before that recording falls back to the table: the piece the table names
        `name`, then that piece's newest approved tile."""
        rows = self.stills(doc)
        named = [r for r in rows if r.get("state") == "approved"
                 and str(r.get("material") or "").lower() == name.lower()]
        if not named:
            piece = None
            for section in (doc.get("sections") or {}).values():
                for row in ((section.get("data") or {}).get("tiles") or []):
                    if isinstance(row, dict) and str(row.get("name") or "").lower() == name.lower():
                        piece = str(row.get("piece") or "")
            if piece:
                named = [r for r in rows if r.get("state") == "approved" and r.get("cmd") == "tile"
                         and str((r.get("args") or {}).get("kind") or "") == piece]
        if not named:
            raise ApiError(409, f"No approved seamless tile for the {name} material yet — "
                                "make one with the tile action and approve it first.",
                           gate="approvals", needed=["tile"], missing=[name], cmd="wang")
        return self.resolve_file(named[0]["path"])

    def _wang(self, job: Job, subject_id: str, args: dict) -> dict:
        """Make a Wang or blob tileset from two approved seamless materials.

        Python builds the mask of every tile in the set; the masked-edit workflow paints one
        tile per mask (the first material everywhere, the second where the mask is white);
        Python then packs the sheet, draws a preview map from the painted tiles, and — for
        the terrain layouts — writes the Godot TileSet next to the sheet. Every tile of a set
        is painted with the one seed, so the second material reads the same way in each tile."""
        import random

        from PIL import Image

        from depthdriver.comfy.client import ComfyCancelled
        from depthdriver.drivers import run as runner
        from depthdriver.export.godot import tileset
        from depthdriver.imaging import wang
        from depthdriver.imaging.resize import scale_to

        kind = str(args.get("kind") or "wang-corner-16")
        try:
            wang.check_kind(kind)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        first_name = str(args.get("from") or "").strip()
        second_name = str(args.get("to") or "").strip()
        if not first_name or not second_name:
            raise ApiError(400, "name both materials first")
        try:
            size = int(args.get("size") or 128)
        except (TypeError, ValueError):
            raise ApiError(400, "Tile size must be a whole number") from None
        layout = str(args.get("layout") or "sheet")
        exclude = self._exclude_streams(args)
        doc = self._load_for_run(subject_id, exclude)
        step = job.step or ""
        fields = ((doc.get("sections") or {}).get(step) or {}).get("data") or {}
        first = self._material_picture(doc, first_name)
        second = self._material_picture(doc, second_name)
        folder = self.wip() / "gen" / f"{subject_id}-{step}"
        folder.mkdir(parents=True, exist_ok=True)
        tag = f"{subject_id}-{step}-wang-{kind}-{job.id[:6]}"
        seed = random.randint(1, 2**31 - 1)
        tiles: dict[int, Image.Image] = {}
        if kind == "seamless":
            with Image.open(first) as im:
                tiles[0] = scale_to(im.convert("RGBA"), (size, size), "area")
        else:
            mask_dir = folder / f"{tag}-masks"
            mask_dir.mkdir(parents=True, exist_ok=True)
            order = tileset.masks(kind)
            for i, m in enumerate(order):
                job.check_cancel()
                job.emit("stage", f"Tile {i + 1} of {len(order)}: {first_name} into {second_name}",
                         10 + 70 * i // len(order))
                mask_path = mask_dir / f"mask-{i:02d}.png"
                wang.tile_mask(size, kind, m).save(mask_path)
                try:
                    plan = runner.run(self.game, "wang-tile", client=self.comfy_client, dest=folder,
                                      type_id=doc["type"], step=step, subject=subject_id, fields=fields,
                                      images=[first, second], mask=mask_path, seed=seed,
                                      adjust=f"Where the mask is white the material is {second_name}; "
                                             f"everywhere else it is {first_name}.",
                                      store=self.store, exclude_streams=exclude or None,
                                      cancelled=lambda: job.cancel_requested)
                except ComfyCancelled:
                    raise Cancelled() from None
                except ValueError as exc:
                    raise ApiError(400, str(exc)) from None
                for warning in plan.warnings:
                    job.emit("log", warning)
                with Image.open(plan.dest) as im:
                    tile_im = im.convert("RGBA")
                tiles[m] = scale_to(tile_im, (size, size), "area") if tile_im.size != (size, size) else tile_im
        job.check_cancel()
        job.emit("stage", "Packing the sheet", 85)
        # The export module's packaged path packs the sheet and — for the
        # terrain layouts — writes the TileSet beside it; the sheet-only
        # layout asks for the sheet alone. The preview is the studio's own.
        terrain = layout in ("terrain", "both")
        written = tileset.write(kind, tiles, folder, tag, res_folder=f"res://{self.rel(folder)}",
                                first=first_name, second=second_name, with_tres=terrain)
        sheet_path = folder / written["sheet"]
        preview_path = folder / f"{tag}-preview.png"
        wang.preview_tiles(kind, tiles).save(preview_path)
        job.emit("log", f"wang {kind}: {len(tiles)} tile(s) at {size}px from {first_name} and {second_name} (seed {seed})")
        # Every painted tile was sent the same composed request (one seed, one
        # adjust text), so the last tile's plan stands for all of them. The
        # seamless kind sends nothing — Python scales the material itself —
        # so it has no request to record.
        used = []
        if kind != "seamless":
            used = [{"seed": seed, "settings": {"size": size},
                     "prompt": plan.sent.get("prompt", plan.composed.get("prompt")),
                     "negative": plan.sent.get("negative", plan.composed.get("negative")),
                     "workflow": plan.workflow.get("id"),
                     **({"streams_excluded": list(plan.streams_excluded)}
                        if plan.streams_excluded else {})}]
        out: dict = {"ok": True, "kind": kind, "tiles": len(tiles), "columns": tileset.LAYOUT[kind][1],
                     "size": size, "layout": layout, "seed": seed, "used": used,
                     "added": self.register(subject_id, [sheet_path, preview_path], job)}
        if terrain:
            out["tileset"] = self.rel(folder / written["tileset"])
        return out

    def _frame(self, job: Job, subject_id: str, args: dict) -> dict:
        """Trim empty edges, drop specks and centre the subject on the game canvas."""
        from PIL import Image

        from depthdriver.ops import chains
        from depthdriver.ops.core import Context

        job.emit("stage", "Trimming and centring", 30)
        if not args.get("image"):
            raise ApiError(400, "pick a picture to frame first")
        src = self.resolve_file(str(args.get("image")))
        try:
            with Image.open(src) as im:
                picture = im.convert("RGBA")
                picture.load()
        except (OSError, ValueError):
            raise ApiError(400, f"{src.name} is not a picture DepthDriver can open") from None
        res = chains.run_chain([{"op": "trim"}, {"op": "despeckle"}, {"op": "fit", "size": "canvas"}],
                               [picture], Context.for_game(self.game))
        out = res.items[0]
        name = Path(str(args.get("out") or "")).name or f"{subject_id or 'frame'}-framed-{job.id[:6]}.png"
        if not name.lower().endswith(".png"):
            name += ".png"
        dest = self.wip() / "gen" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        out.save(dest)
        job.emit("log", f"framed {out.width}x{out.height} from {src.name}")
        job.check_cancel()  # a cancel asked during the work keeps the result unregistered
        return {"ok": True, "out": self.rel(dest), "added": self.register(subject_id, [dest], job)}

    def _ingest(self, job: Job, subject_id: str, args: dict) -> dict:
        """Bring art made elsewhere in: slice the stored sheet by its declared
        grid and register the frames on the subject, with provenance — the
        record says the art was brought in and from what file, the way a made
        picture records its workflow and seed. With a clip name the frames land
        in the clip's frame layout (review/<subject>-<clip>/down-NN.png, the
        layout the sheet action packs from) behind one registered sheet;
        without one, every frame registers as its own picture. Either way the
        pictures wait for an OK like anything born here — nothing is approved
        by being brought in."""
        from PIL import Image

        from depthdriver import ingest as ingest_mod

        if not args.get("source"):
            raise ApiError(400, "upload a sprite sheet or picture first")
        src = self.resolve_file(str(args["source"]))
        try:
            cols, rows = int(args.get("cols") or 1), int(args.get("rows") or 1)
        except (TypeError, ValueError):
            raise ApiError(400, "columns and rows must be whole numbers") from None
        clip = str(args.get("clip") or "").strip()
        if clip and not self._CLIP_NAME.match(clip):
            raise ApiError(400, "clip name is letters, digits, - and _")
        job.emit("stage", f"Slicing {src.name}", 30)
        try:
            with Image.open(src) as im:
                picture = im.convert("RGBA")
                picture.load()
        except (OSError, ValueError):
            raise ApiError(400, f"{src.name} is not a picture DepthDriver can open") from None
        try:
            out = ingest_mod.slice_grid(picture, cols, rows)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        job.check_cancel()
        return self._register_ingested(job, subject_id, src.name, cols, rows, clip, out)

    def _register_ingested(self, job: Job, subject_id: str, filename: str, cols: int, rows: int,
                           clip: str, out: dict) -> dict:
        """Write a sliced sheet's frames where the pipeline keeps them and
        register them on the subject. Shared by the real ingest and its
        practice fake, so both land in exactly the same shape."""
        from depthdriver import ingest as ingest_mod
        from depthdriver.imaging import stack

        frames, cell = out["frames"], out["cell"]
        if out["skipped"]:
            job.emit("log", f"left out {out['skipped']} empty cell(s) at the end of the sheet")
        job.emit("stage", f"Bringing in {len(frames)} frame(s)", 70)
        if clip:
            folder = self.wip() / "review" / f"{subject_id}-{clip}"
            folder.mkdir(parents=True, exist_ok=True)
            for i, frame in enumerate(frames):
                frame.save(folder / f"down-{i:02d}.png")
            sheet, _meta = stack.pack_sheet(frames, cols=cols)
            sheet_path = folder / "down-sheet.png"
            sheet.save(sheet_path)
            job.emit("log", f"ingest: {clip} — {len(frames)} frames of {cell[0]}x{cell[1]}, "
                            f"{ingest_mod.provenance_words(ingest_mod.provenance(filename, cols, rows, None))}")
            job.check_cancel()  # a cancel asked during the work keeps the clip unregistered
            added = self.register(subject_id, [sheet_path], job, {"clip": clip},
                                  extras=[{"ingested": ingest_mod.provenance(filename, cols, rows, None)}])
            return {"ok": True, "clip": clip, "frames": len(frames), "source": filename, "added": added}
        folder = self.wip() / "gen" / f"{subject_id}-ingest-{job.id[:6]}"
        folder.mkdir(parents=True, exist_ok=True)
        paths = []
        for i, frame in enumerate(frames):
            path = folder / f"frame-{i:02d}.png"
            frame.save(path)
            paths.append(path)
        job.emit("log", f"ingest: {len(frames)} picture(s) of {cell[0]}x{cell[1]} "
                        f"brought in from {filename}")
        job.check_cancel()  # a cancel asked during the work keeps the frames unregistered
        prov = [ingest_mod.provenance(filename, cols, rows, i if len(frames) > 1 else None)
                for i in range(len(frames))]
        added = self.register(subject_id, paths, job, extras=[{"ingested": p} for p in prov])
        return {"ok": True, "frames": len(frames), "source": filename, "added": added}

    def _pixel(self, job: Job, subject_id: str, args: dict) -> dict:
        """Shrink a picture to the game canvas and keep its colours clean (the pixel finish)."""
        from PIL import Image

        from depthdriver.drivers import finish

        job.emit("stage", "Shrinking to game size", 30)
        src = self.resolve_file(str(args.get("image") or ""))
        doc = self._load(subject_id) if subject_id else None
        palette = (self.game.style_for(doc["type"]).get("palette") if doc else None) or None
        size = int(self.game.export.get("canvas_px") or 128)
        out = finish.pixel(Image.open(src), size, palette=palette)
        dest = self.wip() / "gen" / f"{subject_id or 'pixel'}-pixel-{job.id[:6]}.png"
        dest.parent.mkdir(parents=True, exist_ok=True)
        out.save(dest)
        job.emit("log", f"pixel art {out.width}x{out.height} from {src.name}")
        job.check_cancel()  # a cancel asked during the work keeps the result unregistered
        return {"ok": True, "out": self.rel(dest), "added": self.register(subject_id, [dest], job)}

    def _palette_snap(self, job: Job, subject_id: str, args: dict) -> dict:
        """Repaint a picture with the style lock's palette (the pack's palette step)."""
        from PIL import Image

        from depthdriver.imaging import palette as pal

        job.emit("stage", "Snapping to the palette", 30)
        if not args.get("image"):
            raise ApiError(400, "pick a picture to snap first")
        src = self.resolve_file(str(args.get("image")))
        doc = self._load(subject_id) if subject_id else None
        spec = (self.game.style_for(doc["type"]).get("palette") if doc else None) or None
        if not spec:
            raise ApiError(400, "no palette to snap to — set one in the style lock first")
        try:
            with Image.open(src) as im:
                picture = im.convert("RGBA")
                picture.load()
        except (OSError, ValueError):
            raise ApiError(400, f"{src.name} is not a picture DepthDriver can open") from None
        try:
            cols = pal.load_palette(spec)
            out = pal.snap(picture, cols)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        name = Path(str(args.get("out") or "")).name or f"{subject_id or 'palette'}-snap-{job.id[:6]}.png"
        if not name.lower().endswith(".png"):
            name += ".png"
        dest = self.wip() / "gen" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        out.save(dest)
        job.emit("log", f"snapped to {len(cols)} colours from {src.name}")
        job.check_cancel()  # a cancel asked during the work keeps the result unregistered
        return {"ok": True, "out": self.rel(dest), "added": self.register(subject_id, [dest], job)}

    def _normal_map(self, job: Job, subject_id: str, args: dict) -> dict:
        """Make a normal map from a picture itself: silhouette pillow plus shading relief."""
        from PIL import Image

        from depthdriver.imaging import normal

        job.emit("stage", "Making the normal map", 30)
        if not args.get("image"):
            raise ApiError(400, "pick a picture to make a normal map from first")
        src = self.resolve_file(str(args.get("image")))
        try:
            with Image.open(src) as im:
                picture = im.convert("RGBA")
                picture.load()
        except (OSError, ValueError):
            raise ApiError(400, f"{src.name} is not a picture DepthDriver can open") from None
        try:
            strength = float(args.get("strength") or 2.0)
        except (TypeError, ValueError):
            raise ApiError(400, "Strength must be a number") from None
        try:
            out = normal.normal_map(picture, strength=strength)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        name = Path(str(args.get("out") or "")).name or f"{subject_id or 'normal'}-normal-{job.id[:6]}.png"
        if not name.lower().endswith(".png"):
            name += ".png"
        dest = self.wip() / "gen" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        out.save(dest)
        job.emit("log", f"normal map {out.width}x{out.height} from {src.name}")
        job.check_cancel()  # a cancel asked during the work keeps the result unregistered
        return {"ok": True, "out": self.rel(dest), "added": self.register(subject_id, [dest], job)}

    def _material_maps(self, job: Job, subject_id: str, args: dict) -> dict:
        """Make the normal map's companions from a picture itself — height, roughness
        and emissive maps — plus a lit preview of the sprite under a few point
        lights, so the set can be judged the way an engine's 2D lights will use
        it. Every picture of the set is registered with its map role."""
        from PIL import Image

        from depthdriver.imaging import imgio, material

        job.emit("stage", "Making the material maps", 30)
        if not args.get("image"):
            raise ApiError(400, "pick a picture to make material maps from first")
        src = self.resolve_file(str(args.get("image")))
        try:
            with Image.open(src) as im:
                picture = im.convert("RGBA")
                picture.load()
        except (OSError, ValueError):
            raise ApiError(400, f"{src.name} is not a picture DepthDriver can open") from None

        def number(key, default, words):
            try:
                return float(args.get(key) or default)
            except (TypeError, ValueError):
                raise ApiError(400, f"{words} must be a number") from None

        color = None
        if args.get("emissive_color"):
            try:
                color = imgio.parse_color(args["emissive_color"])
            except ValueError:
                raise ApiError(400, f"{args['emissive_color']} is not a colour — "
                                    "write it as #rrggbb or r,g,b") from None
        kw = {"base": number("base", 0.85, "Base roughness"),
              "gloss": number("gloss", 1.0, "Gloss"),
              "emissive_color": color,
              "emissive_strength": number("emissive_strength", 1.0, "Emissive strength")}
        try:
            maps = material.material_maps(picture, **kw)
            maps["lit"] = material.lit_preview(picture, strength=number("strength", 2.0, "Strength"), **kw)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        gen = self.wip() / "gen"
        gen.mkdir(parents=True, exist_ok=True)
        paths, extras = [], []
        for role in ("height", "roughness", "emissive", "lit"):
            dest = gen / f"{subject_id or 'material'}-{role}-{job.id[:6]}.png"
            maps[role].save(dest)
            paths.append(dest)
            extras.append({"map": role})
        job.emit("log", f"material maps {picture.width}x{picture.height} from {src.name}: "
                        "height, roughness, emissive and a lit preview")
        job.check_cancel()  # a cancel asked during the work keeps the results unregistered
        added = self.register(subject_id, paths, job, extras=extras)
        return {"ok": True, "out": self.rel(paths[-1]), "added": added}

    def _unfake(self, job: Job, subject_id: str, args: dict) -> dict:
        """Recover the real pixel grid of a fake pixel-art picture and rebuild it at its native size."""
        from PIL import Image

        from depthdriver.imaging import gridfix

        job.emit("stage", "Recovering the real pixel grid", 30)
        if not args.get("image"):
            raise ApiError(400, "pick a picture to recover the pixel grid of first")
        src = self.resolve_file(str(args.get("image")))
        try:
            with Image.open(src) as im:
                picture = im.convert("RGBA")
                picture.load()
        except (OSError, ValueError):
            raise ApiError(400, f"{src.name} is not a picture DepthDriver can open") from None
        try:
            out, info = gridfix.recover(picture)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        name = Path(str(args.get("out") or "")).name or f"{subject_id or 'unfake'}-unfake-{job.id[:6]}.png"
        if not name.lower().endswith(".png"):
            name += ".png"
        dest = self.wip() / "gen" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        out.save(dest)
        job.emit("log", f"recovered a {info['cols']}x{info['rows']} grid from {src.name} "
                        f"({info['decided']}; confidence {info['confidence']})")
        return {"ok": True, "out": self.rel(dest), "added": self.register(subject_id, [dest], job),
                "grid": {k: info[k] for k in ("cols", "rows", "step_x", "step_y", "decided", "confidence")}}

    def _finish_picture(self, job: Job, subject_id: str, args: dict, stage: str, suffix: str, transform) -> tuple[dict, object]:
        """Shared shape of the flat-finish steps: load the picked picture, transform it
        deterministically, save and register the result. `transform` returns
        (picture, facts dict); the facts ride along in the job result."""
        from PIL import Image

        job.emit("stage", stage, 30)
        if not args.get("image"):
            raise ApiError(400, "pick a picture first")
        src = self.resolve_file(str(args.get("image")))
        try:
            with Image.open(src) as im:
                picture = im.convert("RGBA")
                picture.load()
        except (OSError, ValueError):
            raise ApiError(400, f"{src.name} is not a picture DepthDriver can open") from None
        try:
            out, facts = transform(picture, args)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        name = Path(str(args.get("out") or "")).name or f"{subject_id or suffix}-{suffix}-{job.id[:6]}.png"
        if not name.lower().endswith(".png"):
            name += ".png"
        dest = self.wip() / "gen" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        out.save(dest)
        return {"ok": True, "out": self.rel(dest), "added": self.register(subject_id, [dest], job)}, facts

    def _majority_vote(self, job: Job, subject_id: str, args: dict) -> dict:
        """Shrink flat art by majority vote: no blended colours, ever."""
        from depthdriver.imaging import flatfinish

        def go(picture, a):
            to = a.get("to")
            try:
                to = int(to) if to not in (None, "") else None
            except (TypeError, ValueError):
                raise ApiError(400, "Cells across must be a whole number") from None
            block = a.get("block") or flatfinish.DEFAULT_BLOCK
            try:
                block = int(block)
            except (TypeError, ValueError):
                raise ApiError(400, "Block must be a whole number") from None
            out = flatfinish.majority_downscale(picture, to=to, block=block)
            return out, {"size": list(out.size)}

        result, facts = self._finish_picture(job, subject_id, args, "Downscaling by majority vote", "majority", go)
        job.emit("log", f"majority vote: {facts['size'][0]}x{facts['size'][1]} cells")
        return {**result, **facts}

    def _lone_cleanup(self, job: Job, subject_id: str, args: dict) -> dict:
        """Repaint lone pixels, sparing the high-contrast ones in worked
        spots; a lone pixel interrupting a flat field is repainted
        whatever its contrast."""
        from depthdriver.imaging import flatfinish

        def go(picture, a):
            try:
                spare = float(a.get("spare_contrast") or 90.0)
            except (TypeError, ValueError):
                raise ApiError(400, "Spare contrast must be a number") from None
            out, n = flatfinish.clean_lone_pixels(picture, spare_contrast=spare)
            return out, {"cleaned": n}

        result, facts = self._finish_picture(job, subject_id, args, "Cleaning lone pixels", "lone", go)
        job.emit("log", f"cleaned {facts['cleaned']} lone pixel(s)")
        return {**result, **facts}

    def _outline(self, job: Job, subject_id: str, args: dict) -> dict:
        """Repaint the silhouette edge with the picture's own derived outline colour."""
        from depthdriver.imaging import flatfinish

        def go(picture, a):
            return flatfinish.apply_outline(picture)

        result, facts = self._finish_picture(job, subject_id, args, "Adding the derived outline", "outline", go)
        job.emit("log", f"outline {facts['outline']} on {facts['pixels']} pixel(s)")
        return {**result, **facts}

    def _shade_steps(self, job: Job, subject_id: str, args: dict) -> dict:
        """Emit the per-colour darker/lighter shade steps and the lighter (hit-flash) picture."""
        from depthdriver.imaging import flatfinish

        def go(picture, a):
            try:
                amount = float(a.get("amount") or 0.25)
            except (TypeError, ValueError):
                raise ApiError(400, "Amount must be a number") from None
            steps = flatfinish.shade_steps(picture, amount=amount)
            return flatfinish.shade_picture(picture, amount=amount, which="lighter"), {"shades": steps}

        result, facts = self._finish_picture(job, subject_id, args, "Making the shade steps", "shades", go)
        job.emit("log", f"shade steps for {len(facts['shades'])} colour(s)")
        return {**result, **facts}

    def _measure_gates(self, subject_id: str | None, step: str) -> dict | None:
        """The subject's proportion measures, as `drivers/proportion.gates_for` reads them.

        The step's own section data lists them first; the step's recipe lists them otherwise.
        Section data written by the form lists the picked measure names, with their allowed
        ranges in the sibling `bands` group; authored rows ({id, view, min, max}) pass as-is.
        None when the subject lists no measures anywhere — measuring needs bounds to check against.
        A measures list that names an unknown measure or a missing bound is refused in plain words.
        """
        from depthdriver.drivers import proportion

        spec = None
        if subject_id:
            doc = self._load(subject_id)
            fields = ((doc.get("sections") or {}).get(step) or {}).get("data") or {}
            if isinstance(fields.get("measures"), list):
                spec = {"measures": fields["measures"]}
                if isinstance(fields.get("deltas"), dict):
                    spec["deltas"] = fields["deltas"]
                if isinstance(fields.get("bands"), dict):
                    spec["bands"] = fields["bands"]
            else:
                recipe = self.game.recipe(doc["type"], step) or {}
                if isinstance(recipe.get("measures"), list):
                    spec = {"measures": recipe["measures"]}
                    if isinstance(recipe.get("deltas"), dict):
                        spec["deltas"] = recipe["deltas"]
                    if isinstance(recipe.get("bands"), dict):
                        spec["bands"] = recipe["bands"]
        if spec is None:
            return None
        try:
            return proportion.gates_for(spec)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None

    def _mesh(self, job: Job, subject_id: str | None, args: dict) -> dict:
        """Check the 3D model is one clean piece of the right height, then its proportions
        when the subject lists measures. A check makes no file, so nothing is registered."""
        from depthdriver.drivers import mesh as mesh_driver

        job.emit("stage", "Checking the 3D model", 30)
        if not args.get("glb"):
            raise ApiError(400, "pick a mesh to check first")
        src = self.resolve_file(str(args.get("glb")))
        gates = self._measure_gates(subject_id, job.step or "") if subject_id else None
        try:
            report = mesh_driver.judge(src, gates)
        except (OSError, ValueError) as exc:
            raise ApiError(400, str(exc)) from None
        job.emit("log", f"mesh {src.name}: {'one clean piece' if report['ok'] else report.get('reason', 'failed')}")
        job.check_cancel()  # a check adopts nothing, but a cancel asked during it still ends the job cancelled
        return {"ok": report["ok"], "glb": self.rel(src), "verts": report.get("verts"), "share": report.get("share"),
                "pieces": report.get("pieces"), "reason": report.get("reason", ""),
                "proportion": report.get("proportion", "")}

    def _proportion(self, job: Job, subject_id: str, args: dict) -> dict:
        """Measure a picture or a mesh against the subject's allowed ranges. A check makes no file."""
        from depthdriver.drivers import proportion

        job.emit("stage", "Measuring proportions", 30)
        gates = self._measure_gates(subject_id, job.step or "")
        if gates is None:
            raise ApiError(400, "this subject lists no measures yet — add them to the step first")
        view = None
        if args.get("role"):
            spec = (self.game.checks.get("roles") or {}).get(str(args["role"]))
            if spec is None:
                raise ApiError(400, f"unknown checklist role {args['role']}")
            view = proportion.still_view(spec)
        try:
            if args.get("glb"):
                src = self.resolve_file(str(args["glb"]))
                measure = proportion.check_glb(src, gates)
                job.check_cancel()  # a check adopts nothing, but a cancel still ends the job cancelled
                return {"ok": measure["ok"], "target": self.rel(src), "reason": measure["reason"],
                        "failed": measure["failed"]}
            src = self.resolve_file(str(args["image"]))
            measure = proportion.measure_image(src, gates, view=view)
            measure = proportion.with_reference(self.wip(), subject_id, measure, gates["deltas"], gates=gates)
        except (OSError, ValueError) as exc:
            raise ApiError(400, str(exc)) from None
        job.emit("log", f"proportions {src.name}: {measure['reason']}")
        job.check_cancel()  # a check adopts nothing, but a cancel still ends the job cancelled
        return {"ok": measure["ok"], "target": self.rel(src), "view": measure["view"], "reason": measure["reason"],
                "failed": measure["failed"], "head_ratio": measure["head_ratio"], "thigh_ratio": measure["thigh_ratio"],
                "calf_ratio": measure["calf_ratio"], "aspect_ratio": measure["aspect_ratio"]}

    # ---- picture checks (M4) ---------------------------------------------------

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

    def _cast_picture(self, doc: dict) -> dict | None:
        """The picture a story scene's panel generation borrows for one cast
        member: their approved portrait when they have one — the portrait is
        the picture a cast member is recognised by, and the design names it
        first among "their portrait and locked views" (docs/design/
        story-scenes.md) — else their newest approved picture. The choice
        matters: a full-body design sheet fed as a panel reference redraws
        the sheet instead of steering the person (issue #229's live proof),
        where the portrait steers the person and leaves the panel's staging
        standing."""
        rows = [s for s in self.stills(doc) if s.get("kind") == "still" and s.get("state") == "approved"]
        for row in rows:  # newest first
            if row.get("step") == "portrait":
                return row
        return rows[0] if rows else None

    def _run_body(self, job: Job, subject_id: str, step: str, pictures: list[Path], workflow: str,
                  gates: dict | None) -> tuple[dict, Path | None]:
        """Plate the pictures and build the body through the mesh driver, until one try passes.

        Returns (report, kept mesh or None). The job's cancel flag rides into the driver's
        wait, so a cancel interrupts the run and keeps nothing."""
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
            plan = runner.run(self.game, "edit", client=self.comfy_client, dest=folder,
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
                "added": self.register(subject_id, made, job)}

    def _smooth(self, job: Job, subject_id: str, args: dict) -> dict:
        """Make the body pictures from the recipe's views (one per view its set names —
        the four, or five with the three-quarter), tune each against its checklist role
        (the subject's measures ride along as proportion gates), then build
        the 3D body from the front picture."""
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
                plan = runner.run(self.game, "still", client=self.comfy_client, dest=folder,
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

                def review(path: Path, _role: str = role, _ask=ask) -> dict:
                    return vision.review_image(self.game.checks, path, _role, _ask, log=lambda _m: None)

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
                "tuned": tuned, "used": used, "added": self.register(subject_id, paths, job)}

    def _turnaround(self, job: Job, subject_id: str, args: dict) -> dict:
        """Make the body pictures in one request: the recipe's sheet prompt
        asks for a single 2x2 turnaround sheet, the sheet is split into its
        four views, and each cell is registered as the subject's picture
        for that view. The sheet machinery's production caller (issue
        #924); smooth makes the same pictures as separate stills."""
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
            plan = runner.run(self.game, "still", client=self.comfy_client, dest=folder,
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
        return {"ok": True, "sheets": sheets, "frames": frames_meta, "added": self.register(subject_id, made, job)}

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
        as an ~8-second file that was mostly silence (issue #610)."""
        from depthdriver.comfy.client import ComfyCancelled
        from depthdriver.drivers import run as runner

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
        if not text:
            for row in fields.get("sounds") or []:
                if isinstance(row, dict) and str(row.get("cue") or "").strip() == cue:
                    text = str(row.get("describe") or "").strip()
                    break
        if not text:
            raise ApiError(400, "say what it sounds like: write the description on the sheet, "
                                "or give this cue one in the step's sounds table")
        over = self.overrides_for(subject_id, step)
        run_prompt, run_negative, for_this_run = self.run_words(subject_id, step, args)
        folder = self.wip() / "gen" / f"{subject_id}-{step}"
        job.emit("stage", "Making the sound", 30)
        try:
            plan = runner.run(self.game, "audio", client=self.comfy_client, dest=folder,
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
        job.emit("log", f"sound: saved {made.name} for the {cue} cue")
        return {"ok": True, "cue": cue, "outs": [self.rel(made)],
                "added": self.register(subject_id, [made], job,
                                       extras=[{"seed": used["seed"], "settings": used["settings"],
                                                **({"words": used["words"]} if used.get("words") else {})}]),
                "used": [used]}

    def _pick_changed(self, doc: dict, args: dict, rows: list[dict], pool: list[dict]) -> dict:
        """The picture a preview is about, picked the one way both previews
        pick it: the sheet's chosen picture when one is named (refused in
        plain words when it is not this subject's), else the subject's
        newest picture still waiting for an OK, else its newest picture at
        all — a preview is always reachable, so a subject with pictures
        never refuses for want of a pending one. `pool` is `rows` without
        the previews' own results, so a preview never previews a preview."""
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

        def load(row: dict) -> Image.Image:
            try:
                with Image.open(self.root / row["path"]) as im:
                    pic = im.convert("RGBA")
                    pic.load()
                return pic
            except (OSError, ValueError):
                raise ApiError(400, f"{Path(row['path']).name} is not a picture DepthDriver can open") from None

        job.emit("stage", "Composing the before and after", 50)
        after_im = load(picked)
        if before is not None:
            before_im = load(before)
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
        filming; the game's real files are never written to, the copy is
        deleted whatever happens, and a failed run refuses in plain words
        with nothing registered. The film is registered on the subject
        like the sheet is, and plays where it lands."""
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

        The step's directions choice (8, 4 or 1) sets how many facings are rendered. A subject
        with no posed blend is refused with a gate naming the missing blend and the step that
        provides it (rig the kept body, or make the body first) — the block mannequin is never
        substituted in silence. It renders only when the caller names it on purpose (the
        action's mannequin choice), and that run's result and registered sheets are labelled
        mannequin, where a run from the subject's own blend is labelled subject. The per-facing
        sheets the driver writes are registered as the clip; the frames stay on disk in the
        driver's layout, where keyframes and sheet read them."""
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
        try:
            report = animate_driver.render_clip(self.game, subject_id, clip=clip, dirs=dirs,
                                                stance=data.get("stance") or None, host=self.host)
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
            plan = runner.run(self.game, "frames", workflow="frames-2d", client=self.comfy_client,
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

    def _i2v(self, job: Job, subject_id: str, args: dict) -> dict:
        """Prepare a video seed: fit the picture to the game's source size and write the clip's prompt.

        The seed is the subject's picture for the facing (the caller's picture, else the approved
        still of that view) fitted square on its bottom edge — the fit op — and the description
        is the step's recipe composed for a video, with the clip's action in the adjust words.
        The seed and the prompt are written and registered; making the video stays a separate
        run (dd run video, or the studio's video workflow when one is wired to a step)."""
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
            row = (self._approved_row(doc, "still", "front") or self._approved_row(doc, "still", "side")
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
        else uses the subject's one picture: fitted to the game's canvas and placed by the
        offsets table's row for this body and facing (x, y, scale) where the subject lists one."""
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
        rows: list[dict] = []
        for section in (doc.get("sections") or {}).values():
            for r in ((section.get("data") or {}).get("offsets") or []):
                if isinstance(r, dict):
                    rows.append(r)
        canvas = int(self.game.export.get("canvas_px") or 128)
        job.emit("stage", f"Placing the picture on the {body} body", 30)
        fitted = crop.fit(picture, (canvas, canvas), anchor="bottom")
        for facing in facings:
            match = next((r for r in rows if str(r.get("body") or "") == body
                          and str(r.get("facing") or "") == facing), None)
            layer, ox, oy = fitted, 0, 0
            if match is not None:
                try:
                    s = float(match.get("scale") or 1)
                except (TypeError, ValueError):
                    s = 1.0
                if s and s != 1.0:
                    layer = fitted.resize((max(1, round(canvas * s)), max(1, round(canvas * s))))
                try:
                    ox = int(match.get("x") or 0) + (canvas - layer.width) // 2
                    oy = int(match.get("y") or 0) + (canvas - layer.height)
                except (TypeError, ValueError):
                    ox, oy = (canvas - layer.width) // 2, canvas - layer.height
            dest = folder / f"{subject_id}-{step}-overlay-{body}-{facing}.png"
            stack.restack([layer], offsets=[(ox, oy)], size=(canvas, canvas)).save(dest)
            made.append(dest)
        job.emit("log", f"overlay: {len(made)} worn picture(s) for body {body} at {canvas}px")
        job.check_cancel()
        return {"ok": True, "body": body, "added": self.register(subject_id, made, job, {"body": body})}

    def _export(self, job: Job, subject_id: str, args: dict) -> dict:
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
        family = self.commands.get(cmd, {}).get("family")
        if self.simulated or not family or not self.commands[cmd].get("gpu"):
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
