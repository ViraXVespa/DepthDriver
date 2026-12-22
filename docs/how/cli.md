# How DepthDriver Works — The CLI

The CLI — `dd` — is DepthDriver's command-line surface: the same operations the MCP surface offers agents, shaped for a human at a terminal or a script driving the pipeline. Where a system in DepthDriver has a named everyday face, it is usually one of the CLI's tool families.

## Features

- **One command surface over the pipeline's operations** — invoked as `dd`, from the package's command-line tree and entry points.
- **Named tool families** — `dd img`, `dd clip`, `dd mesh`, and `dd brand` are its standing families, one for each system they front.
- **A shared core** — the CLI does not reimplement the pipeline; it shares the core with the MCP surface.

## How it interacts with the other systems

The CLI is the [MCP surface's](mcp.md) sibling: two faces over the same core operations, one for agents and one for humans and scripts. Its families are other systems' faces — `dd img` for the [imaging toolkit](imaging.md), `dd clip` for [clip, video & audio](clip.md), `dd mesh` for [mesh / 3D](mesh.md), and `dd brand` for the [brand system](brand.md). [Smoke](smoke.md) exercises the CLI surface as one of the surfaces it checks.

**Deeper:** [docs/CLI.md](../../docs/CLI.md)
