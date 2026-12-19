bump: minor
ship: yes
kind: added

The agent-route run for a panels step now names its panel row on
the way back (issue #2513): the step request (dd.step-request/1)
carries the run's panel under `panel`, `generate_answer` and
`dd run-answer` accept the panel identity, and register-back files
the answered artifact against that panel row — so art_needs'
per-panel count moves as panels land: missing loses the panel, and
the step reads finished when every row holds an approved picture.
An answer naming a different panel than its request names is
refused in plain words and never filed; register-back likewise
refuses a panel the step's table does not hold, and a panel named
for a step holding no panels table. An answer that names no panel
files against its request's panel.
