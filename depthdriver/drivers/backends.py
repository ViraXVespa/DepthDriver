"""Execution backends behind the run path (issue #1808): who actually
makes a run's artifacts, behind one route-neutral step contract.

Until this module, the run path's only execution protocol was the
ComfyUI client's — plan, upload the filled graph's files, queue the
graph, wait, save — constructed inside `drivers/run.py` itself, so an
agent's own image/video tools could not stand behind a run without
first becoming a ComfyUI client, and a substituted run left no record
naming the substitution (the blocker census, #2362). The seam: a run
is planned once by the one composer, and a **backend** — resolved from
this module's registry, never constructed ad hoc by a caller —
receives the plan and returns the artifacts it made plus their
provenance. The full design stands in design/generation-backends.md.

The step request (schema ``dd.step-request/1``) is the plan's portable
form: the step, the composed words, the reference pictures with their
role records, the output spec. The step outcome is what a backend
hands back: the saved artifact files, and the provenance the step
record carries — the tool that made them, and the cost when the route
carries one. DepthDriver computes each artifact's sha256 itself at
filing (drivers/execute.py); a backend never reports its own hashes.

Two backends ship:

- ``comfyui`` — the local route: exactly the execution the run path
  always performed, moved behind the contract unchanged.
- ``agent`` — the substituted route: the step request is written into
  a session folder and the backend waits for an answer — the agent
  (or a person; the request is a readable file) generates with its
  own tools and answers with the artifact files, in the session shape
  the tune loop set for its own agent route.

A backend declares the **capabilities** it holds, from the closed
vocabulary below. What a step requires is derived from its plan
(`required_capabilities`); a backend that does not hold a required
capability refuses the run in plain words at planning time — before
anything executes — so an unsatisfiable step is named at setup, never
discovered mid-run. The local route declares every capability (its
workflows are the catalogue's own). The agent route's declaration is
the project's, written at setup in the game's ``[generation]``
section; an agent backend with no declaration holds none, and every
step it is asked to run names the missing declaration.

A backend also declares whether its execution surface takes the
composed **negative** as a parameter of its own
(`negative_parameter`). The local route's workflows do — the negative
fills the graph's negative encode. The agent route's answering
surface takes prompt, images and size, and no negative: a negative
carried to it as its own field was composed, carried, and silently
discarded at the answer step (issue #2891). `negative_delivery` is
the delivery every portable form of the plan passes through: on a
route that takes no negative parameter, the composed negative is
folded into the prompt as its final sentence — the whole list, once,
as exclusions — and a `negative_delivery` record on the request or
packet names the fold; a run whose prompt stands empty has no
carrier for the fold, and the record names the drop instead. A
composed field never stands silently write-only.
"""
from __future__ import annotations

import json
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

# The capability vocabulary (issue #1808, step 1 of its pattern): the
# media tools a route can declare it holds. Closed on purpose — a new
# word is a contract change, not a spelling.
CAPABILITIES = ("text-to-image", "image-edit", "multi-reference",
                "image-to-video", "first-last-frame", "audio")

# What a workflow kind's run makes, in the artifact family's words —
# the same family split the run path's save keys have always used
# (mesh and refine save 3d, audio saves audio, review saves text).
MAKES = {"mesh": "mesh", "refine": "mesh", "audio": "audio",
         "video": "video", "review": "text"}

# The file extensions each artifact family is made of. An agent-route
# answer naming a file outside its step's family is refused in plain
# words: it is not the artifact the step asked for.
MAKES_EXTS = {"pictures": (".png", ".jpg", ".jpeg", ".webp"),
              "video": (".mp4", ".webm", ".mov"),
              "audio": (".wav", ".mp3", ".flac", ".ogg"),
              "mesh": (".glb", ".gltf", ".obj"),
              "text": (".txt", ".md", ".json")}

# The base capability each workflow kind's step requires. Kinds absent
# here ask for no generation capability of their own: a review is a
# judgment the route's own eyes make (the tune loop's agent route is
# the precedent), and a segment's mask is an edit-shaped act on a given
# picture, so it stands under image-edit.
_BASE_CAPABILITY = {"still": "text-to-image", "edit": "image-edit",
                    "multi-ref-still": "text-to-image",
                    "inpaint": "image-edit", "tile": "text-to-image",
                    "wang-tile": "text-to-image", "frames": "text-to-image",
                    "video": "image-to-video", "audio": "audio",
                    "segment": "image-edit"}

