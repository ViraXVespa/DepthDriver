bump: minor
ship: yes
kind: added

A story scene's placements now derive their size from where the
subject stands (issue #2577). Where a placement authors no scale
of its own, the environment the panel names derives the multiple
from its perspective data: the placement's depth reading — where
its feet stand against the place's horizon, or its named depth
plane where either is absent — crossed geometrically against the
place's depth scale, so a subject in the background keeps the
depth scale's share of its standing height and the midground the
square root of it. The packet speaks the derived size as it
speaks an authored one, its multiple attributed to the place's
depth, and the panel's scale relation reads the sizes as drawn.
An authored scale still overrides the derivation whole, exactly
as issue #2564 landed it; a place that states no depth scale
derives nothing, and its panels compose as they did before.
