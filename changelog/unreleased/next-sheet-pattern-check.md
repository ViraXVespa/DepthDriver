bump: minor
ship: yes
kind: added

The check surface gains a pool-sheet pattern read (issue #2400):
`dd data sheet-patterns` (and the MCP tool `sheet_patterns`) reads
every current pool picture of every subject — or one subject's —
splits multi-view sheets into their panels, and compares pattern
presence per colour region across the views of a sheet set and,
view by view, across the subject's sibling sheets. A region's
pattern is measured two ways: how thin its interior line colour
runs, and how short the region's own colour runs are chopped — a
lattice scores high on both, ordinary shading fails at least one.
A pattern standing in exactly one view is reported as a candidate
with the subject, sheet, file, view, region and the measures in
every compared view. The read exists for the recorded defect
class: a plaid crosshatch on one view's garment teaching itself
to every generation from the pool while the other views stand
solid. Candidates only — whether a flagged variation breaks a
subject's canon or is a legitimate variant is a person's call,
and the check edits nothing: no store write, no image edit.
Pictures under the read's height floor are named as too small to
read rather than read badly. Proven on planted departures in
the tests: a plaid front caught on a multi-view sheet and across
single-view files, a consistent sheet silent, the store and its
pictures byte-identical after the read.
