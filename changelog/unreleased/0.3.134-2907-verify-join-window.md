bump: patch
kind: fixed
ship: yes

- `dd clip verify`'s boundary machinery no longer assumes every part is longer than its classification window (DD #2907): the classification window at a boundary is bounded by the parts' own spans in the clip, so a part shorter than the window (the Attempt 5 specimen's legitimate 5-frame parts) classifies within itself and no frame is accused at a boundary it does not belong to; the splice search keeps a run its own boundary's claim stands nearer to, however close a neighbouring claim stands, so a short part's readable cut is measured instead of dropped; and a measured cut anchors at the first frame at or after the splice time, not the nearest frame to a seek-counted time, so the previous part's last frame is never sampled as the next part's first.
