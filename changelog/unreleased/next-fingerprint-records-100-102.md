bump: patch
ship: yes
kind: fixed

The #1013, #2313 and #2403 fingerprint records take their standing
numbers (issues #1013, #2313, #2403): the records that landed in
flight form with the kohya training section, the delivery-target
seam, and the remaining-code rename — each moving smoke cases'
fingerprints — stand as records 100, 101 and 102, numbered by
`tools/fingerprint_records.py land` in the route issue #2238 settled,
in the order the moves landed. The assignment is the whole change,
judged as the pure numbering it is; it is carried here because the
#2390 move's records, drafted against the same base those moves
forked from, reconcile against the numbered chain.
