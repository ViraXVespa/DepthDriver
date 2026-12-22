bump: patch
ship: yes
kind: added

The export contract now lifts a subject's timing beside its frames
and sheets (issue #2704, the VFX audit's G2, issue #2699): `fps`,
`loop`, and `blend` — the frame rate the frames play at, whether
the clip loops, and how the frames blend with what is behind them —
stand at the top level of the exported subject document, lifted
from the section that states them, each in the shape the type
states it. The VFX type states all three as fields of its art
step, so an exported effect now tells the game reading it how its
frames are meant to play; before this, the timing stayed inside
the art section as the type's own business and the document a game
reads could not time a clip from the contract's headline data.
The sections' own statements stand untouched — the lift copies
the keys up, it does not move them — and no other subject type's
export changes: no other type states these keys.
