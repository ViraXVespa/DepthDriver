"""A LoRA training dataset from a game's approved pictures (`dd data export-dataset`).

The style locks let a game *use* LoRAs; this is how a game gets one of its
own: the natural training source for a per-game style LoRA is the art
DepthDriver already generated for that game and the person already approved.
So the dataset holds **approved pictures only** — a picture that was rejected
in review never enters it, and neither does one still waiting for a verdict.
Training itself is external (an outside trainer reads the folder); this
module only prepares the dataset.

The builder has a second source (issue #1013): a subject's **ref pool** —
the curated, identity-locked picture set the pool verbs keep. With
`source="refs"` the dataset holds the pool's current pictures, placed or
loose, each picture's pool provenance (its family and slot, where it
came from) carried into the manifest; superseded pictures and videos
are left out with their reasons named, the way rejected and pending
pictures are left out of the approved-pictures source. Either source
can be scoped to one subject, and a scoped build's captions open with a
trigger word made from the subject's own name.

Each picture is rendered as a matte square at a native resolution bucket
(never upscaled), with a caption file beside it derived from the subject's
own record (trigger word, name, type, view, tags, description words) and an
alpha mask a masked trainer can use. A manifest — `manifest.md` in plain
words, `manifest.json` as the machine record (`dd.dataset/1`) — says what
went in per subject and what was left out, and why.

With `kohya=True` the build also writes the dataset's kohya sd-scripts
dataset config (`dataset_config.toml`, issue #1013 piece A): the image
and caption pairs are already what sd-scripts consumes, so the config
converts nothing — it describes the folder in the trainer's own TOML
form, and the manifest records the emission (the file, its repeats,
the instance count) so it stays citable like everything else here.

The dataset-preparation approach (approved-only collection, matte squares at
native buckets, caption files beside the images) is adapted from
GameAssetStudio's `studio_runtime/lora_trainer.py` — MIT, Copyright (c)
2026 JaySpiffy (https://github.com/JaySpiffy/GameAssetStudio).
"""
from __future__ import annotations

import re
from pathlib import Path

from PIL import Image

from depthdriver.config.schema import validate as validate_schema
from depthdriver.core.store import Store, _write
from depthdriver.grammar import slug
from depthdriver.data.refs import is_current, is_video

DATASET_SCHEMA = "dd.dataset/1"

# The matte a picture is centred on, and the square sizes a picture is
# rendered at: the smallest bucket its native size fits, capped by the
# resolution the person asked for. (Adapted from GameAssetStudio, above.)
MATTE = (27, 30, 36)
BUCKETS = (256, 384, 512, 768, 1024)
RESOLUTIONS = (512, 768, 1024)

PICTURE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
MESH_EXTS = {".glb"}
SOUND_EXTS = {".wav", ".ogg", ".flac"}
VIEWS = ("front", "side", "back", "other")
CAPTION_WORDS_MAX = 240

_TOKEN = re.compile(r"[^A-Za-z0-9_]+")
_WORD = re.compile(r"\s+")


# ---- the subject's pictures, with their review states -------------------------

def _kind(row: dict, path: str) -> str:
    suffix = Path(path).suffix.lower()
    if suffix in MESH_EXTS:
        return "mesh"
    if suffix in SOUND_EXTS:
        return "sound"
    if row.get("clip"):
        return "clip"
    if suffix in PICTURE_EXTS:
        return "still"
    return "other"


def _view(appr: dict, row: dict, path: str) -> str | None:
    """The picture's view: the one recorded at approval, else the one its
    file name or checklist role names (front / side / back), else none."""
    raw = str(appr.get("view") or "").lower().strip()
    if raw in VIEWS:
        return raw
    found: set[str] = set()
    texts = [str((row.get("args") or {}).get("role") or ""), Path(path).stem]
    for text in texts:
        for tok in re.split(r"[-_]+", text.lower()):
            if tok in ("front", "side", "back"):
                found.add(tok)
    return next(iter(found)) if len(found) == 1 else None


