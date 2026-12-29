bump: patch
kind: changed
ship: no

The CI guard tools no longer keep hand-maintained copies that made ordinary changes need a tooling edit (issue #1854). The starter-type count rule and the command list in `cli/main.py`'s docstring are gone, the minigame fixture reads the shipped `checks.yaml` instead of carrying a copy, the field-notes README index is generated from `routes.yaml`, run-status phrases in workflow notes are a warning instead of a failure, and the VRAM, MCP prose and floor checks no longer hold prose or hand-kept tables. The minigame and starter phone e2e suites now run from one matrix job, still side by side and under the same check names.
