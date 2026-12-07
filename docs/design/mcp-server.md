# The MCP server (`dd mcp`)

Split from `docs/design/part-b.md` on 2026-12-06. Wording is unchanged except cross-references, which now name the doc they point to.

## 3.5a The MCP server (`dd mcp`): specification

**Decided (question 17).** Start an MCP server early as the optimized agent tooling for the whole
DepthDriver system — not only game data. Agents working a Build session reach everything they need through it:
game data, image tools, catalogs, the build list and roadmap, status and Working/Broken marks, Verify checks,
feedback reports. The mistakes agents make with it (wrong arguments, confusing tool names, missing calls) are
collected by hand from those sessions and used to reshape the API before it hardens. Because it is only a
wrapper, the CLI and the studio never depend on it. Roadmap item: `mcp-server`.

**Startup.** `dd mcp [--game DIR] [--write] [--by NAME]` starts the server on standard input and output,
local only: no network socket, no HTTP listener, no login. The game folder is found the same way as `dd data`
(`--game`, else this folder or its parents). It holds one studio Backend for that game for the whole session
and runs until its input closes. Standard output carries only the protocol: anything the server wants to say to
a person (startup notes, errors about the game folder) goes to standard error, so an agent reading stdout never
sees it. `--write` turns writes on; without it the server is read-only (below). `--by NAME` signs writes;
otherwise the host file's `[me]` name, like `dd data`.

**Protocol.** JSON-RPC 2.0, one message per line on standard input/output.

- `initialize` — the client says which protocol version it speaks; the server answers with the version it
  speaks (`2024-11-05`), `capabilities: {tools: {}}`, and `serverInfo: {name: "depthdriver", version: <the
  package version>}`. Only tools are offered: no resources, no prompts.
- `notifications/initialized` — a notification, so no answer.
- `tools/list` — every tool with its name, a plain-words description, and its input shape.
- `tools/call` — `{name, arguments}`; the answer is `{content: [{type: "text", text: "<the result as
  JSON>"}]}`.
- `ping` — answers `{}`.
- Anything else the server does not know is a JSON-RPC error: no such method `-32601`, a message that is not
  JSON `-32700`, arguments that do not fit a tool `-32602`, all in plain words. A tool that cannot run (bad
  arguments, an unreadable picture, a missing optional program, a read-only refusal) is *not* a protocol
  error: it answers `isError: true` with the same plain words the CLI would print. A check that did not pass
  is not an error either: the tool's result comes back as usual, with `ok: false` in it (the `fail` flag the
  tool sets is folded into `ok`, exactly as `dd img TOOL --json` does), so the agent can read what failed.

**Wrapper-only rule.** Every tool calls the same layer as the CLI and the studio JSON API, and adds no
behaviour of its own: the data tools call the `depthdriver.data` functions on the same store; the picture
tools call the same `dd img` tool functions, with arguments built from the same argparse definitions, so the
CLI and the server can never drift apart; catalogs, the build list, status, Verify and feedback go through
the same loaders and Backend the studio uses (`catalog.actions()` / `catalog.workflows()`, `buildlist`,
`Status`, `Backend`). No new queries, no new writes, no second copy of a check. If the API cannot serve
something, the server does not offer it. Anything that would need a genuinely new backend capability is a
follow-up below, not built here.

**Token-optimized.** The tools are shaped for agents, not for a screen:

- *Compact returns.* Every tool returns only the fields its table lists. Lists return summaries (ids, labels,
  states, counts); the full text lives behind a detail tool (`roadmap_item`, `build_section`) or the record
  itself (`get`).
- *Pagination.* Every tool that lists things takes `limit` (default 50, at most 200) and `offset` (default 0)
  and returns `{..., total, limit, offset}` alongside the page, so an agent never gets a full dump it did not
  ask for.
- *Batch tools.* `get_many` reads several subjects in one call instead of one call each; `set_many` applies
  one change to everything a `find` matches in one call (below).
- *Summaries over dumps.* `roadmap` and `build` return counts and per-group sizes; the rows come from
  `roadmap_item` / `build_section`. `status` returns counts by state alongside the marks.

**Tool inventory.** Every tool the server registers — the hand-registered tools below and the
`img_*` picture tools — generated from the registry by `tools/mcp_doc.py`, the same list
`tools/list` returns on a running server. `tools/check_pr.py` fails when this table drifts from
the registry, so a registered tool cannot ship undocumented. The group sections that follow
carry the argument and return detail; this table is the complete name list.

