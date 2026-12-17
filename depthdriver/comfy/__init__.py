"""Talking to ComfyUI: queue saved workflows, upload inputs, fetch outputs, keep one model family loaded.

client.py   HTTP client (queue, wait, upload, fetch, interrupt, /free) and the resident-model guard
workflows.py load a saved UI-format workflow, convert it to the API format, fill nodes titled DD:<input>
variants.py  generated API-format cache under workflows/api/<id>.json (nothing reads it at runtime);
             workflow_variant_problems and workflow_loader_problems are wired into dd check;
             regenerate with python -m depthdriver.comfy.variants
pairs.py     the still/edit pair guard: workflow_pair_problems, wired into dd check beside the variant guard
"""
