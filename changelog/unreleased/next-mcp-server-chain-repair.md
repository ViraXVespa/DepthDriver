bump: patch
kind: changed
ship: no

The file-cap baseline's chain for `depthdriver/mcp/server.py` stands
closed at the file's measured size (GameRight issue #2860): the entry
recorded 239,612 bytes while its raises ended at 240,046 — DD #3139's
landing restated the entry to the measured size after its 434-byte
shrink and wrote no record for the shrink, so the chain stood ending
434 past its entry and the landing derivation refused any landing
continuing it. A closing record now succeeds the shrink record,
carrying the entry's 41 raise steps whole and appending the shrink
itself as the closing step, 240,046 to 239,612, under DD #3139. The
file itself is unchanged.