| Tool | What it does |
|---|---|
| `get` | One subject record, whole, with every facet. Not for searching or listing subjects, use find; not for several records at once, use get_many. |
| `get_many` | Several subject records in one call, in order. Not for one record only, use get. |
| `find` | Subjects by type, tag or name: the public summary rows. Not for one subject's whole record, use get. |
| `set` | Set one facet field on one subject, for example lore.description or the tags facet. Not for changing everything a search matches, use set_many. |
| `set_many` | Set one facet field on every subject a find matches (by type, tag or name), in order; stops at the first refusal. Not for one subject only, use set. |
| `link` | Link one subject to another, creating a named relation between them. Not for viewing a subject's existing links and neighbours, use graph. |
| `graph` | One subject and its neighbours: the subjects it links to and the subjects that link to it. Not for creating a link, use link. |
| `upload_lore` | Upload a markdown file as a lore subject: its text is the lore, the name comes from the file's first heading or its file name. |
| `suggest_tags` | Tags a local model proposes for one subject, for a person to accept. Read-only: it saves nothing; keep some with set on the tags facet. Not for the tags a subject already has, use tag_pool. |
| `tag_pool` | The tags a prompt can reference for one subject: its own tags, then the tags of everything it links to. Not for proposing new tags, use suggest_tags. |
| `export_data` | Regenerate the game's data export (subjects, facets and links) in the export folder. Needs --write. |
| `catalog_actions` | The actions a step can offer: id, label, what it does, wired or not. Not for saved workflows, use catalog_workflows. |
| `catalog_workflows` | The ComfyUI workflows in the catalog: id, label, kind, whether the workflow file is saved, fit for this machine. File presence only — marks are in status, run proof is in smoke_coverage. Not for step actions, use catalog_actions. |
| `catalog_types` | The game's subject types: id, label, steps and facets. |
| `brick` | Load one brick file and return it in the new spelling. Not for listing all bricks, use bricks. |
| `bricks` | The bricks DepthDriver can list: the game's own first, then the in-repo ones. Not for loading one brick file, use brick. |
| `pack` | One art style pack, by its reference (an id, or an id and version like pixel-art@1). Not for listing all packs, use packs. |
| `packs` | The art style packs DepthDriver can list: the game's own first, then the shipped ones. Not for one pack's contents, use pack. |
| `set_pack` | Set the game's style pack (or clear it with no reference). Needs --write. |
| `scenarios` | The scenarios DepthDriver can list: the game's own first, then the shipped ones, with broken files. Not for matching words to scenarios, use find_scenarios. |
| `scenario` | One scenario by id, with its resolve report for this game. Not for searching by words, use find_scenarios; not for listing all scenarios, use scenarios. |
| `find_scenarios` | Up to three scenario matches for the words, each with its resolve report. Not for listing every scenario, use scenarios; not for applying a scenario, use apply_scenario. |
| `apply_scenario` | Apply one scenario: add what is missing and create its subjects, each stamped with its provenance. Needs --write. Not for finding scenarios by words, use find_scenarios. |
| `build` | The game's Build list as counts and per-section sizes. Not for the rows of one section, use build_section. |
| `build_section` | One section of the Build list, rows included. Not for counts only, use build; not for one subject's record, use get. |
| `roadmap` | DepthDriver's open spec items: id, title, status, milestone, area, priority, needs. Not for one spec item in full, use roadmap_item. |
| `roadmap_item` | One spec item, whole, as written in spec.yaml. Not for listing open spec items, use roadmap. |
| `check` | Validate the game and its catalogs: counts, problems, notes, ok. Not for the pending Verify checks, use verify. |
| `smoke_coverage` | Live smoke coverage: which workflows, actions and models carry a fresh passing smoke run on this machine, and which are stale, failed or never run. Rows also carry a person's comments on the results, and a flagged count — a flag means someone looked at a result and objected to it, so flagged rows are triage input even when the run passed. The counts split outstanding flags by author: vl_flagged counts the flags the VL review follow-up raised when its model answered No on a result (each entry also carries its review record — the three answers and the explanation). A note that carries a resolution has been addressed and no longer counts as flagged. Not for running the smoke cases, use the dd smoke command; not for the game's own checks, use check. |
| `smoke_note_resolve` | Mark one smoke note done: you addressed what it pointed at. Say what was done — the fix, or the verdict that it is answered and why; without that account the resolve is refused. The note stays on its case as history with the resolution on it, and stops counting as flagged. Needs --write. Not for reading the notes, use smoke_coverage; not for the game's marks, use mark. |
| `job_start` | Start a run: one action on one subject, the same start the studio page uses. Not for watching a run, use job. |
| `job` | Watch one run: status, stage, progress and new events since a sequence number. Not for starting a run, use job_start; not for listing runs, use jobs. |
| `jobs` | The runs, newest first. Not for watching one run, use job. |
| `job_cancel` | Cancel a run: ask a running job to stop. Not for watching a run, use job. |
| `status` | The game's existing Working / Broken marks and notes, with counts by state. Not for leaving a mark, use mark; not for pending checks, use verify. |
| `mark` | Mark one workflow, action, step, kind or instance working or broken, with an optional note. Not for listing the marks that already exist, use status; not for deleting a note, use mark_note_delete. |
| `mark_note_delete` | Delete one note from a mark, by its position in the note list. Not for leaving a mark, use mark. |
| `verify` | The pending Verify checks: what nobody has marked Working or Broken yet. Not for validating the whole game, use check; not for the marks that already exist, use status. |
| `feedback` | The feedback reports, newest first. Not for filing a report, use feedback_report. |
| `feedback_report` | File one feedback report: what is wrong, and where. Not for listing reports, use feedback; not for marking a report seen, use feedback_seen. |
| `feedback_seen` | Mark one feedback report seen. Not for filing a report, use feedback_report. |
| `img_info` | size, content box, margins, dominant colours. Not for colours alone, use palette |
| `img_probe` | the colour of a pixel at given coordinates |
| `img_count` | count pixels near a colour or darker than a limit. Not for the colour at one pixel, use probe |
| `img_spans` | the subject row by row: runs of pixels and their colours |
| `img_regions` | find the elements on a screen and check layout (edges, overlaps, gaps) |
| `img_contrast` | text contrast ratio in a box (WCAG) |
| `img_ocr` | read the text in a picture and rate how readable it is (needs Tesseract) |
| `img_filter` | edge maps, outlines and other filtered views, for preparing a picture before a vision-model review |
| `img_gridlines` | draw a labeled coordinate grid over a picture. Not for reading the colour at a pixel, use probe |
| `img_crop` | cut out a box, optionally enlarged |
| `img_trim` | cut away empty margins |
| `img_pad` | add margins or place a picture on a bigger canvas |
| `img_fit` | scale the subject to fit a canvas, centred or standing on the bottom edge. Not for matching a reference picture, use fit-like |
| `img_fit-like` | place a cut-out on a canvas exactly like a reference picture (size, body size, position). Not for cutting out a box, use crop; not for resizing, use scale |
| `img_despeckle` | keep only the main mass of a cut-out, or clear small specks |
| `img_flip` | mirror a picture |
| `img_scale` | resize with a named method (smooth, exact pixels, thin-line safe) |
| `img_alpha` | apply a soft, crisp or hard edge rule to transparency |
| `img_palette` | dominant colours and how many colours are used. Not for repainting to a palette, use snap |
| `img_snap` | repaint to a palette, or reduce to N colours. Not for listing colours, use palette; not for a frame sequence, use snap-seq |
| `img_normal-map` | make a normal map from the picture itself (silhouette pillow plus shading relief) |
| `img_snap-seq` | quantize a frame sequence to one shared palette, holding each pixel's previous colour within an OKLab margin so it does not flicker |
| `img_colour-lock` | remove only the chroma drift between frames, banded by body height; lightness never changes |
| `img_unfake` | recover the real pixel grid of fake pixel art and rebuild it at its true native size |
| `img_majority-vote` | shrink flat art by majority vote: each output cell takes the majority colour of its source block, never a blend. Not for resizing in general, use scale |
| `img_clean-lone` | repaint lone pixels with the colour that surrounds them, sparing high-contrast pixels. Not for removing specks on clear ground, use despeckle |
| `img_outline` | draw the outline ring in a colour derived from the picture's dominant saturated hue, made very dark. Not for edge maps for a review, use filter |
| `img_shade-steps` | one darker and one lighter step per colour used, for lighting and hit-flash versions of map art |
| `img_diff` | count and locate changed pixels between two pictures, or pair two folders by file name. Not for a heat map picture, use heatmap |
| `img_heatmap` | a heat map of what changed between two pictures. Not for counts only, use diff |
| `img_overlay` | lay a source picture over a target at a scale and anchor point |
| `img_overlap` | compare two silhouettes: shape overlap score and a red/green/yellow picture |
| `img_onion` | blend two same-size pictures (onion skin) |
| `img_group` | one review sheet for a group of pictures, fitted to one cell size. Not for pictures side by side with captions, use montage |
| `img_montage` | pictures side by side with captions. Not for fitting a group to one cell size, use group |
| `img_motion` | how much changes from frame to frame |
| `img_stack` | stack layers into one picture |
| `img_sheet` | pack frames into a sheet. Not for cutting a sheet into frames, use split |
| `img_split` | cut a sheet into frames. Not for packing frames into a sheet, use sheet |
| `img_align` | line frames up on a baseline or centre so a loop does not wobble |
| `img_key` | remove a flat coloured background (chroma key, any colour) |
| `img_plate` | repaint a flat background as one exact colour. Not for listing a picture's colours, use palette |
| `img_wang` | the tiles, masks and sheet of a Wang or blob tile set for two materials. Not for generating a layout of tiles, use wfc |
| `img_wfc` | collapse a seed-driven layout of Wang or blob tiles that all fit, from their peering bits. Not for making the tile set itself, use wang |
| `img_wfc-sample` | grow a larger field from one sample picture, where every small neighbourhood occurs in the sample |
| `img_rewrite` | clean up a painted region map with a rewrite-rule brick (grow, retract, connect, smooth, sprinkle, or the whole cleanup recipe), reproducible from its recorded seed. Not for laying tiles out, use wfc; not for dressing a map into tiles, use marching |
| `img_marching` | dress a painted region map into wang-corner tiles by the marching-squares table, ready for the TileSet export. Not for cleaning a layout up first, use rewrite; not for making the tile set itself, use wang |
| `img_guide-check` | fit a generated frame back onto its guide render and score the agreement (silhouette, box, centre, worst region); a failure asks for a redraw, never a warp. Not for checking a tile seam, use seams; not for proving a tile set, use seam-proof |
| `img_seam-proof` | prove a Wang or blob tile set in an atlas tiles exactly: every neighbourhood the set admits, assembled from the atlas and compared pixel for pixel with an independent global render, with seam-versus-interior counts. Not for checking one repeating picture's seam, use seams; not for making the tile set, use wang; not for laying tiles out, use wfc |
| `img_seamless` | make a picture tile without a seam. Not for checking a seam, use seams |
| `img_seams` | check how visible the seam is when a picture repeats. Not for fixing a seam, use seamless |
| `img_pixelgrid` | find the cell grid of art made of cells; read or clean it |
| `img_find` | find where a small picture appears in a bigger one |
| `img_edges` | edge density |
| `img_sharpness` | how sharp a picture is |
| `img_rim` | check a cut-out for a leftover coloured fringe |
<<<<<<< HEAD
| `smoke_coverage` | Live smoke coverage: which workflows, actions and models carry a fresh passing smoke run on this machine, and which are stale, failed or never run. Rows also carry a person's comments on the results, and a flagged count — a flag means someone looked at a result and objected to it, so flagged rows are triage input even when the run passed. The counts split flags by author: vl_flagged counts the flags the VL review follow-up raised when its model answered No on a result (each entry also carries its review record — the three answers and the explanation). Not for running the smoke cases, use the dd smoke command; not for the game's own checks, use check. |
=======
| `smoke_coverage` | Live smoke coverage: which workflows, actions and models carry a fresh passing smoke run on this machine, and which are stale, failed or never run. Rows also carry a person's comments on the results, and a flagged count — a flag means someone looked at a result and objected to it, so flagged rows are triage input even when the run passed. A note that carries a resolution has been addressed and no longer counts as flagged. Not for running the smoke cases, use the dd smoke command; not for the game's own checks, use check. |
| `smoke_note_resolve` | Mark one smoke note done: you addressed what it pointed at. Say what was done — the fix, or the verdict that it is answered and why; without that account the resolve is refused. The note stays on its case as history with the resolution on it, and stops counting as flagged. Needs --write. Not for reading the notes, use smoke_coverage; not for the game's marks, use mark. |
>>>>>>> origin/main
| `job_start` | Start a run: one action on one subject, the same start the studio page uses. Not for watching a run, use job. |
| `job` | Watch one run: status, stage, progress and new events since a sequence number. Not for starting a run, use job_start; not for listing runs, use jobs. |
| `jobs` | The runs, newest first. Not for watching one run, use job. |
| `job_cancel` | Cancel a run: ask a running job to stop. Not for watching a run, use job. |
| `status` | The game's existing Working / Broken marks and notes, with counts by state. Not for leaving a mark, use mark; not for pending checks, use verify. |
| `mark` | Mark one workflow, action, step, kind or instance working or broken, with an optional note. Not for listing the marks that already exist, use status; not for deleting a note, use mark_note_delete. |
| `mark_note_delete` | Delete one note from a mark, by its position in the note list. Not for leaving a mark, use mark. |
| `verify` | The pending Verify checks: what nobody has marked Working or Broken yet. Not for validating the whole game, use check; not for the marks that already exist, use status. |
| `feedback` | The feedback reports, newest first. Not for filing a report, use feedback_report. |
| `feedback_report` | File one feedback report: what is wrong, and where. Not for listing reports, use feedback; not for marking a report seen, use feedback_seen. |
| `feedback_seen` | Mark one feedback report seen. Not for filing a report, use feedback_report. |
| `img_info` | size, content box, margins, dominant colours. Not for colours alone, use palette |
| `img_probe` | the colour of a pixel at given coordinates |
| `img_count` | count pixels near a colour or darker than a limit. Not for the colour at one pixel, use probe |
| `img_spans` | the subject row by row: runs of pixels and their colours |
| `img_regions` | find the elements on a screen and check layout (edges, overlaps, gaps) |
| `img_contrast` | text contrast ratio in a box (WCAG) |
| `img_ocr` | read the text in a picture and rate how readable it is (needs Tesseract) |
| `img_filter` | edge maps, outlines and other filtered views, for preparing a picture before a vision-model review |
| `img_gridlines` | draw a labeled coordinate grid over a picture. Not for reading the colour at a pixel, use probe |
| `img_crop` | cut out a box, optionally enlarged |
| `img_trim` | cut away empty margins |
| `img_pad` | add margins or place a picture on a bigger canvas |
| `img_fit` | scale the subject to fit a canvas, centred or standing on the bottom edge. Not for matching a reference picture, use fit-like |
| `img_fit-like` | place a cut-out on a canvas exactly like a reference picture (size, body size, position). Not for cutting out a box, use crop; not for resizing, use scale |
| `img_despeckle` | keep only the main mass of a cut-out, or clear small specks |
| `img_flip` | mirror a picture |
| `img_scale` | resize with a named method (smooth, exact pixels, thin-line safe) |
| `img_alpha` | apply a soft, crisp or hard edge rule to transparency |
| `img_palette` | dominant colours and how many colours are used. Not for repainting to a palette, use snap |
| `img_snap` | repaint to a palette, or reduce to N colours. Not for listing colours, use palette; not for a frame sequence, use snap-seq |
| `img_normal-map` | make a normal map from the picture itself (silhouette pillow plus shading relief) |
| `img_snap-seq` | quantize a frame sequence to one shared palette, holding each pixel's previous colour within an OKLab margin so it does not flicker |
| `img_colour-lock` | remove only the chroma drift between frames, banded by body height; lightness never changes |
| `img_unfake` | recover the real pixel grid of fake pixel art and rebuild it at its true native size |
| `img_majority-vote` | shrink flat art by majority vote: each output cell takes the majority colour of its source block, never a blend. Not for resizing in general, use scale |
| `img_clean-lone` | repaint lone pixels with the colour that surrounds them, sparing high-contrast pixels. Not for removing specks on clear ground, use despeckle |
| `img_outline` | draw the outline ring in a colour derived from the picture's dominant saturated hue, made very dark. Not for edge maps for a review, use filter |
| `img_shade-steps` | one darker and one lighter step per colour used, for lighting and hit-flash versions of map art |
| `img_diff` | count and locate changed pixels between two pictures, or pair two folders by file name. Not for a heat map picture, use heatmap |
| `img_heatmap` | a heat map of what changed between two pictures. Not for counts only, use diff |
| `img_overlay` | lay a source picture over a target at a scale and anchor point |
| `img_overlap` | compare two silhouettes: shape overlap score and a red/green/yellow picture |
| `img_onion` | blend two same-size pictures (onion skin) |
| `img_group` | one review sheet for a group of pictures, fitted to one cell size. Not for pictures side by side with captions, use montage |
| `img_montage` | pictures side by side with captions. Not for fitting a group to one cell size, use group |
| `img_motion` | how much changes from frame to frame |
| `img_stack` | stack layers into one picture |
| `img_sheet` | pack frames into a sheet. Not for cutting a sheet into frames, use split |
| `img_split` | cut a sheet into frames. Not for packing frames into a sheet, use sheet |
| `img_align` | line frames up on a baseline or centre so a loop does not wobble |
| `img_key` | remove a flat coloured background (chroma key, any colour) |
| `img_plate` | repaint a flat background as one exact colour. Not for listing a picture's colours, use palette |
| `img_wang` | the tiles, masks and sheet of a Wang or blob tile set for two materials. Not for generating a layout of tiles, use wfc |
| `img_wfc` | collapse a seed-driven layout of Wang or blob tiles that all fit, from their peering bits. Not for making the tile set itself, use wang |
| `img_wfc-sample` | grow a larger field from one sample picture, where every small neighbourhood occurs in the sample |
| `img_rewrite` | clean up a painted region map with a rewrite-rule brick (grow, retract, connect, smooth, sprinkle, or the whole cleanup recipe), reproducible from its recorded seed. Not for laying tiles out, use wfc; not for dressing a map into tiles, use marching |
| `img_marching` | dress a painted region map into wang-corner tiles by the marching-squares table, ready for the TileSet export. Not for cleaning a layout up first, use rewrite; not for making the tile set itself, use wang |
| `img_guide-check` | fit a generated frame back onto its guide render and score the agreement (silhouette, box, centre, worst region); a failure asks for a redraw, never a warp. Not for checking a tile seam, use seams; not for proving a tile set, use seam-proof |
| `img_seam-proof` | prove a Wang or blob tile set in an atlas tiles exactly: every neighbourhood the set admits, assembled from the atlas and compared pixel for pixel with an independent global render, with seam-versus-interior counts. Not for checking one repeating picture's seam, use seams; not for making the tile set, use wang; not for laying tiles out, use wfc |
| `img_seamless` | make a picture tile without a seam. Not for checking a seam, use seams |
| `img_seams` | check how visible the seam is when a picture repeats. Not for fixing a seam, use seamless |
| `img_pixelgrid` | find the cell grid of art made of cells; read or clean it |
| `img_find` | find where a small picture appears in a bigger one |
| `img_edges` | edge density |
| `img_sharpness` | how sharp a picture is |
| `img_rim` | check a cut-out for a leftover coloured fringe |

