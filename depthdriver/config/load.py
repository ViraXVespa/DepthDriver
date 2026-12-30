"""Load one game: depthdriver.toml plus its content folder (types, lists, recipes, style checks).

Everything the studio shows about subject types comes from here; nothing about a game is hard-coded.
`load_game` never raises on content problems; it collects them in `game.problems` for `dd check`.
"""
from __future__ import annotations

import copy
import fnmatch
import json
import re
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from depthdriver import CONFIG_NAME, PKG_DIR, yamlio
from depthdriver.catalog import bricks as bricks_mod
from depthdriver.config import uses as uses_mod
from depthdriver.config.schema import validate
from depthdriver import bodyroute
from depthdriver import shipcatalog as catalog
from depthdriver import chain
from depthdriver.imaging import platekey
from depthdriver.style import packs as packs_mod

def host_folds_name_case() -> bool:
    """Whether the host's filesystem treats file names that differ only
    in letter case as the same file: Windows does, and so does macOS's
    default volume; a case-sensitive host (Linux) does not. Name gates
    must judge a name the way the filesystem that serves it does — on a
    folding host, a differently-cased spelling IS the hidden file
    (issue #1859)."""
    return sys.platform in ("win32", "darwin")


DEFAULT_CHECKS = PKG_DIR / "templates" / "project" / "depthdriver" / "style" / "checks.yaml"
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
    warnings: list[str] = field(default_factory=list)  # plain-words warnings (e.g. a skipped pack step), not problems
    pack: dict | None = None  # the resolved [style] pack (None when the game names none)
    # Brick id -> {"brick": the loaded doc, "types": [type ids, in first-use
    # order]}: every brick this game's types include. dd doctor and the Build
    # list's "Bricks not set up" section read it (bricks.md §1.6).
    brick_uses: dict[str, dict] = field(default_factory=dict)
    # The shipped catalog's reads the store side works from — the
    # reference families doc, the workflow entries and the kind
    # words — handed in by
    # load_game at the load (issue #1794), so the data layer never
    # reaches into the machinery's catalog module for them. None on a
    # game that never came through load_game; the data layer refuses
    # in plain words when a read needs them and they are absent.
    shipped_ref_families: dict | None = None
    shipped_workflows: list | None = None
    shipped_kind_words: dict | None = None
    # The chain edit-applier (chain.apply_edits: (game, type_id,
    # edits) -> (rows, problems)), handed in by load_game at the load
    # (issue #1794): the store's save and the data layer's chain-edits
    # verb apply a record's chain edits through it, so neither reaches
    # into the machinery's chain module. None on a game that never
    # came through load_game; the store refuses in plain words then.
    chain_edits: object | None = None
    # The body routes module (depthdriver.bodyroute: the route
    # vocabulary, the stored read's shape and its fingerprint),
    # handed in by load_game at the load (issue #1794): the data
    # layer's sprite-read act works through it, and that layer may
    # not import the machinery's package. None on a game that never
    # came through load_game; the data layer refuses in plain words.
    body_routes: object | None = None
    # The plate keying pass (imaging.platekey.key_plate: (image) ->
    # (image, account)), handed in by load_game at the load (issue
    # #3081, on #1794's form): plate registration keys a plate
    # through it, so the data layer never reaches into the imaging
    # machinery for the pass. None on a game that never came
    # through load_game; registration then files the plate under
    # the record's word alone, as it did before the pass stood.
    plate_keyer: object | None = None

    # ---- paths ---------------------------------------------------------------
    def _path(self, key: str, default: str) -> Path:
        return (self.root / ((self.config.get("paths") or {}).get(key) or default)).resolve()

    @property
    def name(self) -> str:
        return str(self.config.get("name") or self.root.name)

    @property
    def project_id(self) -> str:
        """The identity records are stamped with and resolved by (#1959).

        The fixed `id` from the config when the game carries one —
        written once by `dd init` at setup and never moved by a rename,
        so the display name can change freely without changing which
        project a record belongs to. A game set up before the fixed id
        existed carries none: its identity is its display name, the
        identity its records were already stamped with, until the
        migration (#1948) writes an id and restamps its records.
        """
        raw = self.config.get("id")
        return str(raw) if isinstance(raw, str) and raw.strip() else self.name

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
        return {"canvas_px": 128, "source_px": 256, "pixels_per_metre": 128, "tileset": "tres",
                **((self.pack or {}).get("sizes") or {}), **(self.config.get("export") or {})}

    @property
    def delivery(self) -> list[str] | None:
        """The project's delivery list: the target names [export]
        `targets` carries, in the order the send calls them, or None
        when the setting is absent — the send then writes the Godot
        subject export alone, as projects have today. The list is
        read here and nowhere else; the targets it names are data in
        depthdriver/export/targets.py (issue #2313)."""
        raw = (self.config.get("export") or {}).get("targets")
        if raw is None:
            return None
        return [str(name) for name in raw]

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
        # The comparison follows the host's case rules (host_folds_name_case):
        # on a folding host both sides fold, so a request that spells a
        # hidden name in different letter case is judged the same file the
        # filesystem would serve; on an exact host the standing comparison
        # stands untouched, and a case-variant name stays the different,
        # visible file it is there (issue #1859).
        fold = host_folds_name_case()
        probe = name.casefold() if fold else name
        for row in self.config.get("hide") or []:
            files = [f.casefold() if fold else f for f in row.get("files") or []]
            tokens = [tok.casefold() if fold else tok for tok in row.get("tokens") or []]
            if probe in files or any(tok in probe for tok in tokens):
                return True
        return False

    @property
    def seams(self) -> list[dict]:
        return list(self.config.get("seams") or [])

    @property
    def models(self) -> dict:
        return dict(self.config.get("models") or {})

    @property
    def generation(self) -> dict:
        """The `[generation]` declaration (issue #1808): which execution
        backend a run takes when none is named, and the agent route's
        own declaration under it (its tool name and the capabilities
        its tools hold), declared at project setup. Empty when the game
        declares none — the run path then takes the local route, and an
        agent route asked for by name holds no capabilities."""
        return dict(self.config.get("generation") or {})

    @property
    def storage_backend(self) -> str | None:
        """The `[storage] backend` a game picked ('files' or 'sqlite'), or None
        when it picked none — the store then keeps an existing store's backend
        and starts a new store on SQLite (see depthdriver/core/backends.py)."""
        raw = (self.config.get("storage") or {}).get("backend")
        return str(raw) if raw else None

    @property
    def storage_file(self) -> str | None:
        """The `[storage] file` name for the SQLite database, when a game sets one."""
        raw = (self.config.get("storage") or {}).get("file")
        return str(raw) if raw else None

    @property
    def storage_changelog_keep_months(self) -> int:
        """How many months of changelog stay as monthly files before a year
        rolls into its archive (`[storage] changelog_keep_months`, default 12)."""
        raw = (self.config.get("storage") or {}).get("changelog_keep_months")
        return int(raw) if raw else 12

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

    def flag_linked(self, type_id: str) -> bool:
        """Whether this type opted in (`flag_linked: true` in its type file) to having
        linked subjects marked "Might need a look" when one of its subjects'
        description or lore changes (game-data.md §3.6). Off unless a type asks."""
        return bool(self.types[type_id].get("flag_linked"))

    def step_spec(self, type_id: str, step: str) -> dict:
        if step == "start":
            return {"id": "start", "fields": [], "actions": ["reference"], "needs": [], "group": None, "open_question": None}
        if step == "export":
            return {"id": "export", "fields": [], "actions": ["export", "preview", "preview-run"], "needs": [], "group": None, "open_question": None}
        for s in self.types[type_id]["steps"]:
            if s["id"] == step:
                return s
        raise KeyError(f"no step {step} on {type_id}")

    def recipe(self, type_id: str, step: str) -> dict | None:
        return self.recipes.get(f"{type_id}/{step}")

    # ---- style lock ----------------------------------------------------------------
    def style_for(self, type_id: str, pack: dict | None = _USE_GAME_PACK, *,
                  include_type: bool = True) -> dict:
        """Game-wide style plus the per-type override (extend by default, or replace).

        The pack's defaults sit underneath both: its prompt and avoid-list come first, then
        the game's, then the type's (extend mode); a type in `mode = "replace"` replaces the
        pack and the game below it. The pack's `{canvas_px}` / `{source_px}` templates are
        filled with the game's export sizes. Refs run pack, then game, then type; the pack's
        resolve against the pack's folder. LoRAs are game, then type, then pack
        (the game's entry wins a repeated name, matching the game-over-type rule). Palette:
        type, then game, then pack — first non-empty wins. `pack` defaults to the game's own
        pack; pass None for no pack (practice mode does this when its pick clears the pack).
        The result names the pack it used, or None when there is none.

        `include_type=False` reads the style without the type's own layer — the pack and
        the game only. Composition reads it that way when a subject's framing declaration
        stands the type layer down (style/compose.py, issue #2390).

        The subject tier (issue #1013, piece C) is not read here: the run path heads
        the composed list with the subject record's own `lora` entry itself
        (data/lora.py's `head_subject_lora`, applied in drivers/run.py), so this read
        is the lock's tiers alone — game, type and pack as they compose."""
        if pack is _USE_GAME_PACK:
            pack = self.pack
        style = self.config.get("style") or {}
        over = ((style.get("types") or {}).get(type_id) or {}) if include_type else {}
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
        # The look's track and camera resolve the palette's way — type, then
        # game, then pack, first non-empty wins (issue #1816).
        track = over.get("track") or style.get("track") or (pack or {}).get("track") or ""
        camera = over.get("camera") or style.get("camera") or (pack or {}).get("camera") or ""
        # `apply_refs_to` reads None when the project declares none: the
        # undeclared case is a different fact from an empty list (the
        # composition's reference default turns on it, issue #1816).
        declared_refs = list(style["apply_refs_to"]) if style.get("apply_refs_to") is not None else None
        return {"prompt": join("prompt"), "negative": join("negative"), "refs": refs,
                "palette": palette, "track": track, "camera": camera,
                "apply_refs_to": declared_refs, "mode": "replace" if replace else "extend",
                "loras": loras, "pack": pack_info}

    def look_for(self, type_id: str, pack: dict | None = _USE_GAME_PACK) -> dict:
        """The project's look record for one type (issue #1816): the track
        and the camera profile the look declares, the pack it resolved
        through, the palette, and the reference pictures — read through
        `style_for`, so the record can never disagree with the composition
        a run of this type is made from. The run plan and the agent ask
        carry this record, so the media source can be swapped per asset
        kind or step against the same look."""
        style = self.style_for(type_id, pack)
        return {"track": style.get("track") or "", "camera": style.get("camera") or "",
                "pack": style.get("pack"), "palette": style.get("palette") or "",
                "refs": list(style.get("refs") or [])}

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


