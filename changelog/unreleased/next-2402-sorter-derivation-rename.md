bump: patch
ship: no
kind: changed

The issue sorter's board-finish comment concept is renamed to what it
is — the derivation record (issue #2402). In tools/route.py the concept
stood under the house's banned accounting word: the head constant, the
reader function, the derivation's source string, and the two files'
docstrings and test names carried it. All rename in the derivation
vocabulary — DERIVATION_HEAD, derivation_comment(), "derivation
comment" — and the stored forms do not move: the comment is still found
by its `Board finish` head line and still carries the `Predicted row:`
field, so no board record changes and the sorter derives every open
issue exactly as before (verified against a full-board snapshot taken
before the rename).
