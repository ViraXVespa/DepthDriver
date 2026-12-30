# Generation backends: the route-neutral step contract

Status: current plan

The design for running one subject step's generation on whichever
execution route the project declares — the local ComfyUI route, or an
agent's own image/video tools standing in for it — behind one shared
step contract, so the media source can be swapped per project without
the step, its record, or its checks changing shape. This is issue
#1808's build, named by the blocker census on #2362: until this
landed, the run path's only execution protocol was the ComfyUI
client's (upload a filled graph, queue it, wait, save), the MCP
surface exposed only a run's dry plan, and a substituted run left no
record naming the substitution.

The pattern is #1808's: both routes walk the same steps — decide,
prompt, edit, code, check — and differ only in who executes the prompt
step. The agent route's session shape follows `drivers/agent_tune.py`
(issue #2065): a folder holding the request and the answers, a loop
that is never re-implemented at the surface.

## The contract

A run is planned once, by the one composer (`drivers/run.py`'s plan):
the workflow pick, the composed prompt and negative, the reference
pictures with who chose each and the family/slot it came from, the
seed and the settings that actually reach the work. Planning is
route-neutral. What a backend receives is the plan's portable form —
the **step request** (schema `dd.step-request/1`):

- the step: game, type, step, subject, and the workflow kind;
- the words: prompt and negative, as composed (and as read back out of
  the filled workflow on the local route);
- the references: every picture the run is fed, in feed order, with
  its role record (path, name, who chose it, family, slot);
- the output spec: the size when one is set, the seed, the length in
  seconds for a timed run, and what the run makes (pictures, video,
  audio, a mesh, or text — the artifact family the workflow kind
  produces);
- the step record's standing half: the workflow id and the settings
  that reached the work;
- the panel row, when the step is a panels step and the run is for
  one row (issue #2513): the request names it under `panel`, the
  answer names it back, and register-back files the artifact against
  that row, so the step's per-panel count moves as panels land. An
  answer naming a different panel than its request is refused in
  plain words and never filed.

The negative's delivery (issue #2891): a backend declares whether its
execution surface takes the composed negative as a parameter of its
own (`negative_parameter`). The local route's workflows do — the
negative fills the graph's negative encode. The agent route's
answering surface — prompt, images, size — does not, so a step request
composed for that route folds the composed negative into the prompt
as its final sentence (the whole list, once, as exclusions) and
carries a `negative_delivery` record naming the fold; the request's
answer instruction says the same in words. The prompt packet states
the same delivery against the game's declared route, and its parts
declaration no longer lists the negative as travelling on its own
where the fold stands. A run whose prompt stands empty has no carrier
for the fold on such a route: the record names the drop instead. A
composed field never stands silently write-only on a route that
cannot take it.

What a backend returns is the **step outcome**: the artifact files it
made, and its provenance — the tool that made them, and the cost when
the route carries one. DepthDriver computes each artifact's sha256
itself at filing; a backend never reports its own hashes.

## The backends

Backends are registered by id in `drivers/backends.py`; the run path
resolves a backend from the registry instead of constructing a
ComfyUI client. Two ship:

- **`comfyui`** — the local route. It performs exactly what the run
  path performed before the seam: upload the plan's files, queue the
  filled graph, wait (honouring the caller's cancel flag), save the
  outputs under the run's folder. Its behaviour, telemetry and error
  words are unchanged, and a run that names no backend takes this
  route exactly as before.
- **`agent`** — the substituted route. The backend writes the step
  request into a session folder under the game's wip
  (`agent-runs/<job id>/`: `request.json`, and the artifacts and
  `answer.json` as they land) and waits. The agent — a person, or an
  agent driving the CLI or the MCP surface — reads the request,
  generates with its own tools, and answers with the artifact files it
  made, the tool it used, and the cost when its route carries one. The
  backend copies the answered artifacts into the run's folder and
  returns them as the run's outputs. A wait that times out or is
  cancelled saves nothing, the same discipline as a cancelled local
  run. The "no tool at all" fallback stands inside this shape: the
  request is a file a person can read and answer by hand.

A backend declares the **capabilities** it holds, from the closed
vocabulary #1808 names: `text-to-image`, `image-edit`,
`multi-reference`, `image-to-video`, `first-last-frame`, `audio`. The
local route declares all of them (its workflows are the catalogue's
own). What a step requires is derived from the plan at planning time:
the workflow kind's base capability (a still asks text-to-image, an
edit asks image-edit, a video asks image-to-video, a sound asks
audio), multi-reference when more than one reference picture is fed,
first-last-frame when a video run is fed two or more pictures. A step
whose required capability the declared backend does not hold is
refused in plain words **at planning time** — when the run is planned,
before anything executes — naming the missing capability, the
backend, and where the declaration lives, so an unsatisfiable step is
named at setup, never discovered mid-run.

## Capability declaration at project setup

A game declares its generation route in `depthdriver.toml`:

```toml
[generation]
backend = "agent"            # the route a run takes when none is named

[generation.agent]
tool = "agent-image-tools"  # the tool name written into step records
capabilities = ["text-to-image", "image-edit", "multi-reference",
                "image-to-video", "first-last-frame", "audio"]
```

The declaration is the setup act (Vira on #1808, 2026-12-13: agent
capabilities are declared in a dedicated phase of project setup, and
the rest of the process reacts to them). An agent backend with no
declaration holds no capabilities: every step it is asked to run is
refused at planning time, naming the missing declaration — an
undeclared route never silently passes as a capable one. A run may
name a backend per run (`dd run --backend`, the MCP start's
`backend`), which wins over the game's declaration; the record always
names the route actually used.

## A job of record

Execution through the seam is a job in the one job registry
(`depthdriver/jobs/__init__.py`, the package the studio and the MCP server share), started
by `drivers/execute.py`:

- **CLI:** `dd run --backend <id>` (or any `dd run` in a game whose
  `[generation]` names a route) runs through the registry:
  the run is created, watched to its end by the caller, and its record
  stands in the registry beside the studio's jobs. `dd run-answer`
  writes an agent session's answer (the artifact files, the tool, the
  cost) — the CLI face of answering. A dry run under a named backend
  prints the step request instead of the ComfyUI payload, and the
  planning-time capability refusal fires there too.
- **MCP:** the `generate` family — `generate_start` (start one step's
  run on a backend, as a job), `generate_answer` (answer the standing
  agent session), `generate_status` (the job and, while it waits, the
  request it waits on). The standing `jobs` family reads the same
  registry, so a seam run is watched there too.

## Register-back: the step record

When a seam run lands, every artifact it made is registered on the
subject's picture registry (the one registry, #1951 — its rows carry
every artifact kind; the kind reads from the file) as a step output,
carrying #1808's step record:

- `route`: the backend id actually used;
- `tool`: the tool the backend names (the agent declaration's tool, or
  the answer's own when it names one; the local route's workflow
  runner);
- `sha256`: the artifact's hash, computed at filing;
- `refs`: the references the run was fed, with their role records;
- `prompt` / `negative`: the words the run was made from;
- `cost`: the cost the route reported, when it carries one;
- beside them, the standing provenance the registry already keeps:
  the seed and settings that reached the work, the workflow id, the
  job id, the step, and the stamp.

Registration is by file, the registry's own rule: a re-run that lands
the same file changes nothing. The studio's own job bodies keep their
register path — the seam's register-back serves the surfaces the
agentic workflow drives (CLI and MCP), which registered nothing
before.

## Checks

A step's output-spec checks (size, alpha, key colour, count — #1808
step 5) are route-neutral by construction: they read the artifact,
not the route. What this build does not add is a new check layer; a
check that does not exist yet is named "not proven" in the step
record's terms (depthdriver/notproven/__init__.py) rather than implied.
