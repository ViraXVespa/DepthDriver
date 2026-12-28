"""Art style packs: contributable presets the style lock builds on (schema dd.style/1).

A pack is a data tuple, not a workflow: prompt, avoid-list, reference pictures, LoRAs,
a default chain (stages with steps), export sizes, how previews are drawn, and suggested
workflows and models. A pack may also declare its local model setup per workflow kind
(`setup`, issue #1820): the workflow the local route runs for that kind, the LoRA stack
it applies, and conditioning presets as fill values — where `suggests` only ever
suggested, a declared setup is what choosing the pack sets up. The registry lists pack files — in the game under
`depthdriver/styles/<id>/style.yaml` (found first) and in-repo under `styles/<id>/style.yaml`
(the shipped packs) — and one file loads through `load_pack`. A game names its pack in
`[style] pack = "pixel-art@1"`: the id, and the major version it accepts.

Shape note (SpriteKiln audit 2026-12-06): a preset is one line bundling prompt template,
size, colour count, LoRA strength and transparency. Hard-coded preset tables in code do not
fit — packs are contributable data. Reimplement the shape; do not copy SpriteKiln's table
(GPLv3; DepthDriver is Apache-2.0).

A pack's prompt and negative are templates: `{canvas_px}` and `{source_px}` are replaced
with the game's export sizes when the pack is applied. A chain step's params may name the
same sizes, and `from_style_or_game` for the palette the style lock resolves to.
"""
from __future__ import annotations

import re
from pathlib import Path

from depthdriver import shared, yamlio
from depthdriver.config.schema import validate
from depthdriver.core import chain as chain_mod

SCHEMA = "dd.style/1"
FILE = "style.yaml"
REF = re.compile(r"^[a-z0-9][a-z0-9_-]*(@[0-9]+(\.[0-9]+)*)?$")
SYMBOLS = ("canvas_px", "source_px")


def parse_ref(ref: object) -> tuple[str, str | None]:
    """A pack reference `id` or `id@version` as (id, version or None), in plain words when it is not one."""
    if not isinstance(ref, str) or not REF.match(ref):
        raise ValueError(f"pack {ref!r} is not a pack id, like 'pixel-art' or 'pixel-art@1'")
    parts = ref.split("@", 1)
    return parts[0], parts[1] if len(parts) == 2 else None


def version_matches(pack_version: str, ref_version: str | None) -> bool:
    """A reference version matches when it is a prefix of the pack's version: `@1` accepts 1.0.0 and 1.2.0."""
    if ref_version is None:
        return True
    want = ref_version.split(".")
    have = str(pack_version or "").split(".")
    return have[:len(want)] == want


def normalize_pack(doc: object) -> dict:
    """Return a loaded pack file with defaults filled in.

    Refused in plain words on an unknown schema or a bad shape. LoRAs are normalized the
    way the style lock normalizes them (first entry winning a repeated name)."""
    from depthdriver.config.load import normalize_loras  # lazy: load.py imports this module

    if not isinstance(doc, dict):
        raise ValueError("a pack file must be a mapping with schema dd.style/1")
    problems = validate(doc, "style", "style.yaml")
    if problems:
        raise ValueError("; ".join(problems))
    out = dict(doc)
    out.setdefault("version", "1.0.0")
    out.setdefault("label", out.get("id", ""))
    out.setdefault("about", "")
    out.setdefault("prompt", "")
    out.setdefault("negative", "")
    out.setdefault("refs", [])
    out.setdefault("loras", [])
    out.setdefault("palette", "")
    out.setdefault("track", "")
    out.setdefault("camera", "")
    out.setdefault("sizes", {})
    out.setdefault("preview", "smooth")
    out.setdefault("chain", {})
    out.setdefault("suggests", {})
    out.setdefault("setup", {})
    out["loras"] = normalize_loras(out["loras"])
    out["setup"] = {str(kind): _normalize_setup_entry(entry, normalize_loras)
                    for kind, entry in (out["setup"] or {}).items() if isinstance(entry, dict)}
    out["chain"] = {str(stage): [dict(s) for s in steps if isinstance(s, dict)]
                    for stage, steps in (out["chain"] or {}).items() if isinstance(steps, list)}
    return out


