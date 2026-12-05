# Architecture

```
dd.py / dd (console script)      depthdriver/cli/main.py: init, check, doctor, studio, version
depthdriver/config/              find.py (which game), host.py (this machine), load.py (Game), schema.py (validator)
depthdriver/core/                store.py (subjects, links, flags, export, lock), flow.py (step gates),
                                 jobs.py (job registry), catalog.py (actions, workflows, field presets)
depthdriver/catalog/             actions.yaml (every studio action, plain words, milestone), fields.yaml (presets)
depthdriver/studio/              server.py (HTTP, PIN), api.py (routes), backend.py (real mode),
                                 sim.py + fakes.py (practice mode), web/ (the phone page, no build step)
depthdriver/templates/game/      what dd init copies
workflows/                       catalog.yaml now; saved ComfyUI workflows from M3
schemas/                         JSON Schema for every file DepthDriver reads or writes
tools/release_check.py           run before every push
tests/                           unit (stdlib unittest), e2e (Playwright), fixtures/minigame
```

**Generic vs game.** DepthDriver holds code, generic workflows, schemas, templates and docs. A game holds its
config, types, recipes, style lock, subjects, outputs and test status. DepthDriver contains no game's names;
`tools/release_check.py` enforces it.

**Two modes, one page.** Real mode works on the game's subjects and export folder. Practice mode
(`--simulate`) uses the same store code on `<wip>/_sim`, with fake long jobs and pictures marked SIMULATED,
so nothing reaches the game. In M1 only Send to the game is real; every other action answers "Not set up yet"
in real mode and is listed under Coverage > Left to build with the milestone that brings it.

**One model at a time.** GPU jobs run one at a time; a lock file records which model family is loaded.

**The page.** Plain ES modules, no bundler. It reads everything about types, steps, fields, actions and labels
from `/api/studio/info`, so a game's type files drive the whole UI.
