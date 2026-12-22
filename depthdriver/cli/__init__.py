# DepthDriver
# python -m depthdriver.cli loads this before cli/main.py. A game root's
# content folder is also named depthdriver/ and would already be bound
# as a namespace package; step past it before main.py imports names.
from depthdriver.__main__ import release_game_shadow as _release_game_shadow

_release_game_shadow()