def picture_rows(doc: dict) -> list[dict]:
    """Every media row on a subject record, with its review state.

    The candidates are the record's picture registry (#1951): every
    picture the subject has had made, with the standing the one
    registry holds for it. Sorted by path, so the dataset built from
    an unchanged store is identical every time.
    """
    from depthdriver.core import pictures as picreg

    out = []
    entries = [e for e in picreg.registry(doc).values() if isinstance(e, dict) and e.get("file")]
    for entry in sorted(entries, key=lambda e: str(e["file"])):
        path = str(entry["file"])
        out.append({"path": path, "state": entry.get("state", "pending"),
                    "kept": entry.get("kept"), "kind": _kind(entry, path),
                    "view": _view(entry, entry, path)})
    return out


# ---- captions ------------------------------------------------------------------

def _words(value: object) -> str:
    return _WORD.sub(" ", str(value or "")).strip()


def _description(doc: dict) -> str:
    """The subject's own description words: a `description` field from any of
    its facets, else a `lore` field — the fields the data layer treats as the
    subject's words about itself — trimmed to a caption-sized line."""
    facets = doc.get("facets") or {}
    for field in ("description", "lore"):
        for facet in facets.values():
            if isinstance(facet, dict):
                text = _words(facet.get(field))
                if text:
                    if len(text) > CAPTION_WORDS_MAX:
                        text = text[:CAPTION_WORDS_MAX].rsplit(" ", 1)[0].rstrip(",;:")
                    return text
    return ""


def caption_for(store: Store, doc: dict, view: str | None, trigger: str | None) -> str:
    """One picture's caption, from the subject's record: the trigger word,
    the subject's name, its type, the view, its tags, its description words."""
    parts: list[str] = []
    if trigger:
        parts.append(trigger)
    parts.append(doc["name"])
    label = (store.game.types.get(doc["type"]) or {}).get("label") or doc["type"]
    if label and label.lower() != doc["name"].lower():
        parts.append(str(label))
    if view:
        parts.append(f"{view} view")
    parts += [_words(t) for t in (doc.get("facets") or {}).get("tags") or [] if _words(t)]
    words = _description(doc)
    if words:
        parts.append(words)
    return ", ".join(parts)


def clean_trigger(raw: str | None) -> str | None:
    if raw is None:
        return None
    token = _TOKEN.sub("_", raw.strip()).strip("_")
    return token or None


def default_trigger(store: Store) -> str:
    return clean_trigger(f"{slug(store.game.name)}_style") or "game_style"


def default_subject_trigger(doc: dict) -> str:
    """A scoped build's own trigger: the subject's name as a token — the
    word the trained LoRA answers to is the subject itself."""
    return clean_trigger(doc["id"]) or "subject"


# ---- collection: what goes in, what is left out --------------------------------

def _dataset_name(doc: dict, path: str, used_names: set[str]) -> str:
    """One entry's output name: the subject's id and the picture's own
    stem, numbered when a name is already taken — the one naming rule
    both sources build by, so a file's name says whose it was."""
    stem = re.sub(r"[^a-z0-9]+", "-", Path(path).stem.lower()).strip("-") or "picture"
    name = f"{doc['id']}-{stem}"
    n = 2
    while name in used_names:
        name = f"{doc['id']}-{stem}-{n}"
        n += 1
    used_names.add(name)
    return name


