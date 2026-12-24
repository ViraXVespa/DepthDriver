bump: minor
ship: yes
kind: added

A story scene's panels can now stand as one another, and its
props carry state (issues #2566, #2565). A panel row names the
panel it stands as and states in its own words what changes;
the composition inherits the named panel's picture under the
row's own stated fields and speaks the difference as its
closing sentence, and the scene check judges the references —
an undeclared source, a panel standing as itself, a circle, a
difference with no source. A props table on the panels step
sets a prop's count, position and arrangement on a panel, the
state carrying forward field by field until a later panel
changes it; the state standing in a panel rides its film
segment as data, and the check judges the table's rows against
the scene's panels.
