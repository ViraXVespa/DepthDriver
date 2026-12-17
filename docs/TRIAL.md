# Try DepthDriver in your game

DepthDriver is a content pipeline: subjects (characters, enemies,
items…) live in a game's DepthDriver store, get their art made and
approved there, and are exported as data + pictures that the game
reads. Adopting it means designing your game's content flow around
that store — a real commitment to make on a first look.

The **trial path** is the low-commitment version. It puts a small,
complete DepthDriver setup *inside your existing Godot project*,
in one folder of its own, so you can watch the whole loop — store,
studio, export, art on a stage in your own engine — before deciding
anything. Your game does not change shape around it, and removing
the trial is deleting the folder.

You need: a Godot 4 project, and DepthDriver installed (clone this
repo and `pip install -e ".[studio]"`, which gives you the `dd` command and the studio). No
GPU and no ComfyUI are needed for the trial itself.

## 1. Build the trial

```
dd godot trial --into <your Godot project>
```

This creates one folder, `dd_trial/`, in the project (pick another
name with `--dest`). Inside it:

- a small, real DepthDriver game (`dd_trial/game/`) with four
  generic subjects — a hero, two pieces the hero wears, a slime —
  whose pictures are simple drawn practice art, already approved
  and exported;
- the game's export and its art, laid out the way a game reads
  them (`dd_trial/art/…`);
- the portable Godot testbed (the same one `dd godot testbed`
  places) and a trial scene wired to the trial game.

Nothing is written anywhere else in your project. The trial game
is a genuine DepthDriver game in miniature — three starter types,
a normal store, a normal export — so everything you try in it is
the real machinery, at toy scale.

## 2. See it in your project

Open the project in Godot and let it import, then run
`res://dd_trial/trial.tscn`. The trial subjects stand on a stage
one at a time (Prev / Next), at the size their export declares,
with their record data beside them; on the right, the hero's
paperdoll is assembled live from the export — the hair and cape are
separate subjects, stacked in the order the hero's record declares.

No editor handy? The same proof runs headless:

```
godot --headless --path <your project> --import
godot --headless --path <your project> res://dd_trial/trial_check.tscn
```

`TRIAL OK` and exit code 0 mean the export loaded, every subject
staged with its picture, and the paperdoll assembled.

## 3. Make it yours

The trial game is yours to experiment on. Open the studio on it:

```
dd studio --game dd_trial/game
```

(real mode talks to your ComfyUI; add `--simulate` for practice
mode, where jobs are faked and nothing real runs). Rename the
slime. Change a prompt and generate a real picture. Approve it.
Then re-run the trial command:

```
dd godot trial --into <your Godot project>
```

Re-running **never rebuilds the trial game** — it re-exports its
subjects and re-lays the art, so your change shows up in the trial
scene the next time you run it. Subjects you add in the studio are
picked up the same way.

Two cautions, both by design: the files the step placed (the
testbed and the trial scenes) are tracked, and re-running refuses
to overwrite one you edited by hand rather than silently losing
your edit (`--force` replaces it when that is really what you
want); and the drawn practice pictures are placeholders — the
studio is where real ones come from.

## 4. Remove it, or adopt DepthDriver

Remove the trial by deleting the `dd_trial/` folder. Nothing
outside it was touched, and nothing in your project refers to it.

If the trial convinced you, adoption is the same machinery at full
scale: `dd init` sets up a real game (your choice of starter
types), the studio drives its content, and the export contract
([EXPORT.md](EXPORT.md)) is the same one the trial scene reads.
The testbed's own README (`dd_trial/README.md` in a trial, or
`depthdriver/godot/testbed/README.md` in this repo) covers the
stage, the paperdoll and records in depth.
