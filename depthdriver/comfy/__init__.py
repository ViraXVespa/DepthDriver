"""Talking to ComfyUI: queue saved workflows, upload inputs, fetch outputs, keep one model family loaded.

client.py   HTTP client (queue, wait, upload, fetch, interrupt, /free) and the resident-model guard
workflows.py load a saved UI-format workflow, convert it to the API format, fill nodes titled DD:<input>
variants.py  generated API-format cache under workflows/api/<id>.json (nothing reads it at runtime);
             workflow_variant_problems and workflow_loader_problems are wired into dd check;
             regenerate with python -m depthdriver.comfy.variants
pairs.py     the still/edit pair guard: workflow_pair_problems, wired into dd check beside the variant guard;
             deliberate file and recipe divergences stand in its exemption tables, each with its reason
"""
# python -m depthdriver.comfy.<module> (the variant rebuild, and the rest)
# loads this package first. From a game root the content folder shadows
# the install; release it before any submodule imports package names.
from depthdriver.__main__ import release_game_shadow as _release_game_shadow

_release_game_shadow()
