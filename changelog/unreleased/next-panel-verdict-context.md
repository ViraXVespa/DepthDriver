bump: patch
ship: yes
kind: fixed

Mesh judging no longer reloads the whole mesh for every panel claim a
reading raises (issue #2321). The panel check settled each panel claim
by loading, welding and rastering the judged mesh from disk — on a
dense mesh about twelve seconds a claim — so one fail reading whose
explanation classified into hundreds of panel claims burned hours in
silence. The panel verdict now rides the per-entry corroboration
context: it is read off the front raster the context already computes
when it loads (the same reading the path verdict returns on the same
mesh), computed once per entry however many claims ask, and a context
without the raster falls back to the path verdict memoised the same
way. Judging also names itself as it goes: a settling long enough to
cross the progress interval writes claims-settled-of-total lines to
the run's log, and the judged record — the meshset run's judged block
and the smoke review's corroboration block alike — states the claim
count the reading raised, a signal about the explanation that was
invisible in the record before. No verdict changes: the settled
claims, profiles and judged states are byte-identical to the pre-fix
record, audited in the #2092 fixture.