REQUEST_SCHEMA = "dd.step-request/1"
ANSWER_FILE = "answer.json"
REQUEST_FILE = "request.json"


class BackendError(ValueError):
    """A backend refused or failed a run, in plain words for the caller."""


class _AnswerUnreadable(BackendError):
    """The answer file stands but cannot be read or parsed yet
    (issue #2717): the shape a file caught mid-write has — zero bytes,
    or partial JSON. The agent backend's wait treats it as not yet
    answered and keeps waiting; it is never the wait's own verdict on
    a finished answer."""


class RefusalError(BackendError):
    """The answering side refused the request (issue #2715): the
    route's own answer to the step, carried as structured state —
    the panel the run was for, the refusal's kind in the route's
    own vocabulary, and the route's own message. A refusal is an
    answer, not a failure of the run machinery: before the refusal
    answer form stood, a refused panel could only surface as a
    wait that timed out or an answer that read malformed, and the
    scene had no state to carry. `record` is the refusal as data,
    the shape a scene's record carries it in."""

    def __init__(self, *, panel: str | None, kind: str, message: str,
                 route: str = "agent") -> None:
        self.panel = panel or None
        self.kind = kind
        self.message = message
        self.route = route
        where = f"panel {panel}" if panel else "the step"
        super().__init__(f"the {route} route refused {where}: "
                         f"{kind} — {message}")

    @property
    def record(self) -> dict:
        return {"panel": self.panel, "route": self.route,
                "refusal": {"kind": self.kind, "message": self.message}}


@dataclass
class Outcome:
    """What a backend hands back from one run: the plan as executed
    (the local route re-plans against its upload names, so its plan is
    the executed one), the artifact files it saved under the run's
    folder, and the provenance the step record carries."""
    plan: object
    saved: list[Path] = field(default_factory=list)
    provenance: dict = field(default_factory=dict)


def makes_for(kind: str) -> str:
    """The artifact family a workflow kind's run makes."""
    return MAKES.get(kind, "pictures")


def required_capabilities(plan) -> list[str]:
    """The capabilities one planned step requires, derived from the
    plan itself: the workflow kind's base capability, multi-reference
    when the run is fed more than one reference picture, and
    first-last-frame when a video run is fed two or more pictures (the
    first and the last are the control the route must hold). In the
    vocabulary's order, so refusal words are stable."""
    kind = plan.workflow["kind"]
    needed: set[str] = set()
    base = _BASE_CAPABILITY.get(kind)
    if base:
        needed.add(base)
    pictures = [p for p in plan.uploads
                if p.suffix.lower() in MAKES_EXTS["pictures"]]
    if kind in ("still", "edit", "multi-ref-still", "inpaint", "tile",
                "wang-tile", "frames") and len(pictures) > 1:
        needed.add("multi-reference")
    if kind == "video" and len(pictures) >= 2:
        needed.add("first-last-frame")
    return [c for c in CAPABILITIES if c in needed]


def negative_delivery(prompt, negative, backend) -> tuple[str, dict | None]:
    """The composed negative's delivery to one route (issue #2891):
    (the prompt as it travels, the delivery record or None).

    A route that takes the negative as a parameter of its own (the
    local route's workflows) receives it as itself, and no record
    stands. A route that takes none — the agent route's answering
    surface is prompt, images and size — receives it folded into the
    prompt as its final sentence, the whole composed list stated once
    as exclusions, and the record names the fold beside the `negative`
    field, which stands as the record of what was composed. A run
    whose prompt stands empty has no carrier for the fold on such a
    route: the negative is not carried, and the record names the drop
    — a field never stands silently write-only."""
    if backend is None or getattr(backend, "negative_parameter", False):
        return prompt, None
    neg = str(negative or "").strip()
    if not neg:
        return prompt, None
    words = str(prompt or "")
    if not words.strip():
        return prompt, {"form": "not carried", "backend": backend.id,
                        "note": (f"the {backend.id} route takes no negative "
                                 f"parameter and this run's prompt stands "
                                 f"empty, so the composed negative has no "
                                 f"carrier on this route: its exclusions are "
                                 f"dropped, and this record is their naming")}
    sentence = f"Exclude: {neg.rstrip('.')}."
    head = words.rstrip()
    sep = " " if head.endswith((".", "!", "?")) else ". "
    return head + sep + sentence, {
        "form": "folded into the prompt", "backend": backend.id,
        "note": (f"the {backend.id} route takes no negative parameter, so "
                 f"the composed negative rides in the prompt as its final "
                 f"sentence; the negative field stands as its record")}


