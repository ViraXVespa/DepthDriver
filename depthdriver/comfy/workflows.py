"""Saved ComfyUI workflows: load the UI-format file, fill the DD:<input> nodes, hand ComfyUI an API prompt.

DepthDriver never builds a graph. A workflow is the file someone saved from ComfyUI (docs/WORKFLOWS.md).
The fill is by title only:

* A node titled ``DD:<name>`` is filled with the value for ``<name>``. Which widget takes it: the node's
  ``properties.dd_inputs`` entry if it has one, else the widget named in ``DEFAULT_WIDGET``, else the
  node's only widget.
* Any node may also list ``properties.dd_inputs = {"DD:seed": "seed", ...}`` to take values without the
  title (a workflow with three samplers can give each one the seed and keep readable titles).
* ``set_widgets={"Node title": {"widget": value}}`` changes a named setting on a titled node for one run
  (the studio's "More settings"). Titles are stable; node ids never matter.
* A picture slot (``DD:image``, ``DD:image2``... or ``DD:mask``) on a LoadImage node that gets no value is
  dropped with every link to it, so one saved file serves "no reference" and "four references".
* A LoRA slot — a ``LoraLoaderModelOnly`` taking ``DD:lora`` as its own setting, standing empty — is
  spliced out of a run fill the same way: an empty name is no file the server can be asked to load
  (its ``lora_name`` takes the server's file-list type, never an empty string), and the loader with
  no name passes the model through, so the nodes that read its model are re-pointed at its own model
  source and the run's graph is the graph that stood before the slot. The unfilled variant build
  keeps the slot standing, as it keeps every input.
  The drop takes the readers the picture stranded with it: a VAEEncode left with no pixels is
  dropped too, and a ReferenceLatent left with no latent is spliced out of its conditioning
  chain (the chain runs on without that reference), so a chained-reference file like the Klein
  edit serves one, two or three references from the one saved graph. A model pass-through left
  with no picture — a ControlNet patch, an IPAdapter — is spliced out the same way, with the
  loaders that fed it, so a reference file like the SD stills also serves a text-only run.

Widget names: a file saved by DepthDriver's own converter lists them in ``properties.dd_widgets``. A file
saved straight from ComfyUI does not, so pass ``object_info`` (``Client.object_info()``) and the names come
from the server's node definitions.

Two node-family rules live here because they are about filling, not building: the Qwen Image text encoder
(a reference picture goes to the positive only; no picture means the sampler's negative comes from the main
encode) and the Hi3D refine chain (a run picks which of the saved passes to keep). Both only remove or
re-link saved nodes.

`splice` is the one place saved workflows are joined: a subject's chain compiled into one workflow (S2),
each step's saved picture feeding the next step, with every step's DD inputs renamed after its step.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

from depthdriver.core.chain import CABLE_WORDS

SKIP_TYPES = {"MarkdownNote", "Note", "PrimitiveNode", "Reroute"}
SEED_CONTROL = {"KSampler", "KSamplerAdvanced", "Hi3DSampler", "RandomNoise"}
DEFAULT_WIDGET = {
    "prompt": ("text", "prompt"), "negative": ("text", "negative_prompt", "prompt"), "seed": ("seed", "noise_seed"),
    "save": ("filename_prefix", "output_prefix"), "mesh": ("model_file", "mesh", "absolute_or_input_relative_path"),
    "mask": ("image",), "width": ("width",), "height": ("height",), "steps": ("steps",), "strength": ("denoise", "strength"),
    "seconds": ("seconds", "seconds_total"), "max_length": ("max_length",),
}
_PICTURE = re.compile(r"^(?:image\d*|mask\d*)$")
_LINK_TYPES_HINT = {"MODEL", "CLIP", "VAE", "CONDITIONING", "LATENT", "IMAGE", "MASK", "CLIP_VISION", "CLIP_VISION_OUTPUT",
                    "MESH", "VOXEL", "AUDIO", "SIGMAS", "SAMPLER", "GUIDER", "NOISE", "CONTROL_NET"}


class WorkflowError(ValueError):
    """The saved file cannot be filled as asked. The message names the workflow and the input."""


# ---- reading ---------------------------------------------------------------------------------------

def load(path: Path | str) -> dict:
    path = Path(path)
    if not path.is_file():
        raise WorkflowError(f"workflow file is missing: {path.name}")
    doc = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or not isinstance(doc.get("nodes"), list):
        raise WorkflowError(f"{path.name} is not a ComfyUI UI-format workflow (save it from the menu, not Export API)")
    return doc


def _title(node: dict) -> str:
    return str(node.get("title") or "")


def _dd_name(title: str) -> str | None:
    return title[3:] if title.startswith("DD:") and len(title) > 3 else None


def _targets(node: dict) -> dict[str, list[str]]:
    """{dd input name: [widget names]} this node takes."""
    out: dict[str, list[str]] = {}
    for key, widgets in ((node.get("properties") or {}).get("dd_inputs") or {}).items():
        name = _dd_name(str(key)) or str(key)
        out[name] = [widgets] if isinstance(widgets, str) else [str(w) for w in widgets]
    own = _dd_name(_title(node))
    if own and own not in out:
        out[own] = []  # resolved against the widget list later
    return out


def _input_order(label: str) -> list[tuple]:
    """Alphabetical, with digit runs compared as numbers, so image2 precedes image10."""
    return [(0, int(part)) if part.isdigit() else (1, part) for part in re.split(r"(\d+)", label)]


def inputs(ui: dict) -> list[str]:
    """Every DD:<name> this workflow takes, as "DD:<name>", sorted (pictures in slot order)."""
    names = set()
    for node in ui.get("nodes") or []:
        if node.get("type") in SKIP_TYPES:
            continue
        names.update(_targets(node))
    return sorted((f"DD:{n}" for n in names), key=_input_order)


def picture_slots(ui: dict) -> list[str]:
    """DD picture inputs on LoadImage nodes, in order: image, image2, image3..."""
    found = []
    for node in ui.get("nodes") or []:
        if node.get("type") not in ("LoadImage", "LoadImageMask"):
            continue
        for name in _targets(node):
            if _PICTURE.match(name):
                found.append(name)
    def order(name: str) -> tuple[int, int]:
        digits = re.sub(r"\D", "", name)
        return (0 if name.startswith("image") else 1, int(digits) if digits else 1)
    return sorted(set(found), key=order)


# ---- widget names ------------------------------------------------------------------------------------

def widget_names(node: dict, object_info: dict | None = None) -> list[str]:
    """Names matching node.widgets_values, in order. Seeds get a '_control' entry after them."""
    props = node.get("properties") or {}
    if props.get("dd_widgets") is not None:
        return [str(n) for n in props["dd_widgets"]]
    if props.get("pipeline_widgets") is not None:  # files converted by the old tool
        return [str(n) for n in props["pipeline_widgets"]]
    kind = str(node.get("type"))
    info = (object_info or {}).get(kind)
    if not info:
        raise WorkflowError(f"node {_title(node) or kind} has no widget names; pass object_info from the running ComfyUI")
    linked = {str(i.get("name")) for i in node.get("inputs") or [] if i.get("link") is not None and not i.get("widget")}
    names: list[str] = []
    for section in ("required", "optional"):
        for name, spec in ((info.get("input") or {}).get(section) or {}).items():
            typ = spec[0] if isinstance(spec, list) and spec else spec
            if isinstance(typ, str) and typ.upper() in _LINK_TYPES_HINT or name in linked:
                continue
            names.append(name)
            extra = spec[1] if isinstance(spec, list) and len(spec) > 1 and isinstance(spec[1], dict) else {}
            if extra.get("control_after_generate") or (name in ("seed", "noise_seed") and kind in SEED_CONTROL):
                names.append("_control")
            if extra.get("image_upload"):
                names.append("_upload")
    values = node.get("widgets_values") or []
    if isinstance(values, list) and len(values) != len(names):
        names = names[:len(values)] + [f"_extra{i}" for i in range(len(values) - len(names))]
    return names


# ---- fill --------------------------------------------------------------------------------------------

def _resolve(node: dict, name: str, widgets: list[str], names: list[str]) -> list[str]:
    if widgets:
        return widgets
    real = [n for n in names if not n.startswith("_")]
    for cand in DEFAULT_WIDGET.get(re.sub(r"\d+$", "", name), ()):
        if cand in real:
            return [cand]
    if _PICTURE.match(name) and "image" in real:
        return ["image"]
    if len(real) == 1:
        return real
    raise WorkflowError(f"{_title(node) or node.get('type')}: cannot tell which setting takes DD:{name}; add properties.dd_inputs")


def to_api(ui: dict, values: dict | None = None, *, set_widgets: dict | None = None, object_info: dict | None = None,
           keep_unfilled_pictures: bool = False) -> dict:
    """Fill a UI workflow and return the API prompt. `values` keys are DD names with or without 'DD:'."""
    vals = {(_dd_name(str(k)) or str(k)): v for k, v in (values or {}).items()}
    sets = dict(set_widgets or {})
    nodes = {str(n["id"]): n for n in ui.get("nodes") or [] if n.get("type") not in SKIP_TYPES and n.get("mode") not in (2, 4)}
    links = {row[0]: row for row in ui.get("links") or [] if isinstance(row, list) and len(row) >= 5}
    drop: set[str] = set()
    api: dict[str, dict] = {}
    seen_titles = set()
    for nid, node in nodes.items():
        names = widget_names(node, object_info)
        widgets = list(node.get("widgets_values") or []) if isinstance(node.get("widgets_values"), list) else []
        inputs: dict[str, object] = {n: v for n, v in zip(names, widgets) if not n.startswith("_")}
        for name, targets in _targets(node).items():
            if name not in vals:
                if _PICTURE.match(name) and node.get("type") in ("LoadImage", "LoadImageMask") and not keep_unfilled_pictures:
                    drop.add(nid)
                continue
            for widget in _resolve(node, name, targets, names):
                inputs[widget] = vals[name]
        title = _title(node)
        if title in sets:
            inputs.update(sets[title])
            seen_titles.add(title)
        for inp in node.get("inputs") or []:
            row = links.get(inp.get("link"))
            if row is not None and str(row[1]) in nodes:
                inputs[str(inp.get("name"))] = [str(row[1]), int(row[2])]
        api[nid] = {"class_type": node.get("type"), "inputs": inputs, "_meta": {"title": title or str(node.get("type"))}}
    missing = set(sets) - seen_titles
    if missing:
        raise WorkflowError(f"no node titled {', '.join(sorted(missing))}")
    if drop:
        _drop(api, drop)
        _drop_stranded(api)
    if not keep_unfilled_pictures:
        _splice_empty_lora(api)
    return api


# ---- reading a fill back -----------------------------------------------------------------------------

def _shown(value: object) -> str:
    """A value as a problem message shows it: its repr, cut short when long (a prompt)."""
    text = repr(value)
    return text if len(text) <= 120 else text[:117] + "..."


def _fill_spots(ui: dict, api: dict):
    """Yield (name, api node, title, widgets) for every DD input a node in the filled graph takes.

    Only nodes the fill kept are walked: a node dropped from the graph (an unfilled
    picture slot) or switched off in the saved file (mode 2 or 4) holds nothing, and
    the read-back has to be able to say exactly that."""
    for node in ui.get("nodes") or []:
        if node.get("type") in SKIP_TYPES or node.get("mode") in (2, 4):
            continue
        nid = str(node["id"])
        if nid not in api:
            continue
        targets = _targets(node)
        if not targets:
            continue
        try:
            names = widget_names(node)
        except WorkflowError:
            continue
        for name, widgets in targets.items():
            try:
                resolved = _resolve(node, name, widgets, names)
            except WorkflowError:
                continue
            yield name, api[nid], _title(node) or str(node.get("type")), resolved


def sent_values(ui: dict, api: dict) -> dict:
    """The DD values a filled workflow actually holds, read back out of the graph.

    Every node that takes a DD input contributes the value sitting in the widget the
    fill writes; where several nodes take the same input they were all filled with
    the same value, so the first read stands. This is the evidence of what reached
    the model — what a caller *meant* to send is the other side of `fill_problems`."""
    out: dict[str, object] = {}
    for name, node, _title, widgets in _fill_spots(ui, api):
        if name in out:
            continue
        inputs = node.get("inputs") or {}
        for widget in widgets:
            if widget in inputs:
                out[name] = inputs[widget]
                break
    return out


def fill_problems(ui: dict, api: dict, values: dict, *, set_widgets: dict | None = None) -> list[str]:
    """Plain-words problems where a filled workflow does not hold the values it was filled with.

    `values` are the DD values the fill was given — the run's prepared side. A value
    is proven when every node that takes its input holds it in the filled graph, in
    the widget the fill writes (or in the widget a `set_widgets` entry for that
    node's title deliberately set instead — the caller's own override, applied by
    the same fill). Anything else is the silent no-op this guards against: the value
    dropped with a dropped or switched-off node, aimed at a setting the graph does
    not have, or changed on the way in — the shape of the bug that once let an
    action generate from a workflow's saved words while its record claimed the
    job's prompt had been sent."""
    sets = set_widgets or {}
    claimants: dict[str, str] = {}
    for node in ui.get("nodes") or []:
        if node.get("type") in SKIP_TYPES:
            continue
        for name in _targets(node):
            claimants.setdefault(name, _title(node) or str(node.get("type")))
    spots: dict[str, list[tuple[dict, str, list[str]]]] = {}
    for name, node, title, widgets in _fill_spots(ui, api):
        spots.setdefault(name, []).append((node, title, widgets))
    problems: list[str] = []
    for name, value in values.items():
        label = f"DD:{name}"
        if name not in spots:
            if name in claimants:
                problems.append(f"{label} never reached the model: the node that takes it "
                                f"({claimants[name]}) is not in the filled workflow — it was "
                                f"dropped, or it is switched off in the saved workflow")
            else:
                problems.append(f"{label} never reached the model: no node in the workflow takes it")
            continue
        problem = None
        for node, title, widgets in spots[name]:
            inputs = node.get("inputs") or {}
            for widget in widgets:
                expected = (sets.get(title) or {}).get(widget, value)
                if widget not in inputs:
                    problem = (f"{label} never reached the model: node {title} has no "
                               f"{widget} setting in the filled workflow")
                    break
                if inputs[widget] != expected:
                    problem = (f"{label} reached the model changed: the run prepared "
                               f"{_shown(expected)}, but the filled workflow holds {_shown(inputs[widget])}")
                    break
            if problem:
                break
        if problem:
            problems.append(problem)
    return problems


