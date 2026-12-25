bump: minor
ship: yes
kind: added

A story scene's panels gain authored animation (issues #2579,
#2567). An animations table on the panels step declares, per
panel, the elements that move or hold over the shot — the
element, the layer it stands on (frame, environment, subject,
detail), its timing shape (hold, ramp, steps, loop), the
change's two ends, its own words, and when in the shot the
change falls. An in-place change inside a held composition is
one row whose from and to both stand. The film compile speaks
a panel's animations in its segment's prompt and carries them
in the segment as data for the execution leg to stage; a
still's packet never carries them. The scene check judges the
table against the scene's panels and the shape and layer
vocabularies, and a change must state both of its ends.
