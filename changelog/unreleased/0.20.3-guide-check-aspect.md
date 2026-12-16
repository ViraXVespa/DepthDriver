bump: patch
ship: yes

The guide checker no longer squeezes a drawing onto its guide's
canvas. A frame whose aspect differs from its guide's was resized
to the guide's size whatever the proportions, then scored as the
distorted picture it had become — and reported as not warped. The
checker now scales a frame onto the guide's canvas only when the
aspect matches within a pixel of rounding (and names the scale it
applied in the fit); a frame at a different aspect is refused
unmeasured, with both sizes named and a redraw as the next step —
the rule the keyset loop already kept for its own readback, now in
the shared checker, so the CLI, the guide-check op, the Studio's
guide-redraw loop and the smoke verdict all share it. The Studio
loop's log no longer calls every scoreless try an empty drawing:
the checker's own message names the cause.
