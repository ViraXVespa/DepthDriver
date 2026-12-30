# The MCP server (`dd mcp`)

Status: current plan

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
sees the notes. The first of those notes is the substrate announcement (issue #844): the DepthDriver version, the
checkout stamp of the code the process loaded, and the interpreter, so a resident server's log names what it
is from its first line — and the `server_info` tool reports the same stamp on request, naming it when the
checkout has since moved. The announcement and the tool also carry the checkout's currency (issue #1116):
the branch it stands on (or its detached state), its uncommitted changes, and how many commits it stands
behind or ahead of the `origin/main` ref recorded in the checkout — the server never fetches, so the
comparison is as fresh as the last fetch, and a checkout with no such ref recorded says it cannot compare
rather than reporting itself current. If the folder is not a DepthDriver store (no `depthdriver.toml`), the
server cannot start, and the refusal travels the protocol stream as well as standard error (issue #2061):
the process answers every request with the one JSON-RPC error naming the state and the remedy
(`dd init DIR`), so a client reads the diagnosis on the stream it reads everything else on — never just
a closed stream — and exits when the stream closes. The same shape covers every other way the session dies before it is
serving (issue #2572): an argument the command does not accept, a session that exits while starting, and any other
startup failure whose words would otherwise stay on standard error or vanish as the pipe closes. That reason is
printed on standard error and, when standard input is not a terminal, answered on every request as the one JSON-RPC
error; the process then exits when the stream closes. On a terminal, where no client is listening, it still exits
at once with the reason on standard error. `--write` turns writes on; without it the server is read-only (below). `--by NAME` signs writes;
otherwise the host file's `[me]` name, like `dd data`.

**Protocol.** JSON-RPC 2.0, one message per line on standard input/output.

- `initialize` — the client says which protocol version it speaks; the server answers with the version it
  speaks (`2024-11-05`), `capabilities: {tools: {}}`, and `serverInfo: {name: "depthdriver", version: <the
  package version>}`. Only tools are offered: no resources, no prompts.
- `notifications/initialized` — a notification, so no answer.
- `tools/list` — every tool with its name, a plain-words description, and its input shape. Since the
  surface consolidated (issue #563), the tools are the root tools: one per family, each description
  carrying its operations' index.
- `tools/call` — `{name, arguments}`; a call names a root tool and carries `op` — the sub-operation —
  with the operation's own arguments beside it, and the root validates the rest against that
  operation's schema before anything runs. The answer is `{content: [{type: "text", text: "<the result as
  JSON>"}], structuredContent: <the same object>}`. When the result is an object, `structuredContent`
  carries that object, so a client reads the record without parsing the text a second time. The text
  block stays, and a result that is not an object has no `structuredContent`. A client that only reads
  the text block is unchanged. The protocol version stays `2024-11-05`; the extra field is ignored by a
  client that does not know it.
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

- *Compact returns.* Every operation returns only the fields its table lists. Lists return summaries (ids, labels,
  states, counts); the full text lives behind a detail operation (`roadmap_item`, `build_section`) or the record
  itself (`get`).
- *Pagination.* Every operation that lists things takes `limit` (default 50, at most 200) and `offset` (default 0)
  and returns `{..., total, limit, offset}` alongside the page, so an agent never gets a full dump it did not
  ask for. An operation that returns more than one list (`refs_rules`, `smoke_coverage`) windows each list
  with the same limit and offset; where a list's total would collide with another field's, the total is
  named for its own list (`subject_total`, `pending_total`). The operations that return a list without paging, each bounded
  by its own ask, by one subject, or as the account of the call's own act, are: `find_scenarios` (at most
  three matches, by construction), `get_many` (one entry per subject the caller named), `set_many` and
  `set_fields` (the account of the one change they made), `graph`, `tag_pool` and
  `art_needs` (one subject's own neighbourhood, tags and steps), `build` (the fixed section
  set, sizes not rows), `audio_diarize` (one source's turns, its own call's output), and `refs_ingest`,
  `audio_batch` and `audio_backfill` (the account of the batch they ran). Every other list operation is paged; `tools/mcp_doc.py`
  holds the registry to that, against the recorded classification in `tools/mcp_registry.py`.
- *Batch operations.* `get_many` reads several subjects in one call instead of one call each; `set_many` applies
  one change to everything a `find` matches in one call (below).
- *Summaries over dumps.* `roadmap` and `build` return counts and per-group sizes; the rows come from
  `roadmap_item` / `build_section`. `status` returns counts by state alongside the marks.

**Tool inventory.** Every root tool the server registers — one per family, each holding its
operations (issue #563) — generated from the registry by `tools/mcp_doc.py` and rendered at
the publish where the marker below stands, the same list `tools/list` returns on a running
server. `tools/check_pr.py` holds the group sections against the registry and fails when the
table cannot render from it, so a registered root cannot ship undocumented. The group sections
that follow carry the argument and return detail for the operations; the rendered table is
the complete root list.

<!-- generated-table:begin -->
The inventory table renders here at the publish, generated from the MCP registry by
`tools/mcp_doc.py --render` — the committed file carries this pointer, not the table.
<!-- generated-table:end -->

**Subject tools — the `subjects` root.** The same shapes as `dd data --json` and `/data/...`; each row below is an operation, called as `subjects` with that `op`:

| tool | arguments | returns |
|---|---|---|
| `get` | `type`, `id`, `exclude?` | the whole record (same as `dd data get type/id --json`). The record is the record: use `find` when a summary will do. With `exclude` — stream names the game declares in `streams.yaml` — the answer is `{subject, excluded, absent}`: the record with those streams' homes left out of the copy, the streams that removed something, and the streams that removed nothing on this type. The stored record is never changed, and the copy can never be saved. |
| `get_many` | `subjects: [{type, id}]`, `exclude?` | `{subjects: [{type, id, subject} or {type, id, error}]}` — one entry per subject asked for, in order. A subject that is not there reports its error in its entry instead of failing the whole call. One `exclude` list applies to every subject in the call; each entry then also carries its `excluded` and `absent` stream notes. |
| `find` | `type?`, `tag?`, `name?`, `limit?`, `offset?` | `{subjects: [{id, type, name, tags}], total, limit, offset}` — the public summary rows. |
| `create` | `type`, `name`, `id?`, `template?` | the whole new record. Blank, or copied from the `template` subject (which must be of the same type). The id comes from the name as a slug unless `id` says otherwise. Refused in plain words — and nothing is written — when the type is unknown, the id is reserved or taken, or the record does not fit the subject schema. Needs `--write`. |
| `set` | `type`, `id`, `path`, `value`, `by?` | the whole updated record. `path` is `facet.field`, a list facet such as `tags`, `chain.edits` for the subject's step changes, `project` for the project the record's design belongs to, `sections.<step>.<field>` for one field of a step's own data, or `sections.pictures.pictures` for the subject's picture registry (the list of the pictures it has had made, each entry naming its file); `value` is words, a number, true/false, a list or an object — the same rule as `dd data set`. Refused in plain words when the value does not fit the field the type (or the step) declares. A path that starts with `prompts` is refused the same way and writes nothing: the `prompts` block is legacy — `prompts.detail` and `prompts.steps` are stored and shown by `get`, but no run reads them and no write path maintains them (the words a run sends are the style lock and the step recipe). |
| `set_many` | `type?`, `tag?`, `name?`, `path`, `value`, `by?` | `{applied: [{type, id}], refused: {type, id, reason} or null, skipped: [{type, id}]}`. This is the bulk form game-data.md §3.5 left undesigned: one change applied to everything a `find` matches, through the same `set_field` validation per subject. It applies in order and stops at the first refusal, so the answer says exactly what changed, what was refused and why, and what was never attempted. No matches means nothing applied and no refusal. |
| `set_fields` | `type`, `id`, `items`, `by?` | `{subject: {type, id}, applied: [...]}` — several fields on one subject in one call, all-or-nothing: each item is a `{path, value}` pair set with `set`'s own validation, and if any item is refused the record is restored to what it was before the batch, so there are no partial writes. The answer names the applied paths, or the refused item with its reason and what was rolled back, and a refusal's answer carries a note saying in so many words that nothing was applied. Needs `--write`. |
| `link` | `type`, `id`, `rel`, `target`, `props?`, `by?` | the whole updated record. `target` is `type/id`; `props` is an object of plain values. Refused in plain words when the link does not fit the relation the game declares. |
| `update_link` | `type`, `id`, `rel`, `target`, `props?`, `about?`, `phase?`, `by?` | the whole updated record. `props` states the link's full set of values, checked against the relation's declared props before anything is stored, so a refused correction leaves the link untouched; the link must already exist. `about` / `phase` name which link is meant when a pair carries several; an update never changes what a link is about or which phase it is. Needs `--write`. |
| `pair` | `type`, `id`, `target`, `claim`, `about_rel?`, `scope?`, `note?`, `source?`, `by?` | the whole updated record. Records a checked pair (game-data.md §3.5): `claim` is one of `absent`, `unattested`, `distinct`, `co-present`; the target must exist and not be the subject itself, and an `about_rel` must name a declared relation. A pair record is not a link and asserts no relation. Needs `--write`. |
| `pair_remove` | `type`, `id`, `target`, `claim?`, `about_rel?`, `by?` | the whole updated record. Removes a pair record between two subjects, from whichever side it is named; `claim` and `about_rel` narrow which record goes when the pair holds several. Needs `--write`. |
| `remove_subject` | `type`, `id`, `by?` | the removal report. Removes the subject's record (game-data.md §3.5): the links pointing at it and the checked pairs naming it come off the subjects that hold them, links about it lose their `about`, and every subject it was connected to is flagged 'Might need a look'. Never refused because other subjects link to it. The subject's folder is left standing, named in the report with its file count. Needs `--write`. |
| `pairs` | `claim?`, `about_rel?`, `pair?`, `from?`, `with?`, `limit?`, `offset?` | `{pairs: [...], total, limit, offset}` — pair records across the whole game matching every filter given; `pair` (the two subjects as `type/id,type/id`) answers everything checked about one pair, either direction. Each row names the holder, the other subject, the claim and the record's fields. Read-only. |
| `graph` | `type`, `id` | `{subject: {id, type, name, tags}, neighbours: [{rel, id, type, name, direction, props}]}`. Links in read under the inverse relation when the game declares one. |
| `links` | `rel?`, `from?`, `to?`, `from_type?`, `to_type?`, `prop?`, `value?`, `about?`, `phase?`, `endpoint_kind?`, `participation?`, `limit?`, `offset?` | `{links: [...], total, limit, offset}` — every stored link matching all the filters given (the data layer's `find_links`, game-data.md §3.5): a prop alone asks that links carry it, with a value it must equal it or hold it in a list; `about` is a mention query, never a connection; `phase` reads a pair's sequence (`phased`, a seq, or `current`); each row names the from-subject, the relation, the target, the qualifiers the link carries and its whole props. Read-only. |
| `upload_lore` | `filename`, `text`, `name?`, `by?` | the whole new record. `filename` ends `.md`; `text` is the markdown. The name comes from the file's first heading, or its file name. Refused in plain words when the file is not markdown, empty, or over 1 MB. |
| `tag_pool` | `type`, `id` | `{tags: [{tag, from, name, rel}]}` — the subject's own tags first, then the tags of everything it links to in either direction, each named once with the subject it came from. |
| `sheet_compose` | `type`, `id`, `front?`, `side?`, `back?`, `other?`, `details?`, `lines?`, `height?`, `by?` | the sheet's registry row — `{file, status, pose, sheet: {version, sources: [{file, sha256, role}], file_sha256, composed_at, by, locked}}`. One reference-sheet image composed from the subject's own pictures (the named views, or the registry's stills by view; the details strip; a palette derived from the views; typeset identity lines) and registered in the subject's picture registry at `pictures/<id>-sheet-v<n>.png`. An unlocked earlier sheet is replaced; a locked one stands and the compose lands as the next version beside it. Needs `--write`. |
| `sheet_lock` | `type`, `id`, `version?`, `by?` | the sheet's registry row, its `sheet.locked` now `{at, by}`. The deliberate freeze: the sheet is never overwritten while locked. Needs `--write`. |
| `sheet_unlock` | `type`, `id`, `version?` | the sheet's registry row with `sheet.locked` cleared, so a recompose can replace it. Needs `--write`. |
| `sheet_verify` | `type`, `id` | `{ok, problems}` — every registered sheet audited against its provenance: the sheet file's hash and every source picture's hash recomputed; each missing or changed file is named in `problems`. Read-only. |
| `typeset` | `type`, `id`, `panel`, `step?`, `out?` | `{schema, subject, step, panel, source, output, details, lettering, notes}` — one story-scene panel's typeset still (issue #2895): the panel's declared lettering rows and its standing detail objects rendered onto its approved picture by the tooling, deterministically — the same declarations over the same picture render the same picture, byte for byte. The account names each row's reading (face, weight, ink, size, placement, where it stands) and each detail object's performance (a border drawn, a format object applied, or standing unperformed, named). The still is written beside the panel's picture (or at `out`, under the game root) and is not registered as approved. Refuses in plain words when the panel holds no approved picture or declares nothing the typesetter performs. Needs `--write`. |
| `effects` | `type`, `id`, `panel`, `step?`, `out?` | `{schema, subject, step, panel, source, output, effects, notes}` — one story-scene panel's effects still (issue #2897): the panel's declared over-frame effects laid over its approved picture in row order by the tooling, each resolved from its declared source — standing art (a subject's approved picture), a declared plate (the pool entry carrying the named form, keyed and trimmed), or a procedural render by the leg's own tool (static, flash, whiteout, glow) — and laid under its declared blend at its declared strength, deterministically — the same declarations over the same picture render the same picture, byte for byte. The account names each effect's laying and source, and names the effects standing at a lower depth for the composite step and the kinds standing unperformed. The still is written beside the panel's picture (or at `out`, under the game root) and is not registered as approved. Refuses in plain words when the panel holds no approved picture, declares no effects, or names material that does not stand. Needs `--write`. |
| `prompt` | `type`, `id`, `step`, `kind`, `seed?`, `workflow?`, `adjust?`, `prompt?`, `negative?`, `size?`, `pick?`, `drop?`, `exclude?` | `{subject, step, kind, workflow, prompt, negative, uploads, api, identity, parts, refs?, refs_dropped?, streams_excluded?, warnings?, premises?, fitted?}` — the packet `dd run KIND --subject ID --step STEP --dry-run` prints, from the run driver's own dry plan: the workflow pick, the composed prompt and negative (the sent values, read back out of the filled workflow), the uploads (the reference pictures the run would be fed, as paths), the filled workflow with its housekeeping stripped, and — when references were assembled — `refs` naming each fed picture's pool family and slot and who chose it. The plan's warnings ride in `warnings` (the CLI prints them to standard error, which this surface has nowhere to put). The packet declares its own parts in `parts`: `prompt`, `negative` and `identity` are portable — they travel to any generator, on either route — while `workflow`, `uploads` and `api` are the local route's cargo (a ComfyUI workflow id, this machine's paths, the filled ComfyUI payload), which an agent-route caller leaves behind. `identity` names whose prompt it is: the subject's name, the identity words at `lore.description`, and the identity reference pictures riding with the packet — or, when neither the description nor an identity picture rides, a plain stamp that the packet carries no identity and where identity lives. A premise the composed prompt asserts but the subject does not meet — its identity language standing on reference pictures the pool did not give — is stated in `premises`, the way `art_needs` states a step's blockers. `fitted` names the starter texts swapped for a model family's shorter prompts (issue #3050). Read-only: the plan contacts nothing and writes nothing. |
| `art_needs` | `type`, `id` | `{subject: {type, id, name}, steps: [...], refs: {...}, counts: {...}}` — the subject's art-needs map. Each step row (the type's steps between Start and Send to the game) carries its step-flow `status`, a map `state` — `filled` (nothing art-wise is owed), `gap` (a generatable artifact is missing), `blocked` (generation cannot close it) or `empty` (a step that declares no need and asks for no required field, standing empty by design — nothing is owed on it, and no blocker stands; issue #2573). A step with something outstanding (gap or blocked) also carries the flow gate that stands in its way (`blocked_by`); a filled or empty-by-design step carries none — its declared `needs`, the artifact kind still owed (`needs_kind`: picture, clip, mesh, sound or plate, or null), the flow's `finish_blocker` code and `missing` list, and for a `gap` the `prompt` packet for the step (kind `still`), composed the same way the `prompt` tool composes it; a step whose packet cannot be composed carries `packet_problem` in plain words instead of failing the map. A `blocked` step carries `blocker`: why no generated picture closes it — a mesh need, pictures waiting on a person's approval, fields that need words, unplaced panel slots, missing animation clips. The `refs` half is the `refs` tool's tree, restated for the worklist: each family's slots with their state (filled, gap, proposed, awaiting), `needs_kind` picture on the empty ones, each empty slot's fill `words`, its entries, and a `blocker` on an awaiting slot (a generated fill waits for a person's approval); and its `plates` block, in the same grammar — a cast subject (a type the cast families plan for) holding no current plate reads `gap` with `needs_kind` plate and no packet, any other type reads `proposed`, and a subject holding plates reads `filled` with their paths. `counts` totals the map: steps filled/gap/blocked/empty, ref slots filled/gap/proposed/awaiting, and `ref_plates_gap`. Read-only. |
| `flags` | `limit?`, `offset?` | `{flags: [...], total, limit, offset}` — the game's progression flag definitions from `progression.yaml` (game-data.md §3.8): plain flags and stage flags with their stages in order. Definitions only; which flags a playthrough has set is the game's save state. Read-only. |
| `conditions` | `limit?`, `offset?` | `{conditions: [...], total, limit, offset}` — the game's named compound conditions from `progression.yaml`: the check trees (all/any/not over flag, history, picked and game-key checks) that content names by key and the game evaluates at runtime. Read-only. |
| `export_data` | — | `{path, subjects}` — regenerates the game's data export (subjects, facets, links and pair records) in the export folder and reports where it landed and how many subjects it holds. Needs `--write`. |
| `export_dataset` | `name?`, `out?`, `resolution?`, `trigger?`, `no_trigger?` | `{path, pictures, left_out, trigger}` — builds a LoRA training dataset from the game's approved pictures only (rejected and unapproved pictures never enter it): matte squares at native buckets, a caption file per picture from its subject's record, alpha masks, and a manifest naming what was left out and why. The same call as `dd data export-dataset`. Needs `--write`. |
| `export_send` | `subjects`, `areas?`, `bypass?` | `{sent: [{id, type, name, path, sent, failed}]}` — sends the named subjects to the game's delivery targets (the `[export] targets` list): the Godot subject export and the export index, the plain-files delivery folders — the send the studio's step performs. The report names, per subject, the document path when the Godot target wrote, the targets that wrote, and any target that failed, in plain words. The same call as `dd data export-send`. Needs `--write`. |
| `train_lora` | `arch`, `type?`, `id?`, `dataset?`, `model_version?`, `base_model?`, `dit?`, `vae?`, `text_encoder?`, `clip_l?`, `t5xxl?`, `ae?`, `trainer?`, `trainer_commit?`, `network_dim?`, `network_alpha?`, `learning_rate?`, `epochs?`, `seed?`, `repeats?`, `submit?` | `{run_folder, record}` — prepares a LoRA training run (issue #1013, piece B) from a subject (its ref-pool dataset refreshed through `export_dataset`'s kohya path) or a dataset folder standing as it is, and submits it as one laptop-queue job. The run folder beside the dataset holds the dataset config, the full argument set (`args.json`), the generated job script and the run record (`run.json`, schema `dd.train-run/1`: trainer repo and pinned commit, entry point, architecture, base model and companions, dim/alpha, learning rate, epochs, seed, trigger, the dataset manifest it trained from, the output name, the queue job id). The trainer is architecture-routed over the Kohya family — sd-scripts (`sdxl_train_network.py`, `flux_train_network.py`) and musubi-tuner (`flux_2_train_network.py` with its two pre-caching steps) — and the job lands `<subject>-lora.safetensors` and `train.log` in the run folder. Model and trainer paths come from the arguments or the host file's `[train]` section; `submit: false` prepares everything and submits nothing. The same call as `dd data train-lora`. Needs `--write`. |
| `register_lora` | `type`, `id`, `run`, `strength?` | `{subject, entry, installed}` — registers a training run's trained LoRA onto its subject (issue #1013, piece C): installs the run folder's `.safetensors` into ComfyUI's `models/loras` under its recorded name and writes the registration onto the subject record — the installed file name, the strength composition applies it at (default 1.0), the trigger it trained with, and its provenance as content-relative citations (the dataset manifest, the run folder). Composition then heads the subject's runs' LoRA list with the subject's own LoRA. A run that has produced no `.safetensors` yet refuses. The same call as `dd data register-lora`. Needs `--write`. |
| `export_subject` | `type`, `id`, `out?` | the export report — writes ONE subject as a portable bundle folder (the whole record verbatim, facets whole, every file in the subject's own folder, the provenance in the bundle's envelope) for `import_subject` in another project, and names any pool file the record names but the disk does not hold. The same call as `dd data export-subject`. Needs `--write`. |
| `import_subject` | `bundle` | `{subject, name, provenance, files_landed, files_already_there, files_not_in_manifest, links_connected, links_not_connected, pairs_connected, pairs_not_connected, ...}` — imports a bundle written by `export_subject`: the subject lands whole with its files; a link or pair record whose other end this game holds connects, one whose other end is absent is named in the report and flagged on the record, never invented; an id that already stands, or a file standing with different bytes, refuses the import and nothing is written. The same call as `dd data import-subject`. Needs `--write`. |

**Reference tools.** A subject's reference pool against its planned tree (game-data.md §3.9): the
same `depthdriver.data.refs` verbs as `dd data refs…`, on the same store.

| tool | arguments | returns |
|---|---|---|
| `refs` | `type`, `id` | the subject's pool against its plan: each family's slots with their state (filled, gap, proposed, awaiting) and entries, the loose pool, the plates (the pool entries standing as plates, `kind: plate`, each with its form tags), and the sample source. The plan is computed from the reference families, never stored. Read-only. |
| `refs_drift` | `type`, `id`, `candidates?`, `out?` | the drift report: every current pool member and each named candidate measured against the locked references (the sample source and the identity family; the pool's own consensus when neither stands) on palette shares, stylegate measures, face reads and declared accessory regions, one row per picture with its departures named, the unmeasured classes named (accessories among them, where no regions are declared), and — with `out` (needs --write) — a heatmap written per drifting picture and cited in its row. Read-only without `out`. |
| `sheet_patterns` | `subject?` | the pattern-consistency report (issue #2400): every current pool picture read (one subject's, when `subject` names it as type/id), multi-view sheets split into their panels, and each colour region's pattern — a line colour inside the region, measured line-thin and by the shortness of the region's own runs — compared across the views of a sheet set and, view by view, across the subject's sibling sheets. The candidates: a pattern standing in exactly one view, each with its subject, sheet, file, view, region and the measures in every compared view; the pictures too small to read named as skipped. Candidates only — whether a flagged variation breaks the subject's canon or is a legitimate variant is a person's call. Read-only. |
| `refs_add` | `type`, `id`, `file`, `family?`, `slot?`, `source?`, `replace?`, `tags?`, `plate?`, `by?` | the whole updated record. Adds a picture — or a video, a motion reference, filed with `kind: video` on its entry — to the pool: copied into the subject's pool folder unless it already lives in the subject's folder; placed in a family slot when `family` and `slot` say so, else loose. A different file with the same file name is filed beside the one already there, unless `replace` is set. `tags` records the entry's per-entry dimension (#2561) at filing. `plate` files the picture as the subject's plate (#2896), with `kind: plate` on its entry: its full-figure picture on a flat, keyable ground, the material a scene's layers composite from — a plate fills no slot and supersedes nothing, and its form rides its `tags`. Filing with the mark runs the plate keying pass over the picture (#3081): the filed file is re-stood keyed clean when the pass changes it, and the pass's account is recorded on the entry as its `keying`; `replace` over a plate entry runs the pass the same way. Needs `--write`. |
| `refs_tag` | `type`, `id`, `name`, `add?`, `remove?`, `set?`, `by?` | the whole updated record. Records a sort on one standing pool entry: its tags — the per-entry dimension a classification of the pool is written in, by form, by treatment, by any dimension a run's pick can then select by (a pick naming a tag is fed every current entry carrying it). Exactly one of `add`, `remove` or `set` names the act. The picture is named by its record path or its file name. Needs `--write`. |
| `refs_plate` | `type`, `id`, `name`, `plate?`, `by?` | the whole updated record. Marks one standing pool entry as the subject's plate (#2896) — the mark is the entry's `kind: plate` — or takes the mark off with `plate: false`. Marking runs the plate keying pass over the entry's picture (#3081) and records its account on the entry as its `keying` — the file itself is re-stood keyed clean when the pass changes it; unmarking takes the `keying` account off with the mark. A plate fills no slot and supersedes nothing wherever it sits, and a motion reference refuses the mark. The picture is named by its record path or its file name. Needs `--write`. |
| `refs_place` | `type`, `id`, `name`, `family?`, `slot?`, `by?` | the whole updated record. Moves one pool picture into a family slot, or back into the loose pool (no `family`). The picture is named by its record path or its file name. Needs `--write`. |
| `refs_remove` | `type`, `id`, `name`, `by?` | the whole updated record. Takes one picture out of the pool; a copy the pool folder holds goes with it, a picture elsewhere in the subject's folder stays. Removing the sample source clears the sample. Needs `--write`. |
| `refs_seed` | `type`, `id`, `name`, `slot?`, `by?` | the whole updated record. Names one pool picture as the subject's sample source; a loose sample is also filed under identity, in the slot it depicts (`front` by default). Needs `--write`. |
| `refs_signature_add` | `type`, `id`, `name`, `label?`, `words?`, `by?` | the whole updated record. Declares one signature expression of the subject's own — a free-form name beyond the expressions family's core vocabulary, under which its portraits can then be filed. The name's shape is checked; its meaning never is. Needs `--write`. |
| `refs_signature_remove` | `type`, `id`, `name`, `by?` | the whole updated record. Takes one signature declaration away; pictures filed under it stay in the pool and read with the loose pool. Needs `--write`. |
| `refs_families` | `limit?`, `offset?` | `{families: [...], total, limit, offset}` — the reference families in force: the shipped set and the game's own declarations, each with its origin (`shipped`, `game`, or `game-replaces`), the types it plans for, and its slots. Read-only. |
| `refs_family_set` | `family` | the family as declared, with its origin. Declares one family in the game's own `ref-families.yaml`: a new id adds a family, a shipped family's id replaces the shipped one whole. The shipped catalog is never written. Needs `--write`. |
| `refs_family_remove` | `family` | `{id, restored}` — takes one family out of the game's own file; when the game was replacing a shipped family, the shipped one stands again. A shipped family itself can only be replaced, never removed. Needs `--write`. |
| `refs_lift_facet` | `type`, `id`, `by?` | the lift report: what was taken from the subject's hand-written references note into real pool entries (the primary picture becomes the identity front and the sample source), what was already there, and what was skipped with its reason. The facet itself is left as written. Needs `--write`. |
| `refs_ingest` | `type`, `catalog`, `by?` | the ingest report: every cell of a harvested cell catalog (a CSV whose rows name a subject of the type, a cell picture file, and the cell's provenance) filed loose in its subject's pool through the same path as `refs_add`, marked `external` with its provenance on the entry — each cell named as landed, already there, or refused with its reason. One refused cell never stops the batch. Needs `--write`. |
| `refs_rules` | `type`, `id`, `limit?`, `offset?` | `{subject: [...], type: [...], subject_total, type_total, limit, offset}` — the subject's Situations (selection rules), its own and its type's, each read in words with the pictures it would feed from the pool right now. Each list is windowed on its own, with its own total; the subject's rules keep their standing numbers under the window (the first subject rule is 1), the numbers `refs_rule_remove` takes. Read-only. |
| `refs_rule_add` | `type`, `id`, `when`, `use`, `by?` | the subject's rules as they now stand. Adds one Situation: `when` names the run it is for (a `step`, a `kind` of run, and/or a `workflow`, at least one), `use` the families or single slots to feed, in the order written. Every name is checked and a refusal says in words what does not exist. Needs `--write`. |
| `refs_rule_remove` | `type`, `id`, `number`, `by?` | the subject's rules as they now stand. Takes one Situation off, by the number `refs_rules` shows (the first is 1). Needs `--write`. |
| `refs_associations` | `type?`, `id?`, `workflow?`, `brick?`, `step?`, `limit?`, `offset?` | `{associations: [...], total, limit, offset}` — the ref associations: the `refs:` declarations workflows and bricks carry, each read in words; with a subject (`type` and `id`), also what each would feed from that subject's pool right now. A workflow or brick that declares no refs answers with the empty page and a `note` saying so. Read-only: a declaration is edited in the workflow's catalog entry or the brick file itself. |
| `refs_fills` | `type`, `id`, `limit?`, `offset?` | `{fills: [...], total, limit, offset}` — the subject's fill history, in the order the fills were made: the ones waiting for the user's word, the ones approved into the pool, and the attempts (rejected with their reason, failed, or unjudged by the checks), each with the picture it made. Read-only. |
| `refs_fill` | `type`, `id`, `only?`, `turns?`, `by?` | the fill run's report. Grows the subject's planned tree from its sample source: every gap worth filling is generated (identity through the views machinery from the sample, other families as variants from the identity front), judged by the shipped ref-fill checks with the tune repair chance, and lands as a proposed fill; `only` names the families or slots to fill. Only families the game's config sets to auto-accept land straight in the pool, and identity never auto-accepts. Runs real generation against ComfyUI and can take a while. Needs `--write`. |
| `refs_fill_approve` | `type`, `id`, `name`, `by?` | the fill, approved into the pool at the family slot it was made for. The fill is named by its record path, its file name, or family/slot. Needs `--write`. |
| `refs_fill_reject` | `type`, `id`, `name`, `reason`, `by?` | the fill, recorded as rejected: the reason is kept on the slot, the picture stays in the subject's refs folder as the attempt record and never joins the pool, and the slot is filled again only when a later fill run names it. Needs `--write`. |

**Voice tools — `subjects` operations.** A subject's voice block (issue #1586): the reference pool's parallel for sound —
references that are spans of ingested audio, seated in family slots with the pool's supersession
semantics, and the subject's voice profile. The same `depthdriver.data.voice` verbs as
`dd data voice…`, on the same store.

| tool | arguments | returns |
|---|---|---|
| `voice` | `type`, `id` | the subject's voice block as the read shows it: every reference with its citation and standing (current, superseded, predating the latest design change), the seats and what fills them, the stale list, the Situations, the design changes, and the profile — current and history — without the centroid vectors. Read-only. |
| `voice_add` | `type`, `id`, `citation`, `family?`, `slot?`, `source?`, `provenance?`, `by?` | `{voice}` — the updated block, profiles shown without their centroid vectors. Seats the cited span (`audio-id@MM:SS-MM:SS`, judged against the audio's record) in the named family slot, or loose with neither. Seating into an occupied slot supersedes its current entry; superseding an enrolment reference records a voice design change and drops a confirmed profile back to proposed. Needs `--write`. |
| `voice_profile` | `type`, `id`, `by?` | `{voice}` — builds the profile from the subject's current enrolment references through the host file's `[embedder]` provider and stores it `proposed`; a profile already standing is superseded into the block's history with its stamp. Fewer than two enrolment spans, too-short spans, and mixed embedders are refused by name. Needs `--write`. |
| `voice_confirm` | `type`, `id`, `by?` | `{voice}` — a person's confirmation of the proposed profile as the voice's enrolment anchor; only a proposed profile, and only under a name. Needs `--write`. |
| `voice_recast` | `type`, `id`, `detail`, `by?` | `{voice}` — records a voice design change by hand (a recast, a new synthetic voice, a new direction): the current references are stamped as predating it and a confirmed profile drops back to proposed. Needs `--write`. |
| `voice_rules` | `type`, `id`, `limit?`, `offset?` | `{subject: [...], total, limit, offset}` — the subject's voice Situations, each read in words with the citations it would feed from the block right now and the use names holding nothing current. The rules keep their standing numbers under the window (the first is 1), the numbers `voice_rule_remove` takes. Read-only. |
| `voice_rule_add` | `type`, `id`, `when`, `use`, `by?` | `{voice}` — adds one voice Situation: `when` names the run (step, kind and/or workflow), `use` the voice families or family/slot names to feed, in order. Needs `--write`. |
| `voice_rule_remove` | `type`, `id`, `number`, `by?` | `{voice}` — takes one voice Situation off, by its number as `voice_rules` shows it. Needs `--write`. |

**Body route tools — `subjects` operations.** A step that declares the route option (the npc body step) finishes one of two
ways (issue #1218): on the mesh route, an approved 3D model, as always; on the sprite route, the
subject's approved body pictures with a measures read taken from them. The route is a field on the
step's own form; the read is a stored record on the step, each measure it lists valued from a named
picture and view or standing unmeasured with its reason. The same `depthdriver.data.bodyroute`
verbs as `dd data body-route` / `dd data body-read`, on the same store.

| tool | arguments | returns |
|---|---|---|
| `body_route` | `type`, `id`, `step?` | the route view: whether the step offers the option, the route the record names, and the stored read with its currency — each measure's value with the picture and view it was taken from, or its unmeasured reason. Read-only. |
| `body_read` | `type`, `id`, `step?`, `by?` | the route view, after taking the read: the subject's approved body pictures are measured where they stand and the read is stored on the record; the step finishes on it while the pictures and the measure list stand. Refused in plain words when the step offers no route, the subject is on the mesh route, no measures are listed, or the step holds no approved picture. Needs `--write`. |

**Video and audio source tools — `subjects` operations.** The citable source material a game has ingested (`dd video` /
`dd audio`): the records live with the game, and a moment is cited as `video-id@MM:SS` or
`audio-id@MM:SS` (an audio stretch as `audio-id@MM:SS-MM:SS`).

| tool | arguments | returns |
|---|---|---|
| `video_sources` | `limit?`, `offset?` | `{videos: [...], total, limit, offset}` — each ingested video's id, name, length, extracted frame count, where it was published, and whether its transcript and on-screen text have been read. Read-only. |
| `video_source` | `id` | one video's whole record: its provenance, the video's facts, the extraction settings, every extracted frame with its timestamp, and the transcript's segments and the on-screen text, when those steps have run. Read-only. |
| `video_frame` | `id`, `at` | the extracted frame standing nearest the cited time: its timestamp, which extraction control took it, and its file path. Read-only. |
| `video_ingest` | `file`, `id?`, `name?`, `url?`, `post_id?`, `date?`, `interval?`, `diff?`, `sample_step?`, `by?` | `{id, name, sec, ...}` — the video stored under `sources/video` with its provenance, its frames extracted under the composed controls (a base interval, and a diff threshold: a frame whenever the picture changes by more than that share). Needs `--write`. |
| `video_transcribe` | `id`, `language?`, `by?` | `{id, transcript}` — the transcript step run for one video: its speech as timestamped segments, written on the video's record. The step uses the transcription provider the host file configures; with none configured, the record says so and no words are invented. Needs `--write`. |
| `video_screen_text` | `id`, `by?` | `{id, screen_text}` — the on-screen text step run for one video: the words its extracted frames show, read through the imaging OCR and written on the record with each frame's timestamp. Needs Tesseract on this machine; without it the record says so and nothing is read. Needs `--write`. |
| `audio_sources` | `limit?`, `offset?` | `{audios: [...], total, limit, offset}` — each ingested audio source's id, name, length, kind, the subject it is a take of when it is one, its integrated loudness, and whether its transcript has been read. A damaged record lists with its problem named. Read-only. |
| `audio_source` | `id` | one audio source's whole record: its provenance, the audio's facts, the measures taken at ingest (integrated loudness, true peak, loudness range, the silence map and the speech spans, with the measuring commands named), and the later legs (transcript, speaker turns, voice embedding), each stated as not run yet until its step has run. Read-only. |
| `audio_span` | `id`, `at`, `end?` | the cited stretch of one audio source: its times, its citation written back, the stored file's path, and the speech and silence spans the record's measures hold inside it. Read-only. |
| `audio_ingest` | `file?`, `from_video?`, `id?`, `name?`, `url?`, `post_id?`, `date?`, `subject?`, `kind?`, `by?` | `{id, name, sec, ...}` — one audio file stored under `sources/audio` with its provenance, measured as it lands (integrated loudness, true peak, loudness range and silence map published on the record). A video file's audio leg is stored instead of the file; an already-ingested video's soundtrack is promoted by naming its id as `from_video`. Needs `--write`. |
| `audio_transcribe` | `id`, `language?` | `{id, transcript, segments}` — the transcript step run for one audio source: its speech as timestamped segments, written on the audio's record, each segment citable as `audio-id@MM:SS-MM:SS` with its words attached (the segment rows carry the citations). The step uses the transcription provider the host file configures; with none configured, the record says so and no words are invented. Needs `--write`. |
| `audio_embed` | `id`, `command?` | `{id, voice}` — the voice embedding step run for one audio source: a speaker embedding of its speech (the mean of its speech spans' embeddings), written on the audio's record with the embedder that produced it named (model, library version, weights source). The step uses the embedding provider the host file configures (its [embedder] command); with none configured, the record says so and no vector is invented. Needs `--write`. |
| `audio_voicecheck` | `take`, `enrol` | the consistency read itself — a profile-to-be built from the enrolment span citations of one voice (its centroid, its own scatter, its built_from citations, left proposed) and the take's span scored against it: both cosines published (to the centroid, and to the profile's least-similar enrolment span), the verdict band, and the judge's identity. A span with too little speech, and any cross-embedder comparison, read as UNMEASURED with the remedy named, never as a number. Read-only. |
| `audio_diarize` | `id`, `light?`, `command?` | `{id, turns}` — the diarization step run for one audio source: its speaker turns (spans with boundaries and a label per turn, never names), written on the audio's record with the diarizer that produced them named. The step uses the diarization provider the host file configures (its [diarizer] command); with light set it runs the light diarizer instead — the record's own speech spans, embedded through the [embedder] command and clustered — and with no provider at all, the record says so and no turn is invented. Needs `--write`. |
| `audio_attribute` | `id`, `cast`, `command?` | `{id, attribution}` — the attribution read over one audio source's diarized turns against a closed cast of established subjects (each named as type/subject): every turn lands on the record as a claim — attributed with its basis in numbers and its confidence band, ambiguous with its candidates named, unattributed in those words when no cast member's confirmed voice profile reads as the turn's voice, or unmeasured when the turn holds too little speech. Only confirmed voice profiles ground claims; a proposed profile is named as excluded and grounds none, and nothing is ever attributed outside the named cast. Uses the embedding provider the host file configures (its [embedder] command). Needs `--write`. |
| `audio_assemble` | `lines`, `out`, `target_lufs?` | `{track, manifest}` — a dialog track assembled from a line list: each line a cited span of an ingested audio source, in order, with the speaker named where known and the gap that should follow it. Every line is loudness-normalised to the stated target by a two-pass measure (one fixed gain per line), the gaps are laid in as true silence, the boundaries are de-clicked, and the render lands at 48 kHz beside a dialog manifest (`dd.dialog/1`) — the plan and the assembly's own per-line measurements. The target is a parameter with a provisional default; the house dialog loudness target is an open question. Needs `--write`. |
| `audio_dialogcheck` | `track`, `manifest?`, `target_lufs?` | the smoothness read itself — a rendered dialog track measured against its manifest's claims, the audio itself and never the plan re-read: each line's loudness against the stated target and the track's own line median, every join's level jump and click read, and every gap measured off the render's own sound edges against the claimed gap. Verify-shaped, with per-line and per-join numbers and the judge's identity; an input that cannot support the read returns UNMEASURED with the remedy named. The read states on its face what it cannot judge. Read-only. |
| `audio_batch` | `ids?`, `legs?`, `cast?`, `light?`, `language?` | the batch report — one row per audio source with a disposition per leg (`transcribe`, `embed`, `diarize`, `attribute`, `offer`): `done`, `standing` (already on the record, not run again), `unmeasured` (the leg's own statement — no provider configured, never an invented result), `skipped` (with its reason), or `failed` (named in the words the leg refused with), plus the per-leg tallies. Resume reads the records themselves, never a side ledger. The offer leg files an embedded source's speech spans into its named subject's voice block as loose, unconfirmed references; enrolment stays a person's act. Needs `--write`. |
| `audio_backfill` | `ids?`, `legs?`, `cast?`, `light?`, `language?` | the backfill's disposition table — one row per video record: the `promote` leg (its soundtrack becomes an audio source linked by provenance), the `video-transcript` leg (the record's own transcript step), and the voice legs over the promoted source, each `done` / `standing` / `unmeasured` / `skipped` / `failed` with its words, plus the tallies — every record ends carrying content or a plain-words statement per leg, no silent skips. Needs `--write`. |

**Driving DepthDriver without the local AI system (issue #1018).** DepthDriver's primary layer is
organizing data and maintaining resilient prompts; the local AI system (ComfyUI on a GPU) is the
interchangeable execution layer underneath. `prompt` and `art_needs` close the agent loop over that
layer: enumerate what a subject needs (`art_needs`), fetch each gap's composed packet (`prompt`, or
the packet the map already carries), generate the art with any external generator, file it back
(`refs_add`, `ingest`, `set`), and watch the map drain — no studio and no ComfyUI anywhere in it.
`prompt` exposes only a run's dry *plan*, and the packet is the run driver's own plan, so the MCP
and CLI surfaces cannot hold two compositions of the same prompt. Executing a run on a declared
backend is the `generate` family's work (issue #1808): the same plan, run as a job of record on
the local route or on the agent's own tools, with the step record written at filing — the
hand-carry above remains the fallback for routes no backend serves.

**Tune tools — the `tune` root.** The tune loop — review a still, edit it, review again until the
checklist passes, a fix is unknown, or the turn limit hits — exposed on the agent route (issue
#2065). The loop is the local route's own `run_tune` (drivers/tune.py), never a second loop: its
review and edit callables become questions the loop asks the agent, who reviews with its own eyes
and edits with its own tools, so the discipline DepthDriver owns locally — correction plans derived
from the failed checks, the turn limit, the hold when a check goes unjudged (named, never a pass),
and the `dd.tune/1` report — holds unchanged on this route. A session is a folder under the game's
wip (`tune-agent/<session>`): `session.json` (the run's inputs and every answer given), the turn
pictures, and the report. Each answer re-enters the one loop, which replays the recorded answers
and continues from the same place, so a session survives the server process that started it.

| tool | arguments | returns |
|---|---|---|
| `tune_start` | `type`, `id`, `step`, `image`, `role`, `turns?`, `locked?`, `restate?`, `seed?` | `{session, dest, schema, role, state, ask?}` — a session opened over the starting picture and advanced to its first question: a review question (the picture and the role's checks with their `fail_if` wording) or, when the loop ends without one, the finished report. `locked` lines ride every edit prompt exactly as written (the starting prompt's structural lines); `restate` lines are re-stated in every edit prompt. Needs `--write`. |
| `tune_answer` | `session`, `verdict?`, `image?` | the next question, or `{state: "done", report}` — the finished `dd.tune/1` report. For a review question, `verdict` is the review object `{failed, checks, unjudged}`; for an edit question, `image` is the edited picture's path. An answer that does not fit the standing question is refused in plain words and the question stands. Needs `--write`. |
| `tune_status` | `session` | the session as it stands: the question it waits on, or its finished report. Read-only. |

**Generation tools — the `generate` root.** One subject step's generation run on a registered
execution backend (issue #1808; design/generation-backends.md). The run is planned by the one
composer — the same plan `prompt` returns as a packet — and executed by the backend the game
declares in its `[generation]` section, or the one the start names: `comfyui`, the local route,
or `agent`, the caller's own image/video tools standing in for it. On the agent route the run
waits as a job: its step request (schema `dd.step-request/1` — the composed prompt and negative,
the reference pictures with their role records, the size/seed/seconds output spec, and what the
run makes) stands in a session folder under the game's wip (`agent-runs/<job id>/`), the caller
generates from it with its own tools and answers with the artifact files, and the waiting job
files them itself. Either way the run is a job of record in the one registry, so the `jobs`
family watches it too, and when it lands, every artifact is registered on the subject's picture
registry with the step record — the route actually used, the tool, the artifact's sha256
(computed at filing, never reported by the route), the references used, the prompt, and the cost
when the route carries one. A step the declared backend cannot satisfy — a capability from the
closed vocabulary (text-to-image, image-edit, multi-reference, image-to-video, first-last-frame,
audio) that its declaration does not hold — fails the job at planning time, in plain words,
before anything executes.

On the agent route the run is owned by a worker process whose lifetime is the run's (issue
#2720): `generate_start` writes the run's spec into its session folder and starts the worker
detached (`depthdriver/drivers/agentrun.py`), and the worker loads the game, starts the job in
the one registry, and waits for the answer. The session that started the run may end —
ordinarily, or in a restart — and the run stands: its step request, its heartbeat and its
filing publish from the worker, and any later session reads the run through `generate_status`
or the `jobs` family and answers it the same way. A worker that cannot be started is a refusal
at `generate_start`, in plain words naming the lifetime binding, before any work is accepted;
a worker that cannot start its job leaves the job's record as an error row carrying the
reason; a worker killed mid-run leaves the registry's standing form — the job reads `lost`
once its heartbeat stales, with the reason the registry itself states. The resident service
(issue #2033, below) is not this route's answer: it stands optional, and the detachment stands
whether or not a machine runs it. Practice mode keeps the in-process shape, as it does for
every job.

| tool | arguments | returns |
|---|---|---|
| `generate_start` | `type`, `id`, `step`, `kind`, `backend?`, `workflow?`, `prompt?`, `negative?`, `adjust?`, `seed?`, `size?`, `image?`, `pick?`, `drop?`, `exclude?` | `{job, request?, session?}` — the run as started: its job (the registry's own view), and, while an agent-route run waits, the step request it waits on and the session folder. Needs `--write`. |
| `generate_answer` | `job`, `files`, `tool?`, `cost?` | the run as it stands after the answer — the waiting job wakes, files the artifacts and writes the step record; an answer naming a file outside the family the step makes is refused in plain words and the run keeps waiting. Needs `--write`. |
| `generate_status` | `job` | `{job, request?, session?}` — the run as it stands: its job, and the standing step request while it waits. Read-only. |

**Picture tools — the `img` root.** One operation per `dd img` tool, named by the CLI tool's own name
(`info`, `crop`, `diff`, and so on), called as `img` with that `op`. Its arguments are exactly that tool's
CLI arguments, same names and meanings; the input shape is built from the same argparse definitions, so a
new `dd img` option appears in the server without a second list to keep. Picture paths are relative to
where the server was started, same as `dd img`. The result is the tool's result dict as JSON — the same
shape as `dd img TOOL --json`, including `ok`, `tool`, and `outputs` (the pictures it wrote) when it writes.

**Catalog tools — the `catalog` root.** Summaries from the same loaders the Build page reads; the full catalog files stay where
they are and are never returned whole.

| tool | arguments | returns |
|---|---|---|
| `catalog_actions` | `wired_only?`, `limit?`, `offset?` | `{actions: [{id, label, about, wired, port, inputs}], total, limit, offset}`. Leaves out each action's `fields` and `makes`/`gpu`/`subject`/`recipe` flags: an agent that needs them reads the catalog file. |
| `catalog_workflows` | `kind?`, `file?`, `limit?`, `offset?` | `{workflows: [{id, label, kind, family, file, port, heavy, models, fit}], total, limit, offset}`. `file` is `missing` (no saved file yet) or `saved` — file presence only, not a test state; `models` is the plain-words model line; `fit` is how the workflow fits this machine's profile (`{state, words, peak_mib, source, why}`). Leaves out the workflow file contents and node details. |
| `catalog_types` | `limit?`, `offset?` | `{types: [{id, label, note, steps: [step ids], facets: [facet ids]}], total, limit, offset}`. Leaves out each step's actions and every field definition: the field schema stands in `catalog_type`. |
| `catalog_type` | `type` | `{type: {id, label, note, facets: [{id, label, kind?, fields: [field definitions]}], steps: [{id, label, kind, fields: [field definitions]}]}}` — one type whole: each field definition as the engine reads it (key, label, kind, required, default, help; a table field's `columns`; a choice field's `options` and `labels`), presets and list-drawn vocabularies resolved. Refused in plain words when no type answers the id. |
| `brick` | `path` | `{brick: {...}}` — one brick file loaded and returned in the new spelling (the old `dd.subflow/1` and `blocks:` spellings load as `dd.bricks/1` and `bricks:`), refused in plain words on an unknown schema. |
| `bricks` | `limit?`, `offset?` | `{bricks: [{id, version, label, about, source, path, steps}], broken: [{path, problem}], total, limit, offset}` — the game's own bricks first (`depthdriver/bricks/<id>/`), then the in-repo ones (`bricks/<id>/`); a brick file that will not load is listed under `broken` with the reason, and never breaks the list. |
| `pack` | `ref` | `{pack: {...}}` — one art style pack by its reference (an id, or an id and version like `pixel-art@1`), refused in plain words when no pack answers it. |
| `packs` | `limit?`, `offset?` | `{packs: [{id, version, label, about, source, path, preview, sizes, chain, suggests, loras, refs, palette}], broken: [{path, problem}], total, limit, offset}` — the game's own packs first (`depthdriver/styles/<id>/`), then the shipped ones (`styles/<id>/`); a pack file that will not load is listed under `broken` with the reason, and never breaks the list. |
| `derivations` | `limit?`, `offset?` | `{derivations: [{model, version, source, path, failure_modes}], broken: [{path, problem}], total, limit, offset}` — the per-model derivations of the direction vocabulary (issue #2546): the game's own first (`depthdriver/derivations/<model>.yaml`), then the shipped ones (`derivations/<model>.yaml`); a derivation file that will not load is listed under `broken` with the reason, and never breaks the list. |
| `set_pack` | `ref?` | `{pack: {...} or null}` — sets the game's style pack (empty clears it). Needs `--write`; in practice mode the pick stays in practice mode. |

**Scenario tools — `catalog` operations.** The scenario registry (docs/design/scenarios.md): ready-made subject sets a
game can take on. The game's own scenarios (`depthdriver/scenarios/`) list first, then the
shipped ones (`scenarios/`); a scenario file that will not load is listed under `broken` with
the reason, and never breaks the list.

| tool | arguments | returns |
|---|---|---|
| `scenarios` | `limit?`, `offset?` | `{scenarios: [...], broken: [{path, problem}], total, limit, offset}` — every scenario DepthDriver can list, as summaries. |
| `scenario` | `id` | the scenario's resolve report for this game (what it needs, what is missing, what it would change), with the scenario itself under `scenario`. Refused in plain words when no scenario answers the id. |
| `find_scenarios` | `query` | `{matches: [...]}` — up to three scenarios matching the words, each with its resolve report. |
| `apply_scenario` | `id`, `name`, `dry_run?`, `keep_mine?` | applies one scenario: adds what is missing and creates its subjects, each stamped with its provenance, and returns the apply report. `name` names the first new subject; `dry_run` returns the plan instead — the files it would write — and writes nothing; `keep_mine` keeps this game's differing versions. Applying needs `--write`. A dry run does not: the plan is made before the write gate. |

**Build and roadmap tools — the `build` root.** The Build list comes from the same `buildlist` generator as `dd build-list`; the generated markdown
files are never returned whole. The root also finishes and reopens a subject's steps and judges its pictures.

| tool | arguments | returns |
|---|---|---|
| `build` | — | `{counts: {working, broken, unmarked, missing, unwired}, sections: [{id, title, about, rows}]}` — the Build list as counts and per-section sizes. The rows themselves come from `build_section`. |
| `build_section` | `section`, `limit?`, `offset?` | `{section, title, rows: [...], total, limit, offset}`. One section of the Build list (`broken`, `unmarked`, `missing`, `unwired`, `seams`, `decide`, `spec`, `notes`), each row as the generator builds it. |
| `roadmap` | `milestone?`, `group?`, `status?`, `limit?`, `offset?` | `{items: [{id, title, status, milestone, group, needs}], total, limit, offset, counts: {by_milestone, by_status}}`. Deliberately leaves out each item's `want` text: that is what `roadmap_item` is for. |
| `roadmap_item` | `id` | the whole roadmap item, all fields, as written in `design/roadmap.yaml`. |
| `step_finish` | `id`, `step`, `by?` | `{steps: [{id, label, status, available, blocked_by, can_finish, finish_message, done_by, reopened_by}]}` — finishes one of a subject's steps through the studio's own step operation, under the same gates (issue #3043). The first step is `start`. The finish records who made it. Needs `--write`. |
| `step_reopen` | `id`, `step`, `by?` | `{steps: [...]}` — reopens a finished step, in the same form as `step_finish`. Needs `--write`. |
| `picture_judge` | `id`, `path`, `state`, `step?`, `view?`, `by?` | `{path, state, view, kept, state_by}` — approves, rejects, hides or returns to pending one of a subject's pictures through the studio's own operation. `path` is the one a finished job's `pictures` or the subject's picture registry names. Which approvals an agent may make is set in that agent's own configuration (issue #1946); DepthDriver records who made each one. Needs `--write`. |

**Check tool — the `checks` root.** `check` (no arguments) returns the same result `dd check` prints, as structured
data: `{game, root, found_by, counts: {types, recipes, roles}, problems, notes, ok}`. The
composition lives in one shared function (`depthdriver/core/check.py`), so the CLI and the server
never hold two copies of it. It only looks.

**Generation report tool — a `checks` operation.** `generation_report` (`route?`, `subject?`, `since?`, `until?`) returns
this machine's generation accounting (issue #1111): the recorded generation attempts read back as
true success rates — attempts, judged and unjudged counts, first-attempt pass rate, passes by
attempt index, and the failure-mode histogram in the gates' own failure classes — over the smoke
ledger, narrowed by the filters given. Attempts no gate judged are counted as unjudged, never
folded into a rate. Machine state, not game state, like `smoke_coverage`. It only looks.

**Bench report tool — a `checks` operation.** `bench_report` (`limit?`, `offset?`) returns the latest benchmark batch's scores
per model setup, as `{batch, rows, total, limit, offset}`: the batch (id, time, machine, profile, seeds) and one row per
setup — accuracy, median seconds, peak VRAM, consistency and style-lock adherence, tune turns to
approval for editors, the smallest hardware profile each measured peak fits, and the
Working/Broken mark each setup is a candidate for (`depthdriver.bench`). Machine state, not game
state. It only looks; running a batch is the `dd bench` command, which the server does not offer.

**Smoke coverage tool — a `checks` operation.** `smoke_coverage` (`limit?`, `offset?`) returns this machine's live smoke
coverage: which workflows, actions and models carry a fresh passing smoke run, and which are
stale, failed or never run. Each row list (workflows, actions, territory, ops, commands, models)
is windowed with the same limit and offset, and the result carries `total` — the report's row
total across the lists — beside `limit` and `offset`; the counts, review standings and flag
totals stay whole-report. It reads the smoke ledger (`depthdriver/smoke/coverage.py`), so it
is machine state, not game state — the game argument only locates the server. It only looks;
running the cases is the `dd smoke` command, which the server does not offer.

**Smoke note resolve tool — a `checks` operation.** `smoke_note_resolve`, `train_lora` (`case`, `note`, `resolution`, `by?`) marks
one smoke note done: the deliberate close-out for a flag a person left on a result. The
resolution — what was done about it — is required and refused in plain words when missing.
The note stays on its case as history with the resolution on it and stops counting as
flagged in `smoke_coverage`; nothing is deleted. Needs `--write`. The same resolve is on
the studio Smoke page, into the same store (`depthdriver/smoke/notes.py`).

**Status and mark tools — the `status` root.** The same marks the studio reads and `dd status` lists.

| tool | arguments | returns |
|---|---|---|
| `status` | `scope?`, `limit?`, `offset?` | `{marks: {workflows: {...}, actions: {...}, steps: {...}}, counts: {working, broken, notes}, total, limit, offset}` — the marks as they stand, with counts by state. `scope` narrows it to one of `workflows`, `actions`, `steps`. The marks are windowed as one sequence — scopes in the marks file's own order, keys in each scope's order — and folded back into the marks shape; `total` counts the marks the scope filter leaves, and the counts stay whole-game. Anything not marked is simply absent, so unmarked things are not stored and not returned as a list. |
| `mark` | `scope`, `key`, `state`, `note?`, `by?` | `{scope, key, row}` — marks one workflow, action or step `working` or `broken`, with an optional note. Refused in plain words on an unknown scope or key, or a state that is not `working` or `broken`. Keeps `BUILD.md` in step, like the studio. Leaves out the full marks file: ask `status` for that. |
| `mark_note_delete` | `scope`, `key`, `index` | `{scope, key, row}` — deletes one note from a mark, by its position in the note list. |

**Job tools — the `jobs` root.** The studio's own job lifecycle: the server keeps the same registry file the
studio server keeps (`wip/_studio/jobs.json`), and starting a run goes through the same start
path the studio page uses, so the MCP never holds a second copy of it. `dd mcp --simulate`
runs practice mode, with fake jobs on the practice store, the same as `dd studio --simulate`.

The registry file is a live record, not a snapshot (issue #1966): while a job runs, the
process that owns it republishes the file on a short tick — the job's stage, progress and
events, plus a heartbeat — and every reader refreshes from the file before answering, so a
session can watch a run started by the studio page or by another session, not only its own.
An active job reads as running while its owner's heartbeat is fresh and as `lost` once the
heartbeat goes stale; the one bound is that window — a run whose owner died reads as still
running for up to the staleness window (15 seconds) before it reads lost. Cancelling a run
owned by another process relays as a request: the cancelling side writes
`wip/_studio/cancel/<job id>.json` (the same file the store's `request_cancel` writes) and
the owner absorbs it on its tick, so the ask lands within a tick, not instantly. Within one
picture's ComfyUI execution the view is static until the picture lands — the runner takes a
cancel callback but no progress callback, and ComfyUI's sampling progress is not relayed;
that is the named granularity limit of the watch. Watching a run to the end takes a session
that stays open: a one-shot MCP spawn kills its server on return, and a job it started dies
with it.

| tool | arguments | returns |
|---|---|---|
| `job_start` | `cmd`, `subject?`, `step?`, `args?`, `ack_soft?` | `{job}` — the run as started (`id`, `cmd`, `subject`, `step`, `status`, `stage`, `pct`, `simulated`, `gpu`, `ask_about`). Refused in plain words on an unknown command, a step the command is not on, a step that is not open yet (naming the step id to finish with `step_finish`), or a busy GPU. Needs `--write`. |
| `job` | `id`, `since?` | `{job}` — the run's status, stage, progress, result and the events since the sequence number given. A finished run also carries its pictures. |
| `jobs` | `limit?`, `offset?` | `{jobs: [...], total, limit, offset}` — the runs, newest first. |
| `job_cancel` | `id` | `{job}` — the run after the cancel was asked for. A finished run is returned as it stands. Needs `--write`. |

**Verify tool — a `feedback` operation.** `verify` (`limit?`, `offset?`) returns the same pending checks as the studio's Verify
screen: `{checked, total, pending: [{scope, key, kind, title, about, how}], pending_total, limit, offset, plan, new_reports}`. `pending`
is paged; `pending_total` is how many pending checks there are in all, so the page can be placed;
only the words); `new_reports` is the count of unseen feedback reports. The tool only lists: marking a check
Working or Broken is `mark`.

**Feedback tools — the `feedback` root.** The same reports the studio files and lists.

| tool | arguments | returns |
|---|---|---|
| `feedback` | `state?`, `kind?`, `limit?`, `offset?` | `{reports: [...], new, total, limit, offset}` — newest first. Each report is stored as filed (`id`, `kind`, `words`, `trait`, `checker_said`, `where`, `location`, `by`, `at`, `state`, `seen_by`, `seen_at`); `trait` and `checker_said` are set only on a checker miss, `null` otherwise; `new` counts the unseen ones. |
| `feedback_report` | `kind`, `words`, `trait?`, `checker_said?`, `location?`, `by?` | `{report}` — files one report. `kind` is `Gap`, `Bug`, `Feedback` or `Checker miss` (stored as the lowercase id `gap`, `bug`, `feedback` or `checker-miss`, exactly as the studio stores it); `words` is what is wrong (required, under 2000 characters); `location` names where in the studio (`route`, `view`, `subject_id`, `subject_type`, `step_id`, `action`, `job_id`, `image`). A checker miss also needs `trait` — which checklist trait the checker got wrong, in plain words, or `"not listed"` when the checklist does not list the problem — and may carry `checker_said`, what the checker said about that trait. Refused in plain words on a missing kind or empty words, a checker miss with no trait, or a location naming a subject, step or picture that is not there. |
| `feedback_seen` | `id`, `by?` | `{report}` — marks one report seen. |

**Server tool — the `server` root.** `server_info` (no arguments) returns what the server itself is: `{server, version,
checkout, checkout_now, moved, branch, detached, dirty, changed, origin_main, behind, ahead, current,
interpreter, write, words}` — the DepthDriver version, the checkout
stamp of the code the process loaded (captured at startup; `null` when the code did not come from a
readable checkout), the checkout as it stands at the moment of the call, whether the two differ, the
checkout's branch (`null` when it stands on no branch, with `detached` saying so), whether it carries
uncommitted changes and how many, the `origin/main` ref the checkout itself records, how many commits
the checkout stands behind and ahead of that ref, whether it is current (`behind` is zero; `null` when
no ref is recorded and the distance is honestly unknown), the
interpreter, the write mode, and the same account in plain words. A resident server never reloads its
code, so a checkout that moves under it leaves it serving the old code's surface; this read names that
— stamp plus "the checkout has moved to …" — instead of letting the old surface pass as current
(issue #844). A checkout that has not moved but has fallen behind origin is the quieter failure of the
same kind — the surface is old and nothing anywhere says so, which is how a production session once
listed 136 tools with the newest ones silently absent — so the lag is named here with its count and
its remedy (issue #1116). It only looks, so it runs read-only.

**Orient tool — a `server` operation.** `orient` (no arguments) returns the map of this server's
surface: the families — the root tools — how many operations each family holds, what each family is
for, and every operation's name — composed from the live registry at the moment of the call, so the
map is the territory as served, never a written list gone stale (issue #1210). With `family`, it
returns that family's operations with their full descriptions; with `family` and `operation`, that one
operation's description and input schema, so the detail an agent needs is one call away without the
root schemas carrying it all. The words carry the two things a cold caller cannot guess: that
reading a subject starts with `find` (`get` needs the exact type, and the type taxonomy is the
store's, not the caller's), and that the `img` root already does the sheet work callers kept
hand-rolling. It only looks.

**Read-only (default) vs `--write`.** Without `--write`, the server refuses before anything runs, in plain
words — for example "read-only: start `dd mcp --write` to change anything" — and nothing is written. The
writes are: `apply_scenario`, `audio_assemble`, `audio_attribute`, `audio_backfill`, `audio_batch`, `audio_diarize`, `audio_embed`, `audio_ingest`, `audio_transcribe`, `body_read`, `create`, `effects`, `export_data`, `export_dataset`, `export_send`,
`export_subject`, `feedback_report`, `feedback_seen`, `generate_answer`, `generate_start`, `import_subject`, `job_cancel`, `job_start`, `link`, `mark`, `mark_note_delete`,
`pair`, `pair_remove`, `picture_judge`, `refs_add`, `refs_drift`, `refs_family_remove`, `refs_family_set`, `refs_fill`,
`refs_fill_approve`, `refs_fill_reject`, `refs_ingest`, `refs_lift_facet`, `refs_place`,
`refs_plate`, `refs_remove`, `refs_rule_add`, `refs_rule_remove`, `refs_seed`, `refs_signature_add`,
`refs_signature_remove`, `refs_tag`, `register_lora`, `remove_subject`, `set`, `set_fields`, `set_many`, `set_pack`, `sheet_compose`,
`sheet_lock`, `sheet_unlock`, `smoke_note_resolve`, `step_finish`, `step_reopen`, `train_lora`,
`tune_answer`, `tune_start`, `typeset`,
`update_link`, `upload_lore`, `video_ingest`, `video_screen_text`, `video_transcribe`,
`voice_add`, `voice_confirm`, `voice_profile`, `voice_recast`, `voice_rule_add`,
`voice_rule_remove`, and
every picture operation that writes a file. Every other hand-registered operation only looks, so it runs
read-only. Only looking also means never running a program the caller names: where a look-only operation
needs a provider program — the voice consistency read's embedder — the program is the host file's
configured command, and the operation's arguments carry no way to name one; a caller passing such an
argument is refused before anything runs (issue #1891). `refs_drift` stands among the writes for its `out` argument alone: with `out` it writes a
heatmap file for every drifting picture, so `out` needs --write; without `out` it only measures, and
runs read-only. Among the picture tools, these only look: `anchors`, `anim-qa`, `census`, `classes`,
`colours`, `contrast`, `count`, `edges`, `faces`, `find`, `guide-check`, `info`, `markers`,
`motion`, `ocr`, `palette`, `probe`, `prop-set`, `proportions`, `rim`, `seam-proof`, `seams`,
`sharpness`, `spans`, `stage-qa`, `style` — plus the conditional ones, which write only when
their arguments ask for an output: `diff` with `--heatmap`, `pose-variant` with `--ask` and not
`--dry-run`, `regions` with `--annotate` or `--out`, `pixelgrid` with `--sample` or `--fill`,
`filter` without `--list`, `style-profile` with `--out`, and `patch` with `--out` on an apply
(its region-hash read and its `--verify` audit write nothing). Everything else under the `img` root writes
a picture and needs `--write`. With `--write`, all operations run; data writes record `by` like the
CLI. (`tools/mcp_doc.py` holds the lists in this section against the server: the writes against
the handlers' own `_need_write` gate, the picture lists against `IMG_LOOK_ONLY` and the
`_img_writes` conditionals — a tool that changes sides without the prose following fails the
check.)

**Not exposed.** `run` (the CLI's own direct run: runs go through actions instead, via
`job_start`, the studio, or the `generate` family's backend runs), `studio` (starts the phone studio itself), `init` (scaffolds a game),
`doctor` (validates the machine, and prints rather than returning structured data), `profiles`
(hardware profiles; the workflow fit in `catalog_workflows` is the part agents need). These stay CLI-only.

**Follow-ups (built here).** The three follow-ups from the MCP server PR are built: listing bricks
(`bricks`, on the minimal registry in `depthdriver/catalog/bricks.py`), a structured `check` tool
(the `dd check` composition in one shared function, `depthdriver/core/check.py`), and job control
(`job_start`, `job`, `jobs`, `job_cancel`, on the studio's own job lifecycle). Job control still
needs a real ComfyUI run to confirm: its spec item stands at pending verification, and the Verify
screen lists it. (Resolved since: the spec item `mcp-job-control` stands done.)

**Slice 1 (built):** `dd data` (`get`, `find`, `set`, `link`, `graph`) and the studio JSON API (`/data/...`)
with the same shapes — facets, tags and typed links, validated as described in game-data.md §3.3 and §3.5. Links are stored once on the `from`
record; the inverse is computed when reading. Studio tabs, export and migration are later slices.

**The resident service (issue #2033).** The service is **optional, per-machine setup** — an
accelerator for machines whose operators choose to install it, never a precondition for using
the MCP server. The per-session spawn is the standing, first-class route, and `dd mcp` is fully
usable with no service installed. `depthdriver/mcp/service.py` serves the same `Server`
as one long-lived process — one canonical instance per (repo, game store) — on two unix
sockets under the user's runtime directory (`<runtime>/dd-mcp/<store-key>-ro.sock` and
`-rw.sock`, the key a short hash of the store's canonical path). The split keeps the client's
gate where the spawn shape keeps it: a read-only session uses the ro endpoint and the server
itself refuses its writes; the rw endpoint serves only a client started with `--write`
and the connector client's usual `--by` signature, and its server carries that signature. Both servers sit on one Backend, and every call passes
through one lock, so the service serializes store writes the way the stdio loop serializes one
session's calls. The wire is the stdio wire unchanged — newline-delimited JSON-RPC — so each
socket connection is its own channel into `Server.handle` and no proxy or id-rewriting stands
between a client and the server. Supervision is a systemd user service (unit templates in
`tools/systemd/`): restart on failure, and a path unit on the served checkout's HEAD restarts
the service when the checkout moves, because a resident server never reloads its code. On a
machine where the service is installed, the connector client tries the endpoint first and
uses the per-session spawn when the service is down; on a machine without it, the client
spawns per session as a matter of course — the ordinary route, not a degraded one.

**The shell client (issue #3051).** `depthdriver/mcp/client.py` calls one operation from a shell.
It starts the resident service for the project when none answers and reuses it after, so a job
outlives the call that started it. It restarts a service it started when the project's config or
the checkout changed and no job is running.
