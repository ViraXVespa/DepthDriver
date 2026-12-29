# Grok Bot <!-- release-check: allow (the tool's own name; it is this page's subject) -->

This page sets up DepthDriver's stdio MCP server (`dd mcp`) on Grok Bot's Linux box. <!-- release-check: allow (the tool's own name; it is this page's subject) -->
What the server's tools do is in [design/mcp-server.md](../design/mcp-server.md); the
Grok Build setup is [grok-build.md](grok-build.md). <!-- release-check: allow (the tool's own name; names sibling setup page) -->

## Durable checkout and virtual environment

Keep the checkout and virtual environment outside dot-prefixed caches and rebuildable output
folders (`dist`, `build`, `out`, `coverage`, `target`) so box repairs do not wipe them.
Pick a durable root such as `$MCP_ROOT` (for example, a `mcp-servers` folder inside your
workspace):

```bash
export MCP_ROOT="$PWD/mcp-servers"
mkdir -p "$MCP_ROOT"
git clone https://github.com/ViraXVespa/DepthDriver.git "$MCP_ROOT/DepthDriver"
uv venv --python python3 "$MCP_ROOT/venv-depthdriver"
uv pip install --python "$MCP_ROOT/venv-depthdriver/bin/python" \
  -e "$MCP_ROOT/DepthDriver"
```

## Project directory

`dd mcp` serves one project and refuses requests if started without one. Point `--project` at
an existing game project carrying `depthdriver.toml`, or initialize a default project outside
the repo:

```bash
"$MCP_ROOT/venv-depthdriver/bin/dd" init "$MCP_ROOT/dd-project" --name "Default Project"
```

## Avoiding working-directory shadowing

If a `depthdriver` folder exists in the host's working directory and a host starts
`python -m depthdriver` there, Python's default `sys.path[0]` shadows the installed package.
Launch via the venv's `dd` console script (or pass `python -P -m depthdriver`) so the editable
checkout always resolves cleanly.

## Verify the handshake

Run the three-line JSON-RPC 2.0 handshake over stdio:

```bash
printf '%s\n%s\n%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"verify","version":"0"}}}' \
  '{"jsonrpc":"2.0","method":"notifications/initialized"}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}' \
  | "$MCP_ROOT/venv-depthdriver/bin/dd" mcp --project "$MCP_ROOT/dd-project"
```

The server answers `initialize` with `serverInfo.name = "depthdriver"` and `tools/list` with
the root tools.

## Register in Grok Bot <!-- release-check: allow (the tool's own name; it is this page's subject) -->

Add the server as a local stdio MCP server in Grok Bot, replacing `<mcp-root>` with the absolute <!-- release-check: allow (the tool's own name; it is this page's subject) -->
path to `$MCP_ROOT`:

- **command:** `<mcp-root>/venv-depthdriver/bin/dd`
- **args:** `["mcp", "--project", "<mcp-root>/dd-project"]`

The server starts **read-only** by default. Append `"--write"` only when writes should be
allowed, and `"--simulate"` for practice mode without a GPU. The same local command runs on
the box and is shared across agents on the account.

## Keep it current

Fast-forward the checkout and restart the MCP server whenever `server server_info` reports
behind `origin/main` or after editing `depthdriver.toml`:

```bash
git -C "$MCP_ROOT/DepthDriver" pull --ff-only
```
