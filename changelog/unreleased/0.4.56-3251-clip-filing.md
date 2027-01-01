bump: patch
ship: yes
kind: fixed

An agent answer's filing never overwrites a standing file: where
an artifact's plain destination and its renamed form both stand
taken by other takes' bytes, the filing refuses, naming the
collision, instead of silently overwriting the renamed form's
file (wave 2's S01 overwrote Attempt 6's standing clip this way).
Register-back now reads its done state against the row set: a
saved file a standing row holds under a different sha256 — the
bytes under a registered name changed without a filing of their
own — fails the filing, naming the disagreement, rather than
leaving the row claiming its hash over another take's bytes
while the job reads done over an empty added list. The same
take under its registered name still files nothing new, and a
standing file already holding the answer's bytes is still
reused at either name (issue #3251).
