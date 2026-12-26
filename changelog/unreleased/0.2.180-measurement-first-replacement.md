bump: minor
ship: yes
kind: changed

The smoke VL review's measured properties are replaced, not
arbitrated (issue #2357, the measurement-first alternative from
issue #2340's smoke-surface verdict). For every property the
deterministic layer measures — guide fidelity, residual noise,
the seam score, mask coverage and mask placement on the part the
fixture names, the figure read against its reference, and the
picture judges' blank and colour gates — the measure is now the
recorded verdict: every review record carries the entry's measured
verdict per property, read at the judge's own lines, and a review's
claims about those properties carry no verdict weight. A failed
review whose claims the measures all dispose of writes no flag,
whichever way the settlements fall: refuted means the measure
passes the property the reviewer failed, and corroborated means
the measure fails it where the machine judge already failed the
case at the same lines. A flag now stands only on what no measure
settles — the residue of content, quality and detail the review
still judges by name — on a sentence naming nothing measured, or
on a claim the entry carries no reading for. Two settlements are
new: a mask-placement claim settles against the mask judge's
head-region read (issue #1767's measure), and a figure claim
settles against the figure judge's gates, the raised-arm reach
among them. Blank and colour claims now settle on every
picture-family judge, since the picture checks run inside all of
them.
