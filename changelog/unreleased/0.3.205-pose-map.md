bump: patch
kind: added
ship: yes

The macos-6gb profile draws frames. sdpose reads a picture as an
OpenPose map, pose-draw draws a walk map from an OpenPose frame, and
sd15-pose-frames draws one frame from the approved picture and that
map. Denoise 1.0 lets the map move the figure, and the picture
steers identity through the IP-Adapter. A frame whose
pose read misses the map, leaves a lifted foot on the ground, or
turns from a front map, turns its back, bares the plate's
upper arms, paints those sleeves a color the plate does not
wear, or opens the collar into an undershirt the plate keeps
at the neck, is drawn again, up to eight times. The lift reads each side's
main leg, so a stray foot dot does not hide a lifted foot. Making an OpenPose map is
documented in docs/pose-map.md. Measured on the macos-6gb machine
under the profile's Metal caps: pose-draw 516 MiB, sdpose 5,614 MiB,
sd15-pose-frames 5,893 MiB. A repeated run whose cached output was
already cleared draws again and saves a new file. A pose frame
asked for plain ground is drawn with that ask and an avoid-list
for rooms and scenery. After the pose holds, the figure is cut
with sam3-segment and placed on plain gray ground. That segment
run peaked at 3,985 MiB on the macos-6gb machine. The frames draw
does not avoid a scarf or other garment: the approved picture is
what the clothes follow. A denoise that held the standing plate
left the passing frame standing; the saved draw uses denoise 1.0,
IP-Adapter weight 0.95 and ControlNet strength 1.4. A framed
sprite's empty margins filled the identity picture and the walk
left the plate; the frame draw crops the figure and places it
large on the plain gray ground.
