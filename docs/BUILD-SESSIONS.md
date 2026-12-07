# Build sessions

**The workflow-first rule.** Anything that makes pixels, meshes, audio or video is a saved ComfyUI workflow in
UI format, stored under `workflows/` and listed in `workflows/catalog.yaml`. Python only fills the nodes titled
`DD:*`, queues the workflow and post-processes what comes back. No Python-built graphs, no per-type copies of a
workflow, no generation outside ComfyUI. The only work allowed outside ComfyUI is Blender, rigging, downscale,
palette, packing, restack paste, Godot TileSet writing and OpenCV checks. See [WORKFLOWS.md](WORKFLOWS.md).

## How a session runs

1. Read the game's `depthdriver/BUILD.md` from the top: Broken first, then Not marked yet, then Missing, then the
   game's seams, then open spec items. `dd build-list` writes it (the studio also rewrites it on every mark or
   note), and `dd build-list --check` fails when it is stale. The studio shows the same list under
   Coverage > Build list.
2. An item is done when its saved workflow opens in ComfyUI, carries the `DD:*` titles, has run once, and is
   marked Working or Broken in the game's `status.json` with a note (or the owner marks it).
3. No per-type copies, no Python-built graphs, no notes that read like a session diary. History goes in
   [decisions.md](decisions.md); state goes in `status.json`.
4. Work in the game's `tools/depthdriver` submodule checkout, push a DepthDriver branch, then bump the submodule
   pointer on the game's active branch.
5. Before pushing, run all of these and fix what fails:

   ```
   python dd.py check --game <game>
   python -m unittest discover -s tests/unit -t .
   python tools/release_check.py
   python dd.py build-list --roadmap --check
   python dd.py build-list --game tests/fixtures/minigame --check
   python tests/e2e/e2e.py --game <game>
   ```

## Never

- Commit model weights, outputs, host files or anything with a machine path. `tools/release_check.py` refuses them.
- Put a game's names, lists or prompts in DepthDriver. They belong in the game's `depthdriver.toml` and
  `depthdriver/` folder.
- Run a protected action on a protected subject (the game's `[[protect]]` rows), from the studio or by hand.
