"""DepthDriver's Apple Metal fixes for ComfyUI (Apache-2.0).

`dd setup --profile macos-6gb` copies this folder into ComfyUI's
custom_nodes/. It adds no nodes. On import it:

- checks whether this GPU computes a linear layer with a bias correctly,
  and when it does not, adds the bias after the matrix multiply instead;
- tells ComfyUI's memory manager about the Metal memory cap the profile
  sets, so models are unloaded before that cap is reached.

On any other device it does nothing.
"""
from . import mps

mps.apply()

NODE_CLASS_MAPPINGS: dict = {}
NODE_DISPLAY_NAME_MAPPINGS: dict = {}
