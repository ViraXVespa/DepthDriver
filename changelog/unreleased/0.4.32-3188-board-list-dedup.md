bump: patch
ship: yes
kind: fixed

The GPU board list's empty-standing post to the lane card
(issue #2758) now posts when the standing changes, as its
protocol states — not every derivation cycle. The change test
hashed the posted text, and the text carries the derivation's
own derived-at stamp, so the digest differed every cycle and
the unchanged branch could never fire: one empty episode
posted 1,204 times (issue #3188). The digest is now taken
over the standing's canonical form — the composed cards with
the stamp excluded (the record_digest form) — so an unchanged
standing posts once per empty episode and a changed standing
posts afresh; the ready-lane clearing of the mark stands as
it was. Four new tests pin the posting act: a stamp-only
difference posts once, a changed standing posts afresh, the
digest compares the standing and not the stamp, and a ready
lane clears the mark.