def _link(value: object) -> str | None:
    return value[0] if isinstance(value, list) and len(value) == 2 and isinstance(value[0], str) else None


def _drop(api: dict, ids: set[str]) -> None:
    """Remove nodes and every input linked to them (repeats until nothing dangles)."""
    pending = set(ids)
    while pending:
        for nid in pending:
            api.pop(nid, None)
        gone = set(pending)
        pending = set()
        for node in api.values():
            for key, value in list(node["inputs"].items()):
                if _link(value) in gone:
                    del node["inputs"][key]


# The IPAdapter apply nodes: each passes the model through, patching it with
# the reference picture's embedding. The loaders exist only to feed one.
_IPADAPTER_APPLY = {"IPAdapter", "IPAdapterAdvanced", "IPAdapterFaceID", "IPAdapterMS"}
_IPADAPTER_LOADERS = {"IPAdapterUnifiedLoader", "IPAdapterModelLoader", "CLIPVisionLoader",
                      "IPAdapterInsightFaceLoader"}


def _drop_stranded(api: dict) -> None:
    """Take out the readers a picture drop stranded, splicing the pass-throughs.

    Dropping an unfilled LoadImage deletes the links into its readers, and some
    reader shapes cannot be left standing that way. A VAEEncode with no pixels
    left is dead — ComfyUI refuses the whole prompt over its missing input. A
    ReferenceLatent with no latent left has nothing to add, and it passes
    conditioning through, so the nodes that read it are re-pointed at its own
    conditioning source and the chain runs on without that reference. A
    QwenImageDiffsynthControlnet with no image left is the same shape one level
    up: it passes the model through, so its readers are re-pointed at its own
    model source and a text-only run keeps the unpatched model. An IPAdapter
    apply node with no image left is the same shape again — a model
    pass-through — and the loaders that fed it go with it, so a text-only run
    never loads (or fails to find) the adapter files. Repeats until the graph
    settles: dropping one link of a chain strands the next."""
    while True:
        dead: set[str] = set()
        for nid, node in api.items():
            kind = node.get("class_type")
            inputs = node.get("inputs") or {}
            if kind == "VAEEncode" and "pixels" not in inputs:
                dead.add(nid)
            elif kind == "ReferenceLatent" and "latent" not in inputs:
                through = inputs.get("conditioning")
                if isinstance(through, list):
                    for other in api.values():
                        for key, value in list(other["inputs"].items()):
                            if _link(value) == nid:
                                other["inputs"][key] = list(through)
                dead.add(nid)
            elif kind == "QwenImageDiffsynthControlnet" and "image" not in inputs:
                through = inputs.get("model")
                if isinstance(through, list):
                    for other in api.values():
                        for key, value in list(other["inputs"].items()):
                            if _link(value) == nid:
                                other["inputs"][key] = list(through)
                dead.add(nid)
                # The patch loader only existed to feed this node; with the
                # node spliced out it would stand in the prompt unreferenced.
                patch = _link(inputs.get("model_patch"))
                if patch and patch in api and api[patch].get("class_type") == "ModelPatchLoader":
                    read = any(_link(v) == patch for oid, o in api.items() if oid != nid
                               for v in (o.get("inputs") or {}).values())
                    if not read:
                        dead.add(patch)
            elif kind in _IPADAPTER_APPLY and "image" not in inputs:
                through = inputs.get("model")
                if isinstance(through, list):
                    for other in api.values():
                        for key, value in list(other["inputs"].items()):
                            if _link(value) == nid:
                                other["inputs"][key] = list(through)
                dead.add(nid)
                # The loaders only existed to feed this node; with the node
                # spliced out they would stand in the prompt unreferenced.
                for feed in ("ipadapter", "clip_vision"):
                    src = _link(inputs.get(feed))
                    if src and src in api and api[src].get("class_type") in _IPADAPTER_LOADERS:
                        read = any(_link(v) == src for oid, o in api.items() if oid != nid
                                   for v in (o.get("inputs") or {}).values())
                        if not read:
                            dead.add(src)
        if not dead:
            return
        _drop(api, dead)


