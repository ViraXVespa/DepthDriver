# How DepthDriver Works — The MCP Server

The MCP server is DepthDriver's agent surface: the tool surface an agent calls directly, instead of improvising scripts against the project's files. It is one of the pipeline's two faces — this one shaped for agents — and it fronts the systems behind it, so a caller's work goes through stated tools with stated results.

## Features

- **A direct tool surface for agents** — the operations an agent needs, callable as tools.
- **A front for the systems behind it** — the store, imaging, smoke, and generation are reached through this one surface.
- **A service layer under the server** — the server and its service stand as separate pieces in the tree (`server.py`, `service.py`), with a CLI of its own beside them (`cli.py`).

## How it interacts with the other systems

The MCP surface fronts the [subject store](subject-store.md), the [imaging toolkit](imaging.md), [smoke](smoke.md), and the [generation backends](generation.md) for agent callers — it is how an agent's own work enters the pipeline on the proved generation route. The [CLI](cli.md) is its sibling surface: the same operations, shaped for humans and scripts instead of agents.

**Deeper:** [design/mcp-server.md](../../design/mcp-server.md)