def panel_identity(plan) -> str | None:
    """A plan's panel identity, as the step request carries it: a
    panels step's run names its panel row on the request itself
    (issue #2513), so the answer can name it back and register-back
    can file the artifact against that row. A plan naming no panel
    carries none. The identity is consumed only on the agent route —
    the local route's execution reads the request's subject and type,
    never its panel — so it stands as its own function, the
    fingerprint's agent-request leg (issue #2601)."""
    panel = getattr(plan, "panel", None)
    return panel if panel else None


def request_from_plan(plan, *, type_id: str, step: str, subject: str | None,
                      mesh: Path | None = None, mask: Path | None = None,
                      backend: "Backend | None" = None) -> dict:
    """One planned run as the step request every backend receives: the
    plan's portable parts, declared against its local cargo the way
    the MCP prompt packet declares them (issue #2063). The filled
    ComfyUI graph is the local route's own and never travels.

    `backend` is the route the request is composed for: the composed
    negative passes through `negative_delivery` for it (issue #2891),
    so a route that takes no negative parameter receives the
    exclusions folded into the request's prompt, with the delivery
    named on the request. No backend named: the words stand as
    composed, the caller's own statement to make.

    References are the picture files the run is fed (the plan's
    uploads, in feed order), each enriched with its role record from
    the plan (who chose it, the family and slot it came from) when the
    plan carries one for its file name. A record's further naming
    rides along when it carries it: a panel run's cast reference
    (issue #2512) names the cast subject it was lent for under
    `subject`, and a rule's or association's pick names its `via`."""
    roles: dict[str, dict] = {}
    for entry in plan.refs_used:
        roles.setdefault(Path(str(entry.get("path") or "")).name, entry)
    references = []
    for pic in plan.uploads:
        pic = Path(pic)
        if pic.suffix.lower() not in MAKES_EXTS["pictures"]:
            continue
        role = roles.get(pic.name) or {}
        reference = {"path": str(pic), "name": pic.name,
                     "chose": role.get("chose"),
                     "family": role.get("family"),
                     "slot": role.get("slot")}
        for key in ("via", "subject"):
            if role.get(key):
                reference[key] = role[key]
        references.append(reference)
    used = plan.used or {}
    size = None
    if used.get("width") is not None and used.get("height") is not None:
        size = {"width": int(used["width"]), "height": int(used["height"])}
    prompt_words = plan.sent.get("prompt", plan.composed.get("prompt", ""))
    negative_words = plan.sent.get("negative", plan.composed.get("negative", ""))
    prompt_words, delivery = negative_delivery(prompt_words, negative_words,
                                               backend)
    request = {"schema": REQUEST_SCHEMA,
               "subject": subject, "type": type_id, "step": step,
               "kind": plan.workflow["kind"], "workflow": plan.workflow["id"],
               "prompt": prompt_words,
               "negative": negative_words,
               "references": references,
               "size": size,
               "seed": used.get("seed"),
               "seconds": used.get("seconds"),
               "makes": makes_for(plan.workflow["kind"]),
               "settings": {k: v for k, v in used.items() if k != "seed"},
               "warnings": list(plan.warnings)}
    if delivery:
        request["negative_delivery"] = delivery
    if plan.composed.get("scoped"):
        request["scoped"] = plan.composed["scoped"]
    if getattr(plan, "look", None):
        # The look record the run was planned under (issue #1816): the
        # track, the camera profile, the pack, the palette and the
        # reference pictures, so an agent-route run is asked for under
        # the same declared look a local run composes from.
        request["look"] = plan.look
    panel = panel_identity(plan)
    if panel is not None:
        request["panel"] = panel
    if mesh is not None:
        request["mesh"] = str(mesh)
    if mask is not None:
        request["mask"] = str(mask)
    return request


