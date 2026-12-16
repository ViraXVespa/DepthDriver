bump: patch
ship: yes

The MCP server's voice consistency read (`audio_voicecheck`) no longer takes a
command from the caller. The read is look-only, yet a caller could pass an
embedding command template and the read-only server would run it; now the
embedding provider can only be the host file's configured [embedder] command,
as the tool's description always said, and a caller passing a command is
refused before anything runs.