def _splice_empty_lora(api: dict) -> None:
    """Splice out a LoRA loader whose name stands empty, on a run fill.

    The loader is a model pass-through carrying nothing: its ``lora_name``
    holds the saved empty default because the run composed no LoRA (a name
    arriving as a set value, or on a link, leaves the loader standing).
    Left in the graph it asks the server to load a file named "" — and the
    server refuses the whole prompt, since ``lora_name`` takes its
    file-list type and an empty string stands in no list (issue #2751).
    The nodes that read its model are re-pointed at its own model source,
    so the filled graph is the graph that stood before the slot."""
    for nid, node in list(api.items()):
        if node.get("class_type") != "LoraLoaderModelOnly":
            continue
        inputs = node.get("inputs") or {}
        name = inputs.get("lora_name")
        if name is not None and name != "":
            continue
        through = inputs.get("model")
        if not isinstance(through, list):
            continue
        for other in api.values():
            for key, value in list(other["inputs"].items()):
                if _link(value) == nid:
                    other["inputs"][key] = list(through)
        _drop(api, {nid})


def by_class(api: dict, class_type: str) -> list[tuple[str, dict]]:
    return [(nid, n) for nid, n in api.items() if n.get("class_type") == class_type]


def by_title(api: dict, title: str) -> tuple[str, dict]:
    for nid, node in api.items():
        if (node.get("_meta") or {}).get("title") == title:
            return nid, node
    raise WorkflowError(f"no node titled {title}")


