bump: minor
kind: added
ship: yes

The catalog gains a depth-map workflow: `moge-depth`, a new `depth`
kind, running ComfyUI core's MoGe nodes (LoadMoGeModel,
MoGeInference, MoGeRender) over the pinned MoGe-2 ViT-L (normal) fp16
file in the geometry_estimation folder — the model DepthDriver #1062
chose, whose candidates entry this landing strikes. A depth map is
saved as a normalized depth picture at the input's own size, near
reading white and far black, consumable by reference like the
segmenter's mask; the kind takes no prompt. Its derived smoke case
feeds the silhouette fixture and is judged by a new deterministic
`depth` judge, which reads the map against the picture it was made
from: present, the fed picture's size, not flat, and the figure
nearer than its ground by a declared margin — so a flat map, an
inverted map and another picture's map fail by name. Planted proofs
for the judge stand in the geometric-judges tests (issue #1062).
