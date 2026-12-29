bump: patch
kind: fixed
ship: yes

The macos-6gb ComfyUI start stops with a Metal error when Metal is
not available. It does not fall through to CUDA.
