"""Pipeline drivers: each one fills a saved ComfyUI workflow, or does allowed work outside ComfyUI (Blender renders,
rigging tools, fixed post-processing). The image tools as recipe steps are `depthdriver.ops`; these are the steps
that make or finish the asset itself.

run.py     run one catalog workflow for a subject step (pick, compose, upload, fill, queue, save); `dd run`
finish.py  deterministic finishes: integer downscale + palette + hard alpha, frame strips
"""
