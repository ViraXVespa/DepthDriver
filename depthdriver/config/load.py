"""Load one game: depthdriver.toml plus its content folder (types, lists, recipes, style checks).

Everything the studio shows about subject types comes from here; nothing about a game is hard-coded.
`load_game` never raises on content problems; it collects them in `game.problems` for `dd check`.
"""
from __future__ import annotations

import copy
import fnmatch
import json
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from depthdriver import CONFIG_NAME, PKG_DIR, yamlio
from depthdriver.config.schema import validate
from depthdriver.core import catalog, chain
from depthdriver.style import packs as packs_mod

DEFAULT_CHECKS = PKG_DIR / "templates" / "game" / "depthdriver" / "style" / "checks.yaml"
SPECIAL_STEPS = ("start", "export")
# style_for's default: use the game's own pack. (None passed explicitly means no pack.)
_USE_GAME_PACK = object()


@dataclass
class Game:
    root: Path
    config: dict
    types: dict[str, dict] = field(default_factory=dict)      # id -> resolved type (fields expanded)
    lists: dict[str, object] = field(default_factory=dict)
    recipes: dict[str, dict] = field(default_factory=dict)    # "type/step" -> recipe
    checks: dict = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)
    pack: dict | None = None  # the resolved [style] pack (None when the game names none)

    # ---- paths ---------------------------------------------------------------
    def _path(self, key: str, default: str) -> Path:
        return (self.root / ((self.config.get("paths") or {}).get(key) or default)).resolve()

    @property
    def name(self) -> str:
        return str(self.config.get("name") or self.root.name)

    @property
    def content(self) -> Path:
        return self._path("content", "depthdriver")

    @property
    def wip(self) -> Path:
        return self._path("wip", "depthdriver/wip")

    @property
    def export_dir(self) -> Path:
        return self._path("export", "depthdriver/export")

    @property
    def lock_file(self) -> Path:
        raw = (self.config.get("paths") or {}).get("lock")
        return (self.root / raw).resolve() if raw else self.wip / "_studio" / "lock.json"

    # ---- config sections -------------------------------------------------------
    @property
    def export(self) -> dict:
        """Export defaults: the pack's sizes under the game's own [export].

        The pack's sizes are defaults (a pixel-art pack says 128/256); the game's [export]
        wins over them, and the hardcoded sizes stay the fallback (question 34)."""
        return {"target": "godot", "canvas_px": 128, "source_px": 256, "pixels_per_metre": 128, "tileset": "tres",
                **((self.pack or {}).get("sizes") or {}), **(self.config.get("export") or {})}

    @property
    def protect(self) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for row in self.config.get("protect") or []:
            out.setdefault(row["subject"], []).extend(row["actions"])
        return out

    def protected(self, subject_id: str | None, action: str) -> bool:
        return bool(subject_id) and action in self.protect.get(subject_id or "", [])

    @property
    def reserved(self) -> list[str]:
        return [r["id"] for r in self.config.get("reserve") or []]

    def hidden(self, name: str) -> bool:
        for row in self.config.get("hide") or []:
            if name in (row.get("files") or []) or any(tok in name for tok in row.get("tokens") or []):
                return True
        return False

    @property
    def seams(self) -> list[dict]:
        return list(self.config.get("seams") or [])

    @property
    def models(self) -> dict:
        return dict(self.config.get("models") or {})

    # ---- types -------------------------------------------------------------------
    def type_ids(self) -> list[str]:
        return list(self.types)

    def steps(self, type_id: str) -> list[str]:
        return [s["id"] for s in self.types[type_id]["steps"]]

    def facets(self, type_id: str) -> list[str]:
        """Non-art record sections a type declares (lore, dialog, tags); empty when it declares none."""
        return [f["id"] for f in self.types[type_id].get("facets") or []]

    def facet_spec(self, type_id: str, facet_id: str) -> dict | None:
        for f in self.types[type_id].get("facets") or []:
            if f["id"] == facet_id:
                return f
        return None

    def step_spec(self, type_id: str, step: str) -> dict:
        if step == "start":
            return {"id": "start", "fields": [], "actions": ["reference"], "needs": [], "group": None, "open_question": None}
        if step == "export":
            return {"id": "export", "fields": [], "actions": ["export", "preview"], "needs": [], "group": None, "open_question": None}
        for s in self.types[type_id]["steps"]:
            if s["id"] == step:
                return s
        raise KeyError(f"no step {step} on {type_id}")

    def recipe(self, type_id: str, step: str) -> dict | None:
        return self.recipes.get(f"{type_id}/{step}")

    # ---- style lock ----------------------------------------------------------------
    def style_for(self, type_id: str, pack: dict | None = _USE_GAME_PACK) -> dict:
        """Game-wide style plus the per-type override (extend by default, or replace).

        The pack's defaults sit underneath both: its prompt and avoid-list come first, then
        the game's, then the type's (extend mode); a type in `mode = "replace"` replaces the
        pack and the game below it. The pack's `{canvas_px}` / `{source_px}` templates are
        filled with the game's export sizes. Refs run pack, then game, then type; the pack's
        resolve against the pack's folder. LoRAs are game, then type, then pack
        (the game's entry wins a repeated name, matching the game-over-type rule). Palette:
        type, then game, then pack — first non-empty wins. `pack` defaults to the game's own
        pack; pass None for no pack (practice mode does this when its pick clears the pack).
        The result names the pack it used, or None when there is none."""
        if pack is _USE_GAME_PACK:
            pack = self.pack
        style = self.config.get("style") or {}
        over = (style.get("types") or {}).get(type_id) or {}
        replace = over.get("mode") == "replace"
        sizes = self.export

        def join(key: str) -> str:
            base = [] if replace and over.get(key) else [self._template((pack or {}).get(key) or "", sizes),
                                                         style.get(key) or ""]
            parts = base + [over.get(key) or ""]
            return " ".join(p.strip() for p in parts if p and p.strip())

        base_refs = [] if replace and over.get("refs") else list(style.get("refs") or [])
        pack_refs = []
        for ref in (pack or {}).get("refs") or []:
            folder = (pack or {}).get("_dir")
            pack_refs.append(str(Path(folder) / ref) if folder else ref)
        if replace and over.get("refs"):
            pack_refs = []
        refs = pack_refs + base_refs + list(over.get("refs") or [])
        loras = normalize_loras(([] if replace and over.get("loras") else list(style.get("loras") or []))
                                + list(over.get("loras") or [])
                                + ([] if replace and over.get("loras") else list((pack or {}).get("loras") or [])))
        pack_info = ({"id": pack.get("id"), "version": pack.get("version"), "label": pack.get("label", ""),
                      "preview": pack.get("preview", "smooth"), "path": pack.get("_path") or ""} if pack else None)
        palette = over.get("palette") or style.get("palette") or ""
        if not palette and pack:
            raw = pack.get("palette") or ""
            folder = pack.get("_dir")
            # A pack palette that is a file in the pack's folder resolves against that folder;
            # a hex list stays as written.
            palette = str(Path(folder) / raw) if folder and raw and (Path(folder) / raw).is_file() else raw
        return {"prompt": join("prompt"), "negative": join("negative"), "refs": refs,
                "palette": palette,
                "apply_refs_to": list(style.get("apply_refs_to") or []), "mode": "replace" if replace else "extend",
                "loras": loras, "pack": pack_info}

    @staticmethod
    def _template(text: str, sizes: dict) -> str:
        """A pack prompt template with the game's export sizes filled in."""
        return (text or "").replace("{canvas_px}", str(sizes.get("canvas_px") or 128)) \
            .replace("{source_px}", str(sizes.get("source_px") or 256))

    # ---- coverage sources ------------------------------------------------------------
    def coverage_slots(self) -> list[dict]:
        seen: dict[tuple[str, str], dict] = {}
        for row in self.config.get("coverage") or []:
            t = row["type"]
            found: list[tuple[str, str]] = []
            if row.get("dirs"):
                base = self.root / row["dirs"]
                if base.is_dir():
                    found += [(p.name, p.relative_to(self.root).as_posix()) for p in sorted(base.iterdir()) if p.is_dir()]
            if row.get("files"):
                pattern = row["files"]
                folder = self.root / Path(pattern).parent
                if folder.is_dir():
                    found += [(p.stem, p.relative_to(self.root).as_posix()) for p in sorted(folder.iterdir())
                              if p.is_file() and fnmatch.fnmatch(p.name, Path(pattern).name)]
            if row.get("file") and row.get("pattern"):
                path = self.root / row["file"]
                if path.is_file():
                    text = path.read_text(encoding="utf-8", errors="replace")
                    found += [(m, row["file"]) for m in re.findall(row["pattern"], text, re.M)]
            for sid, src in found:
                seen[(t, sid)] = {"id": sid, "type": t, "source": src}
        return [seen[k] for k in sorted(seen)]


