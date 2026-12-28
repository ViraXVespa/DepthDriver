# Nodes and pipeline ops

Status: current plan

Split from `docs/design/part-b.md` on 2026-12-06. Wording is unchanged except cross-references, which now name the doc they point to.

Two different things share the word "node". The design keeps them apart.

## 2.1 ComfyUI custom nodes

**What:** node packs a saved workflow needs (for example a 3D wrapper or an int8 loader). DepthDriver does not
write or fork them by default; it declares, checks and (optionally) installs them.

**Declaring:** each workflow's catalog entry already has `nodes: []`. It becomes a list of pinned packs:

```yaml
nodes:
- {pack: comfyui-hunyuan3d-wrapper, repo: https://github.com/..., rev: 3f2a1c9, license: Apache-2.0, classes: [Hy3DModelLoader, Hy3DGenerate]}
```

`classes` are the node class names the workflow file uses; `tools/release_check.py` can verify every
non-core class in a saved workflow is covered by a declared pack.

**A shared registry** `nodes/packs.yaml` lists each pack once (repo, license, pinned rev, which workflows use it,
known VRAM notes), so two workflows cannot pin the same pack differently without a visible decision.

**Checking:** `dd doctor` reads `custom_nodes/` under the host's ComfyUI root (git rev of each pack) and, when
ComfyUI is up, `/object_info` for class names. It reports per workflow: present, wrong rev, missing.

**Installing:** `dd nodes install [--workflow id|--all]` clones the pinned rev into `custom_nodes/` and runs the
pack's `requirements.txt` in ComfyUI's Python, only after printing what it will do and asking (no silent
installs; Comfy Desktop users may prefer its manager). `dd nodes status` is the read-only view.

**Nodes DepthDriver itself ships** (only if needed): `comfy_nodes/` in the repo, one folder per pack, Apache-2.0,
installed by the same command. Candidates are glue only (for example a `DD:save` node that writes a sidecar with
seed and settings). Anything generative stays a model in a workflow. First shipped pack: `dd_seamless_tile`
(the tile workflow's seam pass — a latent-roll model patch and a wrap-padded VAE decode; it patches how a model
is called and how a latent is decoded, and generates nothing itself). `dd_mps` (issue #3035) adds no nodes: it
corrects a Metal linear-layer fault and holds ComfyUI's memory under the Metal cap, and `dd setup --profile
macos-6gb` copies it in.

**Licenses:** each pack's license is shown in `dd doctor` and the model table in docs/MODELS.md gets a "custom nodes"
companion table. Packs with unclear or non-commercial licenses are flagged like the Qwen note.

## 2.2 DepthDriver pipeline step plug-ins ("ops")

**What:** Python functions for non-generative work between and after workflows: post-processing (downscale,
palette snap, trim, frame), packing (sheets, restack), export adapters (Godot TileSet, engine-specific records),
and checks (OpenCV proportions, seam checks). **Never** generation: an op that would make pixels from nothing,
call a model, or hit the network is refused by review and by the interface (no ComfyUI client is passed in).

**Interface:**

```python
# depthdriver/ops/api.py
@dataclass
class OpSpec:
    id: str                 # "restack"
    version: str            # semver
    label: str              # plain words, shown on the Build list
    takes: dict[str, str]   # {"sheets": "sheet_set", "order": "list"}
    gives: dict[str, str]   # {"sheet": "still"}
    params_schema: dict     # JSON schema for params
    gpu: bool = False       # true only for Blender-driving ops (they take the GPU lock)

class Op(Protocol):
    spec: OpSpec
    def run(self, ctx: OpContext, inputs: dict, params: dict) -> OpResult: ...

@dataclass
class OpContext:            # what an op may touch, nothing else
    scratch: Path           # the job's own scratch folder; outputs go here
    read: Callable[[str], Path]   # resolves an input file the job was given
    log: Callable[[str], None]
    canvas_px: int; source_px: int; palette: list[str] | None
```

`OpResult` lists output files by name and kind, plus plain-language problems (for a check op: pass/fail rows
that feed the "Did that work?" note).

**Registration:**

- Built-in ops: `depthdriver/ops/<id>.py`, registered in `depthdriver/catalog/ops.yaml` (id, module, version).
- Game-local ops: `depthdriver/ops/<id>.py` in the game repo, listed in the game's `[ops]` table. Code in the
  game repo is trusted the way the game's own code is.
- Third-party: Python entry points group `depthdriver.ops`, **off by default**; enabled per op in the host file
  (`[ops] allow = ["pkg:op"]`), because trust is a machine decision, not a repo decision.

**Sandboxing and trust:** ops run in-process (simple, fast) but only get `OpContext`. Real isolation is not
promised: the docs say plainly that an op is code you trust. Optional later: run third-party ops in a
subprocess with a scratch-only working directory and no network (Linux namespaces / Windows job objects).

**Testing:** each op ships `tests/` with fixture inputs and golden outputs (small PNGs under the release
check's size cap), run by `python -m unittest`. `dd ops test <id>` runs one op's fixtures. Ops show in the Build
list as rows like actions ("Ops not set up" when an included brick needs one that is missing), and they get
Working / Broken marks under a new `ops` scope only if Vira wants them marked separately (design-questions.md, question 12).

**Clip post operators:** the registry also carries ops over finished *clips* — file-taking, file-making
members (`depthdriver/ops/post.py`: freeze, shake, flash), invoked by name through the same chains, which
`dd ops chain` runs over files when every op in the chain takes them. Their design record is
`design/detail-tooling.md` (issue #2585).
