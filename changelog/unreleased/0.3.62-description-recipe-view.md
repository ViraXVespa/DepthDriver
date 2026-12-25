bump: patch
ship: yes
kind: fixed

A description run no longer carries two views for a hand to resolve (issue #2493). The enemy description recipe stages "front view" — a design sheet's view — while a subject's look can name the view its delivery needs (Attempt 002's tower-defense pests all ask "side view facing left" for a sprite that walks the path); composition joined both into one packet, and on the local route the recipe's front view could win and deliver a sprite facing the player. When the subject's own words name a view and the recipe's prompt names a different one, the recipe's view phrase now stands down and the subject's view rides in its own words, with the swap recorded on the composition's scoped record — the same never-silent form as the subject-scoping declarations. A look that names no view, or the recipe's own view, composes exactly as before, and a caller's own prompt for a run is the caller's ask and stands either way (issue #2493).
