bump: minor
ship: yes
kind: added

`dd init` now generates starter scenarios from the project's configuration: one per type the game is set up to make, written into the game's own scenario tier, so a fresh game no longer starts with an empty scenario list. Each starter makes one subject of its type, pins that type, names the workflow kinds the type's declared capabilities exercise, and is written for the style pack the config names — or for any pack when the config names none (or names one DepthDriver cannot find), with the default named in setup's report. A file that already stands is never overwritten, so re-running setup only fills in starters for types picked since.
