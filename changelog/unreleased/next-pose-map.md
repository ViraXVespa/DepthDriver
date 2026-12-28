bump: patch
kind: added
ship: yes

The macos-6gb profile draws frames. sdpose reads a picture as an
OpenPose map, pose-draw draws a walk map from an OpenPose frame, and
sd15-pose-frames draws one frame from the approved picture and that
map. A frame whose pose read misses the map, leaves a lifted foot
on the ground, or turns from a front map is drawn again. Making an
OpenPose map is documented in docs/pose-map.md. Measured on the
macos-6gb machine under the profile's Metal caps: pose-draw 516 MiB,
sdpose 5,614 MiB, sd15-pose-frames 5,893 MiB. A repeated run whose cached output was
already cleared draws again and saves a new file. A pose frame
asked for plain ground is drawn with that ask and an avoid-list
for rooms and scenery. After the pose holds, the figure is cut
with sam3-segment and placed on plain gray ground. That segment
run peaked at 3,985 MiB on the macos-6gb machine. The frames draw
also avoids a scarf, cape, staff, weapon and bare midriff unless
the prompt names that garment.
