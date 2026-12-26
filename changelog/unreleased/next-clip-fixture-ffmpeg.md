bump: patch
kind: fixed
ship: no

test_clip's make_scene fixture carries a configure-time guard on its drawbox motion expressions (issue #1866): ffmpeg 7.1 and later evaluate drawbox's position when the filter is configured, at a t outside every frame's span, and reject the out-of-range result, so the fixture's ffmpeg call failed and the nine clip continuity and join tests built on it failed with it on current ffmpeg. The x drift is bounded to the frame and the y drifts bounded or gated to the fixture's own span — bounds no standing call reaches — so inside the span every frame renders exactly as the unguarded expressions rendered it. An overlay of a small color source was tried first and rejected on evidence: it renders a measurably different scene to the colourmatch read, whose footing test then misses its footing.
