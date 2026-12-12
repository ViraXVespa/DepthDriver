# Decisions

Short, dated, final. State lives in the game's marks, not here. When a later entry replaces an
earlier one, the earlier entry says so in place — see "Superseded docs say so" in CONTRIBUTING.md.

- 2026-12-12: The Pages demo tree (`demo/`) stays committed, copied frontend and all (issue #957,
  closing the value audit's F-004). Measured today: 47 files, about 1.36 MB — 29 of them
  byte-identical to their `depthdriver/studio/web/` source, 2 carrying the build's own documented
  edits (the shim tag in index.html, the fileUrl line in js/api.js), the rest the snapshot, the
  shim and the fixture picture pool; 595 `function` tokens in demo/js against the audit's 598.
  It stays because GitHub Pages serves this repo from the main branch root (legacy branch
  serving, read from the repo's Pages settings today): the committed tree is the deployment, and
  the live demo the README links to is served from it. Nobody keeps it in step by hand —
  `tools/build_pages_demo.py` generates it, the Pages workflow rebuilds and commits it whenever
  an input changes, `tools/release_check.py` fails any change whose committed demo differs from
  a fresh build, and merge conflicts in it resolve by regeneration
  (`tools/resolve_generated.py`). The mass is therefore inert: it cannot drift, only be rebuilt.
  Exit condition: if Pages moves to workflow-based deployment (a repo-settings change), `demo/`
  leaves the tree in the same change, and the staleness guard and the generated-files registry
  entry retire with it.
- 2026-12-08: Default sizes without a pack (Q34) are settled: keep 128/256. Decided by Muse under
  Vira's delegation, on the sizes suite's first live batch (`sizes-20261208-011830`): no failures at
  either pair, 128/256 kept more contrast and detail at draw size on every ask, the tile seam was
  effectively tied, and 512/1024 cost about 4× the time. The reading is model-dependent, and the
  game's content-checklist phase could reopen it. See docs/SIZES.md.
- 2026-12-07: The marks live behind the Store seam, in the game's configured backend — one storage
  system (Vira's call, overruling the assessment in issue #188; built as issue #193). In a file store
  the marks document is still `status.json`; in a SQLite store it is a document in the database and
  its changes land in the change record, so `dd data changelog` covers marks.

- 2026-12: Name is DepthDriver; command `dd`; package `depthdriver`.
- 2026-12: Apache-2.0. Model weights are never shipped; docs/MODELS.md links each model's license.
- 2026-12: A game holds `depthdriver.toml` (TOML) plus a `depthdriver/` folder with YAML types, lists and recipes.
- 2026-12: Generic starter types ship as templates; `dd init` copies them.
- 2026-12: Subjects are committed in the game repo (`depthdriver/subjects/`); scratch (`depthdriver/wip/`) is not.
- 2026-12: The studio binds the LAN by default with an optional PIN from the host file.
- 2026-12: `DD_SIMULATE` is the practice-mode switch; the previous name is accepted as an alias until the switch milestone (M9).
- 2026-12: Build sessions edit inside the game's submodule checkout and bump the pointer; later, `main` plus tags.
- 2026-12: Only Send to the game is real in M1. Every other action reports "Not set up yet" in real mode and runs in practice mode. (Superseded: most actions are wired in real mode now; docs/ROADMAP.md carries the current state.)
- 2026-12: Marks are per workflow (each model choice its own row) and per action, with notes on steps too (plan answer 8a). A missing row is Untested and still runs.
- 2026-12: The Build list is per game (`depthdriver/BUILD.md`, with the marks) plus DepthDriver's generated `docs/ROADMAP.md` (plan answer 12a). Both are generated and checked for staleness in CI.
- 2026-12: Approved pictures are committed next to their record; scratch stays local (plan answer 7i).
- 2026-12: "Did that work?" marks both the action and the workflow it used. M3 adds a "Mark the model too" checkbox with the model picker (spec item `mark-the-model`, roadmap only). (Done: the checkbox shipped with the model picker.)
- 2026-12: Marks record `by` from the host file `[me] name` (or `DD_ME_NAME`). When it is unset, `by` is omitted. `dd doctor` mentions it when it is unset.
- 2026-12: Spec items may be tagged `roadmap_only` so they appear on `docs/ROADMAP.md` but not on a game's Build list. The starter-model and mark-the-model items use this.
- 2026-12: The running-job badge is "Running". "Working" is only the mark.
- 2026-12: Starter types (resource and building added back; the count lives in the templates, not here). Customization and sub-boss stay game-specific. The starter default model (Qwen-Image, non-commercial) is a placeholder until the model comparison picks a commercial one. (Resolved 2026-12-07: the comparison picked FLUX.2 klein base 4B as the starter default; see docs/MODELS.md.) (Superseded in part 2026-12-07: customization, sub-boss and biome are starter types now; see the next entry.)
- 2026-12-07: Superseded in part: customization, sub-boss and biome are starter types now (issue #247, from the new game's DD-integration feedback). The starter set carries the game's whole settled 15 alongside area and lore; a game picks exactly its 15 with `dd init --types`.
- 2026-12: Hardware profiles live in `profiles/<id>.toml` (`dd.profile/1`); the host file's `[gpu] profile` picks one. Kind picks go catalog first-of-kind < profile `[models]` < game `[models]`; a game pick that does not fit is kept and reported, not replaced. 16 GB is the official baseline (`reference`); 8, 12 and 24 GB ship as community setup recommendations (`community`, untested).
- 2026-12: Fit is computed from the catalog peak (`vram_mib`, measured) or `vram_est_mib` (estimate, labeled), with a 72% tight line that reproduces the measured 16 GB labels. Fit is machine-specific, so it is shown in the studio and `dd doctor` and never written to a game's `BUILD.md`.
- 2026-12: Pictures in the repo are README screenshots only, in `docs/media/`, under 400 KB each and 4 MB together, shot on a made-up game in practice mode.
- 2026-12: DepthDriver assumes no art style. The starter style lock is neutral (pixel art and painted shown as commented examples), and hardware profiles carry no picture size (`gen_px` removed; sizes come from the game). The `pixel` action, pixelated previews and 128/256 export defaults remain and are listed for a decision with art style packs.
- 2026-12-05: DepthDriver data is the authoritative copy of a game's data, moved one domain at a time so a field never has two editable copies; anything an agent may need to tune (stats, drop tables) must take a few CLI calls. Drop chances are per enemy.
- 2026-12-05: A thin MCP server over the same JSON API as `dd data` and `dd img` starts early, so agents use it in Build sessions and its mistakes shape the design.
- 2026-12-05: Lore is a `lore` subject type, and markdown files can be uploaded in the studio and organized with associations. Lore and descriptions also act as a pool of tags that prompts can reference.
- 2026-12-05: Scenario routes built from parts carry an "untested together" label but free assembly is never blocked; authors may add notes labeled anecdotal.
- 2026-12-05: The "finish action" idea is replaced by a signal-chain model (stages, with steps that can sit at several positions, style packs supplying default chains). Draft in docs/design/signal-chain.md; its open questions are listed in docs/design/design-questions.md.
- 2026-12-05: Security and conduct reports go to viraxvespa@gmail.com; GitHub private vulnerability reporting is also wanted.
- 2026-12-05: The reusable step building blocks are called **Bricks** (not 'blocks' or 'routers'). Code and file names used the old working spelling and were renamed to `bricks` in the bricks-rename change (spec item `bricks-rename`, done); old records still load through an alias.
- 2026-12-05: Work is claimed before it starts: `/claim`, `/checkin` and `/release` comments on GitHub issues, run by a GitHub Action with the built-in token only. One claimant per issue, 10 open claims per person. The claimant opens a draft PR with `Closes #N` right away and pushes to it; with no activity (a push to the PR, a comment by the holder, or `/checkin`) there is a warning at 90 minutes and a release at 120, about, since the 30-minute sweep and GitHub's scheduler can run late (timings in `.github/claims.yml`). The next claimant continues from the released draft PR. PRs say `Closes #N`; a soft check warns when they do not.
- 2026-12-05: Game-folder ops (`<content>/ops/*.py`) are enabled only by `[ops] folder = true` in the host file, not in the game's depthdriver.toml, so a cloned repo cannot enable its own code. A leftover game key is ignored and noted by `dd check` and `dd doctor`. Package ops still use the host file's `[ops] allow`.
- 2026-12-05: Unported promo-clip features from the game DepthDriver grew out of (tracked portrait crop, promo chips, mark/callout/punch, compose/spec JSON, before/after auto-layout) stay in that game; they are not DepthDriver tools.
- 2026-12-05: Video tools (`dd clip`) stay CLI-only; they are not registered as ops. Ops are picture and mesh steps a recipe can run.
- 2026-12-05: A vision-language review (M4) is sent the original picture plus each filtered `prepare` view as separate images, not as one composed sheet. `prepare_for_review` returns that list in `send` (originals first, then views). `prepare_original` still defaults to true.
- 2026-12-05: Shipped edge-filter presets (`catalog/filters.yaml`) use gentler thresholds so low-contrast art still shows edges. They are starting points; they will be tuned once the studio runs reviews.
- 2026-12-05: Neural denoise stays a candidate workflow at M3 (`scunet-denoise`). The first variant to try is SCUNet PSNR (`scunet_color_real_psnr.pth`); the GAN file can be compared later. (Superseded 2026-12-07: `scunet-denoise` shipped with the PSNR file as the default and was measured on the reference card; see docs/MODELS.md.)
- 2026-12-07: Subject records live behind one store seam with two backends, files or SQLite, chosen per game in its config; SQLite is the default for new stores, and a game with records on disk as files keeps using them until it migrates (`dd data migrate-store`). This replaces the earlier files-only framing. See docs/STORAGE.md.

