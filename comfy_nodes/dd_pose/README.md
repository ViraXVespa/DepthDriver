# dd_pose

Loads one OpenPose frame for `SDPoseDrawKeypoints`. The pose-draw workflow
uses it so a frames run can draw a walk map in the limb order and colors
the OpenPose ControlNet reads.

`dd setup` copies this folder into ComfyUI's `custom_nodes/` when a picked
workflow declares it.