def strip_meta(api: dict) -> dict:
    """The prompt exactly as ComfyUI wants it (titles kept in _meta are allowed but some servers log them)."""
    return {nid: {"class_type": n["class_type"], "inputs": n["inputs"]} for nid, n in api.items()}


# ---- splicing (compile a chain into one workflow) ----------------------------------------------------

def splice(parts: list[tuple[str, dict]], *, cables: list[str | None] | None = None) -> dict:
    """Splice saved UI workflows into one, in order: a subject's chain compiled (S2).

    `parts` is (step id, UI document) pairs. Each later part's picture inputs (its
    LoadImage nodes) are dropped, and the nodes that read them are rewired to the
    previous part's saved picture — the link into its SaveImage node, or its
    PreviewImage when it saves nothing. Save and preview nodes of every part but
    the last are dropped, so the combined workflow saves once, at the end. Node
    and link ids are renumbered so nothing collides; `DD:<name>` titles and
    dd_inputs keys become `DD:<step>.<name>`, so each step's inputs stay fillable
    on their own, and every other title gains the step's name as a prefix.

    `cables`, when given, is one chain cable per part (`picture`, `mesh`, `clip`,
    `sound`). A part that is not last and does not make a picture is refused in
    plain words: a 3D model or a clip cannot be passed on inside one ComfyUI
    graph, and that step stays a separate run. A part with no cable that saves
    no picture does not keep the picture from the step before it.
    """
    if not parts:
        raise WorkflowError("nothing to splice: no step has a saved workflow")
    if cables is not None and len(cables) != len(parts):
        raise WorkflowError("splice needs one cable per step, or none")
    out_nodes: list[dict] = []
    out_links: list[list] = []
    node_base = 0
    link_base = 0
    picture: tuple[int, int] | None = None  # (node id, slot) feeding the next part
    for index, (step, doc) in enumerate(parts):
        cable = cables[index] if cables is not None else None
        if index < len(parts) - 1 and cable not in (None, "", "picture"):
            word = CABLE_WORDS.get(cable, cable)
            nxt = parts[index + 1][0]
            raise WorkflowError(
                f"step {step} makes {word}, which can't be passed into step {nxt} "
                "inside one ComfyUI graph — it stays a separate run")
        nodes = copy.deepcopy(doc.get("nodes") or [])
        links = [list(r) for r in doc.get("links") or [] if isinstance(r, list) and len(r) >= 6]
        drop: set = set()
        if index:
            drop |= {n["id"] for n in nodes if n.get("type") in ("LoadImage", "LoadImageMask")}
        if index < len(parts) - 1:
            drop |= {n["id"] for n in nodes if n.get("type") in ("SaveImage", "PreviewImage")}
        kept_links = [r for r in links if r[1] not in drop and r[3] not in drop]
        # The picture this part hands on: what feeds its save (or preview) node.
        hand: tuple[int, int] | None = None
        for n in nodes:
            if n.get("type") in ("SaveImage", "PreviewImage"):
                for inp in n.get("inputs") or []:
                    row = next((r for r in links if r[0] == inp.get("link")), None)
                    if row is not None:
                        hand = (row[1], row[2])
                        break
            if hand:
                break
        # Rewire: links out of dropped picture inputs now come from the previous part.
        rewired: list[tuple[int, int, object]] = []  # (dst node, dst input index, type)
        if index and drop:
            for r in links:
                if r[1] in drop and r[3] not in drop:
                    rewired.append((r[3], r[4], r[5]))
        if rewired and picture is None:
            raise WorkflowError(f"step {step!r} reads a picture, but the step before it saves none to pass on")
        id_map = {}
        for n in nodes:
            if n["id"] in drop:
                continue
            id_map[n["id"]] = node_base + len(id_map) + 1
        link_map = {}
        for r in kept_links:
            link_map[r[0]] = link_base + len(link_map) + 1
        for n in nodes:
            if n["id"] in drop:
                continue
            n["id"] = id_map[n["id"]]
            title = _title(n)
            name = _dd_name(title)
            if name:
                n["title"] = f"DD:{step}.{name}"
            elif title:
                n["title"] = f"{step}: {title}"
            props = n.get("properties") or {}
            dd = props.get("dd_inputs")
            if isinstance(dd, dict):
                props["dd_inputs"] = {(f"DD:{step}.{_dd_name(str(k))}" if _dd_name(str(k)) else k): v
                                      for k, v in dd.items()}
            for inp in n.get("inputs") or []:
                if inp.get("link") in link_map:
                    inp["link"] = link_map[inp["link"]]
                elif inp.get("link") is not None:
                    inp["link"] = None  # its source was dropped; a rewire below may refill it
            for out in n.get("outputs") or []:
                out["links"] = [link_map[l] for l in out.get("links") or [] if l in link_map]
            n["order"] = len(out_nodes)
            out_nodes.append(n)
        for r in kept_links:
            out_links.append([link_map[r[0]], id_map[r[1]], r[2], id_map[r[3]], r[4], r[5]])
        link_base += len(link_map)
        for dst, slot, typ in rewired:
            link_base += 1
            out_links.append([link_base, picture[0], picture[1], id_map[dst], slot, typ])
            node = next(n for n in out_nodes if n["id"] == id_map[dst])
            inputs = node.get("inputs") or []
            if 0 <= slot < len(inputs):
                inputs[slot]["link"] = link_base
            src = next(n for n in out_nodes if n["id"] == picture[0])
            for out in src.get("outputs") or []:
                if out.get("slot_index", 0) == picture[1] or len(src.get("outputs") or []) == 1:
                    out.setdefault("links", []).append(link_base)
                    break
        node_base += len(id_map)
        if hand is not None:
            picture = (id_map[hand[0]], hand[1])
        elif index < len(parts) - 1:
            # No picture from this part. Keeping the earlier part's picture
            # would silently skip this step and feed the one before it forward.
            picture = None
    return {"id": "compiled", "revision": 0, "last_node_id": node_base, "last_link_id": link_base,
            "nodes": out_nodes, "links": out_links, "groups": [], "config": {},
            "extra": {"dd_compiled": [step for step, _ in parts]}, "version": 0.4}


