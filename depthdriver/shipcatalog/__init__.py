"""The generic catalogs DepthDriver ships: actions, workflows, field presets."""
from __future__ import annotations

import json
from functools import lru_cache

from depthdriver import PKG_DIR, shared, yamlio

ACTIONS_FILE = PKG_DIR / "catalog" / "actions.yaml"
FIELDS_FILE = PKG_DIR / "catalog" / "fields.yaml"
SOUND_CLASSES_FILE = PKG_DIR / "catalog" / "sound_classes.yaml"
REF_FAMILIES_FILE = PKG_DIR / "catalog" / "ref_families.yaml"
USES_FILE = PKG_DIR / "catalog" / "uses.yaml"
WORKFLOWS_FILE = shared("workflows") / "catalog.yaml"


@lru_cache(maxsize=None)
def actions() -> dict:
    return dict(yamlio.load(ACTIONS_FILE)["actions"])  # type: ignore[index]


@lru_cache(maxsize=None)
def presets() -> dict:
    doc = dict(yamlio.load(FIELDS_FILE))  # type: ignore[arg-type]
    doc.pop("schema", None)
    return doc


@lru_cache(maxsize=None)
def sound_classes() -> dict:
    """The sound classes (issue #2702), by key: each class's length range,
    loudness target and variation standing, as data. The cue form states a
    cue's class, the sound action reads the class's fields, and the
    delivery lift states them on the delivered cue — all from this one
    table (depthdriver/sound_classes.py is the reading of it)."""
    doc = yamlio.load(SOUND_CLASSES_FILE)
    return {str(c["key"]): dict(c) for c in doc["classes"]}  # type: ignore[index]


@lru_cache(maxsize=None)
def ref_families() -> dict:
    """The shipped reference families (schema dd.ref-families/1): the base plan
    of a subject's ref tree. A game's own families replace these per id when
    the data layer loads them (depthdriver.data.refs.load_families)."""
    return dict(yamlio.load(REF_FAMILIES_FILE))  # type: ignore[arg-type]


@lru_cache(maxsize=None)
def workflows() -> list[dict]:
    return list(yamlio.load(WORKFLOWS_FILE)["workflows"])  # type: ignore[index]


@lru_cache(maxsize=None)
def candidates() -> list[dict]:
    """The standing evaluation-candidate models (issue #2930): model files
    in the store that no workflow loads, declared in the catalog's
    `candidates:` section so a store census reads them as accounted. Each
    entry names the file, its licence as it stands, the card that decides
    it, and its state (standing, chosen, or refused)."""
    doc = yamlio.load(WORKFLOWS_FILE)
    return list(doc.get("candidates") or [])  # type: ignore[union-attr]


@lru_cache(maxsize=None)
def uses_map() -> dict:
    """The [uses] mapping (issue #1779): which toggle gates each workflow
    kind, and which plain media_for asset kinds each kind serves. The
    resolver (depthdriver/config/uses.py) reads it; `dd check` guards it
    (a catalog kind with no row here is a problem there)."""
    doc = dict(yamlio.load(USES_FILE))  # type: ignore[arg-type]
    doc.pop("schema", None)
    return doc


def read_catalog(name: str) -> dict:
    """The shipped actions or workflows file as written, schema line included.

    ``actions()`` and ``workflows()`` return only the entries. ``dd check``
    validates this document instead, so a moved schema const is a real
    problem rather than a line the check stamps itself (issue #1418)."""
    path = {"actions": ACTIONS_FILE, "workflows": WORKFLOWS_FILE}[name]
    return dict(yamlio.load(path))  # type: ignore[arg-type]


@lru_cache(maxsize=None)
def dd_inputs() -> dict:
    """Every DD:<input> a workflow can take, as declared in workflows/catalog.yaml:
    kind, plain-words label and help, and a number's range where it has one."""
    return dict(yamlio.load(WORKFLOWS_FILE).get("inputs") or {})  # type: ignore[union-attr]


def adjust_fields() -> list[dict]:
    """The studio adjust panel's fields, derived from the DD input declarations
    (adjust: true, in declaration order). Text fields are the step's own prompt and
    negative; number fields are saved under `settings`. The studio builds the panel
    from this list — a DD input declared adjustable gets a control with no studio code."""
    out = []
    for name, spec in dd_inputs().items():
        if not spec.get("adjust"):
            continue
        row = {"name": name, "kind": spec["kind"], "label": spec["label"]}
        for key in ("help", "rows", "placeholder", "min", "max", "step", "float"):
            if key in spec:
                row[key] = spec[key]
        if spec["kind"] == "number":
            row["in"] = "settings"
        out.append(row)
    return out