**Game data tools.** The same shapes as `dd data --json` and `/data/...`:

| tool | arguments | returns |
|---|---|---|
| `get` | `type`, `id` | the whole record (same as `dd data get type/id --json`). The record is the record: use `find` when a summary will do. |
| `get_many` | `subjects: [{type, id}]` | `{subjects: [{type, id, subject} or {type, id, error}]}` — one entry per subject asked for, in order. A subject that is not there reports its error in its entry instead of failing the whole call. |
| `find` | `type?`, `tag?`, `name?`, `limit?`, `offset?` | `{subjects: [{id, type, name, tags}], total, limit, offset}` — the public summary rows. |
| `set` | `type`, `id`, `path`, `value`, `by?` | the whole updated record. `path` is `facet.field`, or a list facet such as `tags`; `value` is words, a number, true/false, a list or an object — the same rule as `dd data set`. Refused in plain words when the value does not fit the field the type declares. |
| `set_many` | `type?`, `tag?`, `name?`, `path`, `value`, `by?` | `{applied: [{type, id}], refused: {type, id, reason} or null, skipped: [{type, id}]}`. This is the bulk form game-data.md §3.5 left undesigned: one change applied to everything a `find` matches, through the same `set_field` validation per subject. It applies in order and stops at the first refusal, so the answer says exactly what changed, what was refused and why, and what was never attempted. No matches means nothing applied and no refusal. |
| `link` | `type`, `id`, `rel`, `target`, `props?`, `by?` | the whole updated record. `target` is `type/id`; `props` is an object of plain values. Refused in plain words when the link does not fit the relation the game declares. |
| `graph` | `type`, `id` | `{subject: {id, type, name, tags}, neighbours: [{rel, id, type, name, direction, props}]}`. Links in read under the inverse relation when the game declares one. |
| `upload_lore` | `filename`, `text`, `name?`, `by?` | the whole new record. `filename` ends `.md`; `text` is the markdown. The name comes from the file's first heading, or its file name. Refused in plain words when the file is not markdown, empty, or over 1 MB. |
| `suggest_tags` | `type`, `id` | `{suggestions: [...], tags: [...]}` — the tags a local model proposes for the subject, alongside the tags it already has. Read-only: nothing is saved; a person accepts by keeping some with `set` on the tags facet. |
| `tag_pool` | `type`, `id` | `{tags: [{tag, from, name, rel}]}` — the subject's own tags first, then the tags of everything it links to in either direction, each named once with the subject it came from. |
| `export_data` | — | `{path, subjects}` — regenerates the game's data export (subjects, facets and links) in the export folder and reports where it landed and how many subjects it holds. Needs `--write`. |

