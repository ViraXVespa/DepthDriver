bump: patch
ship: no

Baseline growth records are no longer appended to the shared
growth ledger by hand in the change that raises a baseline. A
change that raises a size baseline re-saves it with its raise
record standing on the entry (the reason and the authorising
issue, written by the check's own save), and the ledger's
record is assembled at landing from that raise by the
GameRight machinery and judged on the landed tree — so two
landings can no longer collide on a hand-carried tail, and a
record's words are the raise's words by construction. The
baseline pawl now guards the ledger's own properties
(append-only history; records added in a change are the
landing assembly's, in the raise's own denomination) instead
of demanding a record in the same change.