def collect(store: Store, trigger: str | None,
            subject: tuple[str, str] | None = None) -> dict:
    """Walk every subject and divide its pictures into the dataset and the
    left-out, each left-out picture with its plain-words reason. Approved
    pictures only: that discipline is the point of the export. Scoped to
    one subject when `subject` (a type/id pair) names one: the other
    subjects are not walked at all."""
    root = store.game.root
    entries: list[dict] = []
    excluded: list[dict] = []
    quiet: list[str] = []          # subjects with no media rows at all
    seen_files: dict[Path, str] = {}
    used_names: set[str] = set()
    for entry in sorted(store.list_subjects(), key=lambda r: r["id"]):
        if subject is not None and entry["id"] != subject[1]:
            continue
        doc = store.load(entry["id"])
        rows = picture_rows(doc)
        if not rows:
            quiet.append(doc["id"])
            continue
        for row in rows:
            base = {"subject": doc["id"], "type": doc["type"], "name": doc["name"], "path": row["path"]}
            if row["kind"] == "mesh":
                excluded.append({**base, "reason": "a 3D model, not a picture"})
                continue
            if row["kind"] == "sound":
                excluded.append({**base, "reason": "a sound, not a picture"})
                continue
            if row["kind"] == "other":
                excluded.append({**base, "reason": "not a picture file"})
                continue
            if row["state"] == "rejected":
                excluded.append({**base, "reason": "rejected in review"})
                continue
            if row["state"] == "hidden":
                excluded.append({**base, "reason": "hidden in the studio"})
                continue
            if row["state"] != "approved":
                excluded.append({**base, "reason": "not approved yet"})
                continue
            if row["kind"] == "clip":
                excluded.append({**base, "reason": "an animation clip, not a single picture"})
                continue
            kept = row["kept"]
            src = root / kept if kept and (root / kept).is_file() else root / row["path"]
            if not src.is_file():
                excluded.append({**base, "reason": "approved, but the picture file is missing"})
                continue
            key = src.resolve()
            if key in seen_files:
                excluded.append({**base, "reason": f"the same picture as {seen_files[key]}, already in the dataset"})
                continue
            name = _dataset_name(doc, row["path"], used_names)
            seen_files[key] = row["path"]
            entries.append({**base, "file": f"{name}.png", "caption_file": f"{name}.txt",
                            "mask": f"masks/{name}.png", "source": src,
                            "caption": caption_for(store, doc, row["view"], trigger)})
    return {"entries": entries, "excluded": excluded, "quiet": quiet}


# ---- collection: the ref-pool source (issue #1013) ------------------------------

def _pool_file(store: Store, entry_path: str) -> Path:
    """A pool entry's file: pool paths are named from the content folder
    (the subjects folder's parent), the base the refs module resolves
    entry paths against."""
    return store.lay.subjects.parent / entry_path


def _ref_view(entry: dict) -> str | None:
    """The view a pool entry depicts, from its identity placement: the
    identity family's slots are views (front / side / back /
    three-quarter). Any other placement, and the loose pool, name none."""
    if entry.get("family") == "identity" and entry.get("slot"):
        return str(entry["slot"])
    return None


