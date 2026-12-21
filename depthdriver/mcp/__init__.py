"""`dd mcp`: the MCP server for agents (docs/design/mcp-server.md).

A wrapper over the same layers as the CLI and the studio JSON API. Standard
library only.
"""
# python -m depthdriver.mcp.service loads this package first. From a game
# root the content folder shadows the install; release it first.
from depthdriver.__main__ import release_game_shadow as _release_game_shadow

_release_game_shadow()
