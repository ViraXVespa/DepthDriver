bump: patch
ship: yes
kind: fixed

The review node's standing geometry, completed (#1904, in the
Studio remainders batch): the stand's group advance reads the
presented group against the review node's internal geometry, and
the batch's scale snaps inside the node moved that resting
geometry past the e2e's tolerance. The node's internal spacing,
its badge padding and its field padding keep their standing
values under a named counter-rule in the Smoke dress; the leg's
scales apply everywhere else on the surface, and every control
inside the node keeps the 44px tap floor.
