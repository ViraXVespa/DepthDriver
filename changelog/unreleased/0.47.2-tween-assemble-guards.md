bump: patch
ship: yes
kind: fixed

Two of the clip ops now name their consequences at their own
surface. `img tween` places a layer by its anchor, and a position
key could set the layer mostly outside the frame while every op
in the chain reported ok (issue #2559): the op's result now
carries a warning for each such key, naming the visible fraction
and the placed box, computed from the layer's box against the
frame's box at the key — an authored off-frame placement stays
legitimate, and no default changes; its consequence is simply
visible where it is authored instead of only in the rendered
frames. And `img assemble`'s one-shot form held a full clip's
pictures and frames in memory at once, and a spec of the op's own
shape — 216 frames across three layers of 1280×720 pictures —
killed the MCP server silently, process and stream gone (issue
#2535): the op now estimates that load from the spec's own
declarations, reading only the named pictures' headers, and
refuses a spec past a 1 GiB ceiling in plain words before loading
anything, naming the smaller-units route its doc prescribes —
assemble each panel's segment on its own, then join the segment
clips with `dd clip join`.
