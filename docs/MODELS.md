# Models and licenses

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

## What runs where

A subject type is a list of steps. Each step's actions call saved ComfyUI workflows on your own GPU: Qwen Image
or Klein for pictures, Hunyuan3D or Pixal3D for a mesh, Hi3D or Direct3D-V3 to refine, Blender to rig and render,
Wan 2.2 for short clips, then Python only for the non-generative parts (downscale, palette, sheet packing, Godot
TileSet writing).
