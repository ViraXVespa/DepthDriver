bump: minor
ship: yes
kind: added

A shell client for the MCP server (issue #3051). `python -m depthdriver.mcp.client` calls one operation on a background service for the project, so jobs keep running between calls, and `--wait` waits for the job a call starts. The service reloads changed project config on the next call, and its default socket folder now works on macOS. The Grok Build setup page covers Cloud Agents, the Agents Window and the Terminal UI. <!-- release-check: allow (the tool's own name; the page's subject, DD #3051) -->