**Picture tools.** One tool per `dd img` tool, named `img_<name>` (`img_info`, `img_crop`, `img_diff`, and so
on). Its arguments are exactly that tool's CLI arguments, same names and meanings; the input shape is built
from the same argparse definitions, so a new `dd img` option appears in the server without a second list to
keep. Picture paths are relative to where the server was started, same as `dd img`. The result is the tool's
result dict as JSON — the same shape as `dd img TOOL --json`, including `ok`, `tool`, and `outputs` (the
pictures it wrote) when it writes.

**Catalog tools.** Summaries from the same loaders the Build page reads; the full catalog files stay where
they are and are never returned whole.

| tool | arguments | returns |
|---|---|---|
| `catalog_actions` | `wired_only?`, `limit?`, `offset?` | `{actions: [{id, label, about, wired, port, inputs}], total, limit, offset}`. Leaves out each action's `fields` and `makes`/`gpu`/`subject`/`recipe` flags: an agent that needs them reads the catalog file. |
| `catalog_workflows` | `kind?`, `file?`, `limit?`, `offset?` | `{workflows: [{id, label, kind, family, file, port, heavy, models, fit}], total, limit, offset}`. `file` is `missing` (no saved file yet) or `saved` — file presence only, not a test state; `models` is the plain-words model line; `fit` is how the workflow fits this machine's profile (`{state, words, peak_mib, source, why}`). Leaves out the workflow file contents and node details. |
| `catalog_types` | — | `{types: [{id, label, note, steps: [step ids], facets: [facet ids]}]}`. Leaves out each step's actions and each facet's fields: an agent that needs them reads the type file. |
| `brick` | `path` | `{brick: {...}}` — one brick file loaded and returned in the new spelling (the old `dd.subflow/1` and `blocks:` spellings load as `dd.bricks/1` and `bricks:`), refused in plain words on an unknown schema. |
| `bricks` | `limit?`, `offset?` | `{bricks: [{id, version, label, about, source, path, steps}], broken: [{path, problem}], total, limit, offset}` — the game's own bricks first (`depthdriver/bricks/<id>/`), then the in-repo ones (`bricks/<id>/`); a brick file that will not load is listed under `broken` with the reason, and never breaks the list. |
| `pack` | `ref` | `{pack: {...}}` — one art style pack by its reference (an id, or an id and version like `pixel-art@1`), refused in plain words when no pack answers it. |
| `packs` | `limit?`, `offset?` | `{packs: [{id, version, label, about, source, path, preview, sizes, chain, suggests, loras, refs, palette}], broken: [{path, problem}], total, limit, offset}` — the game's own packs first (`depthdriver/styles/<id>/`), then the shipped ones (`styles/<id>/`); a pack file that will not load is listed under `broken` with the reason, and never breaks the list. |
| `set_pack` | `ref?` | `{pack: {...} or null}` — sets the game's style pack (empty clears it). Needs `--write`; in practice mode the pick stays in practice mode. |

