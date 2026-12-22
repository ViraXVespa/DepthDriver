bump: patch
ship: yes
kind: fixed

The FLUX.2 (flux2-klein) training defaults no longer carry
`--fp8_scaled` beside `--fp8_base`. The route's DiT checkpoint is
already fp8, and `--fp8_scaled` switches on musubi-tuner's
re-quantization path, which refuses pre-quantized weights — the
acceptance leg's seventh run (issue #1013) completed both caching
steps and died at the train step on exactly that refusal. With
`--fp8_base` alone the checkpoint loads as fp8 as-is; the emitted
flag set is pinned by a test now, so the pairing cannot drift back
in unexamined.