class Backend:
    """One execution route. `capabilities` is the frozenset the route
    declares it holds, or None for a route that satisfies every step
    by construction (the local route: its workflows are the
    catalogue's own). `negative_parameter` declares whether the
    route's execution surface takes the composed negative as a
    parameter of its own (issue #2891): a route that has not declared
    it is treated as taking none, so its requests and packets carry
    the negative folded and named, never silently dropped."""

    id = ""
    label = ""
    capabilities: frozenset | None = frozenset()
    negative_parameter = False

    def missing(self, plan) -> list[str]:
        """The capabilities this step requires that the route does not
        hold — the planning-time check, empty when the step can run."""
        if self.capabilities is None:
            return []
        return [c for c in required_capabilities(plan)
                if c not in self.capabilities]

    def refusal(self, plan, missing: list[str]) -> str:
        """Why this step cannot run on this route, in plain words."""
        return (f"this step needs {', '.join(missing)}, and the {self.id} route "
                f"does not hold {'it' if len(missing) == 1 else 'them'} — "
                f"declare the capability where the route is set up, or run the "
                f"step on a route that holds it")

    def execute(self, game, plan, *, kind: str, dest: Path | None,
                timeout: float, cancelled, replan, emit,
                session_dir: Path | None, request: dict) -> Outcome:
        raise NotImplementedError


class ComfyBackend(Backend):
    """The local route: a saved ComfyUI workflow, executed exactly as
    the run path always executed it — upload the plan's files, queue
    the filled graph, wait, save the outputs under the run's folder.
    `client` is the caller's own ComfyUI client when it holds one (the
    studio passes its); otherwise the host's is constructed here, as
    the run path constructed it."""

    id = "comfyui"
    label = "ComfyUI (the local route)"
    capabilities = None
    negative_parameter = True

    def __init__(self, client=None) -> None:
        self.client = client

    def execute(self, game, plan, *, kind: str, dest: Path | None,
                timeout: float, cancelled, replan, emit,
                session_dir: Path | None, request: dict) -> Outcome:
        from depthdriver import telemetry
        from depthdriver.comfy import workflows as W

        client = self.client
        if client is None:
            from depthdriver.comfy.client import Client
            from depthdriver.config.host import load_host
            client = Client.from_host(load_host(), game.wip)
        # Every real run funnels through here (studio jobs, CLI runs,
        # tune edits, mesh builds, smoke workflow cases), so this is
        # the one place a model_run report is measured. A passthrough
        # when telemetry is off.
        with telemetry.measure_run(client, model=str(plan.workflow.get("id") or ""),
                                   kind=kind) as outcome:
            names = {p: client.upload(p) for p in plan.uploads}
            p = replan(names)
            item = client.wait(client.queue(W.strip_meta(p.api)), timeout,
                               cancelled=cancelled)
            leaf = f"{request.get('subject') or request.get('type')}-{request.get('step')}"
            folder = dest or (game.wip / "gen" / leaf)
            keys = {"mesh": ("3d",), "refine": ("3d",), "audio": ("audio",),
                    "review": ("text", "images")}.get(p.workflow["kind"], ("images",))
            try:
                saved = client.save_all(item, folder, keys)
            except Exception as exc:
                # A cached answer can name an output the earlier run already
                # cleared. Forget that prompt and run the graph again, once.
                if "404" not in str(exc) or not hasattr(client, "drop_history"):
                    raise
                prompt = item.get("prompt")
                prompt_id = str(prompt[1]) if isinstance(prompt, list) and len(prompt) > 1 else ""
                if not prompt_id:
                    raise
                client.drop_history(prompt_id)
                # History alone does not clear ComfyUI's node cache. The
                # cached SaveImage names the file the earlier run deleted,
                # so the retry changes the save prefix and writes a new file.
                retry = W.strip_meta(p.api)
                for node in retry.values():
                    if isinstance(node, dict) and node.get("class_type") == "SaveImage":
                        inputs = node.setdefault("inputs", {})
                        prefix = str(inputs.get("filename_prefix") or "dd/retry")
                        inputs["filename_prefix"] = f"{prefix}-again"
                item = client.wait(client.queue(retry), timeout, cancelled=cancelled)
                saved = client.save_all(item, folder, keys)
            # The run's close (issue #2916): the fetch above harvested
            # the run's outputs to its folder; what the server's
            # output folder still holds of this run is residue, and
            # the run clears it itself, here — the one funnel every
            # generation run passes through. The account rides the
            # provenance into the run's record.
            outputs = _outputs_account(client, item)
            if not saved and p.workflow["kind"] == "review":
                p.dest = folder
                outcome["ok"] = True
                return Outcome(plan=p, saved=[], provenance={"tool": "comfyui",
                                                             "outputs": outputs})
            if not saved:
                from depthdriver.comfy.client import ComfyError
                raise ComfyError("ComfyUI finished but saved nothing")
            p.dest = saved[0]
            outcome["ok"] = True
            return Outcome(plan=p, saved=list(saved),
                           provenance={"tool": "comfyui", "outputs": outputs})


