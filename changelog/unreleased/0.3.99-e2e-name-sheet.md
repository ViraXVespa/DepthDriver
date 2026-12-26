bump: patch
kind: fixed
ship: yes

- The served-demo click-through (tests/e2e/pages_demo.py) now drives the studio's name sheet: on a machine with no name on the host file, the session's first record post raises the sheet ("What name goes on this?") and the post waits behind it, so the "It worked" answer never reached the serve and the walk's answer step failed on every board run while passing wherever a name stood (DD #2849). The walk dismisses the sheet through its "Not now" route — the designed unnamed path — and the serve's own output is kept to a log in the shots dir instead of being discarded, so a board failure carries the serve's words in the artifact.
