# One-step setup on macOS (`macos-6gb`)

The `macos-6gb` hardware profile runs DepthDriver on a Grok Build macOS cloud machine. <!-- release-check: allow (the tool's own name; the machine this page sets up, DD #3035) -->
That machine is a virtualized Apple silicon Mac with 10 GB of memory shared by the CPU and the GPU.
The profile gives ComfyUI a 6 GB budget and a small set of models that fit it.

## Set it up

From a DepthDriver checkout on the machine:

```
bash tools/setup_macos.sh
```

That one command:

1. Builds the repo's `.venv` and installs DepthDriver with the studio and OpenCV extras.
2. Installs ffmpeg and Tesseract with Homebrew when they are missing.
3. Runs `dd setup --profile macos-6gb`, which:
   - installs the pinned ComfyUI and its Python into `~/.local/share/depthdriver/ComfyUI`;
   - copies the Metal fixes (`comfy_nodes/dd_mps`) and installs the IPAdapter node pack;
   - downloads every model file the profile uses;
   - writes the host file with the ComfyUI folder and the profile;
   - starts ComfyUI in the background and runs the doctor's machine check.

Each step is skipped when its result is already there, so running the command again is safe.
Run it again after the machine sleeps: the files stay, but ComfyUI stops, and the command starts it.
If Metal is not available, the start stops with a Metal error and does not fall through to CUDA.
A Metal GPU timeout can leave the device unavailable until the machine restarts. A run that hits that timeout reports it in those words. When Metal stays unavailable after that timeout, the next start says the device stopped answering and that a machine restart brought it back.

`--no-start` installs everything and leaves ComfyUI stopped. `--comfy-root FOLDER` puts ComfyUI
somewhere else. ComfyUI's log is `dd-comfy.log` in its folder.

The install needs about 20 GB of free disk.

## Use it

```
. .venv/bin/activate
dd init ~/my-project --name "My project"
cd ~/my-project
dd run still --type item --step art --adjust "a wooden treasure chest"
```

`dd run`, the Studio's jobs and the drivers pick the profile's workflow for each kind. To drive the same runs through the MCP server,
use the shell client in [grok-build.md](grok-build.md). <!-- release-check: allow (the tool's own name; the page it names, DD #3051) -->

SSD-1B reads short prompts best. Its still runs put the subject's words first and use shorter
wording wherever the project still has the starter style lock, type style or recipe
([CONFIG.md](CONFIG.md#the-style-lock)). `--prompt` replaces the recipe and turns this off.

## The models

Peaks are the highest memory the whole ComfyUI process used over three `dd run` passes on
2026-12-27. They live in `workflows/catalog.yaml` as `mps_mib`. Times are ComfyUI's own run times
once the model is loaded.

| Workflow | Model | What it does | Peak | Time |
|---|---|---|---|---|
| `ssd-1b` | Segmind SSD-1B | Pictures from words, 1024×1024 | 5,515 MiB | 17–18 s |
| `ssd-1b-edit` | Segmind SSD-1B | Repaints a picture | 5,863 MiB | 19–20 s |
| `sd15` | Stable Diffusion 1.5 + IP-Adapter | Pictures steered by one reference, 512×512 | 5,605 MiB | 5 s |
| `sd15-edit` | Stable Diffusion 1.5 + IP-Adapter | Repaints a picture, with an optional reference | 5,254 MiB | 5 s |
| `scunet-denoise` | SCUNet | Cleans noise and grain | 3,025 MiB | under 1 s |
| `stable-audio-3` | Stable Audio 3 small | Sound effects | 4,009 MiB | under 1 s |
| `sam3-segment` | SAM 3.1 | Finds a named part of a picture | 4,453 MiB | 2 s |
| `birefnet-v2` | BiRefNet v2 | Removes a picture's background | 3,818 MiB | under 1 s |
| `sd15-pose-frames` | SD 1.5, OpenPose ControlNet, IP-Adapter | One frame from a picture and a pose map | 5,893 MiB | about 15 s |
| `sdpose` | SDPose | Reads a picture as an OpenPose map | 5,614 MiB | about 5 s |
| `pose-draw` | SDPoseDrawKeypoints | Draws a walk map from an OpenPose frame | 516 MiB | about 5 s |

The first run of each model also loads it, which adds 5 to 15 seconds.

SSD-1B draws from words alone. An IP-Adapter beside it ran out of memory, so for a picture that
follows a reference, name the SD 1.5 workflow:

```
dd run still --workflow sd15 --type item --step art --image reference.png
```

The cutout rig on this profile keeps each part's visible pixels: `ssd-1b-edit` repaints a picture
and cannot redraw the hidden stretch of a part.

Bodies are 2D on this profile. Every body step takes the sprite route, and `animate` makes 2D
clips from the approved body picture, moving the cutout rig's parts when the subject has one.
`frame` with `remove_background` turns a generated picture into a transparent sprite.

Licenses are in [MODELS.md](MODELS.md).

## What is left out

Multi-reference pictures, inpainting, review, 3D meshes, mesh refinement, tiles and
video are left out, because no setup of those kinds fits the budget. Pose frames use
the SD 1.5 OpenPose setup. The profile's `[why]` lines say why for each left-out kind.
The agent can review pictures itself, and a project can send kinds to the agent's own
tools with `[uses] media = "mixed"` ([CONFIG.md](CONFIG.md#what-the-project-uses-uses)).

A recipe whose `model` names a workflow this profile does not install, as the starter
`building/views` recipe does, runs on the profile's own pick. A recipe marked `model_override`
still runs the model it names.

## Why ComfyUI starts this way

The profile's `[comfy]` table pins ComfyUI 0.50.0 and PyTorch 2.16.0 and starts them with:

- `--use-pytorch-cross-attention --gpu-only --cache-classic`, which keep the models on the GPU and
  avoid extra copies in shared memory;
- `PYTORCH_MPS_HIGH_WATERMARK_RATIO=0.8` and `PYTORCH_MPS_LOW_WATERMARK_RATIO=0.6`, which cap Metal's
  memory at about 5.3 GB. Without the cap, Metal's cache grew past 9 GB and the machine swapped.

`comfy_nodes/dd_mps` adds two fixes when ComfyUI starts:

- On this virtual GPU, PyTorch's linear layer returns wrong results when it has a bias. Without a
  fix, pictures come out as flat colour and masks come out empty. The pack tests for this and, when
  it finds it, adds the bias after the matrix multiply.
- ComfyUI counts the whole machine's memory as free GPU memory. The pack tells it about the Metal
  cap, so it unloads models before reaching that cap.

ComfyUI's `/system_stats` reports the whole machine's memory on Metal, so `dd smoke --vram` does not
measure this profile's peaks. Measure the ComfyUI process itself.

## Candidate cases for future work

Four more models fit this budget and have no workflow kind in DepthDriver yet. They are kept as
candidate test cases in `tools/candidates/`. Each case is a saved ComfyUI workflow with `DD:image`
and `DD:save`, ready to move into the catalog when its kind is built. `manifest.yaml` there records
each model file's download source, license and the future work it is kept for. Setup does not
install these models. SDPose left this set when it became the catalog's `sdpose` pose workflow.

| Case | Model | What it does | Peak | Time |
|---|---|---|---|---|
| `depth-anything-3` | Depth Anything 3 mono large | Depth map | 2,378 MiB | under 1 s |
| `moge-2-normals` | MoGe 2 | Normal map | 3,393 MiB | under 1 s |
| `real-esrgan-x4` | Real-ESRGAN x4plus | Enlarges 512 to 2048 | 5,630 MiB | 9–10 s |

With ComfyUI running, rerun the cases with:

```
.venv/bin/python tools/candidateset.py --out ~/candidates --fetch
```

`--fetch` downloads the missing models, about 4 GB for all four. The runner draws a test subject
with `ssd-1b`, or takes `--image PICTURE`, and runs each case three times. It saves the outputs and
writes each run's check, time and peak memory to `results.jsonl`. `--list` shows the cases, and
naming cases runs only those. The two depth models inform issue #1062's depth-map workflow.
Making an OpenPose map from a picture, and checking a frame against it, is
[pose-map.md](pose-map.md).

Anima Turbo drew well but needed 7 to 8 GB. The fp8 and int8 builds of the larger catalog models
have no fast path on Metal.

## In a cloud environment

To have every new agent start with this installed, put the install in the environment's `install`
script and the start in its `start` script:

```json
{
  "platform": "macos",
  "install": "[ ! -d '/agent/repos/DepthDriver' ] || cd '/agent/repos/DepthDriver' || exit $?; bash tools/setup_macos.sh --no-start",
  "start": "[ ! -d '/agent/repos/DepthDriver' ] || cd '/agent/repos/DepthDriver' || exit $?; bash tools/setup_macos.sh"
}
```
