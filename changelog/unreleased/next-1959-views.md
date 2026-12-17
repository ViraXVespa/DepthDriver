bump: patch
ship: yes
kind: fixed

Move 077's record is whole (issue #2293): the #1959 change — a record's project becoming the project's fixed id — recorded only the tracked view when it landed, so the thirty-four territory and thirty-seven workflow values it superseded stood unrecorded, their only home a derivation against the tree the change forked from. Two late records in the standing companion form now carry them, authored from that derivation (which reproduces the tracked record's supersedes and values exactly at the fork and merge trees): `PRE_1959_TERRITORY_ACTION_FINGERPRINTS` and `PRE_1959_WORKFLOW_FINGERPRINTS` stand as named views, each with its stale-read test, so an entry the laptop holds under a pre-1959 territory or workflow fingerprint reads stale by a pinned read instead of by live comparison alone. Nothing already standing is edited; the chain is append-only, and the pair numbers at landing like any in-flight record.