def _duplicate_field_keys(fields: list, where: str, problems: list[str]) -> None:
    """A step's (or facet's) fields after resolution: two fields with one key
    write the same value in the step's data, so a repeated key is a problem
    naming the key — and both kinds when they differ, which is a kind change
    through the back door. Judged on the resolved fields, so a preset `use`
    and a plain `key` that land on the same key collide here too."""
    seen: dict[str, dict] = {}
    for f in fields:
        if not isinstance(f, dict):
            continue
        k = f.get("key")
        if not k:
            continue
        if k in seen:
            first_kind, kind = seen[k].get("kind"), f.get("kind")
            if first_kind and kind and first_kind != kind:
                problems.append(f"{where}: field {k!r} is listed twice, as kind {first_kind!r} and as kind "
                                f"{kind!r} — two fields with one key overwrite each other")
            else:
                problems.append(f"{where}: field {k!r} is listed twice — "
                                "two fields with one key overwrite each other")
        else:
            seen[k] = f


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


def _edit_toml_key(root: Path, section: str, key: str, line: str | None) -> bool:
    """Replace, insert, or delete one assignment in one section of depthdriver.toml.

    `line` is the full assignment, including its trailing newline. None deletes
    the key. A section that is not there yet is appended when inserting, and
    left absent when deleting. Comments and every other line stay as they are.
    The file must parse before the edit and after it. Returns True when the
    file changed.
    """
    path = Path(root) / CONFIG_NAME
    # utf-8-sig, as read_config reads it: an editor's byte-order mark is
    # tolerated on the way in, and the write below leaves plain UTF-8, so
    # an edit also retires the mark (issue #1855).
    text = path.read_text(encoding="utf-8-sig")
    tomllib.loads(text)  # the file must still parse before it is touched
    lines = text.splitlines(keepends=True)
    header = re.compile(r"^\s*\[" + re.escape(section) + r"\]\s*(#.*)?$")
    entry = re.compile(r"^(\s*)" + re.escape(key) + r"\s*=.*$")
    start = next((i for i, line in enumerate(lines) if header.match(line.rstrip("\n"))), None)
    if start is None:
        if line is None:
            return False
        if lines and not lines[-1].endswith("\n"):
            lines[-1] += "\n"
        lines.extend(["\n", f"[{section}]\n", line])
    else:
        end = next((i for i in range(start + 1, len(lines)) if lines[i].lstrip().startswith("[")), len(lines))
        at = next((i for i in range(start + 1, end) if entry.match(lines[i].rstrip("\n"))), None)
        if line is None:
            if at is None:
                return False
            del lines[at]
        elif at is not None:
            lines[at] = line
        else:
            lines.insert(start + 1, line)
    new = "".join(lines)
    tomllib.loads(new)  # the edited file must still parse before it is written
    path.write_text(new, encoding="utf-8")
    return True