# ---- node-family fill rules --------------------------------------------------------------------------

def qwen_references(api: dict, pictures: int, *, negative: str = "", match_size: bool = False,
                    vision_only: bool = False, size: int | None = None) -> dict:
    """Qwen Image text encoders: references go to the positive only.

    No picture: the separate negative encode is dropped and the sampler reads the main encode's negative
    output; `size` sets the generation size. With pictures: the negative encode keeps text only, and
    `match_size` lets each reference keep its own size (resolution 0)."""
    samplers = by_class(api, "KSampler")
    if len(samplers) != 1:
        return api
    sampler = samplers[0][1]
    main, neg = _link(sampler["inputs"].get("positive")), _link(sampler["inputs"].get("negative"))
    if not main or api.get(main, {}).get("class_type") != "TextEncodeQwenImage21":
        return api
    if not pictures:
        if neg and neg != main:
            _drop(api, {neg})
        for key in [k for k in api[main]["inputs"] if k.startswith("images.")]:
            del api[main]["inputs"][key]
        sampler["inputs"]["negative"] = [main, 1]
        if size:
            api[main]["inputs"]["resolution"] = int(size)
        return api
    if neg and neg in api and neg != main:
        kept = api[neg]["inputs"]
        kept["prompt"] = negative
        kept["negative_prompt"] = negative
        for key in [k for k in kept if k == "vae" or k.startswith("images.")]:
            del kept[key]
        if match_size:
            kept["resolution"] = 0
        sampler["inputs"]["negative"] = [neg, 0]
    if match_size:
        api[main]["inputs"]["resolution"] = 0
    if vision_only:
        api[main]["inputs"].pop("vae", None)
    return api


