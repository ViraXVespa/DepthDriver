# Grok Build <!-- release-check: allow (the tool's own name; it is this page's subject, DD #2650) -->

Hand a fresh Grok Build session this page. It is the <!-- release-check: allow (the tool's own name; this page's subject, DD #2650) -->
operator page for attaching this repo's MCP server
(`dd mcp`) to Grok Build. What the server's tools do stays <!-- release-check: allow (the tool's own name; this page's subject, DD #2650) -->
in [design/mcp-server.md](../design/mcp-server.md); this
page does not restate the tool inventory.

## Running DepthDriver on a macOS cloud machine

On a macOS cloud machine, `bash tools/setup_macos.sh` installs DepthDriver, ComfyUI and the
`macos-6gb` profile's models in one step and starts ComfyUI. The profile and its models are in
[macos-setup.md](macos-setup.md).

## What to read first

1. This page.
2. The issue you are about to claim, the whole face.
3. The tree's boot: [README.md](../README.md) and the docs
   index, [INDEX.md](INDEX.md).
4. The serve's version and its distance from landed main,
   before any work — the rule in the next section. Do not
   proceed on a version that read did not return.

## The serve's version and its distance from landed main

Attaching does not say whether the serve is current. One
call does: `server_info`, an operation of the `server` root
tool — the call an attaching surface makes first, before
any work. The read carries, in one call:

- the DepthDriver version the serve is running;
- the checkout its code loaded from, the branch that
  checkout stands on, and its uncommitted changes;
- how far the served code stands behind or ahead of
  `origin/main`, as recorded at the last fetch — the serve
  does not fetch, so the comparison is as fresh as the
  checkout's last fetch;
- the interpreter the serve runs under;
- whether the checkout has moved since the server started.

The read's `words` field states the same account in plain
words.

A stale serve — the served code behind `origin/main` — is
refused or refreshed, and the surface says which it did.
Refreshing is updating the checkout (or reinstalling) and
starting the server again from the refreshed code, then
making the read again. A refresh does not change the
process already attached: that process still carries the
code it started with until it is started again and the read
is made again.

A version that was not read, or a distance that was not
read, is a refusal. Where the read cannot name the distance
— no `origin/main` ref recorded in the checkout, or the
comparison unreadable — it says so, and an unknown distance
is never a current serve. Where no checkout stands behind
the serve (an installed build), the read says that instead;
the serve may proceed once its version and that statement
have been read.

## The project file

Grok loads `.grok/config.toml` from the repo once the
folder is trusted. This repo carries the file; the server
is read-only. This is the whole file:

```toml
# Grok Build project config: the repo's own MCP. Folder trust loads it. release-check: allow (the tool's own name; the config this page commissions, DD #2650)
[mcp_servers.depthdriver]
command = "python"
args = ["-m", "depthdriver", "mcp"]

[permission]
allow = ["MCPTool(depthdriver__*)"]
```

`python -m depthdriver mcp` is the server. Which `python`
decides which DepthDriver serves: it must be this repo's
venv (`.venv`), the same interpreter the rest of this
repo's Python runs use — start Grok with that venv active.
The freshness read names the interpreter the serve actually
runs under, so a wrong `python` is visible in the same one
call.

`grok mcp add` writes `~/.grok/config.toml` unless you pass
`--scope project`. The user file loads in every folder.
Keep this server in the project file.

Writes are off. Adding `--write` to `args` allows them;
that is a decision for the work, not a change to make in
passing.

## The game folder

The project file names no game, and no game is committed in
this repo. The server finds the game the same way `dd data`
does: a `--game` argument first, then the `DD_GAME`
environment variable, then walking up from the folder the
server starts in to the first `depthdriver.toml`, then the
git superproject when DepthDriver is mounted as a
submodule.

A project file replaces a user-level server of the same
name, and the replacement starts in this repo — where the
walk-up may not reach your game. Keep the path in the
environment instead: set `DD_GAME` to your game folder in
the environment you start Grok from. The server inherits
it, and it survives the project file taking the name.

## Trust and the doctor

A project server does not start while the folder is
untrusted. From the repo, once:

```
grok --trust mcp doctor depthdriver
```

Healthy output says the command was found, the server
started, the handshake succeeded, and tools were discovered.
The user config line in that report should show no
`depthdriver` server.

## Calling the tools

Grok does not put MCP tools in its native tool list. Find
them with `search_tool` and call them with `use_tool`. The
name is the server, two underscores, then the root tool:
`depthdriver__server`, and the other roots named in
[design/mcp-server.md](../design/mcp-server.md). A root tool
takes an `op`: the operation's name. The `server` root's
`orient` operation maps the roots and their operations, and
`server_info` — the freshness read above — is one of its
operations.

Start Grok in the trusted folder so it loads the project
server. A session that was already open keeps the servers
it started with.