def set_style_loras(root: Path, loras: list[dict]) -> bool:
    """Set the game-wide [style] loras in depthdriver.toml (or clear them, when the list is empty).

    A surgical text edit, not a rewrite: the file is the game's own, comments and order stay as they are.
    Returns True when the file changed.
    """
    loras = validate_loras(loras)
    return _edit_toml_key(root, "style", "loras", _loras_line(loras) if loras else None)


def recipe_file(game: Game, type_id: str, step: str) -> Path:
    """The file one type/step's default recipe lives in (the loader's own layout)."""
    return game.content / "recipes" / type_id / f"{step}.yaml"


def recipe_problems(doc: object, game: Game, type_id: str, step: str) -> list[str]:
    """Every problem the loader would find in one recipe document: the recipe
    schema, the type/step existing, and the ops-chain + prepare checks
    (ops.chains.check_recipe — the same checks `dd check` runs over a loaded
    game). An empty list means load_game would accept the recipe."""
    where = f"recipes/{type_id}/{step}.yaml"
    if type_id not in game.types:
        return [f"{where}: this game has no type {type_id!r}"]
    if step not in game.steps(type_id):
        return [f"{where}: {type_id} has no step {step!r}"]
    if not isinstance(doc, dict):
        return [f"{where}: a recipe is a YAML map of settings, not a {type(doc).__name__}"]
    problems = validate(doc, "recipe", where)
    if problems:
        return problems
    from depthdriver.ops.chains import check_recipe

    return check_recipe(game, f"{type_id}/{step}", doc)


