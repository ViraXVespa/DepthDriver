"""``dd nodes``: the ComfyUI node packs — what the workflows declare,
what the shared registry pins, what this machine has installed.

The registry is `nodes/packs.yaml` at the repo root: each pack once,
with its repo, its license as a recorded field, its pinned rev and the
workflows that use it. `status` is the read-only three-way report;
`install` clones the pinned revs into ComfyUI's `custom_nodes/` after
printing the plan and asking — never unpinned, never silent.
"""
