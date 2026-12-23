bump: minor
ship: yes
kind: added

A subject record carries its creation provenance on itself (issue
#2547): `created`, the timestamp the store stamped when the record
came to be, and `created_by`, the acting identity that made it,
resolved the way a save's signature resolves (the caller's `by`, else
the host file's [me] name; no name known, none recorded). The stamp
is put on by `Store.create` — the one creation path every surface
shares, blank records and template copies alike, a copy taking a
fresh stamp with its fresh revision — and it is a system field
beside `rev`: no later save or merge moves it, and a record written
before the fields existed carries neither, unstated. The creation
also signs the record (`updated_by`), so the change record's
creation entries name their actor from the same fact — an unsigned
creation is why they named nobody. The subjects
read serves the record whole, so one call now answers who created a
subject and when, where before the question took git archaeology
across the store's changelog. The MCP create tool and `dd data
create` take the surface's standing `by` argument; the subject
schema and the game-data design record state the pair.
