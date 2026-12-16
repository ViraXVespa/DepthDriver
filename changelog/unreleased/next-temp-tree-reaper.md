bump: patch
ship: yes

Test runs no longer leak their per-run temp trees for good (issue
#2205). A run that exits cleanly already removed its `dd-test-*` roots
at exit (issue #1630), but a killed or timed-out run never reaches that
cleanup, and its roots — up to ~40MB and ~5,000 files each — stood in
the temp dir forever; a build night of them filled /tmp. The test
harness now reaps before it creates: the first `fresh_game()` of a
process removes every `dd-test-*` root whose newest content is older
than six hours, an age a live run never reaches because it keeps
writing into its trees, and the age is read off the newest file in the
tree, never the root's own stamp, so a neighbour's long-lived but
active tree is never taken. Roots the process itself holds live are
never touched, and reaping is best-effort — a failure to reap never
fails a test run. The six-hour bound doubles as the diagnosis window:
a failed run's trees stand until it passes, then the next run reclaims
them. No test's behaviour changes; the trees were always scratch.
