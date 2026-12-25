bump: patch
ship: no
kind: fixed

A style pack's second step of a kind no longer vanishes from the chain (issue #1905). A pack that names a kind again in the same stage — pixelate early in Shape and again in Finish, the shape the signal chain names as the point of step instances — now contributes every step it names: pack instances are numbered (`pack:<stage>:<kind>`, then `-2`, `-3`, …), and the chain no longer treats a type's own step as satisfying the pack's step of that kind, wherever either sits. Where a type's own step and a pack's step of a kind overlap, both stand — the Author's ruling on the issue (2026-12-13): neither is silently dropped, the overlap is flagged to the user in plain words where the pack is chosen and in `dd check`, and each step can be switched off on its own by its instance id, so the numbered steps are individually addressable in a subject's chain edits.
