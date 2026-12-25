bump: patch
ship: yes
kind: fixed

`dd doctor` now judges the generation route the game declares
(issue #2392). The machine half's ComfyUI verdicts — the server
liveness line and the per-model-file lines — were fixes whenever
the server was silent or a file was absent, read before the game
was loaded and without reference to the game's `[generation]`
declaration, so a project on the agent route, whose runs never
call ComfyUI, read its one FIX there. The doctor now resolves the
game's route with the run path's own resolver
(`drivers.backends.for_game`, the read every run takes): on a
game whose route is not the local route, the ComfyUI lines and
the node-pack check read as notes naming that the declared route
does not use them, and the game half prints the declared route's
own verdict — an ok line naming the agent route, its declared
tool and its declared capabilities, or a fix carrying the
resolver's own words when the declaration itself is refused (a
capability word outside the vocabulary, an unregistered backend
name). A local-route game, and the machine half standing alone
(`doctor_machine`, setup's caller), read exactly as before.
