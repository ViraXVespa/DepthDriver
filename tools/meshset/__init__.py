"""The known-verdict mesh set and its evaluation harness (#801, slice 4 of #791).

The set is the court every mesh-reviewer configuration faces before
adoption (slice 5, #802): real kept and machine-failed meshes harvested
from the smoke ledger, plus constructed defects built from kept bases,
each enrolled with a known verdict and the measurements that prove it.
The manifest (manifest.yaml, in this folder) is the contract; the GLBs
live in a set home beside the smoke ledger, never in the repo.

    setlib.py    the manifest model, the enrolment measurements, verify
    construct.py the construction recipes, each verified at enrolment
    harvest.py   propose / enrol entries from a ledger + artifacts store
    run.py       the evaluation harness: suspicion -> corroboration -> flag,
                 scored per entry and per defect class against the bar
    protocol.py  the fixed review protocol (issue #2526): the protocol
                 ask around the production construction, and the
                 counting rules the judging applies to settled claims
    recreate.py  the recreation path (issue #945): plan states, per entry,
                 whether the repo's records state its recreation;
                 build rebuilds the constructions into a clean home and
                 verifies each against the manifest as it lands
"""
