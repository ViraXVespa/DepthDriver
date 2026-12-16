bump: patch
ship: yes

A style pack whose chain snaps to a palette (the pixel-art and flat-finish packs) no longer adds its palette-snap step to a game that has no palette set: the step cannot run without one, so it is skipped for every type the style lock resolves no palette for. The user is warned in plain words — "This style snaps to a palette, but this game doesn't have one yet; set a palette to turn this step on." — where the pack is chosen (the studio and MCP pack pick now return the warning, and loading the game carries it) and in `dd check`, where it appears as a note. A game with a palette keeps the step and gets no warning.
