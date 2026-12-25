bump: patch
ship: yes
kind: fixed

The native motion leg (issue #2767) no longer pays for the same
frames three times over. A segment's frames were PNG-encoded to
disk three times and decoded twice on their way from `img tween`
through `img assemble` to the encoded clip — some 600 encodes and
400 decodes at 1280×720 for a 214-frame segment, before ffmpeg did
any work. `img assemble` gains a `--clip-only` form that writes no
frame set, and the clip encode now streams the assembled frames to
ffmpeg as raw pixels over its stdin instead of saving them as
PNGs into a temp directory first; a layer whose picture covers the
canvas at its corner is its own composite, so the single full-frame
layer that is the leg's ordinary case no longer pays a stage buffer
and a composite per frame for an identity placement; and a tween's
frame-invariant work — keyframe and easing validation, the layer
conversion, the full-image transparency scan — is prepared once
(`tween.prepare_tween`) instead of repeated on every frame. The
route's outputs do not move: on the drive's standing specimen
(panel S04, 214 frames at 1280×720, 24 fps) the cured route's 214
tween frames are byte-identical to the standing route's and the
encoded segment is byte-identical to the standing segment, while
the wall clock fell from 2,444.9 s to 777.8 s on the house VM —
the assemble leg from 1,575.5 s to 175.5 s, the tween leg from
869.4 s to 602.4 s.