class AgentBackend(Backend):
    """The substituted route: the step request is written into a
    session folder, and the backend waits for the answer — the agent
    generates with its own tools and answers with the artifact files
    it made (see `write_answer`). The answered artifacts are copied
    into the run's folder, so a substituted run's outputs live where
    every run's outputs live.

    The declaration is the project's: `tool` names the tool written
    into step records (an answer may name its own, which wins — the
    record names the tool actually used), and `capabilities` is the
    declared set from the game's `[generation]` section — empty when
    the project declared none, in which case every step names the
    missing declaration at planning time."""

    id = "agent"
    label = "the agent's own tools (the substituted route)"

    def __init__(self, *, tool: str | None = None,
                 capabilities=(), session_root: Path | None = None) -> None:
        self.tool = tool
        self.capabilities = frozenset(capabilities)
        self.session_root = session_root

    def refusal(self, plan, missing: list[str]) -> str:
        if not self.capabilities:
            return (f"this step needs {', '.join(missing)}, and this game declares "
                    f"no agent-route capabilities — declare what the agent's tools "
                    f"hold in the game's [generation] section at setup, or run the "
                    f"step on the local route")
        return (f"this step needs {', '.join(missing)}, and the agent route this "
                f"game declares does not hold {'it' if len(missing) == 1 else 'them'} "
                f"(it declares: {', '.join(sorted(self.capabilities))}) — extend the "
                f"declaration in the game's [generation] section if the tools have "
                f"grown, or run the step on a route that holds it")

    def execute(self, game, plan, *, kind: str, dest: Path | None,
                timeout: float, cancelled, replan, emit,
                session_dir: Path | None, request: dict) -> Outcome:
        from depthdriver.comfy.client import ComfyCancelled

        session = session_dir or (
            (self.session_root or (game.wip / "agent-runs"))
            / f"{plan.workflow['kind']}-{int(time.time())}")
        session.mkdir(parents=True, exist_ok=True)
        request = dict(request)
        panel_words = (
            f" This run makes panel {request['panel']}: name it back in "
            f"the answer (\"panel\": \"{request['panel']}\") so the "
            "artifact is filed against that panel row."
            if request.get("panel") else "")
        request["answer"] = (
            "Generate the artifact this request names with your own tools, "
            "then answer: write answer.json in this folder — "
            "{\"artifacts\": [{\"file\": \"<path of each file you made>\"}], "
            "\"tool\": \"<the tool you used>\", \"cost\": \"<what it cost, when "
            "your route carries a cost>\"} — or answer through DepthDriver "
            "(dd run-answer, the MCP generate_answer). DepthDriver files the "
            "artifacts and writes the step record itself." + panel_words)
        delivery = request.get("negative_delivery") or {}
        if delivery.get("form") == "folded into the prompt":
            request["answer"] += (
                " The prompt's final sentence (Exclude: …) is the run's "
                "composed negative, folded in because your generation "
                "surface takes no negative parameter; the request's "
                "negative field stands as its record.")
        elif delivery.get("form") == "not carried":
            request["answer"] += (
                " The request's composed negative could not be carried: "
                "your surface takes no negative parameter and the prompt "
                "stands empty — the drop stands named in the request's "
                "negative_delivery record.")
        request["answer"] += (
            " If your tools refuse the request — a safety check or any "
            "refusal on your side — answer the refusal instead: write "
            "answer.json as {\"refused\": {\"kind\": \"<the refusal's "
            "error kind, in your route's own vocabulary>\", \"message\": "
            "\"<the refusal's own message>\"}} (or dd run-answer "
            "--refuse, the MCP generate_answer's refusal). A refusal "
            "answered stands as the step's answer, not as its failure.")
        _write_json(session / REQUEST_FILE, request)
        if emit is not None:
            emit("request", f"the {self.id} route waits on the agent's tools",
                 request=request, session=str(session))
        answer_path = session / ANSWER_FILE
        deadline = time.time() + timeout
        answer = None
        unreadable: _AnswerUnreadable | None = None
        while answer is None:
            if answer_path.is_file():
                try:
                    answer = _read_answer(answer_path, request)
                except _AnswerUnreadable as exc:
                    # The file stands but does not parse yet — a write
                    # caught mid-flight (issue #2717). Not an answer:
                    # the wait goes on, the way it waits on a missing
                    # file, and the read is tried again.
                    unreadable = exc
            if answer is not None:
                break
            if cancelled is not None and cancelled():
                raise ComfyCancelled("the run was cancelled while the agent "
                                     "route waited for its answer")
            if time.time() >= deadline:
                if unreadable is not None:
                    raise unreadable
                raise BackendError(
                    f"the agent route waited {timeout:g} seconds and no answer "
                    f"landed in {session} — the request stands there "
                    f"({REQUEST_FILE}); answer it, or run the step on the "
                    f"local route")
            time.sleep(0.2)
        if answer.get("refused"):
            # A refusal is the route's answer (issue #2715): it ends
            # the run as structured state the caller can carry — the
            # panel, the kind, the route's own message — never as a
            # timeout or a malformed answer.
            refused = answer["refused"]
            raise RefusalError(panel=answer.get("panel") or request.get("panel"),
                               kind=refused["kind"], message=refused["message"],
                               route=self.id)
        if answer.get("panel"):
            # The answer's panel (validated against the request's in
            # _read_answer) rides the plan into the step record, so
            # register-back files the artifact against that panel row.
            plan.panel = str(answer["panel"])
        leaf = f"{request.get('subject') or request.get('type')}-{request.get('step')}"
        folder = dest or (game.wip / "gen" / leaf)
        folder.mkdir(parents=True, exist_ok=True)
        saved: list[Path] = []
        for row in answer["artifacts"]:
            src = Path(row["file"])
            target = folder / src.name
            if target.is_file() and _same_bytes(target, src):
                saved.append(target)
                continue
            if target.exists():
                # A filing never overwrites a standing file (issue
                # #3251): the renamed form is the answer's own name
                # when it stands free or already holds these bytes —
                # and when both names stand taken by other takes'
                # bytes, the filing refuses, naming the collision,
                # rather than silently overwriting the renamed form's
                # file the way wave 2's S01 overwrote Attempt 6's clip.
                renamed = folder / f"{src.parent.name}-{src.name}"
                if renamed.is_file() and _same_bytes(renamed, src):
                    saved.append(renamed)
                    continue
                if renamed.exists():
                    raise BackendError(
                        f"the answer's artifact {src.name} cannot be filed: "
                        f"{target} and {renamed} both already stand with "
                        f"different contents, and a filing never overwrites "
                        f"a standing file — move or rename one of the "
                        f"standing files, or answer with a differently "
                        f"named artifact")
                target = renamed
            shutil.copy2(src, target)
            saved.append(target)
        provenance = {"tool": answer.get("tool") or self.tool or "agent"}
        if answer.get("cost") not in (None, ""):
            provenance["cost"] = answer["cost"]
        plan.dest = saved[0] if saved else None
        return Outcome(plan=plan, saved=saved, provenance=provenance)


