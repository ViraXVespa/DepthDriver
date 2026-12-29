"""The judge identity: which judge reads a case's result, and which
version of that judge.

A case's fingerprint covers what the case is made of — its workflow,
its definition, its fixtures — but a verdict is a fact about two
things: the run, and the judge that read it. Until now the fingerprint
carried only the judge's name (its key), so when judge code changed —
issue #717's founding example is #688, which fixed the chest yardstick
in the proportion measure — the verdicts the old judge had given kept
standing as covered passes, and flags parked on those cases could
never clear by re-run: the watcher owes only missing, stale and
failed, and the cases read covered.

So the fingerprint's judge part is now an identity: the judge's key,
a hash of the code that produces its verdicts, and — for the cases
the VL review reads — a hash of the review's identity (the review
workflow and model, and the contract the review is asked and parsed
under, including the pictures the media module makes of non-picture
results). A judge change changes the identity, the identity changes
the fingerprint, and the case reads stale through the ordinary
machinery — owed a re-run under the judge as it now stands, no new
staleness concept anywhere.

The code hash is a source closure, not a version number a person must
remember to bump (a hand-bumped version is exactly the step a judge
fix forgets). Starting from the verdict function for the case's judge
key — plus, where a verdict is gated by measure code outside
verdicts.py, that code's entry points — the closure follows every
DepthDriver function and module constant the verdict path reaches:
the judge function itself, the helpers it calls, the measure modules
it delegates to (the proportion measure, the mesh checker, the
animation QA), and the thresholds it reads. What a judge does not
reach is not in its identity: a fix to the strip judge does not stale
the audio cases, and a proportion fix stales exactly the cases the
proportion measure reads — the body, smooth and check cases among
them. The sources are hashed, never executed, so derivation stays a
pure read, the same posture as the rest of case derivation.

The closure stops at the package boundary: third-party code and the
values it holds (an optional dependency's constants, the platform
string) are facts about the machine the derivation runs on, not
about the checkout, and an identity that moved with the machine
would read the same verdict covered on one machine and stale on
another. Whether an optional dependency happens to be installed —
OpenCV is the case that proved the point, present on the CI runners
and absent from the repo venv — never moves an identity.
"""
from __future__ import annotations

import ast
import hashlib
import importlib
import inspect
import json
import textwrap
import types

_PKG = "depthdriver"
_PLAIN = (type(None), bool, int, float, str, bytes, tuple, list, dict, set, frozenset)


def _hash(payload: object) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]


def _stable(value: object) -> str:
    """A constant's stable text: JSON where it can, repr where it must,
    and a hash of the text when the value is too large to carry whole
    (a gate table is evidence; a fixture-sized table is ballast). A
    set is rendered from its elements' stable texts, sorted: a set's
    own repr is ordered by hash, which is randomised per process, so
    a set constant recorded by repr would give the same checkout a
    different identity in every process that derived it — the driver
    closure was the first to reach one (comfy.workflows' node-type
    sets, issue #1754)."""
    if isinstance(value, (set, frozenset)):
        return "{" + ", ".join(sorted(_stable(v) for v in value)) + "}"
    try:
        text = json.dumps(value, sort_keys=True, default=str)
    except (TypeError, ValueError):
        text = repr(value)
    if len(text) > 8192:
        return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    return text


