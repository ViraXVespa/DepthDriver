# How DepthDriver Works — The Imaging Toolkit & Ops

The imaging toolkit is DepthDriver's set of deterministic image operations — the unglamorous, repeatable work of preparing and checking pictures. Each operation is callable two ways: as a tool an agent or a person invokes directly, and as a named pipeline step — an "op" — that recipes string together, so the same operation means the same thing in both places.

## Features

- **Deterministic image operations** — crop, trim, stack, and key among them; the same input gives the same output.
- **Tiles and Wang masks** — tile work and Wang mask handling for seamless and tileable art.
- **OCR check** — text in images can be checked rather than assumed.
- **Callable as tools and as ops** — one operation, two call shapes: a direct tool call, or a named step inside a pipeline recipe.

## How it interacts with the other systems

The [MCP surface](mcp.md) and the [CLI](cli.md) — `dd img` — are how callers reach the toolkit. The [generation routes](generation.md) compose its ops into the recipes they run. And it prepares filtered views for VL picture checks, so a picture check reads a prepared view of the image rather than the raw file.

**Deeper:** [docs/TOOLS.md](../../docs/TOOLS.md) · [design/nodes-and-ops.md](../../design/nodes-and-ops.md)
