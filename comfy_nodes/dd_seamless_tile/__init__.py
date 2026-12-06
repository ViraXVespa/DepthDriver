"""DepthDriver's seamless-tile ComfyUI nodes (Apache-2.0).

Copy or link this folder into ComfyUI's `custom_nodes/` and restart ComfyUI.
No dependencies beyond what ComfyUI itself ships (torch).
"""
from .nodes import NODE_CLASS_MAPPINGS, NODE_DISPLAY_NAME_MAPPINGS

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
