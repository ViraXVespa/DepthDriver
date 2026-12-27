bump: minor
ship: yes
kind: changed

The agent surface closes to the Studio route (issue #2873): no
MCP tool writes the store except through the Studio's operations,
and the `dd data` CLI writes through the same operations, its
own-Store write path retired. The Studio's operations carry the
data writers as their bodies on the Studio's store, and the set
family carries the Studio's step gate — through a gate hook the
Studio's set operations supply to the writers — so an agent write
is judged by the one rule set: a field of an approved step refuses
an agent write as it refuses the Studio's own, and a value the
field spec refuses is refused on every route alike. The surfaces'
answers are unchanged — same tools, same commands, same words —
and a test stands guard: a data writer imported by the agent
surface or the CLI fails it.