class _Closure:
    """The source units a set of root functions reaches: each function's
    source, each DepthDriver class's source, and each module constant
    read along the way — keyed by dotted name, so the collection is
    stable across processes and machines running the same checkout.
    Each function's subtree is collected once and memoised, so the
    judges that share helpers (most of them compose the picture judge)
    do not re-walk them per judge.

    `blocked` names units the walk stops at (issue #2601): reaching
    a blocked function records nothing and does not descend, so a
    caller can carve a named subtree out of a closure — the driver
    identity cuts its exercised legs out of its core this way. The
    judge closures pass no blocked set and walk exactly as before."""

    def __init__(self, pkg: str = _PKG,
                 blocked: frozenset[tuple[str, str]] = frozenset()) -> None:
        self.units: dict[str, str] = {}
        self._subtrees: dict[tuple[str, str], frozenset] = {}
        self._active: set[tuple[str, str]] = set()
        self._blocked = blocked
        self._pkg = pkg

    # -- recording ------------------------------------------------------

    def _record(self, key: str, text: str) -> None:
        if key not in self.units:
            self.units[key] = text

    def add_constant(self, key: str, value: object) -> frozenset:
        if isinstance(value, _PLAIN):
            self._record(key, _stable(value))
            return frozenset({key})
        return frozenset()

    def add_class(self, cls: type) -> frozenset:
        key = (cls.__module__, cls.__qualname__)
        dotted = f"{key[0]}.{key[1]}"
        if dotted not in self.units:
            try:
                self._record(dotted, textwrap.dedent(inspect.getsource(cls)))
            except (OSError, TypeError) as exc:
                self._record(dotted, f"<source unavailable: {exc}>")
        return frozenset({dotted})

    def add_function(self, fn: types.FunctionType) -> frozenset:
        """One function's subtree: its own unit plus everything its
        verdict path reaches. A function met again while its own
        subtree is still being collected (a cycle) contributes just
        its own unit — the outer collection is already gathering
        everything the cycle reaches."""
        key = (fn.__module__, fn.__qualname__)
        if key in self._blocked:
            return frozenset()
        if key in self._subtrees:
            return self._subtrees[key]
        dotted = f"{key[0]}.{key[1]}"
        if key in self._active:
            return frozenset({dotted})
        self._active.add(key)
        try:
            source = textwrap.dedent(inspect.getsource(fn))
        except (OSError, TypeError) as exc:
            self._record(dotted, f"<source unavailable: {exc}>")
            self._active.discard(key)
            self._subtrees[key] = frozenset({dotted})
            return self._subtrees[key]
        self._record(dotted, source)
        found = {dotted}
        try:
            tree = ast.parse(source)
        except SyntaxError:
            tree = None
        if tree is not None:
            # One walk, three buckets: the names, the attribute chains,
            # and the import statements the environment is built from.
            names: list[ast.Name] = []
            chains: list[ast.Attribute] = []
            imports: list = []
            for node in ast.walk(tree):
                if isinstance(node, ast.Name):
                    names.append(node)
                elif isinstance(node, ast.Attribute):
                    chains.append(node)
                elif isinstance(node, (ast.Import, ast.ImportFrom)):
                    imports.append(node)
            env = self._env(fn, imports, {n.id for n in names})
            for node in names:
                found |= self._resolve(env.get(node.id), f"{fn.__module__}.{node.id}")
            for node in chains:
                found |= self._resolve_chain(node, env)
        self._active.discard(key)
        self._subtrees[key] = frozenset(found)
        return self._subtrees[key]

    # -- resolution ------------------------------------------------------

    def _env(self, fn: types.FunctionType, imports: list, used: set) -> dict:
        """The names a function's body can reach: its module globals,
        plus the bindings its own import statements make (the judge
        functions import their measures inside the body, in this
        codebase's lazy-import idiom). Only bindings the body actually
        names are resolved — an import sitting in a branch the verdict
        never takes (a ComfyUI client, a run driver) must not be loaded
        just to fingerprint a judge that never reaches it."""
        env = dict(fn.__globals__)
        for node in imports:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    bound = alias.asname or alias.name.split(".")[0]
                    if bound not in used:
                        continue
                    if alias.name.split(".")[0] != self._pkg:
                        # A third-party import is not judge code, and
                        # whether it is installed on this machine must
                        # never move the identity (see _resolve_chain).
                        continue
                    try:
                        env[bound] = importlib.import_module(
                            alias.name if alias.asname else alias.name.split(".")[0])
                    except ImportError:
                        continue
            elif isinstance(node, ast.ImportFrom):
                wanted = [a for a in node.names
                          if a.name != "*" and (a.asname or a.name) in used]
                if not wanted:
                    continue
                module = self._import_from(fn, node)
                if module is None or not module.__name__.startswith(self._pkg):
                    continue
                for alias in wanted:
                    obj = getattr(module, alias.name, None)
                    if obj is None:
                        # `from pkg import submodule`, where the package
                        # itself has not imported the submodule yet.
                        try:
                            obj = importlib.import_module(f"{module.__name__}.{alias.name}")
                        except ImportError:
                            obj = None
                    if obj is not None:
                        env[alias.asname or alias.name] = obj
        return env

    @staticmethod
    def _import_from(fn: types.FunctionType, node: ast.ImportFrom) -> types.ModuleType | None:
        try:
            if node.level:
                # level 1 is the function's own package; each further
                # level climbs one more.
                parts = fn.__module__.split(".")[:-1]
                if node.level > 1:
                    parts = parts[: -(node.level - 1)] if node.level - 1 <= len(parts) else []
                base = ".".join(parts)
                name = f"{base}.{node.module}" if node.module else base
                return importlib.import_module(name)
            return importlib.import_module(node.module or "")
        except ImportError:
            return None

    def _resolve(self, obj: object, key: str) -> frozenset:
        """Classify one resolved name: a DepthDriver function is followed,
        a DepthDriver class is recorded, a plain constant is recorded,
        anything else (a module, a third-party callable, an instance)
        is not judge code and stops here."""
        if obj is None or isinstance(obj, types.ModuleType):
            return frozenset()
        if isinstance(obj, types.FunctionType):
            if (obj.__module__ or "").startswith(self._pkg):
                return self.add_function(obj)
            return frozenset()
        if isinstance(obj, type):
            if (obj.__module__ or "").startswith(self._pkg):
                return self.add_class(obj)
            return frozenset()
        return self.add_constant(key, obj)

    def _resolve_chain(self, node: ast.Attribute, env: dict) -> frozenset:
        """An attribute chain (glb.check, tile.seam_score, …): walk it
        from its base name, following modules to the member they name.
        Only modules, classes and functions are stepped through — an
        attribute read on a value a function holds (a picture, a path)
        is not judge code and is never touched."""
        attrs: list[str] = []
        cur: ast.expr = node
        while isinstance(cur, ast.Attribute):
            attrs.append(cur.attr)
            cur = cur.value
        if not isinstance(cur, ast.Name):
            return frozenset()
        obj = env.get(cur.id)
        if obj is None:
            return frozenset()
        found: set[str] = set()
        path = cur.id
        for attr in reversed(attrs):
            if isinstance(obj, types.ModuleType):
                if not obj.__name__.startswith(self._pkg):
                    # The chain leaves DepthDriver's own code here —
                    # into a third-party module (cv2's constants, PIL's,
                    # sys.platform). What it holds is a fact about the
                    # machine the derivation happens to run on, not
                    # about the checkout, and an identity that moves
                    # with the machine would read the same verdict
                    # covered on one machine and stale on another.
                    # Third-party code contributes nothing.
                    return frozenset(found)
                path = f"{obj.__name__}.{attr}"
                obj = getattr(obj, attr, None)
            elif isinstance(obj, type) or isinstance(obj, types.FunctionType):
                path = f"{path}.{attr}"
                obj = getattr(obj, attr, None)
            else:
                return frozenset(found)
            if obj is None:
                return frozenset(found)
            if isinstance(obj, types.FunctionType):
                if (obj.__module__ or "").startswith(self._pkg):
                    found |= self.add_function(obj)
                return frozenset(found)
            if isinstance(obj, type):
                if (obj.__module__ or "").startswith(self._pkg):
                    found |= self.add_class(obj)
                # a class's members may still be constants worth naming
                continue
            if not isinstance(obj, types.ModuleType):
                found |= self.add_constant(path, obj)
                return frozenset(found)
        return frozenset(found)


