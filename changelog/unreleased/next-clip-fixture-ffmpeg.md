bump: patch
kind: fixed
ship: no

test_clip's make_scene fixture builds its moving block by overlay instead of drawbox (issue #1866): ffmpeg 7.1 and later evaluate drawbox's position when the filter is configured, before `t` exists, and reject the out-of-range result, so the fixture's ffmpeg call failed and the nine clip continuity and join tests built on it failed with it on current ffmpeg. The overlay of a small white color source carries the same motion expressions, so every case reads the same moving block it read before.
