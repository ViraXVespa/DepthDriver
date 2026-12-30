bump: patch
kind: changed
ship: no

The file-cap baseline's chain for `depthdriver/mcp/server.py` stands
closed at the file's measured size (GameRight issue #2860): the entry
recorded 239,612 bytes while its raises ended at 240,046 — DD #3139's
landing restated the entry to the measured size after its 434-byte
shrink and wrote no record for the shrink, so the span between the
chain's end and the entry stood covered by no record, and the landing
derivation refused any landing whose claim chained from the chain's
end. A restate record now succeeds the shrink record, carrying the
entry's 41 raise steps whole and stating the closure in its note:
the span is DD #3139's shrink, recorded there. The file itself is
unchanged.
