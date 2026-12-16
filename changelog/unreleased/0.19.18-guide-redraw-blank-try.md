bump: patch
ship: yes

The Studio's guide-redraw loop no longer crashes when a redraw
comes back blank. A try the guide checker reads as empty carries
no overlap score; the loop now compares tries by the checker's
own ordering, in which a scoreless try counts as the worse
drawing, so a blank try is discarded and redrawn instead of
raising KeyError and losing every drawing the run had already
made. When every try comes back blank, the first stands as the
best of what came back and the result is marked for redraw.
