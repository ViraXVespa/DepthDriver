bump: patch
ship: no
kind: fixed

The seam-1808 fingerprint move's two companion records (issue #1808) named the move's own record by its in-flight filename; the numbering's rename would have left that removed path named in the numbered records (prove's diff-drift, on the abandoned numbering PR #2386). The two notes now name the move's record without its filename (issue #2387). No record values, supersedes or pins move.
