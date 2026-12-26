bump: patch
ship: yes
kind: fixed

The GPU feeder's route standing now compares timestamps as instants, not strings (issue #2394). A staged_at is stamped by the staging machine in its own offset and a result's finished_at by the laptop's runner in its offset, so the string order of the two could disagree with their instant order: a route whose job was refused on the live queue read as re-entered — unbroken — because the staging stamp's UTC hour string-sorted after the failure's local hour, and the broken-route flag never stood in the feeder's state (the outcome record on the entry itself was correct). Route-event ordering, the per-route latest staging, and the re-entry test now all compare parsed instants, with a string fallback for a shape that does not parse.