def _normalize_setup_entry(entry: dict, normalize_loras) -> dict:
    """One kind's declared local setup with defaults filled in: the workflow it
    names (or None), its LoRA stack normalized the way the lock's is, and its
    conditioning presets as written (fill values a run of that kind takes)."""
    out = dict(entry)
    out["workflow"] = str(out["workflow"]) if out.get("workflow") else None
    out["loras"] = normalize_loras(out.get("loras") or [])
    out["settings"] = {str(k): v for k, v in (out.get("settings") or {}).items()}
    return out


def setup_for(pack: dict | None, kind: str) -> dict | None:
    """The local model setup a pack declares for one workflow kind, or None
    when the pack declares none for it: {workflow, loras, settings}. This is
    the read the run path's pick ladder, the doctor and `dd setup` share —
    the pack's declared word for the kind, never a suggestion.

    The two still kinds are one family here, as they are in the run
    path's kind check: a multi-ref-still workflow may stand as a still
    run's pick, so a setup declared under either still kind governs
    both, the exact kind's word first."""
    if not pack:
        return None
    setup = pack.get("setup") or {}
    entry = setup.get(kind)
    if not isinstance(entry, dict) and kind in ("still", "multi-ref-still"):
        entry = setup.get("multi-ref-still" if kind == "still" else "still")
    if not isinstance(entry, dict):
        return None
    return {"workflow": entry.get("workflow"),
            "loras": [dict(lora) for lora in entry.get("loras") or []],
            "settings": dict(entry.get("settings") or {})}


def load_pack(path: str | Path) -> dict:
    """Load a pack file from disk and return it with defaults filled in (plus `_dir`, its folder)."""
    path = Path(path)
    pack = normalize_pack(yamlio.load(path))
    pack["_dir"] = path.parent
    return pack


def create_pack(game_root: str | Path, pack_id: str, *, label: str = "",
                track: str = "", camera: str = "") -> dict:
    """Write a new style pack into the project's own styles and return it loaded.

    The pack starts empty — a label, the look's track and camera when they
    are given, and nothing else — for the project to fill in. An id that
    already stands in either tier (the project's own or the built-in
    styles) is refused in plain words: a new pack never shadows a standing
    one. The written file is read back through the standing load and the
    standing judgments before it is returned, so what stands on disk is
    what every other read will see."""
    game_root = Path(game_root)
    for root in (game_root / "depthdriver" / "styles", shared("styles")):
        if (root / pack_id / FILE).is_file():
            raise ValueError(f"a style pack called {pack_id!r} already stands; "
                             "pick another id, or edit that pack where it stands")
    doc: dict = {"schema": SCHEMA, "id": pack_id, "label": label or pack_id,
                 "prompt": "", "negative": "", "refs": [], "loras": [], "palette": "",
                 "chain": {}, "suggests": {}}
    if track:
        doc["track"] = track
    if camera:
        doc["camera"] = camera
    dest = game_root / "depthdriver" / "styles" / pack_id / FILE
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(yamlio.dumps(doc), encoding="utf-8")
    pack = load_pack(dest)
    problems = validate_pack(pack, where=f"pack {pack_id!r}")
    if problems:
        raise ValueError("; ".join(problems))
    return pack


def public_pack(pack: dict) -> dict:
    """A pack as the studio and the MCP server show it: the file's own keys, no internals."""
    return {k: v for k, v in pack.items() if not str(k).startswith("_")}