# ---- loading ---------------------------------------------------------------------------
def _resolve_options(fd: dict, lists: dict, where: str, problems: list[str]) -> None:
    opts = fd.get("options")
    if isinstance(opts, dict) and "list" in opts:
        name = opts["list"]
        value = lists.get(name, opts.get("fallback"))
        if value is None:
            problems.append(f"{where}: list {name!r} is not in lists.yaml")
            value = []
        if isinstance(value, dict):
            fd.setdefault("labels", {str(k): str(v) for k, v in value.items()})
            value = list(value)
        if opts.get("only"):
            value = [v for v in value if v in opts["only"]]
        fd["options"] = list(value)


def _resolve_field(fd: dict, presets: dict, lists: dict, where: str, problems: list[str]) -> dict:
    if "use" in fd:
        name = fd["use"]
        if name not in presets:
            problems.append(f"{where}: unknown field preset {name!r}")
            return {"key": name, "label": name, "kind": "text"}
        base = copy.deepcopy(presets[name])
        extra = {k: v for k, v in fd.items() if k != "use"}
        fd = {**base, **extra}
    else:
        fd = copy.deepcopy(fd)
    fd.setdefault("help", "")
    _resolve_options(fd, lists, where, problems)
    for sub in ("columns", "fields"):
        if sub in fd:
            fd[sub] = [_resolve_field(x, presets, lists, f"{where}.{x.get('key') or x.get('use')}", problems) for x in fd[sub]]
    return fd