**Scenario tools.** The scenario registry (docs/design/scenarios.md): ready-made subject sets a
game can take on. The game's own scenarios (`depthdriver/scenarios/`) list first, then the
shipped ones (`scenarios/`); a scenario file that will not load is listed under `broken` with
the reason, and never breaks the list.

| tool | arguments | returns |
|---|---|---|
| `scenarios` | `limit?`, `offset?` | `{scenarios: [...], broken: [{path, problem}], total, limit, offset}` — every scenario DepthDriver can list, as summaries. |
| `scenario` | `id` | the scenario's resolve report for this game (what it needs, what is missing, what it would change), with the scenario itself under `scenario`. Refused in plain words when no scenario answers the id. |
| `find_scenarios` | `query` | `{matches: [...]}` — up to three scenarios matching the words, each with its resolve report. |
| `apply_scenario` | `id`, `name`, `dry_run?`, `keep_mine?` | applies one scenario: adds what is missing and creates its subjects, each stamped with its provenance, and returns the apply report. `name` names the first new subject; `dry_run` returns the plan instead — the files it would write — and writes nothing; `keep_mine` keeps this game's differing versions. Needs `--write`, dry runs included (the write gate is checked before the plan is made). |

**Build and roadmap tools.** From the same `buildlist` generator as `dd build-list`; the generated markdown
files are never returned whole.

