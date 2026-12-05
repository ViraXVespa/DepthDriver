"""Talking to ComfyUI: queue saved workflows, upload inputs, fetch outputs, keep one model family loaded.

client.py   HTTP client (queue, wait, upload, fetch, interrupt, /free) and the resident-model guard
workflows.py load a saved UI-format workflow, convert it to the API format, fill nodes titled DD:<input>
"""
