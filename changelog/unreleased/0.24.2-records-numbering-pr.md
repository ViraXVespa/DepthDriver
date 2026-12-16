bump: patch
ship: yes

The fingerprint records' numbering takes its second shape
(issue #2238, reopened). The carry workflow landed by the first
shape cannot push its assignment: branch protection's required
status checks decline a direct push that brings no checks
(GH006, in the failed run's log), and the baseline-growth carry
fails the same way for the same reason. The numbering now lands
as its own pull request — a branch off current main with
`tools/fingerprint_records.py land` run on it, carrying only the
assignment — and the gate's check learns to read exactly that
shape: a diff is a numbering only when every removed record is
an in-flight record standing at the base, nothing standing is
edited, and the added records are precisely the assignment the
plan computes over the base's standing chain, each the removed
record itself with only its `seq` written. A numbering with
altered contents, a number the plan does not assign over the
merge-base, or another change riding along is refused per file
by the standing rules, so a numbering computed against a stale
base is refused and cured by running `land` again on the moved
base. The carry workflow is removed. `verify`, the landed read,
stands as landed by the first shape.
