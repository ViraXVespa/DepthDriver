bump: patch
kind: fixed
ship: yes

- `dd doctor`'s Blender verdict is scoped to what the project calls for (DD #2504): on a project running on the agent route whose resolved `[uses]` ask Blender for rigging only through the resolver's defaults — the project itself declares no 3D bodies or 3D rig animation, and no subject in its store holds a 3D body — a missing Blender stands as a note, not a fix, in the form DD #2392's cure established for ComfyUI. A project whose own `[uses]` declare 3D bodies or rig animation, whose store holds a subject's 3D body, or which declares nothing on the local route, keeps the fix in its standing words.
