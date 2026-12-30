bump: patch
ship: no
kind: changed

CI's extras legs are gated by the change-set classifier (issue #3126,
the CI-efficiency lane's first landing on issue #3096). The `extras
(cv)` and `extras (studio)` legs each run whole when the change
touches their set's declared terrain — a new `extras:` section in
design/affected.yaml, in the guards registry's shape — and stand
down when it does not: the leg's job succeeds in seconds and posts
the standing skip verdict (job summary, warning annotation, and a
companion `extras (<set>) — SKIPPED (not run)` check run, issue
#1002's form), so the required contexts stand on every PR and their
green reads as a skip, not a pass. `tools/affected_tests.py` gained
`--extra-needed SET`, answering in-process from the declaration: a
full trigger stands every leg up, and a set with no declared
terrain (e2e today) is never stood down. No test is removed and no
selection is narrowed — only the run's condition moved. On the
census's words-class specimen the two legs spent ≈11–15 of the
≈41 wasted runner-minutes; the class prices at ≈80–120
runner-minutes per 12 PRs.
