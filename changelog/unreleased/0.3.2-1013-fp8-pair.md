bump: patch
ship: yes
kind: fixed

The FLUX.2 (flux2-klein) training defaults carry the fp8 pair again —
`--fp8_base` with `--fp8_scaled`, beside `--fp8_text_encoder`. The
pair was dropped (PR #2681) against the DiT then standing at the
route's pointer, the ComfyUI fp8 distribution, whose pre-quantized
weights the scaled switch refuses; the acceptance leg's run 8 showed
the route's demanded DiT is the publisher's plain bf16 file, against
which the pair is musubi-tuner's own stated fp8 form. The plain file
now stands at the pointer (issue #1013), the pair is restored, and
the pinning test carries the pair, so the flag set and the file's
form cannot drift apart unexamined again.
