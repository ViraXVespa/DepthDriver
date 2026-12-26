bump: patch
ship: no
kind: added

The Studio's how-doc gains its recovery procedure (issue #937).
The FastAPI shell is the Studio's only serving path — the retired
stdlib handler left no fallback in the repo — and that sole-shell
risk now stands accepted on the record with the procedure written
down where the Studio is described: read the liveness record
(`dd studio --status`), restart, check the served checkout against
the substrate view, and keep working through the CLI and MCP
surfaces, which drive the same store, while the shell is down.