def save_recipe(game: Game, type_id: str, step: str, doc: dict, path: Path | None = None) -> Path:
    """Write one recipe through the loader's validation, or not at all.

    The document is held to recipe_problems first; any problem raises
    ValueError with the reasons and the file on disk is left exactly as it
    was. A clean document is written atomically (a temp file beside the
    target, then a replace) in yamlio's shape — the shape the loader reads —
    and the game's in-memory recipe is updated, so the running studio sees
    the save without a reload. `path` overrides the destination (practice
    mode keeps its own copies); validation and the in-memory update are the
    same either way. Returns the path written."""
    problems = recipe_problems(doc, game, type_id, step)
    if problems:
        raise ValueError("This recipe cannot be saved:\n" + "\n".join(f"- {p}" for p in problems))
    target = path or recipe_file(game, type_id, step)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".yaml.tmp")
    tmp.write_text(yamlio.dumps(doc), encoding="utf-8")
    tmp.replace(target)
    game.recipes[f"{type_id}/{step}"] = copy.deepcopy(doc)
    return target


def set_style_pack(root: Path, ref: str | None) -> bool:
    """Set the game-wide [style] pack in depthdriver.toml (or clear it, when ref is None).

    A surgical text edit, not a rewrite: the file is the game's own, comments and order stay
    as they are. The pack must exist and answer the reference, or the change is refused in
    plain words. Returns True when the file changed."""
    if ref:
        packs_mod.parse_ref(ref)
        if packs_mod.resolve_pack(root, ref) is None:
            raise ValueError(f"no pack {ref!r} — see the packs DepthDriver can list")
    return _edit_toml_key(root, "style", "pack", f"pack = {json.dumps(ref)}\n" if ref else None)


