"""Live smoke runs: real workflows and studio actions, run through DepthDriver's
own machinery against a real ComfyUI and judged by the checkers DepthDriver
already has (docs/SMOKE.md).

Cases are derived from the catalogs (every saved workflow), with hand-declared
action cases and overrides in depthdriver/catalog/smoke.yaml. Results land in a
ledger beside the machine's host file; coverage is computed from the catalogs
plus the ledger, so what is untested is always visible.
"""