def pack_summary(pack: dict, source: str, rel: str) -> dict:
    """One pack as a list row: what it is, where it lives, what it suggests."""
    return {"id": pack.get("id"), "version": pack.get("version"), "label": pack.get("label", ""),
            "about": pack.get("about", ""), "source": source, "path": rel,
            "preview": pack.get("preview", "smooth"), "sizes": dict(pack.get("sizes") or {}),
            "chain": {s: [{"step": st.get("step"), **{k: v for k, v in st.items() if k != "step"}}
                         for st in steps] for s, steps in (pack.get("chain") or {}).items()},
            "suggests": {k: list(v) for k, v in (pack.get("suggests") or {}).items()},
            "setup": {k: {"workflow": e.get("workflow"), "loras": [dict(l) for l in e.get("loras") or []],
                          "settings": dict(e.get("settings") or {})}
                      for k, e in (pack.get("setup") or {}).items()},
            "loras": list(pack.get("loras") or []),
            "refs": list(pack.get("refs") or []), "palette": pack.get("palette") or "",
            "track": pack.get("track") or "", "camera": pack.get("camera") or ""}


def _scan(root: Path, source: str, prefix: str, seen: set, packs: list, broken: list) -> None:
    """One tier of packs: every `<dir>/<id>/style.yaml` under `root`."""
    if not root.is_dir():
        return
    for folder in sorted(p for p in root.iterdir() if p.is_dir()):
        path = folder / FILE
        if not path.is_file():
            continue
        rel = f"{prefix}/{folder.name}/{FILE}"
        try:
            pack = load_pack(path)
        except (OSError, ValueError) as exc:
            broken.append({"path": rel, "problem": str(exc)})
            # The folder named this id. Leaving it unclaimed let the builtin
            # of the same id answer in its place, and the game looked healthy
            # (issue #1329).
            seen.add(folder.name)
            continue
        pid = str(pack.get("id") or folder.name)
        if pid in seen:
            continue  # an earlier tier already named this pack; the game is found first
        seen.add(pid)
        pack["_source"] = source
        pack["_path"] = rel
        packs.append(pack)


def list_packs(game_root: str | Path) -> dict:
    """Every pack DepthDriver can list, as summaries an agent can read.

    The game's own packs (`depthdriver/styles/<id>/style.yaml`) come first; in-repo packs
    (`styles/<id>/style.yaml`) fill in the ids the game does not name. A pack file that will
    not load is listed under `broken` with the reason in plain words, and never breaks the
    list. That broken file keeps its folder's id, so a builtin of the same id does not
    fill in.
    """
    game_root = Path(game_root)
    packs: list[dict] = []
    broken: list[dict] = []
    seen: set[str] = set()
    _scan(game_root / "depthdriver" / "styles", "game", "depthdriver/styles", seen, packs, broken)
    _scan(shared("styles"), "builtin", "styles", seen, packs, broken)
    return {"packs": [pack_summary(p, p.get("_source", ""), p.get("_path", "")) for p in packs],
            "broken": broken}


def resolve_pack(game_root: str | Path, ref: object) -> dict | None:
    """The pack a reference names, or None when no pack answers it.

    A reference without a version takes the first pack with the id (the game's own first);
    a reference with a version takes the first whose version the reference accepts (`@1`
    accepts 1.0.0 and 1.2.0). A pack file that will not load does not answer, and it keeps
    its id so a builtin of the same id cannot stand in for it. `list_packs` is where the
    break is reported; this function returns None."""
    pid, version = parse_ref(ref)
    game_root = Path(game_root)
    packs: list[dict] = []
    broken: list[dict] = []
    seen: set[str] = set()
    _scan(game_root / "depthdriver" / "styles", "game", "depthdriver/styles", seen, packs, broken)
    _scan(shared("styles"), "builtin", "styles", seen, packs, broken)
    for pack in packs:
        if str(pack.get("id")) == pid and version_matches(str(pack.get("version") or ""), version):
            return pack
    return None


def pack_records(game_root: str | Path) -> list[dict]:
    """Every pack DepthDriver can list, as its full record in public form.

    `list_packs`' sibling: the same two tiers in the same order (the game's
    own packs first, the in-repo packs filling the ids the game does not
    name), but the loaded packs themselves — prompt, negative and all —
    where the summary list keeps only the list row's fields. A pack file
    that will not load is not a record; `list_packs` is where its break
    is reported."""
    game_root = Path(game_root)
    packs: list[dict] = []
    broken: list[dict] = []
    seen: set[str] = set()
    _scan(game_root / "depthdriver" / "styles", "game", "depthdriver/styles", seen, packs, broken)
    _scan(shared("styles"), "builtin", "styles", seen, packs, broken)
    return [public_pack(p) for p in packs]


