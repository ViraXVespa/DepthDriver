bump: patch
ship: no
kind: fixed

DepthDriver carries the same coupling tool as GameRight again (GR #2022): `tools/coupling.py` is now the small entry in front of the `tools/coupling/` pieces, byte for byte the files GameRight carries. With it come GameRight's derived install list (the setup reads the package list from the partner tree's own declaration and names a disagreement with the declared list) and the `--partner` flag for setting up one declared partner.

The roadmap check now reads GitHub issues in batches when its single board read cannot serve, so it makes far fewer requests and is much less likely to fail when GitHub limits those reads.
