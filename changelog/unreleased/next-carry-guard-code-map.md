bump: patch
ship: yes
kind: fixed

The code map now carries tools/carry_guard.py (issue #2366, plan step 29): the carry guard the carry workflows run in CI stands in the Repo tooling row of design/code-map.md, placed by the map's own patch command, so the map's coverage check reads it in its row and the file is no longer unmapped. The map row is the only change; the guard's code is untouched.
