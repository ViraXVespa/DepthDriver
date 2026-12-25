bump: minor
ship: yes
kind: added

The scene check gains the scene-level notation law (issue
#2623). A pass over a scene's panels in order, their action
notation parsed as one body, judges the three cross-panel
rules no per-panel check can state: an action stated as an
action in exactly one panel of the scene (the same step in
two panels plays the beat twice, and both panels are named);
hand state restated across panels (a prop held in a different
hand, or a different holder's, with no handoff spelled in the
step's ends is named); and a placed prop moving only through
an action (a prop key declared with different look text in a
later panel, with no action step there naming it, is a
continuity break). A panel whose notation does not parse is
skipped — the per-panel check already reports it — and what
no panel states is not judged, the law's stated limit.
