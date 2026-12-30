bump: patch
ship: yes
kind: removed

DepthDriver carries no Ollama surface (issue #3139): the tag-suggestions feature is retired
whole — the `dd data suggest-tags` command, the Studio's tag-suggestions surface and its API
route, and the MCP `suggest_tags` tool are gone, and tags are hand-written or set through the
data layer. The host file's `[ollama]` section and its schema are gone. The ComfyUI client's
VRAM arbitration with Ollama still works — a ComfyUI run still frees the card from a loaded
Ollama model — with Ollama's address carried as the client's own default.
