bump: patch
ship: yes
kind: fixed

An MCP session that dies at startup now tells the caller why, instead of closing the pipe with nothing said (issue #2572). A missing game already answered on the protocol stream. The same answer now covers the ways that were still silent: an argument the command does not accept (including a flag placed before `mcp`, which now says where that flag goes), a session that exits while starting, and any other failure before the server is serving. The reason is printed on standard error and, when a client is on the stream, sent as the session's JSON-RPC error before the process exits. On a terminal, where no client is listening, the command still exits at once with the reason on standard error.
