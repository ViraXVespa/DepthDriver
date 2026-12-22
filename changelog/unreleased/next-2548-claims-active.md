bump: patch
ship: no
kind: fixed

The claims bot's release now takes the `active` label off in the same act as `claimed`, so a released issue no longer stays marked active on the board after the hold is freed (issue #2548). The idle sweep uses that same act. The claim path is unchanged and still applies `claimed` alone.
