bump: minor
kind: changed
ship: no

The coupling tool's copy in this tree is now a generated copy (DD #3183, retiring the byte-identical hand-carry of GR #2022). The tool's one home is the coupled GameRight tree: `tools/coupling.py setup` writes this tree's copy from that tree, `advance` refreshes it when that tree moves, the copy is marked as generated in its header and never edited here, and `status` reads the copy's drift against its source and names a copy standing behind. A fix to the tool lands in GameRight's tree through GameRight's doors and reaches this tree by the pull, as content. A source that does not yet carry the generated form is not generated from — the copy stands as committed and the verbs name the standing.
