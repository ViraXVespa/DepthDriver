bump: minor
ship: yes
kind: added

Projects can now declare what they use, in a `[uses]` table in
depthdriver.toml (issue #1779): where media comes from (`local`,
`agent`, or `mixed` per kind of asset), whether characters get 3D
models, how things move, and the rest of the sixteen lines — review,
video, sound, voice, world, paperdoll, sprite look, scenes,
gameplay, source material, testing, delivery, datasets. `dd setup`
downloads only the model files for the kinds the project uses (and
the active profile picks), naming each kind it leaves out and why;
`dd doctor` scopes its checks the same way — a missing Blender is a
note, not a fix, for a project with no 3D bodies and no 3D rig, and
the model files it judges are the used kinds' files. A project with
no `[uses]` table keeps everything it has today. An agent whose
declared capabilities do not cover a toggle turns that toggle off
in effect, in plain words; `sprite_look = "stacked"` is refused in
plain words until sprite stacking is designed (issue #1944).