def collect_refs(store: Store, trigger: str | None,
                 subject: tuple[str, str] | None = None) -> dict:
    """Walk subjects' ref pools and divide their pictures into the dataset
    and the left-out, each left-out picture with its plain-words reason.

    The pool is the curated set — a subject's identity-locked references,
    filed there on purpose — so every current picture goes in, placed or
    loose. What is left out is what the pool itself has moved past
    (superseded pictures: kept as history, never fed), what is not a
    single picture (videos — a run is fed their derived frames, not the
    dataset), and what is not there (a named file that is missing).
    Scoped to one subject when `subject` (a type/id pair) names one.
    """
    entries: list[dict] = []
    excluded: list[dict] = []
    quiet: list[str] = []          # subjects with no pool at all
    seen_files: dict[Path, str] = {}
    used_names: set[str] = set()
    for entry in sorted(store.list_subjects(), key=lambda r: r["id"]):
        if subject is not None and entry["id"] != subject[1]:
            continue
        doc = store.load(entry["id"])
        pool = (doc.get("refs") or {}).get("pool") or []
        if not pool:
            quiet.append(doc["id"])
            continue
        for ref in pool:
            base = {"subject": doc["id"], "type": doc["type"], "name": doc["name"],
                    "path": str(ref.get("path") or "")}
            if not is_current(ref):
                excluded.append({**base, "reason": "superseded — the design has moved past it"})
                continue
            if is_video(ref):
                excluded.append({**base, "reason": "a video, not a single picture"})
                continue
            if Path(base["path"]).suffix.lower() not in PICTURE_EXTS:
                excluded.append({**base, "reason": "not a picture file"})
                continue
            src = _pool_file(store, base["path"])
            if not src.is_file():
                excluded.append({**base, "reason": "in the pool, but the picture file is missing"})
                continue
            key = src.resolve()
            if key in seen_files:
                excluded.append({**base, "reason": f"the same picture as {seen_files[key]}, already in the dataset"})
                continue
            name = _dataset_name(doc, base["path"], used_names)
            seen_files[key] = base["path"]
            kept = {**base, "file": f"{name}.png", "caption_file": f"{name}.txt",
                    "mask": f"masks/{name}.png", "source": src,
                    "caption": caption_for(store, doc, _ref_view(ref), trigger)}
            for key_out, key_in in (("family", "family"), ("slot", "slot"),
                                    ("ref_source", "source"), ("from", "from")):
                if ref.get(key_in):
                    kept[key_out] = ref[key_in]
            entries.append(kept)
    return {"entries": entries, "excluded": excluded, "quiet": quiet}


# ---- rendering: matte squares at native buckets ---------------------------------

def _bucket_for(width: int, height: int, resolution: int) -> int:
    span = max(width, height, 1)
    for bucket in BUCKETS:
        if bucket <= resolution and span <= max(32, round(bucket * 0.90)):
            return bucket
    return resolution