# One closure for the whole process: the judges' subtrees overlap
# heavily, and the units are facts about the checkout, which does not
# change under a running process.
_CLOSURE = _Closure()


def _closure(roots: list) -> dict[str, str]:
    keys: set[str] = set()
    for root in roots:
        keys |= _CLOSURE.add_function(root)
    return {key: _CLOSURE.units[key] for key in sorted(keys)}


# ---- the machine judges ---------------------------------------------------

def _verdict_fns() -> dict:
    """The judge keyspace: every judge key this module knows, mapped to
    the verdicts function that produces its verdicts. This map is the
    registry of record for judge keys — a key with no entry here is a
    judge judgeid does not know, and derivation refuses it. (It replaced
    a hand-kept partial registry in verdicts.py that docstrings cited as
    the keyspace while it drifted behind the live keys, issue #1337.)"""
    from depthdriver.smoke import verdicts
    from depthdriver.smoke.matte import judge_matte

    return {"matte": judge_matte, "picture": verdicts.judge_picture, "tile": verdicts.judge_tile,
            "card": verdicts.judge_card, "figure": verdicts.judge_figure,
            "guide": verdicts.judge_guide,
            "denoise": verdicts.judge_denoise, "inpaint": verdicts.judge_inpaint,
            "wangmask": verdicts.judge_wangmask, "anim": verdicts.judge_anim,
            "frames": verdicts.judge_frames,
            "mesh": verdicts.judge_mesh, "mask": verdicts.judge_mask,
            "depth": verdicts.judge_depth,
            "pose": verdicts.judge_pose,
            "cutout": verdicts.judge_cutout, "overlay": verdicts.judge_overlay,
            "contents": verdicts.judge_declared_contents,
            "audio": verdicts.judge_audio, "review": verdicts.judge_review,
            "check": verdicts.judge_check, "correct": verdicts.judge_correct,
            "preview": verdicts.judge_preview, "mesh-check": verdicts.judge_mesh_check,
            "report": verdicts.judge_report, "tune": verdicts.judge_tune,
            "reviewed": verdicts.judge_reviewed, "describe": verdicts.judge_describe,
            "export": verdicts.judge_export, "wang": verdicts.judge_picture,
            "downsheet": verdicts.judge_sheet, "sheet": verdicts.judge_sheet,
            "pixel": verdicts.judge_pixel,
            "frame": verdicts.judge_frame, "majority": verdicts.judge_majority,
            "palette": verdicts.judge_palette, "unfake": verdicts.judge_unfake,
            "lone": verdicts.judge_lone, "outline": verdicts.judge_outline,
            "shades": verdicts.judge_shades, "normal": verdicts.judge_normal,
            "material": verdicts.judge_material, "grid": verdicts.judge_grid,
            "op": verdicts.judge_op,
            "dataset": verdicts.judge_dataset}


