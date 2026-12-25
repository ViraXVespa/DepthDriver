bump: patch
ship: yes
kind: added

`dd data export-dataset` gains a kohya emission (issue #1013, piece A): with `--kohya` the build also writes the sd-scripts dataset config (`dataset_config.toml`) into the dataset folder — a `[general]` head (caption extension `.txt`, caption shuffling that keeps the trigger), one `[[datasets]]` block at the export's resolution with bucketing across the buckets the renderer produces, and one subset naming the folder, the dataset's trigger as its class tokens, and a repeats count that lands the set in the ~200–400 training-instance band (overridable with `--repeats`). The manifest records the emission — file, repeats, instances — so the config stays citable like everything else in the folder; a re-run without `--kohya` removes a stale config rather than leaving it describing a set it no longer matches, and an empty dataset refuses the config in plain words. The MCP `export_dataset` tool takes the same two arguments.