def hi3d_passes(api: dict, passes: tuple[str, ...], seed: int | None = None) -> dict:
    """Keep only the chosen Hi3D refine passes (titles "Pass <r>", "Sample <r>", "Decode <r>"), in saved order,
    chained from the remesh. The save node then takes the last decode."""
    if not passes:
        raise WorkflowError("pick at least one refine pass")
    stages = {}
    for nid, node in by_class(api, "Hi3DRefineStage"):
        res = str((node.get("_meta") or {}).get("title", "")).split()[-1]
        stages[res] = nid
    unknown = [p for p in passes if p not in stages]
    if unknown:
        raise WorkflowError(f"unknown refine pass {', '.join(unknown)}; this workflow has {', '.join(stages)}")
    order = [r for r in stages if r in passes]
    triples = {}
    for res, stage in stages.items():
        sample = by_title(api, f"Sample {res}")[0]
        decode = by_title(api, f"Decode {res}")[0]
        triples[res] = (stage, sample, decode)
    first_in = api[stages[next(iter(stages))]]["inputs"].get("mesh")
    _drop(api, {nid for r, t in triples.items() if r not in order for nid in t})
    mesh_from = first_in
    for res in order:
        stage, sample, decode = triples[res]
        api[stage]["inputs"]["mesh"] = mesh_from
        if seed is not None:
            api[sample]["inputs"]["seed"] = seed
        mesh_from = [decode, 0]
    for _nid, node in by_class(api, "SaveGLB"):
        node["inputs"]["mesh"] = mesh_from
    return api


