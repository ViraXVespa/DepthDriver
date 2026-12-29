"""DepthDriver's OpenPose keypoint loader for ComfyUI (Apache-2.0).

Copy or link this folder into ComfyUI's `custom_nodes/` and restart ComfyUI.
The node reads one OpenPose frame and hands it to SDPoseDrawKeypoints.
"""
from .nodes import NODE_CLASS_MAPPINGS, NODE_DISPLAY_NAME_MAPPINGS

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
