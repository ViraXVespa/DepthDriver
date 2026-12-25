bump: patch
ship: yes
kind: fixed

The generated surfaces stand regenerated against the current
GameRight generator, at live GameRight main cb9b683d. The
workflows file's baselines comment now names state/baseline-
records/ in place of design/baseline-records/ — GameRight
PR #1980's docs-layout restoration moved the render — and
the roadmap surface re-rendered from the current board
(README, ROADMAP and the badge, with the docs baseline
banked in the same act), stale from the landings since its
last render. The committed surfaces had fallen behind the
generator's render a third time, so CI read them stale and
the generated context stood red on open pull requests until
this regeneration landed (DD #2807).