def known_judges() -> tuple[str, ...]:
    """Every judge key judgeid knows: the machine judges of
    `_verdict_fns`, plus "video" — existence only, unjudged by design,
    its identity its key alone."""
    return tuple(_verdict_fns()) + ("video",)


# The colour-presence axis, named once: the picture-family judges run
# judge_picture's grayscale floor unless the case itself declares no
# colour (a line-art guide, a mask-shaped still), and cases.proof_division
# drops exactly this axis for those cases — it must be able to name it.
COLOUR_AXIS = "it carries colour, not grayscale"

# What each judge's checks actually certify, in plain axis phrases —
# the machine side of a case's division of proof (issue #1069). The
# verdicts declare their own limits the other way, in the *_NOT_PROVEN
# lists in verdicts.py; this table is the positive half of the same
# honesty, written from the checks each judge runs (the measurements
# it records and the problems it can raise), never from what its cases
# wish it measured. A sanity-only judge's entry claims no content
# axis: judge_picture certifies that a sane picture exists, and the
# object, colour, count and setting the scenario names rest on the VL
# review or on nothing — cases.proof_division does that routing. A
# judge key with no entry here is a declaration missing, and
# certifies() refuses it the way derivation refuses an unknown judge.
_CERTIFIES = {
    "picture": ["the picture exists and decodes",
                "its size is the size the case asked for",
                "it is not blank", "it is not one flat colour", COLOUR_AXIS],
    "wang": ["the picture exists and decodes",
             "its size is the size the case asked for",
             "it is not blank", "it is not one flat colour", COLOUR_AXIS],
    "cutout": ["the stack exists and decodes",
               "it is not blank", "it is not one flat colour", COLOUR_AXIS,
               "every part the case declared stands in the rig with a "
               "layer of its own, and no part's layer is a sliver — each "
               "clears the driver's own all-but-missed line",
               "the stack covers the source picture the rig cut, at the "
               "coverage line"],
    "overlay": ["the picture exists and decodes",
                "it is not blank", "it is not one flat colour", COLOUR_AXIS,
                "the first facing sits where the overlay action recorded "
                "placing it, read against its silhouette at the guide "
                "checker's lines",
                "every facing sits at the seat the case declared for it, "
                "at the guide checker's lines",
                "the four facings read as the same object seated the same "
                "way, at the guide checker's lines"],
    "contents": ["the picture exists and decodes",
                 "its size is the size the case asked for",
                 "it is not blank", "it is not one flat colour", COLOUR_AXIS,
                 "the picture carries as many contents as the case "
                 "declares",
                 "its contents are the declared colour-and-shape pairs, "
                 "and no others",
                 "every declared shape stands filled",
                 "on the variant action's card, each region's centre "
                 "reads the colour the case expects, the changed region "
                 "the named change"],
    "tile": ["the tile exists and decodes",
             "its size is the size the case asked for",
             "it is not blank", "it is not one flat colour", COLOUR_AXIS,
             "its seams blend within the measured cap",
             "its edges wrap, so the tile repeats"],
    "guide": ["the redraw exists and decodes",
              "it is not blank", "it is not one flat colour", COLOUR_AXIS,
              "the figure's overlap with the guide and its centre sit "
              "inside the gates"],
    "card": ["the card exists and decodes",
             "it is not blank", "it is not one flat colour", COLOUR_AXIS,
             "its portrait region holds the keyed figure",
             "each shape's centre reads the colour the card declares",
             "the name line carries the subject's own name and no other"],
    "figure": ["the picture exists and decodes",
               "it is not blank", "it is not one flat colour", COLOUR_AXIS,
               "the figure's height is the declared share of the frame",
               "its proportions, placement and arm arrangement sit inside "
               "the gates read against the reference figure",
               "a substantial share of the figure reads in the declared colour"],
    "matte": ["the mask exists and decodes",
              "the mask covers the whole figure and none of the ground"],
    "mask": ["the mask exists and decodes",
             "the share of the picture it claims sits inside the declared band",
             "the mask sits on the part the case named — the share of it "
             "inside that part's known region, and the share of the region "
             "it covers, sit inside the gates"],
    "pose": ["the map exists and decodes",
             "the ground is black",
             "a colored skeleton covers a small share of the map"],
    "depth": ["the map exists and decodes",
              "its size is the size of the picture it was made from",
              "it is not flat — its values span more than the declared line",
              "the fed picture's figure reads nearer than its ground by "
              "more than the declared margin, near reading bright"],
    "inpaint": ["the repaint exists and decodes",
                "its size is the size the case asked for",
                "it is not blank", "it is not one flat colour", COLOUR_AXIS,
                "nothing outside the mask changed",
                "the masked region was replaced, and its fill reads as the "
                "covered region's own ground colour"],
    "wangmask": ["the blend exists and decodes",
                 "its size is the size the case asked for",
                 "it is not blank", "it is not one flat colour", COLOUR_AXIS,
                 "each material landed on its own side of the mask, read in "
                 "the fixtures' colour families"],
    "sheet": ["the sheet exists and decodes",
              "it is not blank", "it is not one flat colour", COLOUR_AXIS,
              "it carries the grid of frames the case asked for",
              "no cell is blank and no two cells are the same frame",
              "its colours sit inside the declared palette where one "
              "is declared"],
    "downsheet": ["the sheet exists and decodes",
                  "it is not blank", "it is not one flat colour", COLOUR_AXIS,
                  "it carries the grid of frames the case asked for",
                  "no cell is blank and no two cells are the same frame",
                  "its colours sit inside the declared palette where one "
                  "is declared"],
    "anim": ["the strip exists and decodes",
             "it is not blank", "it is not one flat colour", COLOUR_AXIS,
             "every frame still holds the figure",
             "the figure's accent colour survives across the frames",
             "the step between frames sits inside the declared band"],
    "frames": ["the strip exists and decodes",
               "it is not blank", "it is not one flat colour", COLOUR_AXIS,
               "it slices into the frames the case asked for, and every "
               "frame holds a figure",
               "every frame's figure keeps the guide it was conditioned "
               "on — its silhouette overlap, box agreement and centre sit "
               "inside the guide checker's gates, frame by frame"],
    "mesh": ["the mesh file exists and parses",
             "its size matches the dimensions the case declared",
             "its faces are clean — no non-manifold edges, no degenerate "
             "or self-intersecting faces",
             "where the case asks for one body, the triangles form one "
             "connected piece"],
    "review": ["the review answered the checklist it was asked",
               "its verdict agrees with its own record — the checks it "
               "names as failed are the ones that failed"],
    "audio": ["the sound exists and decodes",
              "it runs at least the declared minimum length",
              "it sounds through most of its length — not silence",
              "it is not one unvarying tone"],
    "denoise": ["the cleaned picture exists and decodes",
                "it is not blank", "it is not one flat colour", COLOUR_AXIS,
                "the measured noise in the flat areas fell"],
    "pixel": ["the result exists and decodes",
              "it keeps the source's size",
              "it is not blank", "it is not one flat colour", COLOUR_AXIS,
              "every colour in it is in the finish's clean set drawn "
              "from the source"],
    "majority": ["the result keeps the source's size",
                 "no colour appears that was not in the source, and a "
                 "colour in no block's majority is gone"],
    "palette": ["every colour in the output is one of the palette's"],
    "unfake": ["the fake's grid was found",
               "the output is at the true size the grid gives"],
    "lone": ["the planted strays were repainted and none is left in "
             "the output", "the pixel the cleanup must keep was kept",
             "the cleaned count is exact"],
    "outline": ["the ring was drawn in the derived outline colour",
                "the body's own colours were not repainted"],
    "shades": ["each colour stepped to another colour already in the "
               "picture — none invented"],
    "normal": ["the flat areas' interiors carry the flat normal",
               "the alpha survived", "the edges slope"],
    "material": ["the set is complete — height, roughness, emissive and "
                 "the lit preview",
                 "the maps match the picture's size and alpha",
                 "each map holds the picture's flat areas flat",
                 "the preview is lit"],
    "frame": ["the picture sits centred on the canvas at canvas size",
              "the subject's share of the frame is the declared share"],
    "correct": ["the missed check's fix reached the workflow's prompt "
                "and negative"],
    "preview": ["the preview sheet exists and decodes",
                "it is not blank", "it is not one flat colour", COLOUR_AXIS,
                "the two panels sit in the sheet's shape for the pair "
                "the run named, and both panel centres hold picture"],
    "grid": ["the layout answers the transformation the case declared, "
             "cell for cell"],
    "op": ["the op's outcome answers the case's planted material — the "
           "returned pictures pixel for pixel, the returned facts fact "
           "for fact"],
    "dataset": ["the export's accounting — the approved picture went in, "
                "what was left out is named with a reason, and the "
                "manifest is the dataset schema"],
    "check": ["the picture's measured proportions are the ones the check "
              "reported", "the picture passes the gates the case declared, "
              "on the judge's own reading"],
    "mesh-check": ["the check's numbers are recorded — vertices, largest "
                   "piece's share, piece count",
                   "the numbers agree with the pass they rode in on"],
    "report": ["the report answers the probe — its status agrees with its "
               "own rigger facts",
               "the build leg names a state the rig action can be in, and "
               "a claimed build carries its measurements"],
    "tune": ["the tune loop's report ends in the pass its ok claims, with "
             "its turns on record"],
    "reviewed": ["the review's verdict is the pass its ok claims, with no "
                 "failed check standing against it"],
    "describe": ["a description came back and was stored on the subject's "
                 "record"],
    "export": ["the send wrote the subject's document in the export shape",
               "the areas it names are not empty — no export of nothing"],
    "video": ["the clip exists"],
}