def _loras_line(loras: list[dict]) -> str:
    parts = ", ".join("{name = " + json.dumps(e["name"]) + f", strength = {e['strength']!r}" + "}" for e in loras)
    return f"loras = [{parts}]\n"


def read_config(root: Path) -> dict:
    # utf-8-sig, the host file's own read (config/host.py): the config is
    # the user's own file, and ordinary Windows editors write a byte-order
    # mark into it, which tomllib rejects ("Invalid statement (at line 1,
    # column 1)") — tolerate the mark (issue #1855). A file saved in another
    # encoding entirely (PowerShell's `>` writes UTF-16) cannot be decoded
    # as UTF-8 at all; that surfaces as a parse problem in plain words,
    # never as the decode traceback it once escaped load_game as.
    try:
        text = (root / CONFIG_NAME).read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise tomllib.TOMLDecodeError(
            "is not UTF-8 text (saved as UTF-16?) — save it as UTF-8 and try again") from exc
    return tomllib.loads(text)


def set_model_pick(root: Path, kind: str, wid: str | None) -> bool:
    """Set (or clear, when wid is None) one game's [models] pick in depthdriver.toml.

    A surgical text edit, not a rewrite: the file is the game's own, comments and order stay as they are.
    Returns True when the file changed.
    """
    written = None if wid is None else f"{kind} = {json.dumps(wid)}\n"
    return _edit_toml_key(root, "models", kind, written)


_DROP = object()


def _substitute(node: object, values: dict, where: str, problems: list[str]) -> object:
    """Fill `{param: name}` placeholders in a brick step from the include's values.

    A placeholder whose setting has no value is a problem in plain words, and the
    key it sits under is dropped so loading can go on."""
    if isinstance(node, dict):
        if set(node) == {"param"}:
            name = node["param"]
            if name in values:
                return copy.deepcopy(values[name])
            problems.append(f"{where}: the brick setting {name!r} has no value here")
            return _DROP
        out = {}
        for key, value in node.items():
            got = _substitute(value, values, where, problems)
            if got is not _DROP:
                out[key] = got
        return out
    if isinstance(node, list):
        out = []
        for value in node:
            got = _substitute(value, values, where, problems)
            if got is not _DROP:
                out.append(got)
        return out
    return node


