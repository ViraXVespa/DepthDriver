bump: minor
ship: yes
kind: added

A story scene's panel rows can now author the transition into
each panel (issue #2544): a `transition` column over a small
vocabulary — cut, dissolve, fade (through black), match — with
its length in seconds beside it where the kind takes one. The
scene check judges the values the way it judges a panel's camera
values; the film compile carries each segment's transition in
the plan as data (never spoken in a packet — transitions are
composited in post, never rendered), and `dd clip join` executes
a scene's transitions as authored through a per-boundary list
(`--transitions`), its manifest recording each boundary it
executed and `dd clip verify-join` holding each boundary to its
own recorded fade.
