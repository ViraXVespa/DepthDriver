# Grok Build <!-- release-check: allow (the tool's own name; it is this page's subject, DD #2650) -->

This page sets up DepthDriver's MCP server (`dd mcp`) for Grok Build. <!-- release-check: allow (the tool's own name; it is this page's subject, DD #2650) -->
What the server's tools do is in [design/mcp-server.md](../design/mcp-server.md); Grok Bot's box setup is [grok-bot.md](grok-bot.md). <!-- release-check: allow (the tool's own name; names sibling setup page) -->

## Before you start

The server runs from this repo's `.venv` and serves one project. On a macOS cloud machine,
`bash tools/setup_macos.sh` builds the venv and starts ComfyUI with the `macos-6gb` profile
([macos-setup.md](macos-setup.md)). Elsewhere, create `.venv` and install DepthDriver into it
([SETUP.md](SETUP.md)).

Make a project outside the repo:

```
.venv/bin/dd init ~/my-project --name "My project"
```

The server finds the project from `--project`, then `DD_PROJECT` or `DD_GAME`, then the folder it
starts in and that folder's parents. Started in this repo with none of those, it refuses every
request.

## Cloud Agents

A hosted Cloud Agent does not read `.grok/config.toml` or `~/.cursor/mcp.json`. Use the shell
client in this repo:

```
export DD_PROJECT=~/my-project
.venv/bin/python -m depthdriver.mcp.client server server_info
.venv/bin/python -m depthdriver.mcp.client server orient
.venv/bin/python -m depthdriver.mcp.client --write --by agent subjects create '{"type": "item", "name": "Lantern"}'
.venv/bin/python -m depthdriver.mcp.client --write generate generate_start '{"type": "item", "id": "lantern", "step": "art", "kind": "still", "backend": "comfyui"}' --wait
.venv/bin/python -m depthdriver.mcp.client --stop
```

The first call starts a background MCP service for the project, and later calls reuse it. Jobs
keep running between calls. `--wait` waits for the job a call starts and prints how it ended.
Calls are read-only unless `--write` is given. The service restarts on the next call after you
edit `depthdriver.toml`, a type, a recipe or the style, or after the checkout moves, once its
running jobs have ended.

To attach the server as native tools instead, add a stdio MCP server in the Grok Build web app's <!-- release-check: allow (the tool's own name; the page's subject, DD #3051) -->
MCP settings, with the venv's Python as the command and `-m depthdriver mcp --project DIR` as its
arguments. The environment's install step has to build that venv and project first.

## Agents Window

Add the server to `.cursor/mcp.json` in the project you open:

```json
{
  "mcpServers": {
    "depthdriver": {
      "type": "stdio",
      "command": "/path/to/DepthDriver/.venv/bin/python",
      "args": ["-m", "depthdriver", "mcp", "--project", "/path/to/my-project"]
    }
  }
}
```

## Terminal UI

This repo carries `.grok/config.toml`, which the Terminal UI loads once the folder is trusted:

```toml
[mcp_servers.depthdriver]
command = "python"
args = ["-m", "depthdriver", "mcp"]

[permission]
allow = ["MCPTool(depthdriver__*)"]
```

Start the session from the repo with the venv active and the project named:

```
. .venv/bin/activate
export DD_PROJECT=~/my-project
grok --trust mcp doctor depthdriver
```

A healthy doctor says the command was found, the server started, the handshake succeeded and tools
were discovered. Find tools with `search_tool` and call them with `use_tool`. Each root tool is
named `depthdriver__` plus the root, such as `depthdriver__server`. `grok mcp add` without
`--scope project` writes `~/.grok/config.toml`, which loads in every folder.

## Using the tools

Each root tool takes `op`, the operation's name, with the operation's arguments beside it.
`server orient` maps the roots, and `orient` with `family` and `operation` gives one operation's
arguments.

Call `server server_info` first. It names the code the server loaded and how far that code stands
behind `origin/main`. Update the checkout and restart the server when it is behind. A stdio server
reads the project's config once, so restart it after editing `depthdriver.toml` or a recipe.

Writes are off unless the server starts with `--write`. A job on the ComfyUI route started through
a stdio session ends when that session ends. Keep the session open until the job finishes, or use
the shell client.

`jobs job_start` follows the Studio's step order. Finish each step with `build step_finish`,
beginning with `start`, and approve a job's pictures with `build picture_judge`. `build step_reopen`
reopens a finished step. `generate generate_start` runs a step's generation without that gate.
