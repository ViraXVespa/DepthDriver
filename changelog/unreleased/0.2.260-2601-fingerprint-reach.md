bump: minor
ship: yes
kind: changed

Smoke fingerprints: the driver identity is scoped by exercised
reach. A case's fingerprint carried one hash over the whole run
path, so any run-path change — a floor no case's run can trigger,
a panel identity only the agent route reads — owed fresh runs for
every tracked case. The driver part now carries one hash per leg
of the run path a case's run exercises: the shared core, the
review asker, the panels composition, the subject-record read.
A change owes re-runs only for the cases whose exercised legs it
touches; a leg no case exercises owes zero.
