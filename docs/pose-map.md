# Making an OpenPose map

An OpenPose map is the control picture an OpenPose ControlNet reads: a
skeleton drawn on black, each limb in its own color, joints in OpenPose
order. A frames draw follows that map. A skeleton drawn in another limb
order is a different picture to the ControlNet, and the figure can keep
standing when the map asks for a walk.

The map is made by the saved `sdpose` workflow
(`workflows/pose/sdpose.json`). SDPose finds the person in
the picture. `SDPoseDrawKeypoints` draws the skeleton. The workflow is
the drawing step.

## Before you start

ComfyUI is running. The SDPose model is in ComfyUI's `checkpoints`
folder:

`sdpose_wholebody_fp16.safetensors`

`dd setup --profile macos-6gb` installs it with the pose workflows. On
another machine, the download, license and size are on the catalog row.
The picture shows one person, full body, with the feet in frame. Scale
it to the size the frame will be drawn at. A map for a 512 px frame is
drawn at 512 px.

## Make the map

Run `dd run pose --workflow sdpose --image PICTURE`, or open
`workflows/pose/sdpose.json` in ComfyUI, put the picture on `DD:image`,
and queue it. The saved draw settings are the
ones to keep:

| Setting | Saved value | What it draws |
|---|---|---|
| `draw_body` | on | the 18 body joints and their limbs |
| `draw_hands` | on | both hands |
| `draw_face` | on | the face points |
| `draw_feet` | on | the six foot points |
| `draw_head` | on | nose, eyes and ears |
| `stick_width` | 4 | limb thickness |
| `face_point_size` | 2 | face point size |
| `score_threshold` | 0.5 | a joint below this score stays undrawn |

The output is the map, at the picture's own size.

Make the control map at the frame's size. A 512 px frame reads a 512 px
map.

## Check the map

Look at the map before a frames draw uses it.

- The ground is black.
- Each limb keeps the color `SDPoseDrawKeypoints` gives it. The arms,
  legs and head each read as their own colors.
- Both feet have points under the ankles when the feet are in the
  picture.
- The pose is the pose the frame should take. A standing picture makes
  a standing map.

A map with the limbs joined in another order, or drawn in other colors,
is made again from the picture.

## A pose the picture is not in

SDPose reads the pose already in the picture. A walk map comes from a
picture that is already in that walk pose, run through the same
workflow. The map of the approved standing picture is the standing pose,
and a frames draw that uses it draws a stand.

## Check the frame

Run the same workflow on the generated frame. The frame's map should
show the pose the control map asked for: the same stride, the same arm
swing, the feet where the control map put them. A frame whose map is
still a stand, when the control map was a walk, missed the pose and is
drawn again. A passing map lifts one foot; a read whose feet stay level
missed that lift. The lift reads each side's main leg, so a stray foot
dot below a lifted foot does not count as the foot on the ground. A front map keeps the shoulders apart; a read whose
shoulders collapse turned to a side view. A back view can keep the
shoulders apart and drop the face points, so a front map also asks the
read for those points. Either miss is drawn again. A frame can hold
that pose and still drop the plate's sleeves, so the near upper arm is
read against the approved picture. A frame whose upper arms turn bare,
take a sleeve color the plate does not wear, is drawn again. A
passing frame can miss on the first seeds, so the draw tries up
to eight times.

The pose map steers the pose. Denoise 1.0 lets that map move the
figure, including a passing step's lifted foot. The approved picture
steers identity through the IP-Adapter at weight 0.95, so the clothes
stay the reference character's, including a scarf the picture wears
and the prompt does not name. A framed sprite keeps empty margins
around the figure. The frame draw crops that figure and places it
large on the plain gray ground before the adapter sees it. Passed
whole, the margins fill the identity picture and the walk leaves the
plate. The picture is also encoded as the starting latent, for a run
that asks a lower denoise. A frame asked
only for a plain background still painted a room, and a walk frame
still painted a banner. The frames draw asks for "plain flat medium
gray background, empty studio backdrop, no scenery" and avoids
interior, room, window, columns, stone hall, furniture, detailed
background, scenery and landscape.
After the pose holds, the saved `sam3-segment` workflow finds the
character and the figure is placed on plain gray ground. Check that
the ground behind the figure is that plain ground.