def register_terms(pack: dict) -> list[str]:
    """The terms that name one pack's register, lowercased, in standing order.

    A pack is a register — a medium the game's art is made in — and the
    terms that name it are the pack's own declarations: its label, its id
    read as words, and the phrases of its prompt (a phrase's closing
    sentence period is punctuation, not part of the term). A prompt phrase
    carrying a `{template}` names the game's sizes, not the register, and
    is skipped. Composition reads these to name a recipe negative's
    cross-register terms (issue #2574)."""
    terms: list[str] = []

    def add(term: object) -> None:
        text = " ".join(str(term or "").split()).lower().rstrip(".")
        if text and text not in terms:
            terms.append(text)

    add(pack.get("label"))
    add(str(pack.get("id") or "").replace("-", " ").replace("_", " "))
    for phrase in str(pack.get("prompt") or "").split(","):
        if "{" not in phrase:
            add(phrase)
    return terms


def validate_pack(pack: dict, where: str = "pack") -> list[str]:
    """Semantic problems in one loaded pack, in plain words (empty list = the pack is usable).

    The schema already checked the shape; this checks what the schema cannot: chain stages
    and step kinds the chain knows, suggested workflows that exist, reference pictures that
    are in the pack's folder, and export sizes that are whole pixels."""
    from depthdriver import shipcatalog as catalog
    from depthdriver import hwprofiles as profiles

    out: list[str] = []
    kinds = chain_mod.kinds()
    for stage, steps in (pack.get("chain") or {}).items():
        if stage not in chain_mod.STAGE_IDS:
            out.append(f"{where}: unknown stage {stage!r} (idea, shape, extras, make, finish)")
            continue
        for step in steps:
            kind = step.get("step") if isinstance(step, dict) else None
            if kind not in kinds:
                out.append(f"{where}: chain step {kind!r} is not a step kind DepthDriver knows")
    for key, value in (pack.get("sizes") or {}).items():
        if key not in ("canvas_px", "source_px"):
            out.append(f"{where}: unknown size {key!r} (canvas_px, source_px)")
        elif not isinstance(value, int) or isinstance(value, bool) or value < 1:
            out.append(f"{where}: size {key} must be whole pixels, at least 1")
    for kind, wids in (pack.get("suggests") or {}).items():
        if kind not in profiles.KINDS:
            out.append(f"{where}: suggests kind {kind!r} is not a workflow kind")
            continue
        for wid in wids:
            if catalog.workflow(wid) is None:
                out.append(f"{where}: suggests no workflow {wid!r} in the catalog")
    for kind, entry in (pack.get("setup") or {}).items():
        if kind not in profiles.KINDS:
            out.append(f"{where}: setup kind {kind!r} is not a workflow kind")
            continue
        wid = entry.get("workflow")
        if wid:
            target = catalog.workflow(str(wid))
            if target is None:
                out.append(f"{where}: setup for {kind} names no workflow {wid!r} in the catalog")
            elif target.get("kind") != kind:
                out.append(f"{where}: setup for {kind} names {wid!r}, which is a "
                           f"{target.get('kind')} workflow, not a {kind} one")
        for key in (entry.get("settings") or {}):
            if not re.match(r"^[a-z][a-z0-9_]*$", str(key)):
                out.append(f"{where}: setup for {kind} names a setting {key!r} that is not a "
                           f"fill value name (a DD input name, like 'steps' or 'cfg')")
    folder = pack.get("_dir")
    for ref in pack.get("refs") or []:
        if folder is not None and not (Path(folder) / ref).is_file():
            out.append(f"{where}: reference picture {ref!r} is not in the pack's folder")
    return out


