bump: minor
kind: changed
ship: yes

The generated surfaces render at the publish now, on GameRight's removal
build's disposition (GR #2027): no reader is owed a committed copy, and
committed renders no longer stand in merges. The roadmap and its badge
leave the tree and render at the Pages publish from design/roadmap.yaml;
the README's generated block retires to a pointer at the published
roadmap, and tools/roadmap_check.py judges the source alone (the closure
attribution that excused a stale committed render retires with it). The
code map splits: design/code-map-rows.md stands committed as the authored
source and the map renders at the publish. The MCP inventory and the CLI
command table render at the publish spliced into their documents, whose
committed forms carry a pointer where the table stands; docs/INDEX.md
stands as its published page's pointer whole; the showcase page renders
at the publish. The committed workflow API variant cache retires — no
reader stood — and the publish workflow (triage.yml) gains the render
act that produces all of it.