def _outputs_account(client, item) -> dict:
    """One finished run's clearing account (issue #2916): its own
    server-side outputs, cleared at its close or named as residue on
    its record. A failure to clear never fails the run — its
    artifacts stand, and the run's verdict is theirs — so a failure
    here is named in the account, in plain words, instead of raised
    over a landed run."""
    try:
        return client.clear_outputs(item)
    except Exception as exc:
        return {"error": f"the run's server-side outputs could not be cleared: {exc}"}


def _same_bytes(a: Path, b: Path) -> bool:
    try:
        return a.stat().st_size == b.stat().st_size and a.read_bytes() == b.read_bytes()
    except OSError:
        return False


def _write_json(path: Path, doc: dict) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(doc, indent=1), encoding="utf-8")
    tmp.replace(path)


def _read_answer(path: Path, request: dict) -> dict:
    """An agent session's answer, checked against its request: the
    shape is right, every named file stands, and each file is of the
    artifact family the step asked for. A bad answer is refused in
    plain words and never filed. A file that cannot be read or parsed
    yet raises _AnswerUnreadable instead (issue #2717): mid-write is
    not a bad answer, and the caller's wait re-reads it."""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise _AnswerUnreadable(
            f"the answer in {path} cannot be read: {exc}") from None
    if isinstance(doc, dict) and doc.get("refused") is not None:
        return _read_refusal(doc, request)
    if not isinstance(doc, dict) or not isinstance(doc.get("artifacts"), list) \
            or not doc["artifacts"]:
        raise BackendError("the answer names no artifacts: write "
                           "{\"artifacts\": [{\"file\": \"<path>\"}, ...]}")
    makes = request.get("makes") or "pictures"
    exts = MAKES_EXTS.get(makes, ())
    for row in doc["artifacts"]:
        if not isinstance(row, dict) or not row.get("file"):
            raise BackendError("every artifact in the answer names its file")
        f = Path(str(row["file"]))
        if not f.is_file():
            raise BackendError(f"the answer names {f}, which is not a file")
        if exts and f.suffix.lower() not in exts:
            raise BackendError(f"the answer names {f.name}, a {f.suffix.lower()} "
                               f"file, but this step makes {makes} "
                               f"({'/'.join(exts)})")
    # The panel identity (issue #2513): a request that names a panel row
    # is answered for that row. An answer naming a different panel is
    # refused — it is never filed against a row it was not made for —
    # and the effective panel (the answer's when it names one, else the
    # request's) is stated on the returned answer for the step record.
    effective = _answer_panel(doc, request)
    if effective:
        doc["panel"] = effective
    return doc