| tool | arguments | returns |
|---|---|---|
| `build` | — | `{counts: {working, broken, unmarked, missing, unwired}, sections: [{id, title, about, rows}]}` — the Build list as counts and per-section sizes. The rows themselves come from `build_section`. |
| `build_section` | `section`, `limit?`, `offset?` | `{section, title, rows: [...], total, limit, offset}`. One section of the Build list (`broken`, `unmarked`, `missing`, `unwired`, `seams`, `decide`, `spec`, `notes`), each row as the generator builds it. |
| `roadmap` | `milestone?`, `area?`, `status?`, `limit?`, `offset?` | `{items: [{id, title, status, milestone, area, priority, needs}], total, limit, offset, counts: {by_milestone, by_status}}`. Deliberately leaves out each item's `want` text: that is what `roadmap_item` is for. |
| `roadmap_item` | `id` | the whole spec item, all fields, as written in `spec.yaml`. |

**Check tool.** `check` (no arguments) returns the same result `dd check` prints, as structured
data: `{game, root, found_by, counts: {types, recipes, roles}, problems, notes, ok}`. The
composition lives in one shared function (`depthdriver/core/check.py`), so the CLI and the server
never hold two copies of it. It only looks.

**Smoke coverage tool.** `smoke_coverage` (no arguments) returns this machine's live smoke
coverage: which workflows, actions and models carry a fresh passing smoke run, and which are
stale, failed or never run. It reads the smoke ledger (`depthdriver/smoke/coverage.py`), so it
is machine state, not game state — the game argument only locates the server. It only looks;
running the cases is the `dd smoke` command, which the server does not offer.

