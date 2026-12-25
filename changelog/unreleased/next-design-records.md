bump: patch
ship: no
kind: added

# Design records for project uses, outputs and subject operations (issue #1949)

- New design doc `design/project-uses.md`: the `[uses]` declaration, the one resolver, the mapping file, the agent clamp, presets and the init tree — the standing record of the design decided and built under #1779.
- New design doc `design/subject-operations.md`: the shared subject-operations layer, one writer per operation under one rule set (the 2026-12-13 rulings: agents get the same gates as people, step and picture approvals through the layer, per-agent approval permissions), the agent package, and the layer map from #1792, #1793 and #1794.
- `design/routes.yaml`: new doors `project-uses` (Config & host, Setup) and `subject-operations` (Core store & flow, MCP server); the `output-targets` door gains Godot delivery and Export; Config & host, Setup, Godot delivery and Export leave `doorless_systems`.
- `design/README.md`: index rows for both new docs.
