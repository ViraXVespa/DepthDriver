bump: patch
ship: yes
kind: fixed

The generated surfaces stand regenerated against the current
GameRight generator (issue #2782). The `generated` check stood
red on main itself: the committed surfaces had fallen behind
the render the live generator produces — CI renders with the
coupled GameRight checkout at its live main, so a committed
surface goes stale in place as the generator moves. The
regeneration is the generator's own output, whole: ROADMAP.md
and roadmap-badge.json carry the board's current count (160 of
296 done), README.md carries the lines the roadmap surface
feeds it, and design/docs-baseline.json records the roadmap's
new size. The workflows file itself renders fresh under the
current generator and does not move.