def certifies(judge: str) -> list[str]:
    """The axes one judge's own checks certify, in plain words — the
    machine side of a case's division of proof (issue #1069). Declared
    per judge in _CERTIFIES beside the registry of record, written from
    the checks the judge runs. A key with no declaration is refused,
    the way derivation refuses a judge this module does not know: a
    division that guessed would read as certifying what nobody
    measured, which is the defect the division exists to end."""
    try:
        return list(_CERTIFIES[judge])
    except KeyError:
        raise ValueError(f"no certifies declaration for judge {judge!r}") from None


def _machine_roots(judge: str) -> list | None:
    """The verdict-producing entry points for one judge key: the
    verdicts function the runner dispatches to, plus the measure code
    outside verdicts.py that gates the verdict where there is any.
    None for a judge no machine code reads (video: existence only,
    unjudged by design — its identity is its key alone). A key with no
    entry here is a judge this module does not know, and derivation
    refuses it rather than fingerprinting a judge it cannot name."""
    from depthdriver.drivers import mesh as mesh_driver
    from depthdriver.drivers import proportion
    from depthdriver.drivers import review as review_driver
    from depthdriver.mesh import glb

    verdict_fn = _verdict_fns()
    if judge == "video":
        return None
    if judge not in verdict_fn:
        raise ValueError(
            f"smoke judge {judge!r} has no judge identity: judgeid does not know "
            "the code that produces its verdicts, so a case it judges could not "
            "go stale when that code changes (issue #717). Add its verdict "
            "function — and any measure code that gates it — to judgeid.")
    roots = [verdict_fn[judge]]
    if judge == "mesh":
        # The mesh cases' shape is gated inside the run as well as read
        # after it: the mesh driver's own judge (one-body, the panel
        # verdict, the proportion measures on the GLB) is part of the
        # verdict a body, smooth, edit or mesh case stands on.
        roots.append(mesh_driver.judge)
    elif judge == "check":
        # The check verdict records the handler's measurements; the
        # gate itself is the proportion measure the handler ran.
        roots += [proportion.measure_mask, proportion.measure_image,
                  proportion.check_glb, proportion.panel_verdict,
                  proportion.gates_for, proportion.bound_map]
    elif judge == "mesh-check":
        # The mesh checker's reading the verdict records: the GLB
        # checker's own numbers (pieces, the largest piece's share).
        roots.append(glb.check)
    elif judge in ("tune", "reviewed"):
        # These verdicts rest on the production review's reading — the
        # tune loop ends on it, the reviewed action's pass is it.
        roots.append(review_driver.review_image)
    # The wang judge deliberately carries no extra root: its verdict is
    # the picture judge's reading of the sheet plus the tileset the
    # runner checks for, and nothing else gates it. tile.seam_score
    # stood here until issue #1073 on the claim that the verdict folds
    # in the action's own seam check; the runner's wang branch never
    # calls it, and the score itself reads a lone image as a repeating
    # tile — the wang sheet is an atlas in mask order, whose edges join
    # other tiles, never themselves — so it verdicts "seam" on honest
    # sheets and a gate on it would fail every honest run. The identity
    # now names only the code the verdict stands on.
    return roots


