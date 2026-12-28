bump: patch
kind: added
ship: no

Making an OpenPose map is a documented process (docs/pose-map.md). The
saved sdpose workflow draws the skeleton an OpenPose ControlNet reads,
from a picture scaled to the frame size, and the same workflow reads a
generated frame back so a missed pose can be drawn again. The macOS
setup page, the workflow contract and the generation overview point at
that process.