def setting_keys() -> tuple[str, ...]:
    """The adjust panel's numeric settings, from the same declarations."""
    return tuple(f["name"] for f in adjust_fields() if f["kind"] == "number")


def workflow(wid: str) -> dict | None:
    return next((w for w in workflows() if w["id"] == wid), None)


def node_packs(w: dict) -> list[dict]:
    """The custom node packs one workflow's catalog entry declares, as a
    list of pack dicts (pack, repo, rev, license, classes, and platform or
    path where they apply). A bare class name — the form entries carried
    before packs were declared — reads as a pack with no recorded source
    that provides just that class, so an old entry still declares its
    classes honestly."""
    out: list[dict] = []
    for entry in w.get("nodes") or []:
        if isinstance(entry, dict):
            out.append(entry)
        elif isinstance(entry, str):
            out.append({"pack": None, "classes": [entry]})
    return out


def declared_node_classes(w: dict) -> set[str]:
    """Every node class one workflow's declared packs provide."""
    out: set[str] = set()
    for pack in node_packs(w):
        out.update(str(c) for c in pack.get("classes") or [])
    return out


def node_pack_for(w: dict, class_type: str) -> dict | None:
    """The declared pack that provides one node class, or None."""
    for pack in node_packs(w):
        if class_type in (pack.get("classes") or []):
            return pack
    return None


def all_declared_node_classes() -> set[str]:
    """Every node class any catalog workflow's declared packs provide:
    the custom classes, as opposed to ComfyUI's core classes."""
    out: set[str] = set()
    for w in workflows():
        out.update(declared_node_classes(w))
    return out


@lru_cache(maxsize=None)
def core_object_info() -> dict:
    """The trimmed core-node snapshot (depthdriver/comfy/object_info_core.json):
    for every node class stock ComfyUI provides, the required and
    optional inputs with their types and the output types — the shape
    of ComfyUI's /object_info with the model-file lists trimmed out.
    This is what "core class" means wherever the catalog's node packs
    are checked: a class that is neither in this snapshot nor declared
    in a workflow's `nodes:` is a class nothing accounts for."""
    doc = json.loads((PKG_DIR / "comfy" / "object_info_core.json").read_text(encoding="utf-8"))
    return dict(doc.get("classes") or {})


def missing_node_classes(w: dict, object_info: dict) -> list[tuple[str, dict | None]]:
    """(class, pack) pairs a workflow needs that a server's object_info
    does not have: every class in the workflow's saved file the server
    cannot name, with the declared pack that provides it (None when the
    catalog declares none — itself a problem the check guard names)."""
    from depthdriver.comfy import workflows as W

    if not w.get("file"):
        return []
    path = shared("workflows") / w["file"]
    if not path.is_file():
        return []
    ui = W.load(path)
    classes = {str(n.get("type")) for n in ui.get("nodes") or []
               if n.get("type") and n.get("type") not in W.SKIP_TYPES}
    return [(cls, node_pack_for(w, cls)) for cls in sorted(classes) if cls not in object_info]


# What one workflow kind makes, in plain words — the words the studio's Verify
# screen, Build page and scenario routes all use for a kind, so a raw kind id
# like "still" never has to reach a screen.
KIND_WORDS = {"still": "Pictures", "edit": "Changing pictures", "multi-ref-still": "Pictures from several references",
              "review": "Checking pictures", "mesh": "3D models", "refine": "Refining 3D", "inpaint": "Masked fixes",
              "tile": "Tiles", "wang-tile": "Tile edges", "frames": "Flat frames", "video": "Video", "audio": "Sound",
              "denoise": "Cleaning pictures", "segment": "Cutting out",
              "depth": "Depth maps",
              "pose": "Pose maps"}


def workflow_file_state(w: dict) -> str:
    """File presence only: "missing" when the workflow has no saved file in the repo yet,
    "saved" when it has. This says nothing about testing — a person's marks live in the
    game's status file, and run proof lives in the smoke ledger."""
    if not w.get("file") or not (shared("workflows") / w["file"]).is_file():
        return "missing"
    return "saved"