def normalize_loras(raw: object) -> list[dict]:
    """The style lock's LoRAs as {name, strength} (strength 1 when omitted), first entry winning a repeated name.

    The name is a LoRA file name as installed in ComfyUI's models/loras, never a path and never the file
    itself: the lock only names it, so the repo stays free of weights."""
    out: list[dict] = []
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, dict) or not isinstance(entry.get("name"), str) or not entry["name"]:
            continue
        if any(e["name"] == entry["name"] for e in out):
            continue
        try:
            strength = float(entry.get("strength", 1))
        except (TypeError, ValueError):
            continue
        out.append({"name": entry["name"], "strength": strength})
    return out


def validate_loras(entries: object) -> list[dict]:
    """The LoRAs a write may save, in plain words when one is not a usable LoRA entry."""
    if not isinstance(entries, list):
        raise ValueError("LoRAs must be a list of {name, strength}")
    seen: set[str] = set()
    out: list[dict] = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("each LoRA must name a file, like {name: 'my-style.safetensors'}")
        name = entry.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("each LoRA must name a file, like {name: 'my-style.safetensors'}")
        if "/" in name or "\\" in name:
            raise ValueError(f"LoRA {name!r} must be a file name, not a path")
        if name in seen:
            raise ValueError(f"LoRA {name!r} is listed twice")
        seen.add(name)
        strength = entry.get("strength", 1)
        if isinstance(strength, bool) or not isinstance(strength, (int, float)):
            raise ValueError(f"LoRA {name!r} needs a strength from 0 to 1")
        if not 0 <= float(strength) <= 1:
            raise ValueError(f"LoRA {name!r} needs a strength from 0 to 1")
        out.append({"name": name, "strength": float(strength)})
    return out


