# How DepthDriver Works — Mesh / 3D

Mesh is DepthDriver's 3D system: it takes a picture to a 3D form, refines what it gets, and checks proportions. It is the bridge between the pipeline's 2D work and the game projects that consume 3D — a subject that exists as images can be carried into a mesh, and the mesh path has its own place in the generation catalog.

## Features

- **Picture-to-3D** — a mesh is derived from a picture (`depthdriver/mesh/`).
- **Refine** — a mesh can be refined after its first pass.
- **Proportion checks** — the resulting form is checked for its proportions, not just produced.
- **Its own tooling and workflow family** — the mesh tooling stands in `tools/meshset/`, and the generation catalog carries a mesh workflow family (`workflows/mesh/`).

## How it interacts with the other systems

Mesh has its own CLI face — `dd mesh`, one of the [CLI's](cli.md) named families — and its workflows stand among the [generation backends'](generation.md) catalog families. What it makes feeds the Godot side of [export](export.md): the mesh path is how DepthDriver's subjects arrive in a game project as 3D.

**Deeper:** [docs/FEATURES.md](../../docs/FEATURES.md) · [docs/EXPORT.md](../../docs/EXPORT.md)
