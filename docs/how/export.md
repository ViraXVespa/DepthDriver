# How DepthDriver Works — Export

Export is how finished work leaves DepthDriver: approved subjects are packed into a game repo, Godot first. It is the pipeline's outward edge — everything before it makes and checks work inside a project; export is the step where approved work becomes part of the game that consumes it.

## Features

- **Packs approved work into a game repo** — what ships out is what the subject record marks approved (`depthdriver/export/`).
- **Godot first** — the Godot path stands as its own piece of the tree (`depthdriver/godot/`).
- **The build-list contract** — the consuming repo carries a build list of what it takes from DepthDriver, with a CI staleness check, so a game repo can tell when what it holds has fallen behind what the pipeline has approved.

## How it interacts with the other systems

Export reads the [subject store](subject-store.md): the approval state on the record is what decides what may be packed. It is the destination of the [mesh](mesh.md) path — meshes feed the Godot export — and its contract runs the other way as well: the build list lives in the consuming repo, so the agreement between DepthDriver and a game project is kept where the game can check it.

**Deeper:** [docs/EXPORT.md](../../docs/EXPORT.md)
