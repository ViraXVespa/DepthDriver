# 16 GB VRAM notes

**16 GB of VRAM is the official baseline.** Everything DepthDriver ships is built, measured and tested on a 16 GB
card. Other sizes are community setup recommendations: untested until someone runs them, contributions wanted.

Rule: **one model family resident at a time.** Before a family switch DepthDriver asks ComfyUI to free memory.
The studio never runs two GPU jobs at once. Numbers are measured peaks unless marked *est.* Every number lives in
one place — `vram_mib` (or `vram_est_mib` while a setup is still estimated) in
[workflows/catalog.yaml](../workflows/catalog.yaml) — and this page and the hardware profiles restate it. The
restatements are written by machine, not by hand: after a catalog edit, `python tools/vram_check.py --write`
rewrites every restated MiB figure on this page and in the profiles, and this table's Fits cells, from the
catalog, and the PR check fails when a restated figure disagrees. A new measurement gets into the catalog by hand:
`dd smoke --vram` prints, per workflow, what the catalog says next to what this machine's smoke runs measured,
so the number to copy is never buried in run notes.

| Setup | Peak | Fits 16 GB? | Notes |
|---|---|---|---|
| Qwen Image 2.1 int8 still/edit | 8,024 MiB | Yes | Text encoder must stay on the CPU. |
| Qwen Image bf16 still | 15,485 MiB | Yes, tight | Measured 2026-12-07 on the 16 GB card. The text encoder stays on the CPU and the 13.25 GiB transformer fits without offload — the "over 16 GB of weights" estimate it carried before was never measured. |
| Qwen Image bf16 edit | 15,790 MiB | Yes, tight | Measured 2026-12-07 on the 16 GB card (the test-card edit). Same weights as the still; the edit's extra input picture is the difference. |
| Flux 2 Klein base 4B fp8 | 8,940 MiB | Yes | Measured 2026-12-07 on the 16 GB card at 512×512 (8.73 GB in the starter-model comparison). More reference pictures use more. |
| FLUX 3 Image Klein 5.6B int8 still | 16,064 MiB | Yes, tight | Measured 2026-12-07 on the 16 GB card at 1024×1024 (two runs peaked between 15.65 and 15.69 GB, and the highest is the one listed). The prompt upsampler and the picture weights take the stage one after another; the peak lands near the whole card, so it fits with little to spare. FLUX Kommunity License — non-commercial weights (see MODELS.md). |
| Flux 3 Klein 5.6B edit | 16,059 MiB | Yes, tight | Measured 2026-12-07 on the 16 GB card (the test-card edit at 1024×1024; two runs peaked between 15.62 and 15.68 GB, and the highest is the one listed). Same weights as the still; the reference pictures are the difference. |
| Z-Image Turbo int8 | 12,616 MiB | Yes, tight | Measured 2026-12-07 on the 16 GB card at 512×512 (12.32 GB in the starter-model comparison). |
| Krea 2 Turbo fp8 (encoder on CPU) | 14,449 MiB | Yes, tight | Measured 2026-12-06 on the 16 GB card at 512×512 (the edit variant; three runs peaked between 13.83 and 14.11 GB, and the highest is the one listed). |
| Qwen3-VL 8B int8 review | 12,502 MiB | Yes, tight | Free it after a review batch. |
| Hunyuan3D 2.1 (front) | 7,494 MiB | Yes | |
| Hunyuan3D 2.0 multi-view | 6,216 MiB | Yes | Measured 2026-12-07 on the 16 GB card. Well under the estimate it carried before. |
| Hunyuan3D 2.0 turbo | 10,126 MiB | Yes | Measured 2026-12-07 on the 16 GB card. Near the top of the estimate it carried before. |
| Pixal3D multi-view int8 | 4,580 MiB | Yes | |
| Hi3D int8 chain 512-1024-1536 | 11,267 MiB | Yes | |
| Direct3D-V3 stage 1536 | 8,889 MiB | Yes | Measured 2026-12-07 on the 16 GB card through dd's refine driver (int8 checkpoints, single 1536 stage). An earlier, higher figure predates the int8 route. |
| Stable Diffusion XL still/edit | 10,409 MiB | Yes | With-reference peak measured 2026-12-07 on the 16 GB card at 1024×1024, one model on the card — the figure includes the IPAdapter chain (PLUS adapter + CLIP-ViT-H encoder) a reference run loads. The default SD version. Fixed SDXL VAE loaded beside the checkpoint. |
| Stable Diffusion XL Turbo still | 9,852 MiB | Yes | With-reference peak measured 2026-12-07 on the 16 GB card at 512×512, one model on the card — the figure includes the IPAdapter chain (PLUS adapter + CLIP-ViT-H encoder) a reference run loads; a text-only run peaks lower. SDXL distilled for 512×512: four passes, CFG 1, no negative. Stability AI Community License. |
| Stable Diffusion 1.5 still/edit | 4,726 MiB | Yes | With-reference peak measured 2026-12-07 on the 16 GB card at 512×512, one model on the card — the figure includes the IPAdapter chain (PLUS adapter + CLIP-ViT-H encoder) a reference run loads. The smallest picture setup; its home size is 512 by 512. |
| Stable Diffusion 3.5 Medium still/edit | 12,354 MiB | Yes, tight | Measured 2026-12-07 on the 16 GB card at 1024×1024. Split build: the checkpoint carries the diffusion model and the VAE; clip_l, clip_g and t5xxl fp8 load separately from the text_encoders folder. |
| SCUNet denoise | 839 MiB | Yes | Measured 2026-12-07 on the 16 GB card at 512×512 (the PSNR variant). A 1x model — the picture keeps its size — so it can run beside other families. |
| SAM 3.1 segmentation | 2,533 MiB | Yes | Measured 2026-12-07 on the 16 GB card at 256×256, the cutout rig's finder step (whole-card peak while the segment runs ran). |
| Stable Audio 3 | 2,492 MiB | Yes | |
| ACE-Step 1.5 Turbo (music and ambience) | 14,012 MiB | Yes, tight | Measured 2026-12-08 on the 16 GB card through the workflow's smoke case (a 30 s ambient piece, back in 15.2 s). The all-in-one checkpoint carries the diffusion model, the planner and the audio VAE in one file. |
| Wan 2.2 TI2V 5B | 13,809 MiB | Yes, tight | Measured 2026-12-07 on the 16 GB card at 512×512, 49 frames (the saved length), through dd run. Encoder on CPU, short clips. 14B does not fit. |
| Z-Image Turbo int8 frames (frames-2d strip) | 15,777 MiB | Yes, tight | Measured 2026-12-07 on the 16 GB card at 1536×256 through the flatanim action; the guide-redraw stack at a wide latent. |
| Z-Image guide redraw (guide-redraw) | 15,751 MiB | Yes, tight | Measured 2026-12-07 on the 16 GB card: the Fun ControlNet Union stack restyling a frame over its guide render. |
| Blender EEVEE render | *est. 1-2 GB* | Yes | Still runs alone (lock family `blender`). |