def _brick_values(game: Game, brick: dict, entry: dict, where: str, problems: list[str]) -> dict:
    """An include's settings for one brick: the `with` values over the brick's
    defaults; a `from_list` setting reads the game's list of that name."""
    declared = brick.get("params") or {}
    given = entry.get("with") or {}
    values: dict = {}
    for name, spec in declared.items():
        spec = spec if isinstance(spec, dict) else {}
        if name in given:
            values[name] = given[name]
        elif "default" in spec:
            values[name] = spec["default"]
        elif spec.get("from_list"):
            lst = game.lists.get(spec["from_list"])
            if lst is None:
                problems.append(f"{where}: the brick setting {name!r} reads the list {spec['from_list']!r}, which this game does not have")
            else:
                values[name] = lst
        elif spec.get("required"):
            problems.append(f"{where}: the brick needs a value for {name!r} — set it in the include's 'with'")
    for name in given:
        if name not in declared:
            problems.append(f"{where}: the brick has no setting called {name!r}")
    return values


# What one step's override may set (bricks.md §1.3): an override relabels,
# adds help, adds fields, or tightens required — nothing else. A key outside
# this set is named as a problem, never silently passed over, or the author
# believes an override worked that did nothing.
_OVERRIDE_KEYS = ("label", "help", "fields", "required")


def _expand_include(game: Game, entry: dict, type_id: str, problems: list[str], seen_as: set,
                    type_step_ids=(), earlier: dict | None = None) -> list[dict]:
    """One `include:` line as the brick's steps, ids prefixed with the `as` name.

    The brick's declarations (its `requires`, `inputs` and `gates`,
    bricks.md §1.2) are judged for this type in the same pass —
    `type_step_ids` is the type's own step ids and `earlier` maps each
    earlier include's `as` name to the output names its brick declares —
    and the inclusion is recorded on the game for the setup reads
    (dd doctor, the Build list)."""
    ref = entry.get("include")
    where = f"types/{type_id}.yaml include {ref!r}"
    try:
        brick = bricks_mod.resolve_brick(game.root, ref)
    except ValueError as exc:
        problems.append(f"{where}: {exc}")
        return []
    as_name = entry.get("as") or brick.get("id")
    if not isinstance(as_name, str) or not as_name:
        problems.append(f"{where}: 'as' must be a name")
        return []
    if as_name in seen_as:
        problems.append(f"{where}: the name {as_name!r} is already used by another include in this type")
        return []
    seen_as.add(as_name)
    problems += bricks_mod.brick_problems(game, brick, where, type_step_ids, earlier)
    bid = str(brick.get("id") or as_name)
    use = game.brick_uses.setdefault(bid, {"brick": brick, "types": []})
    if type_id not in use["types"]:
        use["types"].append(type_id)
    if earlier is not None:
        earlier[as_name] = [o["name"] for o in brick.get("outputs") or []
                            if isinstance(o, dict) and o.get("name")]
    values = _brick_values(game, brick, entry, where, problems)
    version = str(brick.get("version") or "1.0.0")
    steps: list[dict] = []
    for raw in brick.get("steps") or []:
        if not isinstance(raw, dict) or not raw.get("id"):
            problems.append(f"{where}: a step of brick {brick.get('id')!r} has no id")
            continue
        step = _substitute(copy.deepcopy(raw), values, where, problems)
        step["id"] = f"{as_name}.{raw['id']}"
        step["brick"] = f"{brick.get('id')}@{version}"
        step["as"] = as_name
        step.setdefault("fields", [])
        steps.append(step)
    for key, over in (entry.get("override") or {}).items():
        step = next((s for s in steps if s["id"] == key), None)
        if step is None:
            problems.append(f"{where}: the override names {key!r}, which is not one of this brick's steps here")
            continue
        if not isinstance(over, dict):
            problems.append(f"{where}: the override for {key!r} must be an object")
            continue
        for bad in over:
            if bad not in _OVERRIDE_KEYS:
                problems.append(f"{where}: the override for {key!r} sets {bad!r}, which an override cannot do — "
                                "it only relabels (label), adds help (help), adds fields (fields), "
                                "or tightens required (required)")
        if over.get("label"):
            step["label"] = over["label"]
        if over.get("help"):
            step["help"] = over["help"]
        for extra in over.get("fields") or []:
            if isinstance(extra, dict):
                ekey = extra.get("key") or extra.get("use")
                have = next((f for f in step["fields"] if isinstance(f, dict) and ekey
                             and (f.get("key") or f.get("use")) == ekey), None)
                if have is not None:
                    have_kind, extra_kind = have.get("kind"), extra.get("kind")
                    if have_kind and extra_kind and have_kind != extra_kind:
                        problems.append(f"{where}: the override for {key!r} adds field {ekey!r} as kind "
                                        f"{extra_kind!r}, but the step already has a field {ekey!r} of kind "
                                        f"{have_kind!r} — an override cannot change a field's kind")
                    else:
                        problems.append(f"{where}: the override for {key!r} adds field {ekey!r}, "
                                        "but the step already has a field with that key")
                    continue
            step["fields"].append(extra)
        for fname, want in (over.get("required") or {}).items():
            field = next((f for f in step["fields"] if isinstance(f, dict) and f.get("key") == fname), None)
            if field is None:
                problems.append(f"{where}: the override names field {fname!r}, which {key} does not have")
            elif want:
                field["required"] = True
            elif field.get("required"):
                problems.append(f"{where}: the override cannot make {fname!r} optional — the brick needs it")
    return steps


