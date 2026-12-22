# Per-model derivations

Derivations of the direction vocabulary, one YAML data file per
model (schema `dd.derivation/1`, design/derivations.md): the
phrasings a model reads best for the shared direction vocabulary,
its strength defaults, its negative additions, its time scale,
and its known failure modes with the wording that avoids them.

Files here are the shipped tier. A game's own files, in its
`depthdriver/derivations/<model>.yaml`, stand in front of these.
Tuning findings land in the game's tier through
`depthdriver/style/derivations.py`'s `record_finding`.

No shipped file carries tuning claims nobody measured: the first
files here are written by tuning passes, not by hand at build
time.
