bump: patch
ship: yes
kind: added

Composed packets are now read for duplicated material (issue
#2777): an entry standing more than once inside one composed
string, or a block of entries repeating as a block, is named on
the composition result as a `duplicated` record — the repeated
terms and blocks, per field — and `dd check` names the same
accretion in the packets a game's recipes compose, in plain
words. The read is on the entry grammar composition already
judges negatives by, whole-entry and case-insensitive, and it
counts and names only: no packet's text is altered by it. The
accretion it catches entered downstream of composition's own
entry-grain dedupe (issue #2574) — Attempt 5's leg-1 packets
all carried the same eight-term block twice in one negative,
visible until now only to a reader's eye.
