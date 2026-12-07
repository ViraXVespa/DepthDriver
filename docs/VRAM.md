# 16 GB VRAM notes

**16 GB of VRAM is the official baseline.** Everything DepthDriver ships is built, measured and tested on a 16 GB
card. Other sizes are community setup recommendations: untested until someone runs them, contributions wanted.

Rule: **one model family resident at a time.** Before a family switch DepthDriver asks ComfyUI to free memory.
The studio never runs two GPU jobs at once. Numbers are measured peaks unless marked *est.*; the studio will fill
`vram_mib` in the catalog from an `nvidia-smi` sample on first real runs.

| Setup | Peak | Fits 16 GB? | Notes |
|---|---|---|---|
| Qwen Image 2.1 int8 still/edit | 8,024 MiB | Yes | Text encoder must stay on the CPU. |
| Qwen Image bf16 still/edit | *est. over 16 GB of weights* | Only with offload | Slow; marked heavy. |
| Flux 2 Klein base 4B fp8 | *est. 6-8 GB* | Yes | More reference pictures use more. |
| Z-Image Turbo int8 | *est. 8-10 GB* | Yes | |
| Krea 2 Turbo fp8 (encoder on CPU) | *unknown* | Probably | |
| Qwen3-VL 8B int8 review | 12,502 MiB | Yes, tight | Free it after a review batch. |
| Hunyuan3D 2.1 (front) | 7,494 MiB | Yes | |
| Hunyuan3D 2.0 multi-view / turbo | *est. 8-10 GB* | Probably | |
| Pixal3D multi-view int8 | 4,580 MiB | Yes | |
| Hi3D int8 chain 512-1024-1536 | 11,267 MiB | Yes | |
| Direct3D-V3 stage 1536 | 8,889 MiB | Yes | Measured 2026-12-07 on the 16 GB card through dd's refine driver (int8 checkpoints, single 1536 stage). The earlier 12,233 MiB figure predates the int8 route. |
| Stable Diffusion XL still/edit | 7,942 MiB | Yes | Measured 2026-12-06 on the 16 GB card at 1024×1024 (still 7,942 MiB, edit 7,920 MiB). The default SD version. Fixed SDXL VAE loaded beside the checkpoint. |
| Stable Diffusion 1.5 still/edit | 3,236 MiB | Yes | Measured 2026-12-07 on the 16 GB card at 512×512. The smallest picture setup; its home size is 512 by 512. |
| Stable Diffusion 3.5 Medium still/edit | 12,354 MiB | Yes, tight | Measured 2026-12-07 on the 16 GB card at 1024×1024. Split build: the checkpoint carries the diffusion model and the VAE; clip_l, clip_g and t5xxl fp8 load separately from the text_encoders folder. |
| Stable Audio 3 | 1,830 MiB | Yes | |
| Wan 2.2 TI2V 5B | 13,809 MiB | Yes, tight | Measured 2026-12-07 on the 16 GB card at 512×512, 49 frames (the saved length), through dd run. Encoder on CPU, short clips. 14B does not fit. |
| Z-Image Turbo int8 frames (frames-2d strip) | 15,777 MiB | Yes, tight | Measured 2026-12-07 on the 16 GB card at 1536×256 through the flatanim action; the guide-redraw stack at a wide latent. |
| Blender EEVEE render | *est. 1-2 GB* | Yes | Still runs alone (lock family `blender`). |

The host file's `[gpu] profile = "16gb"` picks [profiles/16gb.toml](../profiles/16gb.toml): encoders on the CPU,
Direct3D stages capped at 1536. Picture sizes are not a hardware setting: they come from the game's
`[export] source_px` (its art style). Setups over the profile are shown with how they fit, never hidden.

## Hardware profiles

| Profile | Status | What it picks | Out of reach |
|---|---|---|---|
| [8gb](../profiles/8gb.toml) | community recommendation, **untested** | Qwen int8 still (tight), Klein 4B edit and multi-reference, Pixal3D mesh, Stable Audio | review, refine, video |
| [12gb](../profiles/12gb.toml) | community recommendation, **untested** | Qwen int8 still and edit, Klein 4B, Hunyuan3D 2.1, Hi3D refine (tight), Stable Audio | review (Qwen3-VL is 12.5 GB), video |
| [16gb](../profiles/16gb.toml) | **official baseline** (the numbers above) | Qwen int8, Klein 4B, Qwen3-VL review, Hunyuan3D 2.1, Hi3D, Wan 2.2 5B, Stable Audio | Qwen bf16 (heavy), Wan 14B |
| [24gb](../profiles/24gb.toml) | community recommendation, **untested** | as 16 GB, with Direct3D-V3 refine | Qwen bf16 is still unmeasured |

Community profiles reuse the 16 GB peaks (a model's peak depends on the model and settings far more than on the
card) and leave out what cannot fit. Nobody has run them; each `why` line says what the pick rests on.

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
(`fit`, `why`). The schema is [schemas/profile.schema.json](../schemas/profile.schema.json). M2 reports
offload and limits; the real runner reads them from M3.

**Add or improve a community profile.** See [CONTRIBUTING.md](../CONTRIBUTING.md#add-a-hardware-profile).
