bump: minor
ship: yes
kind: added

The wang tileset's joins are measured, and the measure is the
recorded verdict for them (issue #2357, slice 2). A wang entry
carried no seam score: the set's tiles are painted one by one and
packed into a sheet, and nothing read how they meet, so a review's
seam claim on a wang case settled against nothing. The join read
now stands in imaging/tile.py beside the seam score: for every
pair of tiles the peering rules admit side by side, the colour
step across the join is compared with the typical step inside the
two tiles, at the seam score's own lines. The runner folds the
read into the wang entry the way judge_tile folds its score,
failing the case on a seam verdict — so the seam property's
recorded verdict stands on wang entries as it already did on tile
entries, and a seam claim settles against the entry's own
measurements. The read stands only on the packed atlas the wang
action writes; a sheet of any other shape keeps the picture
verdict alone and carries no score. Validated by construction: a
set composed from its two materials through the tiles' own masks
reads no join step at all, and a tile painted with its materials
exchanged reads a visible seam.
