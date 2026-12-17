bump: patch
ship: yes
kind: fixed

Claims now move the board's `desk:` label with the claim, as the claim
convention prescribes. `/claim desk:<desk>` names the claiming desk (the
Author's 2026-12-13 ruling: the argument, with claims.yml's new `desks:`
login mapping as the fallback when no desk is named); the claim takes the
label from whichever desk stood there and records it, and a release — the
holder's or the idle sweep's — returns the label to that desk, or to
`desk:pool` when none stood. A desk the repository does not carry refuses
the claim, naming the desks it does. The `state:` half of the original
report needed no change: the label consolidation had already retired the
`state:` spellings, and the `claimed` label a claim adds is the state move
route.py's derivation reads.
