# DepthDriver

DepthDriver is a content pipeline and phone-friendly studio for making game assets with local models in
ComfyUI. You describe a subject (a character, an enemy, an item, a tile set...), walk it through its steps from
your phone, approve the pictures, meshes and clips you like, and send the result to your game.

- **Workflow-first.** Every picture, mesh, sound or clip comes from a saved ComfyUI workflow you can open and
  change. DepthDriver fills the inputs, queues the run and tidies the output. See [docs/WORKFLOWS.md](docs/WORKFLOWS.md).
- **Your game, your types.** Subject types, their steps, fields, lists and prompts live in your game repo
  (`depthdriver.toml` plus a `depthdriver/` folder). `dd init` gives you thirteen starter types to edit.
- **Practice mode.** `dd studio --simulate` runs the whole studio with fake jobs and pictures marked SIMULATED.
  No GPU, no ComfyUI and nothing written to your game.

> **Status: M2 (store, gates, marks).** Config, the studio, practice mode, the subject store with approval gates,
> and Working / Broken marks with notes work. In real mode only *Send to the game* is wired; every other action
> says "Not set up yet" and is on the game's Build list. See [docs/ROADMAP.md](docs/ROADMAP.md).

## Requirements

- Python 3.11 or newer.
- For real runs (from M3): an NVIDIA GPU with **16 GB of VRAM**, [ComfyUI](https://github.com/comfyanonymous/ComfyUI)
  with the custom nodes each workflow lists, the model files you choose to download, and Blender for 3D steps.
  Notes on what fits: [docs/VRAM.md](docs/VRAM.md).

## Install

```
git clone https://github.com/ViraXVespa/DepthDriver
cd DepthDriver
pip install -e .          # gives you the `dd` command
# or, without installing:
pip install -r requirements.txt
python dd.py --help
```

As a git submodule of a game: `git submodule add https://github.com/ViraXVespa/DepthDriver tools/depthdriver`,
then run `python tools/depthdriver/dd.py ...` from the game repo.

## Start

```
cd path/to/your-game
dd init --name "My Game"      # writes depthdriver.toml, depthdriver/ and a host file template
dd check                      # validates the config offline
dd doctor                     # checks this machine: ComfyUI, models, Blender, GPU, port
dd studio --simulate          # practice mode; open the printed address on your phone
dd studio                     # real mode
dd build-list                 # rewrites depthdriver/BUILD.md: what to build or fix next
```

`dd init` never overwrites files. Pick starter types with `--types character,item,area`.
Config reference: [docs/CONFIG.md](docs/CONFIG.md).

## The studio on your network

The studio listens on all addresses (port 8189) so a phone on the same Wi-Fi can open it. On a shared network
set a PIN in the host file (`[studio] pin = "..."`, or `--pin`, or `DD_STUDIO_PIN`); phones enter it once.
For this PC only, use `--host 127.0.0.1`.

## Marks and the Build list

Every workflow (each model choice is its own row) and every action on a step is **Working**, **Broken** or
**Untested**, with notes. Untested things still run. After a run the studio asks "Did that work?"; the answer
and any note go into the game's `depthdriver/status.json` (committed). Steps take notes too. The studio rewrites
`depthdriver/BUILD.md` on every change: Broken first, then Untested, then missing workflows and actions, the
game's seams and open spec items. `dd build-list --check` fails when it is stale, for a game's CI. Practice
mode keeps its own marks and list under `depthdriver/wip/_sim/`.

Approved pictures are copied next to their record (`depthdriver/subjects/<type>/<id>/`), so they survive a
clean scratch folder and travel with the repo.

> **Starter model note.** The starter config picks **Qwen-Image 2.1** for pictures and edits. Qwen-Image is under a
> **non-commercial** license (see the table below). That default is a placeholder: it will switch to a
> commercially usable model once the model comparison picks one (see [docs/ROADMAP.md](docs/ROADMAP.md)). If you
> plan to sell your game, change `still` and `edit` in `[models]` now.

## Models and licenses

DepthDriver never ships model weights. You download them yourself and **you must check each license for your
use**. Summary as of December 2026; the linked page is what counts.

| Model | Used for | License | Watch out for |
|---|---|---|---|
| [Qwen-Image 2.1](https://huggingface.co/Qwen/Qwen-Image-2.1) | pictures, edits (starter default) | Qwen Research License | **Non-commercial.** Commercial use needs permission from Qwen. Pick another still/edit model in `[models]` for a commercial game. |
| [FLUX.2 klein base 4B](https://huggingface.co/black-forest-labs/FLUX.2-klein-base-4B) | pictures from several references | Apache-2.0 | |
| [Z-Image Turbo](https://huggingface.co/Tongyi-MAI/Z-Image-Turbo) | fast pictures | Apache-2.0 | |
| [Krea 2 Turbo](https://huggingface.co/krea/Krea-2-Turbo) | pictures | Krea 2 Community License | Revenue limit, naming and attribution rules; gated download. |
| [Qwen3-VL 8B](https://huggingface.co/Qwen/Qwen3-VL-8B-Instruct) | picture checks | Apache-2.0 | |
| [Hunyuan3D 2.1](https://huggingface.co/tencent/Hunyuan3D-2.1) | 3D from a picture | Tencent Hunyuan Community License | Not licensed in the EU, UK or South Korea; user-count limit. |
| [Hunyuan3D 2.0](https://huggingface.co/tencent/Hunyuan3D-2) | 3D from several views | Tencent Hunyuan Community License | Same as above. |
| [Pixal3D](https://huggingface.co/TencentARC/Pixal3D) | 3D from several views | MIT | Check the licenses of the parts it loads (DINOv3, TRELLIS.2). |
| [TRELLIS.2](https://huggingface.co/microsoft/TRELLIS.2-4B) | 3D | MIT | |
| [Hi3DGen](https://huggingface.co/Stable-X/trellis-normal-v0-1) | 3D detail pass | MIT | |
| [Direct3D-V3](https://github.com/DreamTechAI) | 3D detail pass | MIT | Its DINOv3 encoder is under the DINOv3 License ("Built with DINOv3" attribution). |
| [Wan 2.2 TI2V 5B](https://huggingface.co/Wan-AI/Wan2.2-TI2V-5B) | short clips | Apache-2.0 | |
| [Stable Audio 3](https://huggingface.co/stabilityai) | sounds | Stability AI Community License | Free under a revenue limit; commercial use needs registration. |

## Contributing

Read [docs/BUILD-SESSIONS.md](docs/BUILD-SESSIONS.md) first. Before a push:

```
python -m unittest discover -s tests/unit -t .
python tools/release_check.py
python tests/e2e/e2e.py            # needs: pip install -e ".[e2e]" && playwright install chromium
```

## License

Apache-2.0. See [LICENSE](LICENSE).
