bump: patch
ship: no
kind: fixed

The claims bot now stands a claim up when the holder of a hand assignment posts `/claim` on their own issue. Before, that claim drew "you already hold this one" and changed nothing — no `claimed` label, no claim marker — while releasing the same hand hold wrote its release marker, so a reader of the issue's face read a stood claim as unclaimed (issue #2455, found by the probe suite's P-01 at hop H1). The bot's own claim, when it already stands, still answers as before, and a hand assignment whose holder never posts `/claim` keeps its standing read.