def resolve_symbols(value: object, game, pack: dict, type_id: str) -> object:
    """A chain step param with the pack's sizes and palette filled in.

    `canvas_px` / `source_px` become the game's export sizes; `from_style_or_game` becomes
    the palette the style lock resolves to for the type whose chain is being built — asked
    of `style_for` itself (type, then game, then pack; a pack palette naming a file in the
    pack folder resolves to that file's path), never restated here. Anything else comes
    back as written."""
    if value == "canvas_px":
        return int(game.export.get("canvas_px") or 128)
    if value == "source_px":
        return int(game.export.get("source_px") or 256)
    if value == "from_style_or_game":
        return game.style_for(type_id, pack=pack).get("palette") or ""
    return value


PALETTE_SNAP_WARNING = ("This style snaps to a palette, but this game doesn't have one yet; "
                        "set a palette to turn this step on.")


def _snaps_from_style_or_game(step: object) -> bool:
    """One raw chain step is a palette-snap that takes its palette from the style lock."""
    return (isinstance(step, dict) and step.get("step") == "palette-snap"
            and step.get("palette") == "from_style_or_game")


def pack_snaps_to_palette(pack: dict | None) -> bool:
    """The pack's chain snaps to the style lock's palette (so it needs one to exist)."""
    if not pack:
        return False
    return any(_snaps_from_style_or_game(step)
               for steps in (pack.get("chain") or {}).values() for step in steps)


def missing_palette_warnings(pack: dict | None, game) -> list[str]:
    """The plain-words warning for a palette-snapping pack on a game with no palette.

    Empty when the pack does not snap, or when a palette resolves for every type
    (type, then game, then pack — the style lock's own rule, asked of `style_for`).
    One type with no palette is enough: that type's snap step is the one skipped."""
    if not pack_snaps_to_palette(pack):
        return []
    type_ids = list(game.type_ids()) if hasattr(game, "type_ids") else []
    if type_ids:
        missing = any(not (game.style_for(t, pack=pack).get("palette") or "") for t in type_ids)
    else:
        style = game.config.get("style") or {}
        missing = not (style.get("palette") or pack.get("palette"))
    return [PALETTE_SNAP_WARNING] if missing else []


def overlap_warnings(pack: dict | None, game) -> list[str]:
    """The plain-words flag for a pack step whose kind a type already has (issue #1905).

    The Author's ruling (2026-12-13): when a type's own step and a style pack's step
    of the same kind overlap, neither is silently dropped — both stand in the chain,
    the overlap is flagged to the user when the style changes, and each step can be
    turned on or off independently. This is the flag: one warning per type and kind,
    in type order, surfaced where the pack is chosen and in `dd check`, in the same
    way `missing_palette_warnings` is. A pack step that does not stand for a type
    (a palette-snap skipped for want of a palette) does not overlap."""
    if not pack:
        return []
    out: list[str] = []
    pack_label = pack.get("label") or pack.get("id") or "the pack"
    known = chain_mod.kinds()
    for type_id in game.type_ids():
        own = {chain_mod.kind_of(a) for s in game.steps(type_id)
               for a in (game.step_spec(type_id, s).get("actions") or [])}
        type_label = game.types[type_id]["label"]
        said: set[str] = set()
        for step in chain_steps(pack, game, type_id):
            kind = step["step"]
            if kind in own and kind in known and kind not in said:
                said.add(kind)
                out.append(f"{type_label} already has its own {kind} step, and the {pack_label} pack "
                           f"adds another one — both stand in {type_label}'s chain, so switch either "
                           f"step off on a subject's chain if you only want it once")
    return out


def chain_steps(pack: dict, game, type_id: str) -> list[dict]:
    """The pack's default chain steps for a type, in order, with their params resolved: {stage, step, params}.

    A palette-snap step whose palette comes from the style lock is skipped when the
    lock resolves no palette for this type: the step cannot run without one (issue
    #1933). `missing_palette_warnings` carries the warning that goes with the skip."""
    out: list[dict] = []
    for stage, steps in (pack.get("chain") or {}).items():
        for step in steps:
            if not isinstance(step, dict) or not step.get("step"):
                continue
            params = {k: resolve_symbols(v, game, pack, type_id) for k, v in step.items() if k != "step"}
            if _snaps_from_style_or_game(step) and not params.get("palette"):
                continue
            out.append({"stage": stage, "step": step["step"], "params": params})
    return out