def render_square(src: Path, resolution: int) -> tuple[Image.Image, Image.Image, int]:
    """The picture centred on the matte at its native bucket, and its alpha
    mask. Never upscaled; a picture bigger than the bucket is scaled to fit
    inside it with headroom, the way GameAssetStudio renders its squares."""
    with Image.open(src) as im:
        rgba = im.convert("RGBA")
    bucket = _bucket_for(rgba.width, rgba.height, resolution)
    canvas = Image.new("RGBA", (bucket, bucket), (*MATTE, 255))
    fit = max(32, round(bucket * 0.86))
    scale = min(1.0, fit / max(1, rgba.width), fit / max(1, rgba.height))
    size = (max(1, round(rgba.width * scale)), max(1, round(rgba.height * scale)))
    resized = rgba if size == rgba.size else rgba.resize(size, Image.Resampling.LANCZOS)
    dest = ((bucket - size[0]) // 2, (bucket - size[1]) // 2)
    canvas.alpha_composite(resized, dest=dest)
    mask = Image.new("L", (bucket, bucket), 0)
    mask.paste(resized.getchannel("A"), dest)
    return canvas.convert("RGB"), mask, bucket


# ---- the manifest -----------------------------------------------------------------

def _manifest_md(doc: dict) -> str:
    origin = (f"from {doc['game']}'s subjects' ref pools" if doc.get("source") == "refs"
              else f"from {doc['game']}'s approved pictures")
    lines = [f"# LoRA training dataset: {doc['dataset']}", "",
             f"Generated by `dd data export-dataset` {origin}. "
             "Do not edit it by hand; regenerate it.", ""]
    if doc["trigger"]:
        lines.append(f"Trigger word: `{doc['trigger']}` — it begins every caption, so the "
                     "trained LoRA answers to it.")
    else:
        lines.append("No trigger word: captions carry the subjects' own words only.")
    if doc.get("kohya"):
        k = doc["kohya"]
        lines.append(f"Trainer config: `{k['file']}` — a kohya sd-scripts dataset config "
                     f"for this folder: {k['repeats']} repeat(s) over these pictures, "
                     f"{k['instances']} training instances.")
    lines += ["", f"Pictures are matte squares (matte {doc['matte']}) at native resolution "
              f"buckets up to {doc['resolution']}px, never upscaled. Each picture's caption "
              "is the `.txt` file beside it; `masks/` holds each picture's alpha mask.", ""]
    by_subject: dict[str, list[dict]] = {}
    for e in doc["entries"]:
        by_subject.setdefault(e["subject"], []).append(e)
    lines.append(f"## What went in ({len(doc['entries'])} picture(s))")
    lines.append("")
    if not doc["entries"]:
        nothing = ("Nothing — no subject has a ref picture yet."
                   if doc.get("source") == "refs"
                   else "Nothing — no subject has an approved picture yet.")
        lines += [nothing, ""]
    for subject, rows in by_subject.items():
        first = rows[0]
        lines.append(f"### {first['name']} ({first['type']}/{subject})")
        for e in rows:
            line = f"- `{e['file']}` — from {e['path']}"
            if e.get("family"):
                line += f" ({e['family']}/{e['slot']})"
            lines.append(line + f" — caption: {e['caption']}")
        lines.append("")
    lines.append(f"## What was left out ({len(doc['excluded'])} picture(s) and file(s))")
    lines.append("")
    if not doc["excluded"]:
        lines += ["Nothing was left out.", ""]
    out_by: dict[str, list[dict]] = {}
    for e in doc["excluded"]:
        out_by.setdefault(e["subject"], []).append(e)
    for subject, rows in out_by.items():
        first = rows[0]
        lines.append(f"### {first['name']} ({first['type']}/{subject})")
        for e in rows:
            lines.append(f"- {e['path']} — {e['reason']}")
        lines.append("")
    if doc["quiet"]:
        lines.append("## Subjects with no pictures")
        lines.append("")
        for subject in doc["quiet"]:
            lines.append(f"- {subject}")
        lines.append("")
    return "\n".join(lines)


# ---- writing ------------------------------------------------------------------------

def dataset_dir(store: Store, name: str) -> Path:
    return store.game.content / "datasets" / name


def _stale_file(folder: Path, key: str, raw: object) -> Path:
    """One file a previous dataset manifest names for cleanup, as a path
    inside the dataset folder. The manifests this module writes name bare
    files, plus masks under `masks/` — anything else (a path climbing out
    of the folder, an absolute path, another subfolder) did not come from
    a dataset write, and the cleanup must never reach it: refuse in plain
    words rather than unlink whatever a stray manifest names."""
    name = str(raw)
    parts = Path(name).parts
    if Path(name).is_absolute() or not (
            len(parts) == 1 or (len(parts) == 2 and parts[0] == "masks")):
        raise ValueError(f"the previous dataset manifest names {name!r} as a {key} file, "
                         "which is not one of the files a dataset write leaves in this "
                         "folder — refusing to delete outside the dataset's own files; "
                         "fix or remove manifest.json and run again")
    return folder / name


SOURCES = ("pictures", "refs")


# ---- the kohya dataset config (issue #1013, piece A) ----------------------------

KOHYA_CONFIG = "dataset_config.toml"

# The instance band the repeats default aims at: a subject's set trains
# as a few hundred instances — enough passes over each picture for the
# LoRA to take, few enough that a run stays short. The default aims at
# the band's middle; the manifest records what was chosen.
REPEATS_TARGET = 300
REPEATS_BAND = (200, 400)


def kohya_repeats(pictures: int, repeats: int | None = None) -> int:
    """The kohya subset's repeats for a set of `pictures` pictures: the
    count landing pictures × repeats nearest the band's middle, never
    under one — a set already past the band takes one repeat and its
    true count. An explicit `repeats` wins and must be one or more."""
    if repeats is not None:
        if not isinstance(repeats, int) or isinstance(repeats, bool) or repeats < 1:
            raise ValueError("repeats is a whole number of one or more")
        return repeats
    if pictures < 1:
        raise ValueError("a kohya config needs at least one picture")
    return max(1, round(REPEATS_TARGET / pictures))


def _toml_string(value: str) -> str:
    """One TOML basic string: JSON's string escaping is valid TOML for
    the characters a path or a trigger can carry."""
    import json

    return json.dumps(value)


def kohya_config_text(folder: Path, *, resolution: int, trigger: str | None,
                      repeats: int) -> str:
    """The sd-scripts dataset config for a written dataset folder, in
    kohya's own TOML form: a [general] head (the caption files the
    export writes, shuffling that keeps the trigger in place), one
    [[datasets]] block (the export's resolution; bucketing across the
    buckets the renderer produces, never upscaling), and one
    [[datasets.subsets]] block naming the folder, the trigger as its
    class tokens, and its repeats."""
    lines = ["# Generated by `dd data export-dataset --kohya` — do not edit.",
             "# A kohya sd-scripts dataset config for this folder (issue #1013).",
             "", "[general]",
             'caption_extension = ".txt"',
             "shuffle_caption = true"]
    if trigger:
        lines.append("keep_tokens = 1")
    lines += ["", "[[datasets]]",
              f"resolution = {resolution}",
              "batch_size = 1",
              "enable_bucket = true",
              f"min_bucket_reso = {BUCKETS[0]}",
              f"max_bucket_reso = {resolution}",
              "bucket_reso_steps = 64",
              "bucket_no_upscale = true",
              "", "  [[datasets.subsets]]",
              f"  image_dir = {_toml_string(str(folder))}"]
    if trigger:
        lines.append(f"  class_tokens = {_toml_string(trigger)}")
    lines.append(f"  num_repeats = {repeats}")
    return "\n".join(lines) + "\n"


def write_dataset(store: Store, out: Path | None = None, *, name: str | None = None,
                  resolution: int = 1024, trigger: str | None = None,
                  no_trigger: bool = False, source: str = "pictures",
                  subject: tuple[str, str] | None = None,
                  kohya: bool = False, repeats: int | None = None) -> tuple[Path, dict]:
    """Build the dataset and write it; returns the folder and the manifest.

    The folder is DepthDriver's own (under the game's content folder, or the
    folder named with `out`) — never the export folder, whose tree is the
    game contract and holds nothing else. Re-running replaces the previous
    dataset's files (the ones its manifest lists) and leaves anything else
    in the folder alone.

    `source` says where the pictures come from: the game's approved
    generated pictures (the default), or the subjects' ref pools
    (`"refs"`, issue #1013). `subject` (a type/id pair) scopes the build
    to one subject; a scoped build's captions open with a trigger made
    from the subject's own name unless one is given or refused.

    `kohya` also writes the folder's sd-scripts dataset config (issue
    #1013, piece A) and records it in the manifest; `repeats` overrides
    the config's repeats and names nothing without `kohya`.
    """
    if resolution not in RESOLUTIONS:
        raise ValueError(f"resolution is one of {', '.join(str(r) for r in RESOLUTIONS)}")
    if source not in SOURCES:
        raise ValueError(f"the dataset's source is one of {', '.join(SOURCES)}")
    if repeats is not None:
        if not kohya:
            raise ValueError("repeats names the kohya config's repeats — "
                             "ask for the kohya config too (kohya=True)")
        if not isinstance(repeats, int) or isinstance(repeats, bool) or repeats < 1:
            raise ValueError("repeats is a whole number of one or more")
    subject_doc = None
    if subject is not None:
        subject_doc = store.load(subject[1])
        if subject_doc["type"] != subject[0]:
            raise ValueError(f"{subject[1]} is a {subject_doc['type']}, not a {subject[0]}")
    if no_trigger:
        trig = None
    elif trigger is not None:
        trig = clean_trigger(trigger)
    elif subject_doc is not None:
        trig = default_subject_trigger(subject_doc)
    else:
        trig = default_trigger(store)
    ds_name = slug(name) if name else (trig or "dataset")
    folder = (out or dataset_dir(store, ds_name)).resolve()
    export_dir = store.game.export_dir.resolve()
    if folder == export_dir or export_dir in folder.parents:
        raise ValueError("the dataset cannot go in the export folder — that tree is the game's "
                         "contract and holds nothing else. Pick another folder.")
    plan = (collect_refs(store, trig, subject) if source == "refs"
            else collect(store, trig, subject))
    entries: list[dict] = []
    excluded = list(plan["excluded"])
    for e in plan["entries"]:
        try:
            image, mask, bucket = render_square(e["source"], resolution)
        except (OSError, ValueError):
            excluded.append({"subject": e["subject"], "type": e["type"], "name": e["name"],
                             "path": e["path"], "reason": "the picture could not be read"})
            continue
        e = {**e, "bucket": bucket, "width": image.width, "height": image.height}
        entries.append(e)
        e["_image"], e["_mask"] = image, mask
    excluded.sort(key=lambda r: (r["subject"], r["path"]))
    kohya_doc = None
    if kohya:
        if not entries:
            raise ValueError("the dataset holds no pictures, so there is nothing "
                             "for a trainer to read — no kohya config written")
        chosen = kohya_repeats(len(entries), repeats)
        kohya_doc = {"file": KOHYA_CONFIG, "repeats": chosen,
                     "instances": chosen * len(entries),
                     "resolution": resolution, "trigger": trig}
    doc = {"schema": DATASET_SCHEMA,
           "generated": "Generated by dd data export-dataset — do not edit.",
           "dataset": ds_name, "game": store.game.name, "source": source,
           "trigger": trig,
           "resolution": resolution, "matte": "#%02x%02x%02x" % MATTE,
           "entries": [{k: e[k] for k in ("file", "caption_file", "mask", "subject", "type",
                                          "name", "path", "caption", "bucket", "width",
                                          "height", "family", "slot", "ref_source", "from")
                        if k in e}
                       for e in entries],
           "excluded": [{k: e[k] for k in ("subject", "type", "name", "path", "reason")} for e in excluded],
           "quiet": plan["quiet"]}
    if kohya_doc is not None:
        doc["kohya"] = kohya_doc
    problems = validate_schema(doc, "dataset", "dataset manifest")
    if problems:
        raise ValueError("the dataset manifest does not fit its schema: " + "; ".join(problems[:3]))
    old = folder / "manifest.json"
    if old.is_file():
        try:
            import json
            prev = json.loads(old.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            prev = None
        if isinstance(prev, dict) and prev.get("schema") == DATASET_SCHEMA:
            for e in prev.get("entries") or []:
                if not isinstance(e, dict):
                    raise ValueError("the previous dataset manifest in this folder has an "
                                     "entry that is not an object, so its files cannot be "
                                     "told from anyone else's — refusing to replace the "
                                     "dataset; fix or remove manifest.json and run again")
                for key in ("file", "caption_file", "mask"):
                    if e.get(key):
                        stale = _stale_file(folder, key, e[key])
                        if stale.is_file():
                            stale.unlink()
            prev_kohya = prev.get("kohya")
            if isinstance(prev_kohya, dict) and prev_kohya.get("file"):
                stale = _stale_file(folder, "kohya config", prev_kohya["file"])
                if stale.is_file():
                    stale.unlink()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "masks").mkdir(exist_ok=True)
    for e in entries:
        e.pop("_image").save(folder / e["file"], "PNG")
        e.pop("_mask").save(folder / e["mask"], "PNG")
        (folder / e["caption_file"]).write_text(e["caption"] + "\n", encoding="utf-8")
    _write(folder / "manifest.json", doc)
    (folder / "manifest.md").write_text(_manifest_md(doc), encoding="utf-8")
    if kohya_doc is not None:
        (folder / KOHYA_CONFIG).write_text(
            kohya_config_text(folder, resolution=resolution, trigger=trig,
                              repeats=kohya_doc["repeats"]), encoding="utf-8")
    return folder, doc
