# The resident MCP service's units (issue #2033)

These units are **optional setup** for a machine whose operator wants
the resident-service accelerator. `dd mcp` works fully by per-session
spawn without them — nothing in DepthDriver requires the service, and
running without it installed is a fully supported way to use the MCP
server.

Templates for serving `dd mcp` as a supervised, HEAD-tracking systemd
user service. The instance name is the game store's folder under
`~/workspace`:

    cp dd-mcp@.service dd-mcp.path dd-mcp-head-moved.service ~/.config/systemd/user/
    systemctl --user daemon-reload
    systemctl --user enable --now dd-mcp@isekai-contest.service dd-mcp.path

`dd-mcp@.service` runs `depthdriver.mcp.service` from the shared
checkout (kept fast-forward-only to origin/main) and restarts on
failure. `dd-mcp.path` watches the checkout's HEAD and its main ref;
when either moves, `dd-mcp-head-moved.service` restarts the service,
so the served surface is never older than the checkout. The service
needs the user manager to outlive the login session
(`loginctl enable-linger <user>`) and its runtime directory
(`RuntimeDirectory=dd-mcp` in the unit) for the sockets.

On a machine whose user manager expands `%h` to somewhere other than
the workspace's home, render the units with the real home path
substituted for `%h` at install time; the templates stay generic.