def _expand_type_steps(game: Game, doc: dict, type_id: str, problems: list[str]) -> list[dict]:
    """A type's steps with its `include:` lines expanded (bricks.md §1.3).

    Expansion is at load time and deterministic: a brick's steps take the include
    line's place, or sit after the step its `after` names; their ids are prefixed
    with the include's `as` name; `{param:}` placeholders are filled from the
    include's `with` and the brick's defaults; each step is tagged with the brick
    and version it came from. From here on, the studio, the Build list and the
    store see plain steps."""
    out: list[dict] = []
    held: list[tuple[object, list[dict]]] = []
    seen_as: set = set()
    # The type's own step ids and the outputs of the bricks included so
    # far, in document order: a brick input's `step:` and `brick:` names
    # are judged against them (bricks.md §1.2).
    native_ids = {e["id"] for e in doc["steps"]
                  if isinstance(e, dict) and "include" not in e and e.get("id")}
    earlier: dict[str, list] = {}
    for entry in doc["steps"]:
        if not isinstance(entry, dict) or "include" not in entry:
            out.append(entry)
            continue
        steps = _expand_include(game, entry, type_id, problems, seen_as,
                                native_ids, earlier)
        if entry.get("after"):
            held.append((entry["after"], steps))
        else:
            out.extend(steps)
    for after, steps in held:
        at = next((i for i, s in enumerate(out) if isinstance(s, dict) and s.get("id") == after), None)
        if at is None:
            problems.append(f"types/{type_id}.yaml: an include sits after {after!r}, which is not a step of this type")
            out.extend(steps)
        else:
            out[at + 1:at + 1] = steps
    return out


# Distinct from None, which an empty file loads as. An unreadable file
# is a problem, never a raise and never "there was no document".
_UNREADABLE = object()


def _read_content(path: Path, where: str, problems: list[str]):
    import yaml
    try:
        return yamlio.load(path)
    except UnicodeDecodeError:
        # A file no BOM reading fits (UTF-16 with its mark stripped, an
        # ANSI save): a problem in plain words, never the traceback this
        # once escaped as (issue #1855).
        problems.append(f"{where}: is not UTF-8 text (saved as UTF-16?) — save it as UTF-8 and try again")
        return _UNREADABLE
    except (OSError, yaml.YAMLError) as exc:
        problems.append(f"{where}: could not be read ({exc})")
        return _UNREADABLE


