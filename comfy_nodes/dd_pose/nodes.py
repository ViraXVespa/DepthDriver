"""Load one OpenPose frame for SDPoseDrawKeypoints.

The pose text is the OpenPose frame format SDPose itself emits:
canvas_width, canvas_height, and people with pose_keypoints_2d.
"""
from __future__ import annotations

import json


class DDPoseKeypoints:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"pose": ("STRING", {"multiline": True, "default": ""})}}

    RETURN_TYPES = ("POSE_KEYPOINT",)
    RETURN_NAMES = ("keypoints",)
    FUNCTION = "load"
    CATEGORY = "depthdriver"

    def load(self, pose: str):
        text = (pose or "").strip()
        if not text:
            raise ValueError("DD:pose is empty: the OpenPose frame was not filled")
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"DD:pose is not an OpenPose frame ({exc})") from exc
        frames = data if isinstance(data, list) else [data]
        if not frames or not isinstance(frames[0], dict) or "people" not in frames[0]:
            raise ValueError("DD:pose is not an OpenPose frame: no people list")
        return (frames,)


NODE_CLASS_MAPPINGS = {"DDPoseKeypoints": DDPoseKeypoints}
NODE_DISPLAY_NAME_MAPPINGS = {"DDPoseKeypoints": "OpenPose frame"}