_MACHINE_CACHE: dict[str, dict[str, str]] = {}


def machine_sources(judge: str) -> dict[str, str]:
    """The source units one judge key's identity is made of, by dotted
    name — kept readable so a test (or a person) can see exactly which
    code a case's verdict stands on."""
    if judge not in _MACHINE_CACHE:
        roots = _machine_roots(judge)
        _MACHINE_CACHE[judge] = {} if roots is None else _closure(roots)
    return _MACHINE_CACHE[judge]


def machine_identity(judge: str) -> str:
    """The machine judge's identity for one judge key: a hash of the
    source closure of the code that produces its verdicts."""
    return _hash({"kind": judge, "units": machine_sources(judge)})


# ---- the VL review ----------------------------------------------------------

_REVIEW_CACHE: dict[str, str] | None = None


def _review_workflow_parts() -> list[dict]:
    """The catalog's review workflows, fingerprinted the way a workflow
    case fingerprints its own row: the parts that change what a review
    does or loads — identity, kind, file, inputs, native size and the
    model weight files — with the workflow file's bytes hashed."""
    from depthdriver import shared
    from depthdriver import shipcatalog as catalog

    parts = []
    for row in catalog.workflows():
        if row.get("kind") != "review":
            continue
        part = {k: row.get(k) for k in ("id", "kind", "file", "inputs", "native_px")}
        part["models"] = list((row.get("models") or {}).get("files") or [])
        path = shared("workflows") / row["file"] if row.get("file") else None
        if path is not None and path.is_file():
            part["file_bytes"] = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
        else:
            part["file_bytes"] = "missing"
        parts.append(part)
    return sorted(parts, key=lambda p: str(p.get("id")))


