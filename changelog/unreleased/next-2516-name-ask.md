bump: patch
ship: yes
kind: fixed

The studio app asks for your name again: when no name is set on the PC, the first thing you record in a session — a mark, a note, a report — raises a sheet asking what name goes on it, and the record carries that name instead of none. Saving writes the name to the PC's host file, where the command line and the MCP server read the same one; "Not now" goes ahead with no name on the record, and the studio does not ask again that session. The old web studio had this (issue #577) and the app cutover missed it; the app now carries it in its own shape.