**Smoke note resolve tool.** `smoke_note_resolve` (`case`, `note`, `resolution`, `by?`) marks
one smoke note done: the deliberate close-out for a flag a person left on a result. The
resolution — what was done about it — is required and refused in plain words when missing.
The note stays on its case as history with the resolution on it and stops counting as
flagged in `smoke_coverage`; nothing is deleted. Needs `--write`. The same resolve is on
the studio Smoke page, into the same store (`depthdriver/smoke/notes.py`).

**Status and mark tools.** The same marks the studio reads and `dd status` lists.

| tool | arguments | returns |
|---|---|---|
| `status` | `scope?` | `{marks: {workflows: {...}, actions: {...}, steps: {...}}, counts: {working, broken, notes}}` — the marks as they stand, with counts by state. `scope` narrows it to one of `workflows`, `actions`, `steps`. Anything not marked is simply absent, so unmarked things are not stored and not returned as a list. |
| `mark` | `scope`, `key`, `state`, `note?`, `by?` | `{scope, key, row}` — marks one workflow, action or step `working` or `broken`, with an optional note. Refused in plain words on an unknown scope or key, or a state that is not `working` or `broken`. Keeps `BUILD.md` in step, like the studio. Leaves out the full marks file: ask `status` for that. |
| `mark_note_delete` | `scope`, `key`, `index` | `{scope, key, row}` — deletes one note from a mark, by its position in the note list. |

**Job tools.** The studio's own job lifecycle: the server keeps the same registry file the
studio server keeps (`wip/_studio/jobs.json`), and starting a run goes through the same start
path the studio page uses, so the MCP never holds a second copy of it. `dd mcp --simulate`
runs practice mode, with fake jobs on the practice store, the same as `dd studio --simulate`.

