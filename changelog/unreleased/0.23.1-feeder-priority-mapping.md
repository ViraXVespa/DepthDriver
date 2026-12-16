bump: patch
ship: yes

The laptop queue protocol now declares how a staged GPU job's
feeder priority is set: it derives from the issue's
`priority:critical/high/medium/low` label (feeder 4/3/2/1; an
issue with no priority label stages at 2), so the feeder's
numeric order and the board's priority labels are one system
with the translation written down, instead of two scales the
staging hand re-translated per act (issue #2240).
