# 16 GB VRAM notes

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
| Direct3D-V3 stage 1536 | 12,233 MiB | Yes, tight | |
| Stable Audio 3 | 1,830 MiB | Yes | |
| Wan 2.2 TI2V 5B | *est. 10-14 GB at low res* | Tight | Encoder on CPU, short clips. 14B does not fit. |
| Blender EEVEE render | *est. 1-2 GB* | Yes | Still runs alone (lock family `blender`). |

The host file's `[gpu] profile = "16gb"` sets the defaults: encoders on the CPU, 256 px generation, a cap on
Direct3D stages and Wan resolution. Setups over the profile show "Heavy: slow on this machine" instead of hiding.
