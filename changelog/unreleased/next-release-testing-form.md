bump: patch
ship: no
kind: changed

CI carries no Python version matrix any more (issue #2692): every standing job runs the one working version — 3.15, declared for the generated workflows in coupling.toml and carried into the hand-owned ones — and a new hand-dispatched workflow, release.yml, runs the full unit suite on 3.11 and 3.13 in one pass at release time, so the version spread is caught once, at release, instead of being paid for on every PR, push and night. The floor leg stands unchanged; whether it retires under this form is the open question the issue records.