def set_style_loras(root: Path, loras: list[dict]) -> bool:
    """Set the game-wide [style] loras in depthdriver.toml (or clear them, when the list is empty).

    A surgical text edit, not a rewrite: the file is the game's own, comments and order stay as they are.
    Returns True when the file changed.
    """
    loras = validate_loras(loras)
    path = Path(root) / CONFIG_NAME
    text = path.read_text(encoding="utf-8")
    tomllib.loads(text)  # the file must still parse before it is touched
    lines = text.splitlines(keepends=True)
    header = re.compile(r"^\s*\[style\]\s*(#.*)?$")
    entry = re.compile(r"^(\s*)loras\s*=.*$")
    start = next((i for i, line in enumerate(lines) if header.match(line.rstrip("\n"))), None)
    if start is None:
        if not loras:
            return False
        if lines and not lines[-1].endswith("\n"):
            lines[-1] += "\n"
        lines.extend(["\n", "[style]\n", _loras_line(loras)])
    else:
        end = next((i for i in range(start + 1, len(lines)) if lines[i].lstrip().startswith("[")), len(lines))
        at = next((i for i in range(start + 1, end) if entry.match(lines[i].rstrip("\n"))), None)
        if not loras:
            if at is None:
                return False
            del lines[at]
        elif at is not None:
            lines[at] = _loras_line(loras)
        else:
            lines.insert(start + 1, _loras_line(loras))
    new = "".join(lines)
    tomllib.loads(new)  # the edited file must still parse before it is written
    path.write_text(new, encoding="utf-8")
    return True


def set_style_pack(root: Path, ref: str | None) -> bool:
    """Set the game-wide [style] pack in depthdriver.toml (or clear it, when ref is None).

    A surgical text edit, not a rewrite: the file is the game's own, comments and order stay
    as they are. The pack must exist and answer the reference, or the change is refused in
    plain words. Returns True when the file changed."""
    if ref:
        packs_mod.parse_ref(ref)
        if packs_mod.resolve_pack(root, ref) is None:
            raise ValueError(f"no pack {ref!r} — see the packs DepthDriver can list")
    path = Path(root) / CONFIG_NAME
    text = path.read_text(encoding="utf-8")
    tomllib.loads(text)  # the file must still parse before it is touched
    lines = text.splitlines(keepends=True)
    header = re.compile(r"^\s*\[style\]\s*(#.*)?$")
    entry = re.compile(r"^(\s*)pack\s*=.*$")
    start = next((i for i, line in enumerate(lines) if header.match(line.rstrip("\n"))), None)
    if start is None:
        if not ref:
            return False
        if lines and not lines[-1].endswith("\n"):
            lines[-1] += "\n"
        lines.extend(["\n", "[style]\n", f"pack = {json.dumps(ref)}\n"])
    else:
        end = next((i for i in range(start + 1, len(lines)) if lines[i].lstrip().startswith("[")), len(lines))
        at = next((i for i in range(start + 1, end) if entry.match(lines[i].rstrip("\n"))), None)
        if not ref:
            if at is None:
                return False
            del lines[at]
        elif at is not None:
            lines[at] = f"pack = {json.dumps(ref)}\n"
        else:
            lines.insert(start + 1, f"pack = {json.dumps(ref)}\n")
    new = "".join(lines)
    tomllib.loads(new)  # the edited file must still parse before it is written
    path.write_text(new, encoding="utf-8")
    return True


def _loras_line(loras: list[dict]) -> str:
    parts = ", ".join("{name = " + json.dumps(e["name"]) + f", strength = {e['strength']!r}" + "}" for e in loras)
    return f"loras = [{parts}]\n"


def read_config(root: Path) -> dict:
    with open(root / CONFIG_NAME, "rb") as fh:
        return tomllib.load(fh)


