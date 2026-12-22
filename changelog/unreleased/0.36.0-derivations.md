bump: minor
ship: yes
kind: added

The direction vocabulary now renders per model (issue #2546).
A derivation — one YAML data file per model, in a game's
`depthdriver/derivations/<model>.yaml` or shipped in the repo's
`derivations/` — carries the phrasings that model reads best for
the camera, action, timing and lip-sync vocabulary, its strength
defaults, its negative additions, and its known failure modes
with the wording that avoids them. The film compile renders a
run through its model's derivation and the run record names the
derivation and its version beside the model; a model with no
derivation gets the vocabulary's plain rendering, exactly as
before. Tuning findings land as derivations, written into the
model's game file by a named act, so the knowledge stays
portable and the community can contribute a derivation for a
model they run.
