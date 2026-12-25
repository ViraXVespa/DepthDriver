bump: minor
ship: yes
kind: added

The Studio now hides what a project does not use (issue #1780).
The [uses] mapping (depthdriver/catalog/uses.yaml) gains its action
half: every Studio action names the [uses] line that gates it, in
the kind half's shape, and `dd check` guards it the same way — a
new action cannot ship ungated. The resolver answers per action
(`Uses.action_open` / `action_why`) beside its per-kind verdicts.
The Studio's served listings follow the verdicts: an action whose
gate stands closed is absent from the step plans, the step states,
the command catalog and the recipe sheets, and so is an action
whose workflow kind the active hardware profile leaves out on
purpose. The feature destinations a use owns — Smoke and
Benchmarks under testing, Verify under review — are absent from
the shell's map while that use stands off, carried on /info as
`hidden_destinations`. Hidden means absent, not refused: a hidden
action's run still runs when asked for directly. Switching a use
back on brings everything back with no other change.
