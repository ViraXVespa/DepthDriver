bump: minor
ship: yes
kind: added

New repo tooling: tools/rigset — the known-verdict rigged specimen corpus's machinery (DD #2708). setlib states the rig set's manifest contract (schema dd.rig-set/1); measure_blend and manufacture run inside Blender (direct measurement of a rigged artefact, and the named deterministic edits a specimen is manufactured by); verify re-derives every entry's verdict from fresh measurement under the class definitions in its docstring, none of it resting on the rig stage's build-time proofs. The corpus itself lives in its set home on the gpu-host, enrolled and verified whole under this tooling.