def review_sources() -> dict[str, str]:
    """The source units the review's contract identity is made of: the
    prompt the review is asked with, the reply's parsing, the sheet the
    result is shown on, and the pictures the media module makes of a
    mesh, a video and a sound (what the model sees is part of the
    judge — a waveform drawn on a different scale is a different
    reading, issue #636)."""
    from depthdriver.smoke import media, review

    return _closure([review.assemble_prompt, review.parse_reply,
                     review.summary_verdict, review.build_sheet,
                     review.build_strip_sheet,
                     review.result_panels, media.mesh_views,
                     media.video_frames, media.audio_picture])


def review_identity() -> str:
    """The VL review's identity: the review workflow and model, and the
    contract the review is asked and read under. One identity for every
    reviewed case — the review model is the same for all of them."""
    global _REVIEW_CACHE
    if _REVIEW_CACHE is None:
        _REVIEW_CACHE = {"hash": _hash({"workflows": _review_workflow_parts(),
                                        "units": review_sources()})}
    return _REVIEW_CACHE["hash"]


# ---- the fingerprint part ---------------------------------------------------


def part(judge: str) -> dict:
    """The judge component of a case's fingerprint: which judge reads
    the case, the identity of the code behind its verdict, and — for
    the cases the VL review reads — the review's identity. Cases the
    review never reads carry no review component, so a review change
    stales exactly the reviewed cases."""
    from depthdriver.smoke import review

    return {"kind": judge,
            "code": machine_identity(judge),
            "review": review_identity() if judge in review.REVIEWABLE_JUDGES else None}
