bump: minor
ship: yes
kind: added

The reporting chain gains its end-to-end propagation suite (issue #2354): `tools/probes.py`, scripted probes with known answers injected at the chain's sources — a claim posted and released on a denominated probe issue, a feeder entry staged and unstaged, a merge watched into the smoke watcher's own log and the studio payload, a status packet and its composed report read under a probe requester — with every downstream read surface checked against the injected truth and every divergence filed as a defect against the hop that lost the signal, never against the probe. Each probe is a five-part record (injection, known answer, read-back set with settle windows, tolerance, cleanup) written to an append-only run ledger before its act; a read-back refuses to judge before its window elapses, and the suite's exit is the divergence ledger, never a pass claim.