def set_model_pick(root: Path, kind: str, wid: str | None) -> bool:
    """Set (or clear, when wid is None) one game's [models] pick in depthdriver.toml.

    A surgical text edit, not a rewrite: the file is the game's own, comments and order stay as they are.
    Returns True when the file changed.
    """
    path = Path(root) / CONFIG_NAME
    text = path.read_text(encoding="utf-8")
    tomllib.loads(text)  # the file must still parse before it is touched
    lines = text.splitlines(keepends=True)
    header = re.compile(r"^\s*\[models\]\s*(#.*)?$")
    entry = re.compile(r"^(\s*)" + re.escape(kind) + r"\s*=.*$")
    start = next((i for i, line in enumerate(lines) if header.match(line.rstrip("\n"))), None)
    if start is None:
        if wid is None:
            return False
        if lines and not lines[-1].endswith("\n"):
            lines[-1] += "\n"
        lines.extend(["\n", "[models]\n", f"{kind} = \"{wid}\"\n"])
    else:
        end = next((i for i in range(start + 1, len(lines)) if lines[i].lstrip().startswith("[")), len(lines))
        at = next((i for i in range(start + 1, end) if entry.match(lines[i].rstrip("\n"))), None)
        if wid is None:
            if at is None:
                return False
            del lines[at]
        elif at is not None:
            lines[at] = f"{kind} = \"{wid}\"\n"
        else:
            lines.insert(start + 1, f"{kind} = \"{wid}\"\n")
    new = "".join(lines)
    tomllib.loads(new)  # the edited file must still parse before it is written
    path.write_text(new, encoding="utf-8")
    return True


