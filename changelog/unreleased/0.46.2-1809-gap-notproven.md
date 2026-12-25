bump: patch
ship: yes
kind: added

The checkers' `notProven` lists now carry the #1807 family's standing
gaps in the owning checker's own words (issues #1809, #1811, #1812,
#1814). A picture review's result states that it does not rank the
takes that pass against each other and that nothing checks a mirrored
facing's handedness; the animation QA result states that it does not
judge whether the clip performs the action that was asked for, nor
whether a dressed layer still matches the item picture it was dressed
from; and the auto-tune report (`dd.tune/1`) now carries a `notProven`
list of its own — no redraw-against-the-guide turn, no frame-in-sequence
context, and no layer leak/coverage check behind a dressing edit —
printed in report.md under "Not proven" as well as standing in
report.json. The same-character gap (#1809) already stood carried by
the review's neighbours entry and stands unchanged. No checker's
verdicts change; the lists state what a pass does not establish, so a
green result cannot be read as covering a judgment nobody made.
