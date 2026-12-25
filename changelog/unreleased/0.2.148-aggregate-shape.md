bump: patch
ship: yes
kind: fixed

The mesh-set eval's aggregate no longer dies on a record shape it
does not recognise (issue #2325). `score_configuration` checks its
rows and entries before scoring and refuses a mismatch in words —
naming the row, the key it lacks, and, for the shape the #2176
diagnosis run actually handed it (the set's entries where the rows
belong), the likely swap — instead of the bare `KeyError: 'entry'`
that killed that run's aggregate after all six readings were
complete. And a run whose aggregate fails now writes the failure
into the output record where a reader looks for the summary,
readings attached, and exits failed: a crashed aggregate can no
longer leave a run with neither a summary nor a word about why.