def _answer_panel(doc: dict, request: dict) -> str:
    """The panel an answer stands for (issue #2513): the answer's own
    when it names one, else the request's — and an answer naming a
    different panel than its request is refused in plain words,
    whichever form the answer takes."""
    asked = str(request.get("panel") or "").strip()
    named = str(doc.get("panel") or "").strip()
    if asked and named and named != asked:
        raise BackendError(f"the request names panel {asked}, but the answer "
                           f"names panel {named} — an answer is filed against "
                           f"the panel its request named; answer for {asked}, "
                           f"or start a run for {named} instead")
    return named or asked


def _read_refusal(doc: dict, request: dict) -> dict:
    """An answer that refuses the request (issue #2715): the answering
    side's own tools declined — a safety check is the evidence's case —
    and the refusal is the answer. It names its kind in the route's own
    vocabulary and the route's own message, carries no artifacts (an
    answer is one or the other), and is panel-validated the way an
    artifact answer is. The returned shape is the refusal whole:
    {refused: {kind, message}, panel}."""
    refused = doc.get("refused")
    if not isinstance(refused, dict):
        raise BackendError("the answer's refusal is not a record: write "
                           "{\"refused\": {\"kind\": \"<the refusal's error "
                           "kind>\", \"message\": \"<the refusal's own "
                           "message>\"}}")
    kind = str(refused.get("kind") or "").strip()
    message = str(refused.get("message") or "").strip()
    if not kind or not message:
        raise BackendError("a refusal answer names its kind and the route's "
                           "own message: write {\"refused\": {\"kind\": "
                           "\"<the refusal's error kind>\", \"message\": "
                           "\"<the refusal's own message>\"}}")
    if doc.get("artifacts"):
        raise BackendError("the answer names both artifacts and a refusal — "
                           "an answer is one or the other")
    return {"refused": {"kind": kind, "message": message},
            "panel": _answer_panel(doc, request) or None}