def read_or_refuse(path: Path, where: str) -> object:
    """Read one YAML file, or refuse it in `_read_content`'s plain words.

    Loaders that raise on a bad file (relations, streams, progression)
    use this, so a file that does not parse is a reported problem from
    `dd check` instead of a traceback (issue #1856).
    """
    problems: list[str] = []
    doc = _read_content(path, where, problems)
    if doc is _UNREADABLE:
        raise ValueError(problems[0])
    return doc


def load_game(root: Path) -> Game:
    root = Path(root).resolve()
    problems: list[str] = []
    try:
        config = read_config(root)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        return Game(root=root, config={"name": root.name}, problems=[f"{CONFIG_NAME}: {exc}"])
    problems += validate(config, "config", CONFIG_NAME)
    # The [uses] refusal a schema cannot say (the reserved sprite_look
    # value), in plain words beside the schema's own problems (#1779).
    problems += uses_mod.config_problems(config)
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
    # The shipped catalog, handed in at the load (issue #1794).
    game.shipped_ref_families = catalog.ref_families()
    game.shipped_workflows = catalog.workflows()
    game.shipped_kind_words = catalog.KIND_WORDS
    game.chain_edits = chain.apply_edits
    game.body_routes = bodyroute
    game.plate_keyer = platekey.key_plate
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
        raw_lists = _read_content(lists_path, "lists.yaml", problems)
        if raw_lists is not _UNREADABLE:
            problems += validate(raw_lists or {}, "lists", "lists.yaml")
            if isinstance(raw_lists, dict):
                game.lists = {k: v for k, v in raw_lists.items() if k != "schema"}

    presets = dict(catalog.presets())
    fields_path = content / "types" / "_fields.yaml"
    if fields_path.is_file():
        raw_fields = _read_content(fields_path, "types/_fields.yaml", problems)
        if isinstance(raw_fields, dict):
            presets.update({k: v for k, v in raw_fields.items() if k != "schema"})
        elif raw_fields is not _UNREADABLE and raw_fields is not None:
            problems.append(
                f"types/_fields.yaml: should be a mapping, got {type(raw_fields).__name__}")

    raw_types: dict[str, dict] = {}
    for path in sorted((content / "types").glob("*.yaml")):
        if path.name.startswith("_"):
            continue
        where = f"types/{path.name}"
        doc = _read_content(path, where, problems)
        if doc is _UNREADABLE:
            continue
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
        doc["steps"] = _expand_type_steps(game, doc, t, problems)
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
            _duplicate_field_keys(st["fields"], where, problems)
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
                _duplicate_field_keys(fc["fields"], fwhere, problems)
                if not fc["fields"]:
                    problems.append(f"{fwhere}: no fields")
            fc.setdefault("gated", False)
        doc.setdefault("label", t.replace("-", " ").capitalize())
        doc.setdefault("note", "")
        doc.setdefault("draw_scale", 1)
        doc.setdefault("flag_linked", False)
        game.types[t] = doc

    for path in sorted((content / "recipes").glob("*/*.yaml")):
        where = f"recipes/{path.parent.name}/{path.name}"
        doc = _read_content(path, where, problems)
        if doc is _UNREADABLE:
            continue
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
        doc = _read_content(path, path.name, problems)
        if doc is not _UNREADABLE:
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
    # A palette-snapping pack on a game with no palette: the snap step is
    # skipped (packs.chain_steps), and the skip is warned here, where the
    # pack is chosen — `dd check` surfaces the same warning (issue #1933).
    game.warnings += packs_mod.missing_palette_warnings(game.pack, game)
    # A pack step whose kind a type already has: both steps stand in the
    # chain (neither is dropped), and the overlap is flagged here, where
    # the pack is chosen (issue #1905).
    game.warnings += packs_mod.overlap_warnings(game.pack, game)
    return game
