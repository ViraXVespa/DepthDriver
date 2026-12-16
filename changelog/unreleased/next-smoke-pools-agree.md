bump: patch
ship: yes

The two Smoke surfaces now present the same review pools. A case that stands failed on a person's worded note and is parked under a known issue was counted in Known issues on the new Smoke page but in Reviewed on the old page, so the surfaces disagreed about where the case rests. A person's verdict and flag are now read from the one place the payload already computes them — the coverage accounting that rides on each case's row — instead of each surface re-deriving them from the notes in its own copy of the rule, and the new page's Known-issues and Dispositioned pools carry the same person-fail exclusion the old page's always had.
