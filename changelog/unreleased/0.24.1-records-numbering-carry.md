bump: patch
ship: yes

The smoke fingerprint records' landing number now has a route to
main (issue #2238). A record is authored in flight unnumbered and
the gate refuses a numbered record in any pull request's diff —
with no exception for a numbering — so the #2212 assignment could
never itself land: numbering on the branch failed the guards, and
a direct push of the assignment to main is refused by the
protected branch, so the first records under the regime (issue
#1956's) stood on main still in flight form. The numbering now
rides the carry route the baseline growth ledger's render takes:
a change merges with its records unnumbered, and the new
fingerprint-records carry workflow runs
`tools/fingerprint_records.py land` on main after the merge and
pushes the assignment as its own mechanical commit under the
workflow's token, serialized so two landings never number at
once. The tool gains a `verify` verb — the landed read, run by
the carry before the numbering (the pushed tree must already fold
whole, in flight and all) and after it (nothing stands in flight
and the chain folds whole) — which names a record whose seq is
not the number its name carries, a duplicate pin, a malformed
record, and a record written against the wrong base. The carry's
first assignment numbers the standing #1956 records 076. The
check's rule is unchanged and now absolute in practice as well
as in wording: a numbered add that is not the numbering of a
standing in-flight record is refused, and every numbered add in
a pull request is.
