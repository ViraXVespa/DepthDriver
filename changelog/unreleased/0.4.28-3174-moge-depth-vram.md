bump: patch
kind: fixed
ship: yes

The catalog's `moge-depth` row now carries its measured CUDA peak: `vram_mib: 10958`, where the row stood at `null` (issue #3174). The figure is the gpu-host's standing smoke-ledger measurement — `workflow:moge-depth` on VINCENTV-LAPTOP, profile `16gb`, verdict pass, the ComfyUI process peak the run's poll measured, recorded on issue #1062 — carried into the catalog with its provenance on the change; no new measuring run was owed, the ledger already held the figure.