The host file's `[gpu] profile = "16gb"` picks [profiles/16gb.toml](../profiles/16gb.toml): encoders on the CPU,
Direct3D stages capped at 1536. Picture sizes are not a hardware setting: they come from the game's
`[export] source_px` (its art style). Setups over the profile are shown with how they fit, never hidden.

## Hardware profiles

| Profile | Status | What it picks | Out of reach |
|---|---|---|---|
| [macos-6gb](../profiles/macos-6gb.toml) | community, measured on a virtualized Apple M5 Pro | SSD-1B still and edit, SD 1.5 for reference pictures and pose frames, SCUNet, Stable Audio, SAM 3.1, BiRefNet v2, SDPose | multi-reference, inpaint, review, mesh, refine, tiles, video |
| [8gb](../profiles/8gb.toml) | community recommendation, **untested** | Klein 4B still, edit and multi-reference, Pixal3D mesh, Stable Audio | review, refine, video |
| [12gb](../profiles/12gb.toml) | community recommendation, **untested** | Klein 4B still, edit and multi-reference, Hunyuan3D 2.1 mesh, Hi3D refine (tight), Stable Audio | review (Qwen3-VL is 12.5 GB), video |
| [16gb](../profiles/16gb.toml) | **official baseline** (the numbers above) | Klein 4B still, edit and multi-reference, Qwen3-VL review, Hunyuan3D 2.1 mesh, Hi3D refine, Wan 2.2 5B video, Stable Audio | Wan 14B |
| [24gb](../profiles/24gb.toml) | community recommendation, **untested** | as 16 GB, with Direct3D-V3 refine | — |

Community profiles reuse the 16 GB peaks (a model's peak depends on the model and settings far more than on the
card) and leave out what cannot fit. Nobody has run them; each `why` line says what the pick rests on.

**Which devices the profiles were measured on.** The 16 GB baseline's numbers were measured on an NVIDIA
GeForce RTX 3080 Laptop GPU, and the profile records that in its `measured_on` line; the community profiles
record nothing, because nobody has run them anywhere. AMD and Apple machines are in scope (Vira's ruling,
2026-12-13): detection reads those GPUs too, and when setup picks a profile for one it says plainly that the
profile has not been measured on that hardware. `macos-6gb` was measured on Apple Metal; no profile has been
measured on an AMD device yet — those runs are wanted the same way other sizes' runs are.

**Vendor profiles.** A profile with `vendor` is for that vendor's GPUs only and stays out of the generic size
ladder. Setup takes it when the card's vendor matches and the card's memory is within 2 GB of the profile's
`ram_gb`. A profile with `peaks = "mps"` judges fit by the catalog's `mps_mib`, the peak of the whole ComfyUI
process on Apple Metal. `also` lists further workflows the profile installs, and `[comfy]` pins the ComfyUI
install `dd setup --profile` builds. [macos-setup.md](macos-setup.md) covers the one such profile.

**How fit is worked out.** A workflow's peak is `vram_mib` from the catalog (measured) or, when nothing is
measured, `vram_est_mib` (the top of the estimate above, labeled "estimate"). Against a profile with `vram_gb` V:

| Peak | Shown as |
|---|---|
| up to 72% of V (`tight_above_mib` overrides) | Fits this PC |
| over that, up to V | Tight fit on this PC |
| over V | Too big for this PC |
| no number, marked `heavy` | Heavy: slow on this PC |
| no number | Size not measured yet |

72% is the line that reproduces the measured 16 GB labels in the table above (Hi3D 11,267 MiB "Yes";
Qwen3-VL 12,502 MiB "Yes, tight"). A profile's `[workflows.<id>]` table can override one result with a reason.

**Fields.** `schema`, `id` (the file name), `label`, `status` (`reference` for the 16 GB baseline, `community` for every other size), `vram_gb`, `ram_gb`,
`about`, `[models]` (kind = workflow id), `[why]` (kind = one line), `[offload]` (`text_encoder` cpu/gpu,
`free_between_families`, `lowvram`), `[limits]` (`direct3d_max_stage`), `[workflows.<id>]`
(`fit`, `why`), `vendor`, `peaks`, `also`, `[comfy]`. The schema is [schemas/profile.schema.json](../schemas/profile.schema.json). M2 reports
offload and limits; the real runner reads them from M3.

**Add or improve a community profile.** See [CONTRIBUTING.md](../CONTRIBUTING.md#add-a-hardware-profile).
