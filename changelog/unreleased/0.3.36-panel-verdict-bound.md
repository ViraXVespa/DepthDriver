bump: patch
ship: yes
kind: fixed

The mesh panel verdict no longer reloads and converts the whole mesh on every call (issue #2361). `proportion.panel_verdict` — the verdict judges that run without a measure context rely on — memoises per file, keyed by the path and the file's fingerprint, so repeat calls on an unchanged mesh collapse into the first; and on a mesh past the raster's face limit the weld now runs on the loaded arrays themselves, so the Python conversion is paid only on the welded subset the capped raster consumes, never on every face the file carries. On the multi-million-face specimen that exposed the defect, the conversion alone cost minutes per call; the verdicts themselves do not move — the panel reading on any mesh is the standing route's reading, ordinary meshes first.
