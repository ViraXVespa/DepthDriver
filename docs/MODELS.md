# Models and licenses

DepthDriver never ships model weights. You download them yourself and **you must check each license for your
use**. Summary as of December 2026; the linked page is what counts.

| Model | Used for | License | Watch out for |
|---|---|---|---|
| [Qwen-Image 2.1](https://huggingface.co/Qwen/Qwen-Image-2.1) | pictures, edits | Qwen Research License | **Non-commercial.** Commercial use needs permission from Qwen. Pick another still/edit model in `[models]` for a commercial game. |
| [Qwen-Image-Edit-2511](https://huggingface.co/Qwen/Qwen-Image-Edit-2511) | edits | Apache-2.0 | The int8 build (Comfy-Org's single-file form) is the one DepthDriver sets up. |
| [FLUX.2 klein base 4B](https://huggingface.co/black-forest-labs/FLUX.2-klein-base-4B) | pictures, edits (starter default) | Apache-2.0 | |
| [FLUX 3 Image Klein 5.6B](https://huggingface.co/black-forest-labs/flux-3-image-klein-comfy) | pictures, edits | FLUX Kommunity License | **Non-commercial weights.** If your revenue (including affiliates) is under US$5M, the pictures it makes may be used commercially, and you must either filter its outputs or review them before they ship; above that line a paid Black Forest Labs license is needed. Gated download: you accept the license on Hugging Face yourself before the files will download. The int8 build is the one DepthDriver sets up. |
| [Z-Image Turbo](https://huggingface.co/Tongyi-MAI/Z-Image-Turbo) | fast pictures | Apache-2.0 | |
| [Krea 2 Turbo](https://huggingface.co/krea/Krea-2-Turbo) | pictures | Krea 2 Community License | Revenue limit, naming and attribution rules; gated download. |
| [Stable Diffusion XL base 1.0](https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0) | pictures, edits | CreativeML Open RAIL++-M License | Use restrictions apply (no illegal or harmful use). The default of the three Stable Diffusion versions. |
| [Stable Diffusion XL Turbo](https://huggingface.co/stabilityai/sdxl-turbo) | pictures | Stability AI Community License | Free under a revenue limit; commercial use above it needs an enterprise license. SDXL distilled for fast 512×512 drafts: four passes, guidance off, no negative prompt. |
| [Stable Diffusion 1.5](https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5) | pictures, edits | CreativeML Open RAIL-M License | Use restrictions apply (no illegal or harmful use). The smallest picture setup; softer at large sizes. |
| [Segmind SSD-1B](https://huggingface.co/segmind/SSD-1B) | pictures, edits | Apache-2.0 | A smaller SDXL for the macOS 6 GB profile. It draws from words alone and takes no reference picture. |
| [IP-Adapter](https://huggingface.co/h94/IP-Adapter) | reference pictures for the Stable Diffusion setups | Apache-2.0 | Its CLIP-ViT-H image encoder is MIT. |
| [ControlNet 1.1 OpenPose](https://huggingface.co/lllyasviel/ControlNet-v1-1) | pose maps for Stable Diffusion 1.5 frames | OpenRAIL | The setup downloads the fp16 safetensors build. |
| [SDPose](https://huggingface.co/teemosliang/SDPose-Wholebody) | reading a picture as an OpenPose map | MIT | ComfyUI's SDPose nodes load the whole-body fp16 checkpoint. |
| pose-draw | drawing an OpenPose map from a pose frame | Apache-2.0 | No model file. SDPoseDrawKeypoints draws the frame the dd_pose node loads. |
| [Stable Diffusion 3.5 Medium](https://huggingface.co/stabilityai/stable-diffusion-3.5-medium) | pictures, edits | Stability AI Community License | Free under a revenue limit; commercial use above it needs an enterprise license. Gated download: the license must be accepted first. |
| [Qwen3-VL 8B](https://huggingface.co/Qwen/Qwen3-VL-8B-Instruct) | picture checks | Apache-2.0 | |
| [SCUNet](https://github.com/cszn/SCUNet) | denoise (picture cleanup) | Apache-2.0 | The PSNR weights are the default; the GAN weights are sharper but invent detail. Setup downloads them from the author's GitHub release. |
| [SAM 3.1](https://huggingface.co/Comfy-Org/sam3.1) | finding named parts (segmentation) | SAM License | Commercial use is allowed, but military, weapons, nuclear and espionage uses and reverse engineering are banned. DepthDriver's setup uses Comfy-Org's ungated repack of Meta's weights; Meta's own repos are gated. |
| [BiRefNet v2](https://huggingface.co/Comfy-Org/BiRefNet-v2) | removing a picture's background | DINOv3 License | Comfy-Org lists the DINOv3 License; the upstream BiRefNet-V2 card says MIT. |
| [MoGe-2](https://huggingface.co/microsoft/moge-2-vitl-normal) | depth maps from a picture | CC BY-NC-SA 4.0 | **Non-commercial.** DepthDriver's setup uses ComfyUI core's fp16 conversion of Microsoft's weights, standing in the geometry_estimation folder. The choice reopens the day a priced product is built on these maps. |
| [Hunyuan3D 2.1](https://huggingface.co/tencent/Hunyuan3D-2.1) | 3D from a picture | Tencent Hunyuan Community License | Not licensed in the EU, UK or South Korea; user-count limit. |
| [Hunyuan3D 2.0](https://huggingface.co/tencent/Hunyuan3D-2) | 3D from several views | Tencent Hunyuan Community License | Same as above. |
| [Pixal3D](https://huggingface.co/TencentARC/Pixal3D) | 3D from several views | MIT | Check the licenses of the parts it loads (DINOv3, TRELLIS.2). |
| [TRELLIS.2](https://huggingface.co/microsoft/TRELLIS.2-4B) | 3D | MIT | |
| [Hi3DGen](https://huggingface.co/Stable-X/trellis-normal-v0-1) | 3D detail pass | MIT | |
| [Direct3D-V3](https://github.com/DreamTechAI) | 3D detail pass | MIT | Its DINOv3 encoder is under the DINOv3 License ("Built with DINOv3" attribution). |
| [Wan 2.2 TI2V 5B](https://huggingface.co/Wan-AI/Wan2.2-TI2V-5B) | short clips | Apache-2.0 | |
| [Stable Audio 3](https://huggingface.co/stabilityai) | sounds | Stability AI Community License | Free under a revenue limit; commercial use needs registration. |
| [ACE-Step 1.5](https://huggingface.co/Comfy-Org/ACE-Step-1.5) | music, ambience | Apache-2.0 | The all-in-one turbo checkpoint is the setup. It can sing, but DepthDriver's lyrics are saved empty — no lyrics is the model's instrumental ask — and the sound action's asks are descriptions, so this setup's work is music and ambience. |

## What runs where

A subject type is a list of steps. Each step's actions call saved ComfyUI workflows on your own GPU: a picture
setup (Klein by default; Qwen Image, Z-Image, Krea or a Stable Diffusion version) for pictures, SCUNet to
denoise, Hunyuan3D or Pixal3D for a mesh, Hi3D or Direct3D-V3 to refine, Blender to rig and render,
Wan 2.2 for short clips, then Python only for the non-generative parts (downscale, palette, sheet packing, Godot
TileSet writing).

The `macos-6gb` profile uses a smaller set: SSD-1B for pictures, Stable Diffusion 1.5 for pictures that follow a
reference and for pose frames, SCUNet to denoise, Stable Audio 3 for sounds, SAM 3.1 to find named parts, BiRefNet v2 to remove backgrounds, and SDPose to read a pose. See
[macos-setup.md](macos-setup.md). Candidate models kept for future work, with their licenses, are in
`tools/candidates/manifest.yaml`.
