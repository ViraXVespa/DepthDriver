# Seamless tile nodes for ComfyUI

Two small nodes, original to DepthDriver (Apache-2.0), that make a generated tile
repeat without a visible seam. They are the seam pass of the `tile-seamless`
workflow in `workflows/tile/`; that workflow does not run without them.

- **Seamless tile (latent roll)** (`DDSeamlessTileModel`) sits between the model
  loader and the sampler. At every sampling step it circularly rolls the latent by
  an offset derived from the step's timestep (aligned to the model's patch size),
  so the wrap seam keeps moving into the middle of the picture, where the model
  paints across it. The model's answer is rolled back before the sampler sees it.
- **VAE Decode (seamless tile)** (`DDSeamlessVAEDecode`) replaces the plain VAE
  decode in the tile workflow. It wrap-pads the latent with its own opposite edges
  before decoding and crops the pad off afterwards, so the decode does not shade
  the tile's border like a picture border and reintroduce a seam.

## Install

Copy or link this folder (`dd_seamless_tile`) into the `custom_nodes/` folder of
the ComfyUI install DepthDriver drives, then restart ComfyUI. There is nothing to
pip-install: the nodes use only torch, which ComfyUI already has.

## Notes

- The rolling wrapper only touches latents that are plain spatial grids (4 or
  more dimensions, rolled on the last two axes). Anything else passes through
  untouched, so the node is safe to leave in a graph while experimenting.
- Mind the two layouts: a latent is [batch, channels, height, width], but a
  decoded ComfyUI picture is [batch, height, width, channels]. The decode
  node's crop works in the picture's layout — reading the picture's axes in
  the latent's order once left the padded height in the tile and wrecked the
  vertical wrap while the horizontal measured fine (issue #128).
- Whether a given model's latent reaches the wrapper in that shape, and how much
  the seam improves, is exactly what a real run checks: generate a tile with the
  `tile-seamless` workflow, then run `dd img seams` on the result and compare the
  verdict with a run of the same seed and prompt without the seam nodes.
