# Roadmap

Generated from `workflows/catalog.yaml` once `dd build-list` lands (M2). Until then the studio's
Coverage > Left to build page shows the same list.

| Milestone | Brings |
|---|---|
| M1 | Skeleton: package, config, host file, `dd init/check/doctor`, schemas, starter types, practice-mode studio, release check, CI |
| M2 | Store marks, Working/Broken notes, `status.json`, `dd build-list` |
| M3 | ComfyUI client, titled-input workflows, pictures, style lock, model picker |
| M4 | Picture checks and auto-tune |
| M5 | 3D: mesh from pictures, refine, proportion checks, viewer |
| M6 | Seamless tiles and Wang tilesets |
| M7 | Animation, rigging, 2D frames, image-to-video |
| M8 | Sound, Godot export, Preview v1 |
| M9 | Switch-over for existing users |

## Open items

- **Starter default model.** The starter `[models]` default (Qwen-Image 2.1) is non-commercial. Switch the
  starter to a commercially usable still/edit model once the model comparison (M3) picks one, and update the
  README note. Games already on Qwen-Image keep their own choice.