def load_game(root: Path) -> Game:
    root = Path(root).resolve()
    problems: list[str] = []
    try:
        config = read_config(root)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        return Game(root=root, config={"name": root.name}, problems=[f"{CONFIG_NAME}: {exc}"])
    problems += validate(config, "config", CONFIG_NAME)
    style = config.get("style") or {}
    for where, entries in [("[style]", style.get("loras"))] + [
            (f"[style.types.{t}]", (style.get("types") or {}).get(t, {}).get("loras"))
            for t in (style.get("types") or {})]:
        seen: set[str] = set()
        for entry in entries or []:
            name = entry.get("name") if isinstance(entry, dict) else None
            if isinstance(name, str) and name in seen:
                problems.append(f"{where}: LoRA {name!r} is listed twice")
            if isinstance(name, str):
                seen.add(name)
    game = Game(root=root, config=config, problems=problems)
    ref = style.get("pack")
    if ref is not None:
        try:
            pack = packs_mod.resolve_pack(root, ref)
        except ValueError as exc:
            problems.append(f"[style].pack: {exc}")
        else:
            if pack is None:
                problems.append(f"[style].pack: no pack {ref!r} — see the packs DepthDriver can list")
            else:
                problems += packs_mod.validate_pack(pack, f"[style].pack {ref}")
                game.pack = pack
    content = game.content
    if not content.is_dir():
        problems.append(f"content folder {content} does not exist")
        return game

    lists_path = content / "lists.yaml"
    if lists_path.is_file():
        raw_lists = yamlio.load(lists_path) or {}
        problems += validate(raw_lists, "lists", "lists.yaml")
        game.lists = {k: v for k, v in raw_lists.items() if k != "schema"}  # type: ignore[union-attr]

    presets = dict(catalog.presets())
    fields_path = content / "types" / "_fields.yaml"
    if fields_path.is_file():
        presets.update({k: v for k, v in (yamlio.load(fields_path) or {}).items() if k != "schema"})  # type: ignore[union-attr]

    raw_types: dict[str, dict] = {}
    for path in sorted((content / "types").glob("*.yaml")):
        if path.name.startswith("_"):
            continue
        doc = yamlio.load(path)
        where = f"types/{path.name}"
        errs = validate(doc, "type", where)
        problems += errs
        if errs or not isinstance(doc, dict):
            continue
        if doc["id"] != path.stem:
            problems.append(f"{where}: id {doc['id']!r} does not match the file name")
        raw_types[doc["id"]] = doc
    order = list(((config.get("types") or {}).get("order")) or sorted(raw_types))
    for t in order:
        if t not in raw_types:
            problems.append(f"[types].order names {t!r}, which has no types/{t}.yaml")
    order += [t for t in sorted(raw_types) if t not in order]
    known_actions = catalog.actions()
    for t in order:
        if t not in raw_types:
            continue
        doc = copy.deepcopy(raw_types[t])
        seen = set()
        for st in doc["steps"]:
            where = f"types/{t}.yaml step {st['id']}"
            if st["id"] in SPECIAL_STEPS:
                problems.append(f"{where}: start and export are built in")
            if st.get("stage") is not None and st["stage"] not in chain.STAGE_IDS:
                problems.append(f"{where}: unknown stage {st['stage']!r} (idea, shape, extras, make, finish)")
            if st["id"] in seen:
                problems.append(f"{where}: step listed twice")
            seen.add(st["id"])
            st["fields"] = [_resolve_field(f, presets, game.lists, f"{where} field {f.get('key') or f.get('use')}", problems) for f in st["fields"]]
            if not st["fields"]:
                problems.append(f"{where}: no fields")
            st.setdefault("actions", [])
            st.setdefault("needs", [])
            st.setdefault("group", None)
            st.setdefault("open_question", None)
            for a in st["actions"]:
                if a not in known_actions:
                    problems.append(f"{where}: unknown action {a!r}")
        doc.setdefault("facets", [])
        seen_facets: set[str] = set()
        for fc in doc["facets"]:
            fwhere = f"types/{t}.yaml facet {fc['id']}"
            if fc["id"] in seen_facets:
                problems.append(f"{fwhere}: facet listed twice")
            seen_facets.add(fc["id"])
            if fc.get("kind") == "list":
                if fc.get("fields"):
                    problems.append(f"{fwhere}: a list facet takes no fields")
            else:
                fc["fields"] = [_resolve_field(f, presets, game.lists, f"{fwhere} field {f.get('key') or f.get('use')}", problems) for f in fc.get("fields") or []]
                if not fc["fields"]:
                    problems.append(f"{fwhere}: no fields")
            fc.setdefault("gated", False)
        doc.setdefault("label", t.replace("-", " ").capitalize())
        doc.setdefault("note", "")
        doc.setdefault("draw_scale", 1)
        game.types[t] = doc

    for path in sorted((content / "recipes").glob("*/*.yaml")):
        doc = yamlio.load(path)
        where = f"recipes/{path.parent.name}/{path.name}"
        errs = validate(doc, "recipe", where)
        problems += errs
        t, s = path.parent.name, path.stem
        if t not in game.types:
            problems.append(f"{where}: no type {t}")
        elif s not in game.steps(t):
            problems.append(f"{where}: {t} has no step {s}")
        if not errs:
            game.recipes[f"{t}/{s}"] = doc  # type: ignore[assignment]

    checks_path = content / "style" / "checks.yaml"
    path = checks_path if checks_path.is_file() else DEFAULT_CHECKS
    if path.is_file():
        doc = yamlio.load(path)
        problems += validate(doc, "checks", str(path.name))
        game.checks = doc if isinstance(doc, dict) else {}

    style = config.get("style") or {}
    for t in (style.get("types") or {}):
        if t not in game.types:
            problems.append(f"[style.types.{t}]: no such type")
    for ref in style.get("refs") or []:
        if not (content / ref).is_file() and not (root / ref).is_file():
            problems.append(f"[style].refs: {ref} is missing")
    for row in config.get("coverage") or []:
        if row["type"] not in game.types:
            problems.append(f"[[coverage]] type {row['type']!r} is not a subject type")
    for slot, wid in (config.get("models") or {}).items():
        if catalog.workflow(wid) is None:
            problems.append(f"[models].{slot}: no workflow {wid!r} in the catalog")
    return game