| tool | arguments | returns |
|---|---|---|
| `job_start` | `cmd`, `subject?`, `step?`, `args?`, `ack_soft?` | `{job}` — the run as started (`id`, `cmd`, `subject`, `step`, `status`, `stage`, `pct`, `simulated`, `gpu`, `ask_about`). Refused in plain words on an unknown command, a step the command is not on, a step that is not open yet, or a busy GPU. Needs `--write`. |
| `job` | `id`, `since?` | `{job}` — the run's status, stage, progress, result and the events since the sequence number given. A finished run also carries its pictures. |
| `jobs` | `limit?`, `offset?` | `{jobs: [...], total, limit, offset}` — the runs, newest first. |
| `job_cancel` | `id` | `{job}` — the run after the cancel was asked for. A finished run is returned as it stands. Needs `--write`. |

**Verify tool.** `verify` (`limit?`, `offset?`) returns the same pending checks as the studio's Verify
screen: `{checked, total, pending: [{scope, key, kind, title, about, how}], pending_total, limit, offset, plan, new_reports}`. `pending`
is paged; `pending_total` is how many pending checks there are in all, so the page can be placed;
only the words); `new_reports` is the count of unseen feedback reports. The tool only lists: marking a check
Working or Broken is `mark`.

**Feedback tools.** The same reports the studio files and lists.

| tool | arguments | returns |
|---|---|---|
| `feedback` | `state?`, `kind?`, `limit?`, `offset?` | `{reports: [...], new, total, limit, offset}` — newest first. Each report is stored as filed (`id`, `kind`, `words`, `trait`, `checker_said`, `where`, `location`, `by`, `at`, `state`, `seen_by`, `seen_at`); `trait` and `checker_said` are set only on a checker miss, `null` otherwise; `new` counts the unseen ones. |
| `feedback_report` | `kind`, `words`, `trait?`, `checker_said?`, `location?`, `by?` | `{report}` — files one report. `kind` is `Gap`, `Bug`, `Feedback` or `Checker miss` (stored as the lowercase id `gap`, `bug`, `feedback` or `checker-miss`, exactly as the studio stores it); `words` is what is wrong (required, under 2000 characters); `location` names where in the studio (`route`, `view`, `subject_id`, `subject_type`, `step_id`, `action`, `job_id`, `image`). A checker miss also needs `trait` — which checklist trait the checker got wrong, in plain words, or `"not listed"` when the checklist does not list the problem — and may carry `checker_said`, what the checker said about that trait. Refused in plain words on a missing kind or empty words, a checker miss with no trait, or a location naming a subject, step or picture that is not there. |
| `feedback_seen` | `id`, `by?` | `{report}` — marks one report seen. |

**Read-only (default) vs `--write`.** Without `--write`, the server refuses before anything runs, in plain
words — for example "read-only: start `dd mcp --write` to change anything" — and nothing is written. The
writes are: `set`, `set_many`, `link`, `upload_lore`, `export_data`, `apply_scenario`, `set_pack`,
`mark`, `mark_note_delete`, `feedback_report`, `feedback_seen`, `job_start`, `job_cancel`, and
every picture tool that writes a file. These tools only look, so they run read-only: `check`, `bricks`, `job`,
`jobs`, `info`, `probe`,
`count`, `spans`, `contrast`, `ocr`, `palette`, `seams`, `motion`, `edges`, `sharpness`, `rim`, `find` — plus
`diff` without `--heatmap`, `regions` without `--annotate` or `--out`, `pixelgrid` without `--sample` or
`--fill`, and `filter --list`. Everything else under `img_` writes a picture and needs `--write`. With
`--write`, all tools run; data writes record `by` like the CLI.

**Not exposed.** `run` (runs a saved ComfyUI workflow directly: runs go through actions instead, via
`job_start` or the studio), `studio` (starts the phone studio itself), `init` (scaffolds a game),
`doctor` (validates the machine, and prints rather than returning structured data), `profiles`
(hardware profiles; the workflow fit in `catalog_workflows` is the part agents need). These stay CLI-only.

**Follow-ups (built here).** The three follow-ups from the MCP server PR are built: listing bricks
(`bricks`, on the minimal registry in `depthdriver/catalog/bricks.py`), a structured `check` tool
(the `dd check` composition in one shared function, `depthdriver/core/check.py`), and job control
(`job_start`, `job`, `jobs`, `job_cancel`, on the studio's own job lifecycle). Job control still
needs a real ComfyUI run to confirm: its spec item stands at pending verification, and the Verify
screen lists it.

**Slice 1 (built):** `dd data` (`get`, `find`, `set`, `link`, `graph`) and the studio JSON API (`/data/...`)
with the same shapes — facets, tags and typed links, validated as described in game-data.md §3.3 and §3.5. Links are stored once on the `from`
record; the inverse is computed when reading. Studio tabs, export and migration are later slices.
