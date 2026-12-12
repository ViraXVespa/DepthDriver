# The DepthDriver trial

This folder is a self-contained trial of DepthDriver inside a
Godot project that is **not** built around DepthDriver. It was
placed by DepthDriver's own setup step —

```
dd godot trial --into <the Godot project>
```

— and everything the trial needs lives inside this one folder.
The host project has no DepthDriver store, types or config of its
own, and removing the trial is deleting this folder.

## What's here

| Path | What it is |
|---|---|
| `trial.tscn` | The trial scene: every subject from the trial game's export on a stage (Prev / Next), and the trial hero's paperdoll assembled live. Run it in the editor, or with `godot --path <project> res://dd_trial/trial.tscn`. |
| `trial_check.tscn` | A headless proof that the trial works: loads the export, stages every subject, assembles the paperdoll, prints `TRIAL OK`. Run after an import: `godot --headless --path <project> res://dd_trial/trial_check.tscn`. |
| `game/` | A small, real DepthDriver game — a few generic subjects (a hero, two worn pieces, a slime) with drawn practice pictures, already approved and exported. Yours to experiment on. |
| `game/depthdriver/export/` | The trial game's export: the data contract a game reads (DepthDriver's `docs/EXPORT.md`). |
| `art/` | The trial subjects' pictures, laid out the way the testbed reads them (`art/<type>/<id>/front.png`, `layer-<slot>.png` for paperdoll pieces). Derived from the game — refreshed by re-running the setup step, not edited by hand. |
| `trial.json` | Which subject is the paperdoll's hero, which piece fills which slot, and the cast the trial was built with — the headless check compares the export against that cast. |
| `dd_*.gd`, `*.tscn`, `sample/` | The portable Godot testbed, placed by its own setup step (`dd godot testbed`) — the same scenes the trial scene builds on. Its own README is among them. |

## The loop

1. Run `trial.tscn` — the trial subjects on stage in your project.
2. Open the studio on the trial game:
   `dd studio --game <this folder>/game` (add `--simulate` for
   practice mode, where nothing real runs). Change a subject,
   generate or edit a picture, approve it.
3. Re-run `dd godot trial --into <the Godot project>` — the export
   and the art refresh from the game (the game itself is never
   rebuilt), and run the scene again to see the change.

Placed files are tracked by the two manifests (`.dd-testbed.json`,
`.dd-trial.json`): re-running the step updates files DepthDriver
placed and **refuses** ones you changed by hand, rather than
overwriting them (`--force` replaces a refused file when that is
really what you want). The game under `game/` is the exception —
once built, it is yours; the step never rebuilds it.

## Removing the trial

Delete this folder. Nothing outside it was touched.
