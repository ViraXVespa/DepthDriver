# Future work: measurements that need other hardware

DepthDriver's baseline is one 16 GB card (an RTX 3080 Laptop), and everything on the
[roadmap](ROADMAP.md) can be done or confirmed on it. The measurements below cannot:
each one needs a card of a different size, and there is no way to do them until someone
with that hardware runs them. They left the roadmap on 2026-12-07, by Vira's decision,
so they do not hold up the roadmap's completion count. They are real work, kept here in
full, and each one goes back on the roadmap (a spec item in
`depthdriver/catalog/spec.yaml`, then `dd build-list --roadmap`) when the hardware
exists to do it.

The GitHub issues stay open as the pickup point for anyone with the hardware:
[#3](https://github.com/ViraXVespa/DepthDriver/issues/3) (8 GB),
[#4](https://github.com/ViraXVespa/DepthDriver/issues/4) (12 GB),
[#5](https://github.com/ViraXVespa/DepthDriver/issues/5) (24 GB).

## Measure the 8 GB community setup (was `profile-8gb`, M3)

- **What it is:** `profiles/8gb.toml` is a community recommendation, untested — 16 GB is
  the official baseline. Someone with an 8 GB card runs its picks in ComfyUI, records
  the measured peaks in the catalog (the profile's why lines restate them), and
  changes the picks where they do not fit.
- **Hardware needed:** a PC with an 8 GB VRAM card and ComfyUI.
- **Done looks like:** every pick in `profiles/8gb.toml` has a measured peak in the
  catalog, restated in its why lines, the picks that did not fit are changed, and the
  8 GB row in docs/VRAM.md no longer says "untested".

## Measure the 12 GB community setup (was `profile-12gb`, M3)

- **What it is:** `profiles/12gb.toml` is a community recommendation, untested (16 GB
  is the official baseline). Someone with a 12 GB card runs its picks, records peaks in
  the catalog (the profile's why lines restate them), and changes the picks where
  they do not fit. A review model that fits 12 GB is also wanted (the current review
  setup, Qwen3-VL, peaks at 12.5 GB, so nothing reviews on a 12 GB card today).
- **Hardware needed:** a PC with a 12 GB VRAM card and ComfyUI.
- **Done looks like:** every pick in `profiles/12gb.toml` has a measured peak in the
  catalog, restated in its why lines, the picks that did not fit are changed, a review
  setup that fits 12 GB is named in the profile (or the gap is recorded as real), and
  the 12 GB row in docs/VRAM.md no longer says "untested".

## Measure the 24 GB community setup (was `profile-24gb`, M3)

- **What it is:** `profiles/24gb.toml` is a community recommendation, untested (16 GB
  is the official baseline). Someone with a 24 GB card runs its picks, records peaks in
  the catalog (the profile's why lines restate them), and changes the picks where they
  do not fit.
- **Hardware needed:** a PC with a 24 GB VRAM card and ComfyUI.
- **Done looks like:** every pick in `profiles/24gb.toml` has a measured peak in the
  catalog, restated in its why lines, the picks that did not fit are changed, and the
  24 GB row in docs/VRAM.md no longer says "untested".

## Measure the Qwen Image bf16 peak (was part of `measure-estimates` and `profile-24gb`)

- **What it is:** the Qwen Image bf16 still/edit setups (`qwen-bf16`,
  `qwen-bf16-edit`) carry no number at all: docs/VRAM.md notes that their weights
  alone are over 16 GB, and their catalog rows have neither `vram_mib` nor
  `vram_est_mib`. On the baseline card the setup only runs with offload, slowly — a
  peak measured that way would describe the offload, not the setup. The rest of
  `measure-estimates`
  (Hunyuan3D 2.0 multi-view and turbo, still estimates) is measurable on the 16 GB
  card and stays on the roadmap.
- **Hardware needed:** a card the bf16 setup fits on without offload — the 24 GB
  profile is its expected home.
- **Done looks like:** a measured peak (nvidia-smi, run by hand in ComfyUI) is
  recorded as `vram_mib` in workflows/catalog.yaml — the one place peaks live — and
  docs/VRAM.md and the profiles restate it from there, the same way as the other
  measured peaks.
