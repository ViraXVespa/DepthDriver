bump: patch
ship: no
kind: fixed

The coupling declaration consumes all seven of GameRight's generic toolsets again: `gameright-signal` joins the package list in `coupling.toml`, and the count is corrected from six to seven in `coupling.toml` and in `docs/GAMERIGHT.md`'s toolset list. The declaration had gone stale when signal landed on GameRight main — DepthDriver's installs were never broken by it (this repo consumes no metapackage, so its six resolved clean throughout); the declaration is true again, and the durable fix for the hand-carried list is GameRight's to make.
