bump: patch
ship: yes
kind: fixed

The dataset schema's canonical hash pin is re-pinned (issue
#1013). Piece A's landing (PR #2433) legitimately changed the
schema — the manifest's `kohya` record — without the re-pin the
pin exists to force, so `test_schema_ids` stood red on main and
every PR composing over main inherited the red. The pin now
carries the changed document's hash, the maintenance act of
b8a8cf3db repeated; no schema content changes here.
