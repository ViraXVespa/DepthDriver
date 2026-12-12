"""The generic catalogs DepthDriver ships: actions, workflows, field presets."""
from __future__ import annotations

from functools import lru_cache

from depthdriver import PKG_DIR, shared, yamlio

ACTIONS_FILE = PKG_DIR / "catalog" / "actions.yaml"
FIELDS_FILE = PKG_DIR / "catalog" / "fields.yaml"
REF_FAMILIES_FILE = PKG_DIR / "catalog" / "ref_families.yaml"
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
def ref_families() -> dict:
    """The shipped reference families (schema dd.ref-families/1): the base plan
    of a subject's ref tree. A game's own families replace these per id when
    the data layer loads them (depthdriver.data.refs.load_families)."""
    return dict(yamlio.load(REF_FAMILIES_FILE))  # type: ignore[arg-type]


@lru_cache(maxsize=None)
def workflows() -> list[dict]:
    return list(yamlio.load(WORKFLOWS_FILE)["workflows"])  # type: ignore[index]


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


# What one workflow kind makes, in plain words — the words the studio's Verify
# screen, Build page and scenario routes all use for a kind, so a raw kind id
# like "still" never has to reach a screen.
KIND_WORDS = {"still": "Pictures", "edit": "Changing pictures", "multi-ref-still": "Pictures from several references",
              "review": "Checking pictures", "mesh": "3D models", "refine": "Refining 3D", "inpaint": "Masked fixes",
              "tile": "Tiles", "wang-tile": "Tile edges", "frames": "Flat frames", "video": "Video", "audio": "Sound",
              "denoise": "Cleaning pictures", "segment": "Cutting out"}


def workflow_file_state(w: dict) -> str:
    """File presence only: "missing" when the workflow has no saved file in the repo yet,
    "saved" when it has. This says nothing about testing — a person's marks live in the
    game's status file, and run proof lives in the smoke ledger."""
    if not w.get("file") or not (shared("workflows") / w["file"]).is_file():
        return "missing"
    return "saved"