def load3d_preview(image_name: str) -> dict:
    """The Load3D viewport value a refiner reads; the saved file keeps a placeholder and the run replaces it."""
    return {"image": image_name, "mask": image_name, "normal": image_name, "recording": "",
            "camera_info": {"position": {"x": 0, "y": 1, "z": 3}, "target": {"x": 0, "y": 1, "z": 0}, "zoom": 1,
                            "cameraType": "perspective", "fov": 35}}


# ---- saving (converter for API graphs and old files) --------------------------------------------------

def _widget_type(value: object) -> str:
    if isinstance(value, bool):
        return "BOOLEAN"
    if isinstance(value, int):
        return "INT"
    if isinstance(value, float):
        return "FLOAT"
    return "STRING" if isinstance(value, str) else "*"


def api_to_ui(ident: str, api: dict, *, titles: dict[str, str] | None = None, dd_inputs: dict[str, dict] | None = None,
              out_types: dict[tuple[str, int], str] | None = None, note: str = "") -> dict:
    """Write an API prompt as a UI-format workflow ComfyUI can open, with dd_widgets so DepthDriver can fill it.

    For turning a graph someone exported (or an old tool built) into a saved file once; the saved file is
    what runs after that. `titles` and `dd_inputs` are keyed by node id."""
    titles, dd_inputs, out_types = titles or {}, dd_inputs or {}, out_types or {}
    present = set(api)
    used: dict[str, int] = {}
    for node in api.values():
        for value in (node.get("inputs") or {}).values():
            if _link(value) in present:
                used[value[0]] = max(used.get(value[0], -1), value[1])
    ui_nodes, links, link_id = [], [], 1
    for order, (raw_id, node) in enumerate(api.items()):
        nid, kind = int(raw_id), node["class_type"]
        ins, names, vals = [], [], []
        for key, value in (node.get("inputs") or {}).items():
            if _link(value) in present:
                typ = out_types.get((api[value[0]]["class_type"], value[1]), "*")
                links.append([link_id, int(value[0]), value[1], nid, len(ins), typ])
                ins.append({"name": key, "type": typ, "link": link_id})
                link_id += 1
                continue
            ins.append({"name": key, "type": _widget_type(value), "link": None, "widget": {"name": key}})
            names.append(key)
            vals.append(value)
            if key in ("seed", "noise_seed") and kind in SEED_CONTROL:
                names.append("_control")
                vals.append("fixed")
        outs = []
        for slot in range(used.get(raw_id, -1) + 1):
            typ = out_types.get((kind, slot), "*")
            outs.append({"name": typ, "type": typ, "slot_index": slot,
                         "links": [row[0] for row in links if row[1] == nid and row[2] == slot]})
        props = {"Node name for S&R": kind, "dd_widgets": names}
        if dd_inputs.get(raw_id):
            props["dd_inputs"] = dd_inputs[raw_id]
        ui_nodes.append({"id": nid, "type": kind, "pos": [40 + (order % 4) * 340, 40 + (order // 4) * 280],
                         "size": [320, 160], "flags": {}, "order": order, "mode": 0, "inputs": ins, "outputs": outs,
                         "properties": props, "widgets_values": vals, "title": titles.get(raw_id, kind)})
    if note:
        ui_nodes.append({"id": 9000, "type": "MarkdownNote", "pos": [40, 40 + (len(api) // 4 + 1) * 280], "size": [640, 180],
                         "flags": {}, "order": len(api), "mode": 0, "inputs": [], "outputs": [],
                         "properties": {"Node name for S&R": "MarkdownNote"}, "widgets_values": [note],
                         "title": "How this workflow runs"})
    return {"id": ident, "revision": 0, "last_node_id": max([9000] + [int(k) for k in api]),
            "last_link_id": max([0] + [r[0] for r in links]), "nodes": ui_nodes, "links": links, "groups": [],
            "config": {}, "extra": {"dd_workflow": ident}, "version": 0.4}


def _types_fit(given: str, taken: str) -> bool:
    """Whether an output type fits an input type: equal, either side the
    wildcard, or sharing a member — an input's type may name a union
    ("FILE_3D_GLB,FILE_3D_GLTF,..."), and any one member fits."""
    if given == "*" or taken == "*":
        return True
    return bool({t.strip() for t in given.split(",")} & {t.strip() for t in taken.split(",")})


def graph_problems(api: dict, core_info: dict | None = None,
                   custom_classes: set | None = None) -> list[str]:
    """What ComfyUI would refuse in a filled API graph, read statically.

    Every node class must be known: a core class in the trimmed snapshot
    (workflows/object_info_core.json, see shipcatalog.core_object_info)
    or a custom class a catalog workflow declares in its node packs.
    Every core node's required inputs must be present, it may hold no
    input the class does not take, and every link must land on a node in
    the graph whose output at that slot has the type the input takes.
    A custom node's own inputs are the pack's business — DepthDriver
    cannot know its definition — so only its links' targets are checked.
    This is the check the smoke fake runs at queue time, so a graph the
    real server would refuse fails in CI instead of on the GPU machine."""
    if core_info is None or custom_classes is None:
        from depthdriver import shipcatalog as catalog

        if core_info is None:
            core_info = catalog.core_object_info()
        if custom_classes is None:
            custom_classes = catalog.all_declared_node_classes()
    out: list[str] = []
    for nid, node in api.items():
        kind = node.get("class_type")
        inputs = node.get("inputs") or {}
        if kind in custom_classes:
            for key, value in inputs.items():
                src = _link(value)
                if src is not None and src not in api:
                    out.append(f"node {nid} ({kind}): input {key} links to node {src}, "
                               f"which is not in the graph")
            continue
        spec = core_info.get(kind)
        if spec is None:
            out.append(f"node {nid}: {kind} is not a core node class in the snapshot, and no "
                       f"catalog workflow declares it in a node pack")
            continue
        required = spec.get("required") or {}
        known = {**required, **(spec.get("optional") or {})}
        for name in required:
            if name not in inputs:
                out.append(f"node {nid} ({kind}) is missing its required input {name}")
        for key, value in inputs.items():
            if key not in known:
                out.append(f"node {nid} ({kind}) has an input {key} the class does not take")
                continue
            src = _link(value)
            if src is None:
                continue
            if src not in api:
                out.append(f"node {nid} ({kind}): input {key} links to node {src}, "
                           f"which is not in the graph")
                continue
            src_kind = api[src].get("class_type")
            src_spec = core_info.get(src_kind)
            if src_spec is None:
                continue  # a custom node's outputs are the pack's business
            outs = src_spec.get("outputs") or []
            slot = value[1]
            if not isinstance(slot, int) or isinstance(slot, bool) or slot >= len(outs):
                out.append(f"node {nid} ({kind}): input {key} links to output {slot} of node "
                           f"{src} ({src_kind}), which has {len(outs)} output(s)")
            elif not _types_fit(outs[slot], known[key]):
                out.append(f"node {nid} ({kind}): input {key} takes {known[key]}, but node "
                           f"{src} ({src_kind}) gives {outs[slot]}")
    return out


def problems(ui: dict, *, expect: list[str] | None = None) -> list[str]:
    """What stops this file from filling: duplicate DD titles, unresolvable widgets, expected inputs missing."""
    bad = []
    titles: dict[str, int] = {}
    for node in ui.get("nodes") or []:
        name = _dd_name(_title(node))
        if name:
            titles[name] = titles.get(name, 0) + 1
        if node.get("type") in SKIP_TYPES:
            continue
        try:
            names = widget_names(node)
            for name, targets in _targets(node).items():
                _resolve(node, name, targets, names)
        except WorkflowError as exc:
            bad.append(str(exc))
    bad += [f"DD:{n} is the title of {c} nodes; use properties.dd_inputs for the extra ones" for n, c in titles.items() if c > 1]
    have = set(inputs(ui))
    bad += [f"missing input {name}" for name in expect or [] if name not in have and not name.endswith("..")]
    return bad
