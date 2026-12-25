bump: patch
ship: yes
kind: fixed

The mesh corroboration's arm-extent check can now settle a removed
arm against an input-silhouette reference. The reach read is taken
over the part's signal bands — the bands where the reference's own
reach stands out from its median through the region — instead of an
upper quartile over the whole region, which landed on a torso band
whenever the reference's arm occupied a single band and the
generated torso sat wider in the rest: a genuinely missing arm on a
real workflow mesh read refuted however completely it was removed.
Where the reference's reach stands uniform through the region, the
whole region reads as it stood. The slice-1 corpus replay stays
green: the manufactured missing-arm charges stay refuted, and the
standing presence specimens read as they read.