def write_answer(session: Path, files: list[Path], *, tool: str | None = None,
                 cost: object = None, panel: str | None = None) -> Path:
    """Write one agent session's answer — the surface `dd run-answer`
    and the MCP `generate_answer` share, so an answer is the same
    record whichever face wrote it. The files are named as given; the
    waiting backend checks them against the request when it wakes. A
    panel names the panel row the answer is for (issue #2513), on a
    run whose request names one."""
    session = Path(session)
    if not (session / REQUEST_FILE).is_file():
        raise BackendError(f"no step request stands in {session} — there is "
                           f"nothing to answer there")
    for f in files:
        if not Path(f).is_file():
            raise BackendError(f"{f} is not a file")
    doc: dict = {"artifacts": [{"file": str(f)} for f in files]}
    if tool:
        doc["tool"] = tool
    if cost not in (None, ""):
        doc["cost"] = cost
    if panel:
        doc["panel"] = panel
    _write_json(session / ANSWER_FILE, doc)
    return session / ANSWER_FILE


def refuse_answer(session: Path, *, kind: str, message: str,
                  panel: str | None = None) -> Path:
    """Write one agent session's refusal answer (issue #2715) — the
    surface `dd run-answer --refuse` and the MCP `generate_answer`'s
    refusal share, the way `write_answer` is the artifact answer's
    one surface. The answering side's tools refused the request:
    `kind` is the refusal's error kind in the route's own vocabulary
    and `message` the route's own words for it. A panel names the
    panel row the refusal is for, on a run whose request names one.
    The waiting backend raises the refusal as structured state; the
    cure carries the refusal, it never contests it."""
    session = Path(session)
    if not (session / REQUEST_FILE).is_file():
        raise BackendError(f"no step request stands in {session} — there is "
                           f"nothing to answer there")
    if not str(kind or "").strip() or not str(message or "").strip():
        raise BackendError("a refusal names its kind and the route's own "
                           "message — an unnamed refusal is no answer")
    doc: dict = {"refused": {"kind": str(kind).strip(),
                             "message": str(message).strip()}}
    if panel:
        doc["panel"] = panel
    _write_json(session / ANSWER_FILE, doc)
    return session / ANSWER_FILE


# ---- the registry -----------------------------------------------------------

_BACKENDS: dict[str, Backend] = {}


def register(backend: Backend) -> Backend:
    """Register one backend under its id (a later registration with
    the same id replaces the earlier — how a test or a future route
    stands in for a shipped one)."""
    _BACKENDS[backend.id] = backend
    return backend


def get(backend_id: str) -> Backend:
    """One registered backend by id, or a plain-words refusal naming
    the registered routes."""
    backend = _BACKENDS.get(backend_id)
    if backend is None:
        raise BackendError(f"no generation backend called {backend_id!r}; "
                           f"the registered routes are: "
                           f"{', '.join(sorted(_BACKENDS))}")
    return backend


def registered() -> list[str]:
    return sorted(_BACKENDS)


def for_game(game, name: str | None = None) -> Backend:
    """The backend a run on this game takes: the per-run name when one
    is given, else the game's `[generation]` declaration, else the
    local route. The agent route is built from the game's own
    declaration — its tool name and its declared capabilities — so the
    declaration at setup is the one the planning-time check judges."""
    section = getattr(game, "generation", {}) or {}
    backend_id = name or section.get("backend") or "comfyui"
    if backend_id == AgentBackend.id:
        decl = section.get("agent") or {}
        caps = decl.get("capabilities") or ()
        unknown = [c for c in caps if c not in CAPABILITIES]
        if unknown:
            raise BackendError(
                f"the game's [generation] declaration names "
                f"{', '.join(sorted(unknown))}, which "
                f"{'is' if len(unknown) == 1 else 'are'} not in the capability "
                f"vocabulary ({', '.join(CAPABILITIES)})")
        return AgentBackend(tool=decl.get("tool"),
                            capabilities=tuple(caps),
                            session_root=game.wip / "agent-runs")
    return get(str(backend_id))


register(ComfyBackend())
register(AgentBackend())
