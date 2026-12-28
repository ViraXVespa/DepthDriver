# The DepthDriver Godot testbed

Portable Godot scenes and scripts for exercising how DepthDriver
content is implemented in-game. This is a DepthDriver deliverable:
it ships inside DepthDriver and is placed into a Godot project by
DepthDriver's own setup step —

```
dd godot testbed --into <the Godot project>
```

— which copies (or, with `--link`, links) this folder into the
project as `dd_testbed/`. The copy in the project is the one that
runs, and the project owns it. **Refreshing is re-running the
step, never hand-editing the copy** — the step notices hand edits
and refuses to overwrite them (use `--force` when replacing an
edited copy is really what you want). Changes to the testbed
itself are DepthDriver changes, through DepthDriver's process.

Nothing here is specific to one game. Any Godot 4 project can take
the testbed in; the bundled sample is generic on purpose.

## What it exercises

The surfaces a game needs proven before it builds on them — the
same list the paperdoll acceptance checklist names:

- **Subjects appearing and rendering.** `subject_stage.tscn` /
  `DDSubjectStage` shows one exported subject's picture at the
  size the export declares (its canvas, scaled by its exported
  `draw_scale`), with the subject document readable beside it.
- **Paperdoll layer ordering.** `DDPaperdoll` stacks a base
  subject's layers in the order its exported `paperdoll` rows
  declare (`layer`, with the base picture at 0).
- **Variant swapping.** A record's per-slot choice names the
  subject whose layer fills the slot; changing the choice and
  re-applying changes only that layer.
- **Per-subject tunable application.** Exported tunables are
  applied from data — `draw_scale` on the subject document, and
  each paperdoll row's `x`, `y`, `scale` and `rotation`. A
  record-level `tunables.draw_scale` overrides the exported one.
  A subject whose exported `draw_scale` is `"exempt"` declares
  the scale exemption instead of a size: it stages at natural
  size, `describe()` names the exemption (`scale_exempt`), and
  the record's tunable is how a scene stages it at the size
  that reads right there.
- **The export round-trip.** A character is a record — subject
  ids plus choices, never baked art. Save the record, and the
  assembly re-derives from the export plus the record alone,
  identical every time.
- **Failing loud.** Missing art, a choice naming a subject
  outside the export, a malformed export document — each is a
  plain-words problem, never a placeholder and never a silent
  skip.
- **A change, filmed in the game.** `preview_stage.tscn` /
  `DDPreviewStage` shows one subject on the stage while Godot's
  movie writer records it. DepthDriver's preview run drives it:
  a copy of the game is packed with the subject's fresh export
  and the changed picture as its art, and the film comes back to
  the studio. The camera pushes in slowly, so the film shows the
  subject alive in the engine, not a still of it.

## The pieces

| File | What it is |
|---|---|
| `dd_export_loader.gd` | A small reader for a DepthDriver export folder (the contract in DepthDriver's `docs/EXPORT.md`). Corruption and incompleteness are reported apart, in plain words. A game with its own export reader can skip this class and feed the same dictionaries to the scenes from its own reader. |
| `dd_subject_stage.gd` + `subject_stage.tscn` | One subject on a stage, at its exported size. |
| `dd_preview_stage.gd` + `preview_stage.tscn` | One subject on the stage, filmed: the preview run's scene (subject, view, export and art folders as user arguments). |
| `dd_paperdoll.gd` | The assembly described above; `describe()` reads the built nodes back into a canonical dictionary for comparison. |
| `dd_testbed.gd` + `testbed.tscn` | The interactive scene: subject buttons for the stage, per-slot variant cycling, record save/load. |
| `dd_self_check.gd` + `self_check.tscn` | A headless pass over every surface above against the bundled sample. Prints one line per check, then `TESTBED OK`, and quits with a matching exit code. |
| `sample/` | A tiny hand-made export (seven generic subjects) and a sample record, so the testbed runs before a project has any real content. Its art is not stored as picture files: the setup step draws the sample's simple shapes as it places the testbed, and they land in the placed copy under `sample/art/`. |

## Running the self-check

Import the project once, then:

```
godot --headless --path <project> --import
godot --headless --path <project> res://dd_testbed/self_check.tscn
```

(adjust the scene path if the setup step placed the testbed under
a different `--dest` name). Exit code 0 and a final `TESTBED OK`
mean every surface passed.

## Pointing the testbed at a real export

The interactive scene takes user arguments after `--`:

```
godot --path <project> res://dd_testbed/testbed.tscn -- \
    --dd-export res://depthdriver/export --dd-art res://art \
    --dd-record res://path/to/record.json
```

Art does not live in the export — the export contract is data
only — so the testbed looks for art in an art folder laid out as:

```
<art>/<type>/<id>/front.png          a subject's stage picture
<art>/<type>/<id>/layer-<slot>.png   the layer that subject
                                     contributes to a slot
```

"front" is the default view; another view name reads
`<art>/<type>/<id>/<view>.png`. Layer art is full-canvas: a layer
picture is the whole subject canvas with only that slot's piece
drawn, so layers stack by simple offset.

`dd godot import --project <project> --into <Godot project>` lays a
real export out this way under `dd_content/`, with every approved file
beside `front.png`. `DDExportLoader` then offers `step_texture`,
`sprite_frames` for the packed clips and `sound` for a cue.

## Records

A record is a small JSON document:

```json
{"schema": "dd.testbed-record/1",
 "base": "<subject id>",
 "choices": {"<slot>": "<subject id>"},
 "tunables": {"draw_scale": 2}}
```

`choices` may leave a slot out — an unfilled slot is a choice, not
an error. `tunables` may be empty; today the one tunable the
assembly applies from the record is `draw_scale`.
