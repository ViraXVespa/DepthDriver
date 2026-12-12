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
sees it. The first of those notes is the substrate announcement (issue #844): the DepthDriver version, the
checkout stamp of the code the process loaded, and the interpreter, so a resident server's log names what it
is from its first line — and the `server_info` tool reports the same stamp on request, naming it when the
checkout has since moved. The announcement and the tool also carry the checkout's currency (issue #1116):
the branch it stands on (or its detached state), its uncommitted changes, and how many commits it stands
behind or ahead of the `origin/main` ref recorded in the checkout — the server never fetches, so the
comparison is as fresh as the last fetch, and a checkout with no such ref recorded says it cannot compare
rather than reporting itself current. `--write` turns writes on; without it the server is read-only (below). `--by NAME` signs writes;
otherwise the host file's `[me]` name, like `dd data`.

**Protocol.** JSON-RPC 2.0, one message per line on standard input/output.

- `initialize` — the client says which protocol version it speaks; the server answers with the version it
  speaks (`2024-11-05`), `capabilities: {tools: {}}`, and `serverInfo: {name: "depthdriver", version: <the
  package version>}`. Only tools are offered: no resources, no prompts.
- `notifications/initialized` — a notification, so no answer.
- `tools/list` — every tool with its name, a plain-words description, and its input shape.
- `tools/call` — `{name, arguments}`; the answer is `{content: [{type: "text", text: "<the result as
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
| `get` | One subject record, whole, with every facet; exclude leaves named streams out of the read. Not for searching or listing subjects, use find; not for several records at once, use get_many. |
| `get_many` | Several subject records in one call, in order; one exclude list applies to every record. Not for one record only, use get. |
| `find` | Subjects by type, tag or name: the public summary rows. Not for one subject's whole record, use get. |
| `create` | Create a new subject of a type: blank, or copied from a template subject of the same type. Its id comes from the name unless id says otherwise. Needs --write. Not for uploading a lore file as a subject, use upload_lore; not for adding what a scenario brings, use apply_scenario. |
| `set` | Set one facet field on one subject, for example lore.description or the tags facet; or one field of a step's own data as sections.<step>.<field>, for example sections.dialog.lines; or the subject's picture registry — the pictures it has had made, each entry naming its file — as sections.pictures.pictures. The prompts block stays on the record and get shows it; set does not write that block. Not for changing everything a search matches, use set_many; not for the reference pool, use refs_add. |
| `set_many` | Set one facet field on every subject a find matches (by type, tag or name), in order; stops at the first refusal. The prompts block stays on the record and get shows it; set does not write that block. Not for one subject only, use set. |
| `set_fields` | Set several fields on ONE subject in one call, all-or-nothing: items is a list of {path, value} pairs, each set with set's own validation, and if any item is refused the record is restored to what it was before the batch — no partial writes. The answer names the applied paths, or the refused item with its reason and what was rolled back. Needs --write. Not for one field only, use set; not for every subject a search matches, use set_many. |
| `link` | Record a link between one subject and another, creating a named relation between them. The link may be about a third subject (about, as type/id): its subject matter, never an end of the link — a report to a recipient about someone is a link to the recipient, about that someone. The link may also be one phase of the pair's sequence (phase, as {seq, scope}): a state that held for a span and was then replaced by a later phase; a pair shares one sequence across all its relations. Either end may name a kind rather than the individual (from_kind / to_kind, true): the claim is then of members of that subject's kind. And participation may be 'partial': the claim this link makes is only part of a whole, holding only partly for the named end — the rest is elsewhere and unstated — a share in words, never a percentage. Not for viewing a subject's existing links and neighbours, use graph. |
| `update_link` | Replace the values an existing link carries: props states the link's full set of values, checked against the relation's declared props before anything is stored, so a refused correction leaves the link untouched. The link must already exist. When the pair carries several links about different subjects, about names the one meant; when its links stand at more than one place in its phases, phase (a seq) names the one meant; an update never changes what a link is about or which phase it is. Not for creating a link, use link; not for viewing a subject's links and neighbours, use graph. |
| `pair` | Record a checked pair on a subject: the pair was checked and claim says what the check found — absent (no relation holds), unattested (a named relation is not there), distinct (not the same being under a named relation) or co-present (the two appear together, in a scope). A pair record is NOT a link and asserts no relation; it is stored in the subject's pair_records, never in its links. The subject named by target must exist, the claim must be one of the four words, and about_rel must name a declared relation. Needs --write. Not for creating a relation between subjects, use link; not for listing checked pairs, use pairs. |
| `pair_remove` | Remove a pair record between two subjects, from whichever side it is named; claim and about_rel narrow which record goes when the pair holds several. Needs --write. Not for removing a link between subjects. |
| `pairs` | Pair records across the whole game matching every filter given: the claim word, the relation a record is about, the holder or the other subject (as type/id), or pair — the two subjects as type/id,type/id — for everything checked about one pair, either direction. Each result names the holder, the other subject, the claim and the record's fields. Pair records are checked pairs, never links. Read-only. Not for links, use links; not for one subject's neighbours, use graph. |
| `graph` | One subject together with all its neighbours: the subjects it links to and the subjects that link to it or point at it; its checked pair records ride under their own pair_records key, never as neighbours; and links that are about it — where it is the subject matter, not an end — ride under their own subject_of key, never as neighbours either. Not for creating a link, use link. |
| `links` | Links across the whole game matching every filter given: the relation, the from/to subject (as type/id) or type, one prop condition — prop alone asks that links carry it; prop with a value asks equality, or membership when the prop holds a list, as stance does — about: the subject a link is about (as type/id), a mention query that returns the links whose subject matter it is: every report concerning that subject, whoever sent it, and every further relation concerning it — never the links pointing at it — phase: 'phased' for only phased links, a seq for only that phase's, or 'current' for each pair's latest phase with standing links always included — what holds now, without the superseded phases answering too — endpoint_kind: 'from', 'to' or 'any', for links with a kind-level end on that side — an end naming a kind rather than the individual subject — and participation: 'partial', for links whose claim is only part of its whole, the rest done elsewhere and unstated. Each result names the from-subject, the relation, the target, what the link is about when it is about someone, its phase when it is phased, whether either end names a kind, its participation when it carries one, and the link's whole props. Read-only. Not for one subject's neighbours, use graph; not for creating a link, use link. |
| `upload_lore` | Upload a markdown file as a lore subject: its text is the lore, the name comes from the file's first heading or its file name. |
| `suggest_tags` | Tags a local model proposes for one subject, for a person to accept. Read-only: it saves nothing; keep some with set on the tags facet. Not for the tags a subject already has, use tag_pool. |
| `tag_pool` | The tags a prompt can reference for one subject: its own tags, then the tags of everything it links to. Not for proposing new tags, use suggest_tags. |
| `prompt` | The prompt packet DepthDriver itself composes for one subject's step and a kind of run: the composed prompt, the negative, the reference pictures the run would be fed (the uploads, and which pool slots they came from), and the workflow it picks — the same packet `dd run --dry-run` prints, from the same composition, so an agent can generate the art with an external generator and file it back. Read-only: it plans the run and contacts nothing. Not for the tags a prompt can reference, use tag_pool; not for generating the art here, use refs_fill; not for everything the subject still needs, use art_needs. |
| `flags` | The game's progression flags from progression.yaml: plain marks and stage flags (stages in order). Definitions only — which flags a playthrough has set is the game's save state, not held here. Not for the conditions built on them, use conditions. |
| `conditions` | The game's named compound conditions from progression.yaml: check trees (all/any/not over flag, history, picked and game-key checks) that content names by key and the game evaluates at runtime. Not for the flags themselves, use flags. |
| `refs` | One subject's reference pool against its planned tree: the families that plan for its type, each slot's state (filled, gap, proposed) and entries, the loose pool, and the sample source. The plan is computed from the reference families, never stored. Not for the subject's generated pictures, use get; not for changing the pool, use refs_add, refs_place, refs_remove or refs_seed. |
| `refs_drift` | Measure one subject's reference pool — and any candidate pictures named — against its locked references (the sample source and the identity family): every current pool member and candidate is read on palette (colour-word shares), style register (the stylegate measures against the locked or derived profile), face identity (facereg reads against the master's) and — where the subject declares accessory regions — accessories (each region's colour, material-class shares and presence), and the report names where a picture departs, with the measures and bands, the classes no read can score named unmeasured (accessories among them, for a subject that declares no regions), and — with out, a folder path — a drift heatmap written for each drifting picture and cited in its row. Read-only. Not for the pool's planned tree, use refs; not for changing the pool, use refs_add, refs_place or refs_remove. |
| `art_needs` | Everything one subject still needs, art-wise: each step's state and the artifact kind it is missing (picture, clip, mesh or sound), the prompt packet attached for every gap a generated picture can close, the needs no picture generation can satisfy named plainly as blockers — a step that needs a mesh, pictures waiting for a person's approval, fields that need words — and the reference pool's families and slots with their states (filled, gap, proposed, awaiting), each empty slot's fill words, and the filled slots whose picture predates a design change named stale, with the change's stamp. Read-only. Not for the reference pool alone, use refs; not for one step's packet on its own, use prompt; not for the game's whole build list, use build. |
| `video_sources` | The video source material ingested into this game: each video's id, name, length, extracted frame count, where it was published (url, post id, date) and whether its transcript and on-screen text have been read. Read-only. Not for one video's whole record, use video_source; not for bringing a video in, use video_ingest. |
| `video_source` | One ingested video's whole record: its provenance, the video's facts, the extraction settings, every extracted frame with its timestamp, the transcript's segments with their timestamps when transcription has run, and the on-screen text read from the frames when that has run. Read-only. Not for listing the game's videos, use video_sources; not for one frame's file, use video_frame. |
| `video_frame` | The extracted frame of an ingested video standing nearest a cited time: its timestamp, which extraction control took it, and its file path — cite it as video-id@MM:SS. Read-only. Not for the video's whole record, use video_source. |
| `video_ingest` | Bring one video file into the game as citable source material: the file is stored under sources/video with its provenance (the url, post id and date it was published as, when given), and its frames are extracted under the composed controls — a base interval (a frame at least that often) and a diff threshold (a frame whenever the picture changes by more than that share since the last taken frame). Needs --write. Not for listing or reading ingested videos, use video_sources or video_source; not for a markdown lore file, use upload_lore. |
| `audio_sources` | The audio source material ingested into this game: each source's id, name, length, kind, the subject it is a take of when it is one, its integrated loudness, and whether its transcript has been read. A damaged record lists with its problem named. Read-only. Not for one source's whole record, use audio_source; not for bringing audio in, use audio_ingest. |
| `audio_source` | One ingested audio source's whole record: its provenance, the audio's facts, the measures taken at ingest (integrated loudness, true peak, loudness range, the silence map and the speech spans, with the measuring commands named), and the later legs — transcript, speaker turns, voice embedding — each stated as not run yet until its step has run. Read-only. Not for listing the game's audio, use audio_sources; not for one cited stretch, use audio_span. |
| `audio_span` | The cited stretch of an ingested audio source: its times, its citation written back, the stored file's path, and the speech and silence spans the record's measures hold inside it — cite it as audio-id@MM:SS or audio-id@MM:SS-MM:SS. Read-only. Not for the source's whole record, use audio_source. |
| `audio_ingest` | Bring one audio file into the game as citable source material: the file is stored under sources/audio with its provenance (the url, post id and date it was published as, when given) and measured as it lands — ffmpeg's integrated loudness, true peak, loudness range and silence map are published on the record. A video file's audio leg is stored instead of the file; an already-ingested video's soundtrack is promoted by naming its id as from_video. Needs --write. Not for listing or reading ingested audio, use audio_sources or audio_source. |
| `audio_transcribe` | Run the transcript step for one ingested audio source: its speech as timestamped segments, written on the audio's record, each segment citable as audio-id@MM:SS-MM:SS. The step uses the transcription provider the host file configures (its [whisper] command); with none configured, the record says so and no words are invented. Needs --write. Not for reading a transcript back, use audio_source; not for transcribing a video, use video_transcribe. |
| `audio_embed` | Run the voice embedding step for one ingested audio source: a speaker embedding of its speech, written on the audio's record with the embedder that produced it named (model, library version, weights source). The step uses the embedding provider the host file configures (its [embedder] command); with none configured, the record says so and no vector is invented. Needs --write. Not for reading a record back, use audio_source; not for scoring a take against a voice profile, use audio_voicecheck. |
| `audio_voicecheck` | The voice consistency read: build a profile-to-be from enrolment span citations of one voice (at least two, each cited as audio-id@MM:SS-MM:SS) and score the take's span against it, publishing both cosines — to the profile centroid, and to the profile's least-similar enrolment span — with the verdict band and the judge's identity. The profile is left proposed; a span with too little speech, and any cross-embedder comparison, read as UNMEASURED with the remedy named, never as a number. Uses the embedding provider the host file configures (its [embedder] command). Read-only: nothing is written. Not for embedding one source by itself, use audio_embed; not for reading a record back, use audio_source. |
| `audio_diarize` | Run the diarization step for one ingested audio source: its speaker turns — spans with boundaries and a label per turn (SPEAKER_00, SPEAKER_01, …), never names — written on the audio's record with the diarizer that produced them named. The step uses the diarization provider the host file configures (its [diarizer] command); with light=true it runs the light diarizer instead — the record's own speech spans, embedded through the [embedder] command and clustered — and with no provider at all, the record says so and no turn is invented. Needs --write. Not for reading a record back, use audio_source; not for saying who a turn is, use audio_attribute. |
| `audio_attribute` | Attribute one ingested audio source's diarized turns against a closed cast of established subjects (each named as type/subject): every turn lands on the record as a claim — attributed with its basis in numbers and its confidence band, ambiguous with its candidates named, unattributed in those words when no cast member's confirmed voice profile reads as the turn's voice, or unmeasured when the turn holds too little speech. Only confirmed voice profiles ground claims; a proposed profile is named as excluded and grounds none, and nothing is ever attributed outside the named cast. Uses the embedding provider the host file configures (its [embedder] command). Needs --write. Not for reading the turns themselves, use audio_source; not for diarizing first, use audio_diarize. |
| `audio_assemble` | Assemble a dialog track from a line list: each line is a cited span of an ingested audio source (its record id or one span citation audio-id@MM:SS-MM:SS), in order, with the speaker named where known and the gap that should follow it. Every line is loudness-normalised to the stated target by a two-pass measure (one fixed gain per line), the gaps are laid in as true silence at the stated lengths, the boundaries are de-clicked, and the render lands at 48 kHz beside a dialog manifest — the plan and the assembly's own per-line measurements, citable with their provenance. The target is a parameter with a provisional default: the dialog loudness target is an open question (voice design Q2) and this tool rules on nothing. Needs --write. Not for reading a track's smoothness, use audio_dialogcheck; not for joining video clips, use the clip tools. |
| `audio_dialogcheck` | The dialog smoothness read: measure a rendered dialog track against its dialog manifest's claims — the rendered audio itself, never the plan re-read. Each line's loudness is published against the stated target and against the track's own line median; every join carries its level jump (250 ms windows either side), its click read (the largest sample-to-sample step at the boundary against the track's own 99th-percentile step), and its gap measured off the render's own sound edges against the claimed gap — a manifest that lies about its gaps is caught by the audio. The verdict is Verify-shaped with the judge's identity, and the read states on its face what it cannot judge: no measurable join artefacts and levels within the stated bands, not dramatic rightness. Read-only: nothing is written. Not for assembling a track, use audio_assemble; not for a video join, use the clip verify. |
| `video_transcribe` | Run the transcript step for one ingested video: its speech as timestamped segments, written on the video's record. The step uses the transcription provider the host file configures (its [whisper] command); with none configured, the record says so and no words are invented. Needs --write. Not for reading a transcript back, use video_source; not for the words a video shows on screen, use video_screen_text. |
| `video_screen_text` | Run the on-screen text step for one ingested video: the words its extracted frames show, read through the imaging OCR and written on the video's record with each frame's timestamp. Needs Tesseract on this machine; without it the record says so and nothing is read. Needs --write. Not for reading the result back, use video_source; not for the speech, use video_transcribe. |
| `refs_add` | Add a picture — or a video, a motion reference, which files with kind: video on its entry: the video itself is never fed to a run, but frames derived from it are — to a subject's reference pool: a path on this machine, copied into the subject's pool folder unless it already lives in the subject's folder; placed in a family slot when family and slot say so, else loose. A different file with the same file name is filed beside the one already there, unless replace is set, which writes the new bytes over that file. Needs --write. Not for moving a file already in the pool, use refs_place. |
| `refs_place` | Move one pool picture into a family slot, or back into the loose pool (no family). The picture is named by its record path or its file name. Needs --write. Not for adding a new picture, use refs_add. |
| `refs_remove` | Take one picture out of a subject's pool; a copy the pool folder holds goes with it, a picture elsewhere in the subject's folder stays. Removing the sample source clears the sample. Needs --write. |
| `refs_seed` | Name one pool picture as the subject's sample source — the picture generated fills are made from; a loose sample is also filed under identity, in the slot it depicts (front by default). Needs --write. |
| `refs_signature_add` | Declare one signature expression of a subject's own: a free-form name beyond the expressions family's core vocabulary (which stays closed and checked), under which the subject's portraits can then be filed with refs_add or refs_place at family expressions, slot <name>. The name's shape is checked; its meaning never is. A name the family already has, or one the subject already declared, refuses in plain words. Needs --write. Not for a whole family, use refs_family_set; not for filing a picture, use refs_add. |
| `refs_signature_remove` | Take one of a subject's signature-expression declarations away: pictures filed under it stay in the pool and read with the loose pool, since the plan no longer knows their place. Needs --write. Not for taking a picture out, use refs_remove. |
| `refs_families` | The reference families in force for the game: the shipped set and the families the game itself declares, each with its origin (shipped, game, or game-replaces), the types it plans for, and its slots. Read-only. Not for one subject's pool against the plan, use refs; not for changing a family, use refs_family_set or refs_family_remove. |
| `refs_family_set` | Declare one reference family in the game's own ref-families.yaml: the family object carries an id, a label, the types it plans for (a list of the game's types, or "all"), and its slots (each an id, a label, optional core mark and fill words). A new id adds a family; an id the game already declares is replaced whole; a shipped family's id replaces the shipped one whole for this game. The shipped catalog is never written. Needs --write. Not for a subject's pool, use refs_add or refs_place. |
| `refs_family_remove` | Take one family out of the game's own ref-families.yaml: when the game was replacing a shipped family, the shipped one stands again; when the family was the game's own, it is gone. A shipped family the game does not replace cannot be removed — it can only be replaced with refs_family_set. Needs --write. |
| `refs_lift_facet` | Lift one subject's hand-written references note — the primary and pool wording in its refs facet, from before the pool existed — into real pool entries: the primary picture becomes the identity front and the sample source, and every picture the pool wording names (a file, or every picture in a named folder) joins the loose pool. Pictures already in the pool are reported, never duplicated; paths naming nothing on disk are reported as skipped. The facet itself is left as written. Needs --write. Not for adding one known picture, use refs_add. |
| `refs_ingest` | File a harvested cell catalog into the subjects' reference pools in bulk: the catalog is a CSV whose rows name a subject of the given type, a cell picture file, and the cell's provenance; every cell is filed loose in its subject's pool through the same path as refs_add, marked external with its provenance on the entry, and reported as landed, already there (the same picture, never filed twice), or refused with the reason in plain words (no such subject, no picture at the path, a row naming no subject or no cell). One refused cell never stops the batch. Needs --write. Not for adding one known picture, use refs_add. |
| `refs_rules` | A subject's Situations (selection rules): its own and its type's, each read in words with the pictures it would feed from the subject's pool right now. Not for the pool itself, use refs; not for changing the rules, use refs_rule_add or refs_rule_remove. |
| `refs_rule_add` | Add one Situation to a subject: when names the run it is for (step, kind and/or workflow — at least one), use names the families or slots of its pool to feed, in order. Every name is checked against the type's steps, the kinds of run and the pool's families, and a refusal says in words what does not exist. Needs --write. |
| `refs_rule_remove` | Take one Situation off a subject, by its number as refs_rules shows it (the first is 1). Needs --write. |
| `refs_associations` | The ref associations: the refs: declarations workflows and bricks carry — the pictures they declare they work from, which runs through them are fed automatically. With no selector, every workflow and brick declaration in the game, each read in words; with workflow or brick (and step), that one; with type and id, also what each would feed from that subject's pool right now. Read-only: a declaration is edited in the workflow's catalog entry or the brick file itself. Not for the pool, use refs; not for Situations, use refs_rules. |
| `refs_fills` | A subject's generated fills: the ones waiting for the user's word, the ones approved into the pool, and the attempts that were turned back (rejected with their reason, failed or unjudged by the checks), each with the picture it made. Not for the pool itself, use refs; not for making fills, use refs_fill. |
| `refs_fill` | Grow a subject's planned ref tree from its sample source: every gap worth filling is generated (identity through the views machinery from the sample, other families as variants from the identity front), judged by the shipped ref-fill checks with the tune repair chance, and lands as a PROPOSED fill for the user to approve. Identity gaps are always worth filling; other families only when a Situation names them, unless only names the families or slots to fill. Only families the game's config sets to auto-accept land straight in the pool, and identity never auto-accepts. Runs real generation against ComfyUI and can take a while. Needs --write. Not for approving a waiting fill, use refs_fill_approve; not for adding your own picture, use refs_add. |
| `refs_fill_approve` | Approve one waiting generated fill into the subject's pool, at the family slot it was made for. The fill is named by its record path, its file name, or family/slot. Needs --write. Not for placing a picture you added yourself, use refs_place. |
| `refs_fill_reject` | Reject one waiting generated fill, with the reason in the user's words: the reason is kept on the slot, the picture stays in the subject's refs folder as the attempt record and never joins the pool, and the slot is filled again only when a later fill run names it. Needs --write. |
| `voice` | A subject's voice block: its voice references with their citations and seats — current, superseded (history, never fed), and the current ones predating a design change — its voice Situations, its voice design changes, and its voice profile (proposed or confirmed, with its history) without the centroid vector. Read-only. Not for the reference pool, use refs; not for an audio record itself, use audio_source; not for changing the voice, use voice_add, voice_profile, voice_confirm or voice_recast. |
| `voice_add` | Seat one voice reference on a subject: a span of ingested audio cited as audio-id@MM:SS-MM:SS, placed in a family slot (enrolment, performance or reference) or loose with neither. The citation is judged against the audio's record — the record must be in the store and the span inside it. Seating into an occupied slot supersedes its current entry (kept as history, never fed); superseding an enrolment reference is a voice design change — the other current references are stamped as predating it and a confirmed profile drops back to proposed. Seating a reference already in the block moves it to the named seat; a superseded reference seated again is current again. Needs --write. Not for adding a picture, use refs_add; not for ingesting audio, use audio_ingest. |
| `voice_profile` | Build a subject's voice profile from its current enrolment references and store it proposed: every enrolment span is embedded through the embedding provider the host file configures (its [embedder] command), and the profile is the centroid and scatter over them with the embedder named. Fewer than two enrolment spans, a span with too little speech, and spans embedded by different embedders are each refused by name. A profile already standing is superseded into the block's history with its stamp. The profile stands proposed until a person confirms it with voice_confirm. Needs --write. Not for scoring a take against a profile, use audio_voicecheck; not for confirming, use voice_confirm. |
| `voice_confirm` | Confirm a subject's proposed voice profile: a person's word that it is the voice's enrolment anchor, the profile attribution claims may ground on. Only a proposed profile can be confirmed, and only under a name (the caller's, or the host file's [me] name) — an anonymous confirmation is refused. Needs --write. Not for building the profile, use voice_profile. |
| `voice_recast` | Record a voice design change on a subject by hand — a recast, a new synthetic voice, a new direction — with no reference moving: the change is recorded on the block, its current references are stamped as predating it, and a confirmed profile drops back to proposed, to be re-enrolled against the new voice. A subject with no voice references and no profile has no voice to recast. Needs --write. Not for seating a reference, use voice_add. |
| `voice_rules` | A subject's voice Situations (selection rules): each read in words with the voice references it would feed from the subject's block right now. Not for the block itself, use voice; not for changing the rules, use voice_rule_add or voice_rule_remove. |
| `voice_rule_add` | Add one voice Situation to a subject: when names the run it is for (step, kind and/or workflow — at least one), use names the voice families or slots to feed, in order (enrolment, or enrolment/anchor). Every name is checked, and a refusal says in words what does not exist. Needs --write. |
| `voice_rule_remove` | Take one voice Situation off a subject, by its number as voice_rules shows it (the first is 1). Needs --write. |
| `export_data` | Regenerate the game's data export (subjects, facets, links and pair records) in the export folder. Needs --write. |
| `export_dataset` | Build a LoRA training dataset from the game's approved pictures only: matte squares at native buckets, a caption per picture from its subject's record, and a manifest of what went in and what was left out and why. Needs --write. |
| `export_subject` | Export ONE subject as a portable bundle folder, for import into another project with import_subject: its record and every file it holds travel together, and the provenance (source project, game, subject, export stamp) rides in the bundle's envelope. The report names any pool file named but not on disk. Needs --write. Not for the whole game's data export, use export_data. |
| `import_subject` | Import a subject bundle (from export_subject) into this game: it lands with its files; a link or pair record whose other end this game holds connects, one whose other end is absent is named in the report and flagged on the record, never invented; an id that already stands, or a file standing with different bytes, refuses the import and nothing is written. Needs --write. Not for creating a subject from scratch, use create. |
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
| `apply_scenario` | Apply one scenario: add what is missing and create its subjects, each stamped with its provenance. Applying needs --write; a dry run only lists the files it would write. Not for finding scenarios by words, use find_scenarios. |
| `build` | The game's Build list as counts and per-section sizes. Not for the rows of one section, use build_section. |
| `build_section` | One section of the Build list, rows included. Not for counts only, use build; not for one subject's record, use get. |
| `roadmap` | DepthDriver's open roadmap items: id, title, status, milestone, group, needs. Not for one roadmap item in full, use roadmap_item. |
| `roadmap_item` | One roadmap item, whole, as written in design/roadmap.yaml. Not for listing open roadmap items, use roadmap. |
| `check` | Validate the game and its catalogs: counts, problems, notes, ok. Not for the pending Verify checks, use verify. |
| `smoke_coverage` | Live smoke coverage: which workflows, actions and models carry a fresh passing smoke run on this machine, and which are stale, failed or never run. Rows also carry a person's comments on the results, and a flagged count — a flag means someone looked at a result and objected to it, so flagged rows are triage input even when the run passed. The counts split outstanding flags by author: vl_flagged counts the flags the VL review follow-up raised when its model answered No on a result (each entry also carries its review record — the three answers and the explanation). A note that carries a resolution has been addressed and no longer counts as flagged. Not for running the smoke cases, use the dd smoke command; not for the game's own checks, use check. |
| `generation_report` | Generation accounting (issue #1111): this machine's recorded generation attempts read back as true success rates — attempts, judged and unjudged counts, first-attempt pass rate, passes by attempt index, and the failure-mode histogram in the gates' own failure classes. Optionally one route's or one subject's, or a time window (since/until as ISO dates or datetimes). Attempts no gate judged are counted as unjudged, never folded into a rate; an empty window is an absence of record, not a zero rate. Machine state, not game state, like smoke_coverage — the attempts live in this machine's smoke ledger. Not for running generation, use the dd commands; not for smoke rigging coverage, use smoke_coverage. |
| `smoke_note_resolve` | Mark one smoke note done: you addressed what it pointed at. Say what was done — the fix, or the verdict that it is answered and why; without that account the resolve is refused. The note stays on its case as history with the resolution on it, and stops counting as flagged. Needs --write. Not for reading the notes, use smoke_coverage; not for the game's marks, use mark. |
| `bench_report` | The latest benchmark batch's scores per model setup: accuracy, median seconds, peak VRAM, consistency and style-lock adherence, tune turns to approval for editors, the smallest hardware profile each measured peak fits, and the Working/Broken mark each setup is a candidate for. Benchmarks measure performance against fixed seeds and prompts; they are not the smoke rigging record — for whether a setup works at all, use smoke_coverage. Not for running a batch, use the dd bench command or the studio's Benchmarks page. |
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
| `server_info` | What this server itself is: the DepthDriver version, the checkout its code loaded from, the branch that checkout stands on, whether it has uncommitted changes, how far it stands behind or ahead of origin/main, the interpreter it runs under, and whether that checkout has moved since the server started. Not for the game's status, use status; not for the game's data, use find or get. |
| `orient` | The map of this server's tools: the families they fall into, how many tools each family holds, what each family is for, and every member's name — composed from the live registry, so it cannot drift from the tools actually served. Call it first when the surface is new to you. Not for the game's data, use find; not for what this server is, use server_info. |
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
| `img_rotate` | turn a picture by an angle in degrees, clockwise; right angles are exact |
| `img_scale` | resize with a named method (smooth, exact pixels, thin-line safe) |
| `img_alpha` | apply a soft, crisp or hard edge rule to transparency |
| `img_palette` | dominant colours and how many colours are used. Not for repainting to a palette, use snap |
| `img_snap` | repaint to a palette, or reduce to N colours. Not for listing colours, use palette; not for a frame sequence, use snap-seq |
| `img_ladder` | the stepped states between two graded states of one sprite — plain to finished — mixed at each t and snapped to the palette both states share, the two ends byte-identical to the inputs. Not for repainting one picture to a palette, use snap; not for a frame sequence, use snap-seq |
| `img_hue-band` | rotate one hue band of a picture by a stated number of degrees: the band's colours move with their shading kept, every other colour is byte-untouched. Not for repainting to a palette, use snap; not for correcting locked colours onto their canon, use colour-fix |
| `img_normal-map` | make a normal map from the picture itself (silhouette pillow plus shading relief) |
| `img_material-maps` | make the normal map's companions from the picture itself (height, roughness, emissive) plus a lit preview under a few point lights |
| `img_snap-seq` | quantize a frame sequence to one shared palette, holding each pixel's previous colour within an OKLab margin so it does not flicker |
| `img_colour-lock` | remove only the chroma drift between frames, banded by body height; lightness never changes |
| `img_colour-fix` | correct a generated sprite's locked colours onto their canon: each failing colour assignment's selected pixels are rotated by their measured hue delta, shifted by their saturation delta and moved by their value ratio — scoped to the assignment's own colour window — and the corrected sprite is re-gated and carries its post-correction verdicts. The assignment list is data, read from a spec file or a subject record carrying one. Not for measuring without correcting, use colours; not for repainting to a palette, use snap |
| `img_unfake` | recover the real pixel grid of fake pixel art and rebuild it at its true native size |
| `img_majority-vote` | shrink flat art by majority vote: each output cell takes the majority colour of its source block, never a blend. Not for resizing in general, use scale |
| `img_clean-lone` | repaint lone pixels with the colour that surrounds them, sparing high-contrast pixels in worked spots; a lone pixel interrupting a flat field is repainted whatever its contrast. Not for removing specks on clear ground, use despeckle |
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
| `img_classes` | material-class fractions of a frame sequence, frame by frame: how much of the object is gold, steel, plum or other under the colour rules, so a morph's state is measured across its timeline. Not for counting pixels near one colour in one picture, use count |
| `img_census` | station census of a staged frame: the mean colour of the bright pixels in each named seat window, and whether the stations' colours differ (compared on chromaticity, so a dimmer fill of the same colour is the same colour). Not for a picture's dominant colours, use palette |
| `img_stack` | stack layers into one picture |
| `img_sheet` | pack frames into a sheet. Not for cutting a sheet into frames, use split |
| `img_split` | cut a sheet into frames. Not for packing frames into a sheet, use sheet |
| `img_align` | line frames up on a baseline or centre so a loop does not wobble. The anchor is read from each frame's alpha silhouette and the result carries the basis (anchor, silhouette pixels, residual per frame); a frame that cannot be measured — opaque, so its alpha holds no silhouette, or empty of silhouette — is named with its reason and left where it was, never reported as a measured zero, and when nothing can be measured the tool refuses instead of writing an aligned set |
| `img_key` | remove a flat coloured background (chroma key, any colour) |
| `img_key-figure` | key a figure off a ground by the figure's own protected colours: colours the caller declares are figure even where they match the ground exactly (a black coat on a near-black ground; clothing within the ground's distance of a plum plate), the silhouette closed and the exterior flooded from the border, every dropped mass reported, and a completeness read (protected coverage, kept-mass composition, extent, landmarks) that fails a fragment in plain words. Not for a flat saturated plate the figure shares no colour with, use key |
| `img_paint-out` | paint set dressing out of a raw generated frame by colour class and grounding, under a keep list: masses the keep colours cover are never painted, and with the tabletop rule a prop resting on the removed piece is restored above its widest row instead of being swallowed with it. Every mass found is reported with what was done and why. Not for keying the figure itself, use key-figure |
| `img_composite-back` | restore a repainted region from the source except its intended silhouette: inside a box, only the keep colours' masses touching the box's bottom edge are taken from the edited picture and every other pixel comes from the source — the remedy for an inpaint seam and a repainted background that is not quite the source's colour. Not for painting dressing out of a raw frame, use paint-out |
| `img_plate` | repaint a flat background as one exact colour. Not for listing a picture's colours, use palette |
| `img_wang` | the tiles, masks and sheet of a Wang or blob tile set for two materials. Not for generating a layout of tiles, use wfc |
| `img_wfc` | collapse a seed-driven layout of Wang or blob tiles that all fit, from their peering bits. There is no backtracking: a cell with no tile left fails that seed, and another recorded seed is tried. Not for making the tile set itself, use wang |
| `img_wfc-sample` | grow a larger field from one sample picture, where every small neighbourhood occurs in the sample. There is no backtracking: a contradiction fails that seed, and another recorded seed is tried. |
| `img_rewrite` | clean up a painted region map with a rewrite-rule brick (grow, retract, connect, smooth, sprinkle, or the whole cleanup recipe), reproducible from its recorded seed. Not for laying tiles out, use wfc; not for dressing a map into tiles, use marching |
| `img_marching` | dress a painted region map into wang-corner tiles by the marching-squares table, ready for the TileSet export. Not for cleaning a layout up first, use rewrite; not for making the tile set itself, use wang |
| `img_guide-check` | fit a generated frame back onto its guide render and score the agreement (silhouette, box, centre, worst region); a failure asks for a redraw, never a warp. Not for checking a tile seam, use seams; not for proving a tile set, use seam-proof |
| `img_anim-qa` | deterministic QA over a set of animation frames: foot-slide, loop seam, palette and accent drift, stray islands, collage grids, and readability at game size (64/128 px). Not for raw frame-to-frame change counts, use motion; not for fitting a frame to its guide, use guide-check |
| `img_stage-qa` | staged-frame measures over composited frames: soles on a shared floor line, feet-centroid station, figure height as a share of the frame, and — with --track — a designated object's path shape (centroid track, extents, ry/rx ratio, dwell at the extremes). Not for sprite-set motion QA, use anim-qa; not for fitting a frame to its guide, use guide-check |
| `img_proportions` | proportion stability of a character's pose keys against one skeleton: per-key landmarks (crown, shoulder, hip, sole), the spread of the figure's frame share and segment shares as generated, and the post-registration residuals — the gate a warped set cannot pass on its anchors alone. Not for frame-to-frame motion QA, use anim-qa; not for warping the keys onto the master, use key-reg |
| `img_key-reg` | register a character's pose keys onto the master key's skeleton: landmarks read from each silhouette, each key warped segment by segment onto the master's rows, the landmark table published before and after with the proportion verdicts. Not for measuring stability without warping, use proportions |
| `img_faces` | face hold of a character's pose keys against the master key: per-key feature layout, palette and thumbnail distances from the master's face, and a copy gate — a key whose face is the master's pixels pasted fails as a copy, not a hold. Not for body proportions, use proportions; not for frame-to-frame motion QA, use anim-qa |
| `img_face-crop` | crop one key's face zone: the reference picture a pose variant is generated under, so the face is drawn fresh per pose instead of pasted. Not for measuring a set, use faces |
| `img_prop-set` | gate a prop set — the separate sprites of one tracked object (a weapon's pieces) — against its declared spec: each piece's silhouette and colour measured (its declared anchor, and every other piece's, so swapped colours fail), a declared accent's presence, every pair of silhouettes' shape distance, each piece's share of the set's area, and, with --assembled, the pieces' stations along the whole object's long axis. Not for one picture's own quality, use info/probe; not for a character's pose keys, use proportions |
| `img_pose-variant` | a pose variant of a subject, gated against its master key: check a candidate on the figure's proportions (the key registration gate) and the held prop's scale (its head and length as ratios of the figure's height, the failure the edit route shipped at 1.76x), or generate one with --ask — the edit route in a loop, each failed attempt's measured deviations fed into the retry's ask. Not for measuring a whole key set's stability, use proportions; not for warping a variant onto the master, use key-reg |
| `img_markers` | the marker gate: a generated subject sprite checked against its subject's locked markers (the features that must read, in priority order) at the size it will be staged — rendered at the staged size first, then each marker measured in its region of the figure (colour shares, colour masses, horizontal banding) with per-marker verdicts and their measured basis. The marker list is data, read from a spec file or a subject record carrying one. Not for proportion stability across a key set, use proportions; not for frame-to-frame motion QA, use anim-qa |
| `img_style` | the style gate: a generated picture checked against a locked style profile (the grid the art must survive, the palette cap, the locked palette) on the picture as generated, before any finish — effective colours against the cap, the share of the figure that does not survive the finish's own majority vote onto the locked grid, and the share off the locked palette, each failing in plain words with its numbers when a generation drifts toward detailed illustration. The profile is data, read from a spec file or a subject record carrying one. Not for checking a finished picture's palette snap, use snap; not for the finish itself, use flat-finish |
| `img_style-profile` | derive a locked style profile from reference frames: the palette the references actually use (a colour must cover a stated share of its own frame to count), a cap set to the most effective colours any reference uses, on the grid the caller names — plus the conditioning terms (the prompt and avoid words) the profile hands a generation ask, so a generation is conditioned by the same data it will be gated against. Not for gating a picture, use style |
| `img_colours` | the colour gate: a generated sprite checked against its subject's locked colour assignments — named features with the canon colour each must wear. Each assignment's selected pixels are measured (median hue read circularly around canon, saturation, value) and a delta outside the assignment's stated band fails it in plain words with both numbers; a locked colour not present to measure fails as absent. The assignment list is data, read from a spec file or a subject record carrying one. Not for repainting colours onto canon, use colour-fix; not for the features that must read, use markers |
| `img_anchors` | a generated sprite's staging anchors, read from the picture itself: the crown, shoulder, hip and sole lines from its key-registration landmarks (the same read the proportion gate uses), and — where the caller names the colours — a grip point (the hand colour's largest mass outside the torso's span) and a contact point (the held prop colour's largest mass beyond the torso, on the grip's side). An anchor the picture cannot support is reported absent with its reason, never invented; the read builds the anchors object a picture-registry entry carries. Not for proportion stability across a key set, use proportions; not for warping keys onto a master, use key-reg |
| `img_seam-proof` | prove a Wang or blob tile set in an atlas tiles exactly: every neighbourhood the set admits, assembled from the atlas and compared pixel for pixel with an independent global render, with seam-versus-interior counts. One differing pixel fails the proof; there is no near-match. Not for checking one repeating picture's seam, use seams; not for making the tile set, use wang; not for laying tiles out, use wfc |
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
| `get` | `type`, `id`, `exclude?` | the whole record (same as `dd data get type/id --json`). The record is the record: use `find` when a summary will do. With `exclude` — stream names the game declares in `streams.yaml` — the answer is `{subject, excluded, absent}`: the record with those streams' homes left out of the copy, the streams that removed something, and the streams that removed nothing on this type. The stored record is never changed, and the copy can never be saved. |
| `get_many` | `subjects: [{type, id}]`, `exclude?` | `{subjects: [{type, id, subject} or {type, id, error}]}` — one entry per subject asked for, in order. A subject that is not there reports its error in its entry instead of failing the whole call. One `exclude` list applies to every subject in the call; each entry then also carries its `excluded` and `absent` stream notes. |
| `find` | `type?`, `tag?`, `name?`, `limit?`, `offset?` | `{subjects: [{id, type, name, tags}], total, limit, offset}` — the public summary rows. |
| `create` | `type`, `name`, `id?`, `template?` | the whole new record. Blank, or copied from the `template` subject (which must be of the same type). The id comes from the name as a slug unless `id` says otherwise. Refused in plain words — and nothing is written — when the type is unknown, the id is reserved or taken, or the record does not fit the subject schema. Needs `--write`. |
| `set` | `type`, `id`, `path`, `value`, `by?` | the whole updated record. `path` is `facet.field`, a list facet such as `tags`, `chain.edits` for the subject's step changes, `project` for the project the record's design belongs to, `sections.<step>.<field>` for one field of a step's own data, or `sections.pictures.pictures` for the subject's picture registry (the list of the pictures it has had made, each entry naming its file); `value` is words, a number, true/false, a list or an object — the same rule as `dd data set`. Refused in plain words when the value does not fit the field the type (or the step) declares. A path that starts with `prompts` is refused the same way and writes nothing: `prompts.detail` and `prompts.steps` are stored and shown by `get`, and a run does not read them (the words a run sends are the style lock and the step recipe). |
| `set_many` | `type?`, `tag?`, `name?`, `path`, `value`, `by?` | `{applied: [{type, id}], refused: {type, id, reason} or null, skipped: [{type, id}]}`. This is the bulk form game-data.md §3.5 left undesigned: one change applied to everything a `find` matches, through the same `set_field` validation per subject. It applies in order and stops at the first refusal, so the answer says exactly what changed, what was refused and why, and what was never attempted. No matches means nothing applied and no refusal. |
| `set_fields` | `type`, `id`, `items`, `by?` | `{subject: {type, id}, applied: [...]}` — several fields on one subject in one call, all-or-nothing: each item is a `{path, value}` pair set with `set`'s own validation, and if any item is refused the record is restored to what it was before the batch, so there are no partial writes. The answer names the applied paths, or the refused item with its reason and what was rolled back. Needs `--write`. |
| `link` | `type`, `id`, `rel`, `target`, `props?`, `by?` | the whole updated record. `target` is `type/id`; `props` is an object of plain values. Refused in plain words when the link does not fit the relation the game declares. |
| `update_link` | `type`, `id`, `rel`, `target`, `props?`, `about?`, `phase?`, `by?` | the whole updated record. `props` states the link's full set of values, checked against the relation's declared props before anything is stored, so a refused correction leaves the link untouched; the link must already exist. `about` / `phase` name which link is meant when a pair carries several; an update never changes what a link is about or which phase it is. Needs `--write`. |
| `pair` | `type`, `id`, `target`, `claim`, `about_rel?`, `scope?`, `note?`, `source?`, `by?` | the whole updated record. Records a checked pair (game-data.md §3.5): `claim` is one of `absent`, `unattested`, `distinct`, `co-present`; the target must exist and not be the subject itself, and an `about_rel` must name a declared relation. A pair record is not a link and asserts no relation. Needs `--write`. |
| `pair_remove` | `type`, `id`, `target`, `claim?`, `about_rel?`, `by?` | the whole updated record. Removes a pair record between two subjects, from whichever side it is named; `claim` and `about_rel` narrow which record goes when the pair holds several. Needs `--write`. |
| `pairs` | `claim?`, `about_rel?`, `pair?`, `from?`, `with?`, `limit?`, `offset?` | `{pairs: [...], total, limit, offset}` — pair records across the whole game matching every filter given; `pair` (the two subjects as `type/id,type/id`) answers everything checked about one pair, either direction. Each row names the holder, the other subject, the claim and the record's fields. Read-only. |
| `graph` | `type`, `id` | `{subject: {id, type, name, tags}, neighbours: [{rel, id, type, name, direction, props}]}`. Links in read under the inverse relation when the game declares one. |
| `links` | `rel?`, `from?`, `to?`, `from_type?`, `to_type?`, `prop?`, `value?`, `about?`, `phase?`, `endpoint_kind?`, `participation?`, `limit?`, `offset?` | `{links: [...], total, limit, offset}` — every stored link matching all the filters given (the data layer's `find_links`, game-data.md §3.5): a prop alone asks that links carry it, with a value it must equal it or hold it in a list; `about` is a mention query, never a connection; `phase` reads a pair's sequence (`phased`, a seq, or `current`); each row names the from-subject, the relation, the target, the qualifiers the link carries and its whole props. Read-only. |
| `upload_lore` | `filename`, `text`, `name?`, `by?` | the whole new record. `filename` ends `.md`; `text` is the markdown. The name comes from the file's first heading, or its file name. Refused in plain words when the file is not markdown, empty, or over 1 MB. |
| `suggest_tags` | `type`, `id` | `{suggestions: [...], tags: [...]}` — the tags a local model proposes for the subject, alongside the tags it already has. Read-only: nothing is saved; a person accepts by keeping some with `set` on the tags facet. |
| `tag_pool` | `type`, `id` | `{tags: [{tag, from, name, rel}]}` — the subject's own tags first, then the tags of everything it links to in either direction, each named once with the subject it came from. |
| `prompt` | `type`, `id`, `step`, `kind`, `seed?`, `workflow?`, `adjust?`, `prompt?`, `negative?`, `size?`, `pick?`, `drop?`, `exclude?` | `{subject, step, kind, workflow, prompt, negative, uploads, api, refs?, refs_dropped?, streams_excluded?, warnings?}` — the packet `dd run KIND --subject ID --step STEP --dry-run` prints, from the run driver's own dry plan: the workflow pick, the composed prompt and negative (the sent values, read back out of the filled workflow), the uploads (the reference pictures the run would be fed, as paths), the filled workflow with its housekeeping stripped, and — when references were assembled — `refs` naming each fed picture's pool family and slot and who chose it. The plan's warnings ride in `warnings` (the CLI prints them to standard error, which this surface has nowhere to put). Read-only: the plan contacts nothing and writes nothing. |
| `art_needs` | `type`, `id` | `{subject: {type, id, name}, steps: [...], refs: {...}, counts: {...}}` — the subject's art-needs map. Each step row (the type's steps between Start and Send to the game) carries its step-flow `status`, a map `state` — `filled` (nothing art-wise is owed), `gap` (a generatable artifact is missing) or `blocked` (generation cannot close it) — its declared `needs`, the artifact kind still owed (`needs_kind`: picture, clip, mesh or sound, or null), the flow's `finish_blocker` code and `missing` list, and for a `gap` the `prompt` packet for the step (kind `still`), composed the same way the `prompt` tool composes it; a step whose packet cannot be composed carries `packet_problem` in plain words instead of failing the map. A `blocked` step carries `blocker`: why no generated picture closes it — a mesh need, pictures waiting on a person's approval, fields that need words, unplaced panel slots, missing animation clips. The `refs` half is the `refs` tool's tree, restated for the worklist: each family's slots with their state (filled, gap, proposed, awaiting), `needs_kind` picture on the empty ones, each empty slot's fill `words`, its entries, and a `blocker` on an awaiting slot (a generated fill waits for a person's approval). `counts` totals the map: steps filled/gap/blocked and ref slots filled/gap/proposed/awaiting. Read-only. |
| `flags` | — | `{flags: [...]}` — the game's progression flag definitions from `progression.yaml` (game-data.md §3.8): plain flags and stage flags with their stages in order. Definitions only; which flags a playthrough has set is the game's save state. Read-only. |
| `conditions` | — | `{conditions: [...]}` — the game's named compound conditions from `progression.yaml`: the check trees (all/any/not over flag, history, picked and game-key checks) that content names by key and the game evaluates at runtime. Read-only. |
| `export_data` | — | `{path, subjects}` — regenerates the game's data export (subjects, facets, links and pair records) in the export folder and reports where it landed and how many subjects it holds. Needs `--write`. |
| `export_dataset` | `name?`, `out?`, `resolution?`, `trigger?`, `no_trigger?` | `{path, pictures, left_out, trigger}` — builds a LoRA training dataset from the game's approved pictures only (rejected and unapproved pictures never enter it): matte squares at native buckets, a caption file per picture from its subject's record, alpha masks, and a manifest naming what was left out and why. The same call as `dd data export-dataset`. Needs `--write`. |
| `export_subject` | `type`, `id`, `out?` | the export report — writes ONE subject as a portable bundle folder (the whole record verbatim, facets whole, every file in the subject's own folder, the provenance in the bundle's envelope) for `import_subject` in another project, and names any pool file the record names but the disk does not hold. The same call as `dd data export-subject`. Needs `--write`. |
| `import_subject` | `bundle` | `{subject, name, provenance, files_landed, files_already_there, files_not_in_manifest, links_connected, links_not_connected, pairs_connected, pairs_not_connected, ...}` — imports a bundle written by `export_subject`: the subject lands whole with its files; a link or pair record whose other end this game holds connects, one whose other end is absent is named in the report and flagged on the record, never invented; an id that already stands, or a file standing with different bytes, refuses the import and nothing is written. The same call as `dd data import-subject`. Needs `--write`. |

**Reference tools.** A subject's reference pool against its planned tree (game-data.md §3.9): the
same `depthdriver.data.refs` verbs as `dd data refs…`, on the same store.

| tool | arguments | returns |
|---|---|---|
| `refs` | `type`, `id` | the subject's pool against its plan: each family's slots with their state (filled, gap, proposed, awaiting) and entries, the loose pool, and the sample source. The plan is computed from the reference families, never stored. Read-only. |
| `refs_drift` | `type`, `id`, `candidates?`, `out?` | the drift report: every current pool member and each named candidate measured against the locked references (the sample source and the identity family; the pool's own consensus when neither stands) on palette shares, stylegate measures, face reads and declared accessory regions, one row per picture with its departures named, the unmeasured classes named (accessories among them, where no regions are declared), and — with `out` — a heatmap written per drifting picture and cited in its row. Read-only. |
| `refs_add` | `type`, `id`, `file`, `family?`, `slot?`, `source?`, `replace?`, `by?` | the whole updated record. Adds a picture — or a video, a motion reference, filed with `kind: video` on its entry — to the pool: copied into the subject's pool folder unless it already lives in the subject's folder; placed in a family slot when `family` and `slot` say so, else loose. A different file with the same file name is filed beside the one already there, unless `replace` is set. Needs `--write`. |
| `refs_place` | `type`, `id`, `name`, `family?`, `slot?`, `by?` | the whole updated record. Moves one pool picture into a family slot, or back into the loose pool (no `family`). The picture is named by its record path or its file name. Needs `--write`. |
| `refs_remove` | `type`, `id`, `name`, `by?` | the whole updated record. Takes one picture out of the pool; a copy the pool folder holds goes with it, a picture elsewhere in the subject's folder stays. Removing the sample source clears the sample. Needs `--write`. |
| `refs_seed` | `type`, `id`, `name`, `slot?`, `by?` | the whole updated record. Names one pool picture as the subject's sample source; a loose sample is also filed under identity, in the slot it depicts (`front` by default). Needs `--write`. |
| `refs_signature_add` | `type`, `id`, `name`, `label?`, `words?`, `by?` | the whole updated record. Declares one signature expression of the subject's own — a free-form name beyond the expressions family's core vocabulary, under which its portraits can then be filed. The name's shape is checked; its meaning never is. Needs `--write`. |
| `refs_signature_remove` | `type`, `id`, `name`, `by?` | the whole updated record. Takes one signature declaration away; pictures filed under it stay in the pool and read with the loose pool. Needs `--write`. |
| `refs_families` | — | `{families: [...]}` — the reference families in force: the shipped set and the game's own declarations, each with its origin (`shipped`, `game`, or `game-replaces`), the types it plans for, and its slots. Read-only. |
| `refs_family_set` | `family` | the family as declared, with its origin. Declares one family in the game's own `ref-families.yaml`: a new id adds a family, a shipped family's id replaces the shipped one whole. The shipped catalog is never written. Needs `--write`. |
| `refs_family_remove` | `family` | `{id, restored}` — takes one family out of the game's own file; when the game was replacing a shipped family, the shipped one stands again. A shipped family itself can only be replaced, never removed. Needs `--write`. |
| `refs_lift_facet` | `type`, `id`, `by?` | the lift report: what was taken from the subject's hand-written references note into real pool entries (the primary picture becomes the identity front and the sample source), what was already there, and what was skipped with its reason. The facet itself is left as written. Needs `--write`. |
| `refs_ingest` | `type`, `catalog`, `by?` | the ingest report: every cell of a harvested cell catalog (a CSV whose rows name a subject of the type, a cell picture file, and the cell's provenance) filed loose in its subject's pool through the same path as `refs_add`, marked `external` with its provenance on the entry — each cell named as landed, already there, or refused with its reason. One refused cell never stops the batch. Needs `--write`. |
| `refs_rules` | `type`, `id` | `{subject: [...], type: [...]}` — the subject's Situations (selection rules), its own and its type's, each read in words with the pictures it would feed from the pool right now. Read-only. |
| `refs_rule_add` | `type`, `id`, `when`, `use`, `by?` | the subject's rules as they now stand. Adds one Situation: `when` names the run it is for (a `step`, a `kind` of run, and/or a `workflow`, at least one), `use` the families or single slots to feed, in the order written. Every name is checked and a refusal says in words what does not exist. Needs `--write`. |
| `refs_rule_remove` | `type`, `id`, `number`, `by?` | the subject's rules as they now stand. Takes one Situation off, by the number `refs_rules` shows (the first is 1). Needs `--write`. |
| `refs_associations` | `type?`, `id?`, `workflow?`, `brick?`, `step?` | the ref associations: the `refs:` declarations workflows and bricks carry, each read in words; with a subject (`type` and `id`), also what each would feed from that subject's pool right now. Read-only: a declaration is edited in the workflow's catalog entry or the brick file itself. |
| `refs_fills` | `type`, `id` | the subject's fill history, in the order the fills were made: the ones waiting for the user's word, the ones approved into the pool, and the attempts (rejected with their reason, failed, or unjudged by the checks), each with the picture it made. Read-only. |
| `refs_fill` | `type`, `id`, `only?`, `turns?`, `by?` | the fill run's report. Grows the subject's planned tree from its sample source: every gap worth filling is generated (identity through the views machinery from the sample, other families as variants from the identity front), judged by the shipped ref-fill checks with the tune repair chance, and lands as a proposed fill; `only` names the families or slots to fill. Only families the game's config sets to auto-accept land straight in the pool, and identity never auto-accepts. Runs real generation against ComfyUI and can take a while. Needs `--write`. |
| `refs_fill_approve` | `type`, `id`, `name`, `by?` | the fill, approved into the pool at the family slot it was made for. The fill is named by its record path, its file name, or family/slot. Needs `--write`. |
| `refs_fill_reject` | `type`, `id`, `name`, `reason`, `by?` | the fill, recorded as rejected: the reason is kept on the slot, the picture stays in the subject's refs folder as the attempt record and never joins the pool, and the slot is filled again only when a later fill run names it. Needs `--write`. |

**Voice tools.** A subject's voice block (issue #1586): the reference pool's parallel for sound —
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
| `voice_rules` | `type`, `id` | `{subject: [...]}` — the subject's voice Situations, each read in words with the citations it would feed from the block right now and the use names holding nothing current. Read-only. |
| `voice_rule_add` | `type`, `id`, `when`, `use`, `by?` | `{voice}` — adds one voice Situation: `when` names the run (step, kind and/or workflow), `use` the voice families or family/slot names to feed, in order. Needs `--write`. |
| `voice_rule_remove` | `type`, `id`, `number`, `by?` | `{voice}` — takes one voice Situation off, by its number as `voice_rules` shows it. Needs `--write`. |

**Video and audio source tools.** The citable source material a game has ingested (`dd video` /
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
| `audio_voicecheck` | `take`, `enrol`, `command?` | the consistency read itself — a profile-to-be built from the enrolment span citations of one voice (its centroid, its own scatter, its built_from citations, left proposed) and the take's span scored against it: both cosines published (to the centroid, and to the profile's least-similar enrolment span), the verdict band, and the judge's identity. A span with too little speech, and any cross-embedder comparison, read as UNMEASURED with the remedy named, never as a number. Read-only. |
| `audio_diarize` | `id`, `light?`, `command?` | `{id, turns}` — the diarization step run for one audio source: its speaker turns (spans with boundaries and a label per turn, never names), written on the audio's record with the diarizer that produced them named. The step uses the diarization provider the host file configures (its [diarizer] command); with light set it runs the light diarizer instead — the record's own speech spans, embedded through the [embedder] command and clustered — and with no provider at all, the record says so and no turn is invented. Needs `--write`. |
| `audio_attribute` | `id`, `cast`, `command?` | `{id, attribution}` — the attribution read over one audio source's diarized turns against a closed cast of established subjects (each named as type/subject): every turn lands on the record as a claim — attributed with its basis in numbers and its confidence band, ambiguous with its candidates named, unattributed in those words when no cast member's confirmed voice profile reads as the turn's voice, or unmeasured when the turn holds too little speech. Only confirmed voice profiles ground claims; a proposed profile is named as excluded and grounds none, and nothing is ever attributed outside the named cast. Uses the embedding provider the host file configures (its [embedder] command). Needs `--write`. |
| `audio_assemble` | `lines`, `out`, `target_lufs?` | `{track, manifest}` — a dialog track assembled from a line list: each line a cited span of an ingested audio source, in order, with the speaker named where known and the gap that should follow it. Every line is loudness-normalised to the stated target by a two-pass measure (one fixed gain per line), the gaps are laid in as true silence, the boundaries are de-clicked, and the render lands at 48 kHz beside a dialog manifest (`dd.dialog/1`) — the plan and the assembly's own per-line measurements. The target is a parameter with a provisional default; the house dialog loudness target is an open question. Needs `--write`. |
| `audio_dialogcheck` | `track`, `manifest?`, `target_lufs?` | the smoothness read itself — a rendered dialog track measured against its manifest's claims, the audio itself and never the plan re-read: each line's loudness against the stated target and the track's own line median, every join's level jump and click read, and every gap measured off the render's own sound edges against the claimed gap. Verify-shaped, with per-line and per-join numbers and the judge's identity; an input that cannot support the read returns UNMEASURED with the remedy named. The read states on its face what it cannot judge. Read-only. |

**Driving DepthDriver without the local AI system (issue #1018).** DepthDriver's primary layer is
organizing data and maintaining resilient prompts; the local AI system (ComfyUI on a GPU) is the
interchangeable execution layer underneath. `prompt` and `art_needs` close the agent loop over that
layer: enumerate what a subject needs (`art_needs`), fetch each gap's composed packet (`prompt`, or
the packet the map already carries), generate the art with any external generator, file it back
(`refs_add`, `ingest`, `set`), and watch the map drain — no studio and no ComfyUI anywhere in it.
`prompt` exposes only a run's dry *plan*: executing a run stays unexposed (see **Not exposed**
below), and the packet is the run driver's own plan, so the MCP and CLI surfaces cannot hold two
compositions of the same prompt.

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
| `apply_scenario` | `id`, `name`, `dry_run?`, `keep_mine?` | applies one scenario: adds what is missing and creates its subjects, each stamped with its provenance, and returns the apply report. `name` names the first new subject; `dry_run` returns the plan instead — the files it would write — and writes nothing; `keep_mine` keeps this game's differing versions. Applying needs `--write`. A dry run does not: the plan is made before the write gate. |

**Build and roadmap tools.** From the same `buildlist` generator as `dd build-list`; the generated markdown
files are never returned whole.

| tool | arguments | returns |
|---|---|---|
| `build` | — | `{counts: {working, broken, unmarked, missing, unwired}, sections: [{id, title, about, rows}]}` — the Build list as counts and per-section sizes. The rows themselves come from `build_section`. |
| `build_section` | `section`, `limit?`, `offset?` | `{section, title, rows: [...], total, limit, offset}`. One section of the Build list (`broken`, `unmarked`, `missing`, `unwired`, `seams`, `decide`, `spec`, `notes`), each row as the generator builds it. |
| `roadmap` | `milestone?`, `area?`, `status?`, `limit?`, `offset?` | `{items: [{id, title, status, milestone, area, priority, needs}], total, limit, offset, counts: {by_milestone, by_status}}`. Deliberately leaves out each item's `want` text: that is what `roadmap_item` is for. |
| `roadmap_item` | `id` | the whole roadmap item, all fields, as written in `design/roadmap.yaml`. |

**Check tool.** `check` (no arguments) returns the same result `dd check` prints, as structured
data: `{game, root, found_by, counts: {types, recipes, roles}, problems, notes, ok}`. The
composition lives in one shared function (`depthdriver/core/check.py`), so the CLI and the server
never hold two copies of it. It only looks.

**Generation report tool.** `generation_report` (`route?`, `subject?`, `since?`, `until?`) returns
this machine's generation accounting (issue #1111): the recorded generation attempts read back as
true success rates — attempts, judged and unjudged counts, first-attempt pass rate, passes by
attempt index, and the failure-mode histogram in the gates' own failure classes — over the smoke
ledger, narrowed by the filters given. Attempts no gate judged are counted as unjudged, never
folded into a rate. Machine state, not game state, like `smoke_coverage`. It only looks.

**Bench report tool.** `bench_report` (no arguments) returns the latest benchmark batch's scores
per model setup, as `{batch, rows}`: the batch (id, time, machine, profile, seeds) and one row per
setup — accuracy, median seconds, peak VRAM, consistency and style-lock adherence, tune turns to
approval for editors, the smallest hardware profile each measured peak fits, and the
Working/Broken mark each setup is a candidate for (`depthdriver.bench`). Machine state, not game
state. It only looks; running a batch is the `dd bench` command, which the server does not offer.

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

**Server tool.** `server_info` (no arguments) returns what the server itself is: `{server, version,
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

**Orient tool.** `orient` (no arguments) returns the map of this server's tools: the families they
fall into, how many tools each family holds, what each family is for, and every member's name —
composed from the live registry at the moment of the call, so the map is the territory as served,
never a written list gone stale (issue #1210). The words carry the two things a cold caller cannot
guess: that reading a subject starts with `find` (`get` needs the exact type, and the type taxonomy
is the store's, not the caller's), and that the imaging family already does the sheet work callers
kept hand-rolling. It only looks.

**Read-only (default) vs `--write`.** Without `--write`, the server refuses before anything runs, in plain
words — for example "read-only: start `dd mcp --write` to change anything" — and nothing is written. The
writes are: `apply_scenario`, `audio_assemble`, `audio_attribute`, `audio_diarize`, `audio_embed`, `audio_ingest`, `audio_transcribe`, `create`, `export_data`, `export_dataset`,
`export_subject`, `feedback_report`, `feedback_seen`, `import_subject`, `job_cancel`, `job_start`, `link`, `mark`, `mark_note_delete`,
`pair`, `pair_remove`, `refs_add`, `refs_family_remove`, `refs_family_set`, `refs_fill`,
`refs_fill_approve`, `refs_fill_reject`, `refs_ingest`, `refs_lift_facet`, `refs_place`,
`refs_remove`, `refs_rule_add`, `refs_rule_remove`, `refs_seed`, `refs_signature_add`,
`refs_signature_remove`, `set`, `set_fields`, `set_many`, `set_pack`, `smoke_note_resolve`,
`update_link`, `upload_lore`, `video_ingest`, `video_screen_text`, `video_transcribe`,
`voice_add`, `voice_confirm`, `voice_profile`, `voice_recast`, `voice_rule_add`,
`voice_rule_remove`, and
every picture tool that writes a file. Every other hand-registered tool only looks, so it runs
read-only. Among the picture tools, these only look: `anchors`, `anim-qa`, `census`, `classes`,
`colours`, `contrast`, `count`, `edges`, `faces`, `find`, `guide-check`, `info`, `markers`,
`motion`, `ocr`, `palette`, `probe`, `prop-set`, `proportions`, `rim`, `seam-proof`, `seams`,
`sharpness`, `spans`, `stage-qa`, `style` — plus the conditional ones, which write only when
their arguments ask for an output: `diff` with `--heatmap`, `pose-variant` with `--ask` and not
`--dry-run`, `regions` with `--annotate` or `--out`, `pixelgrid` with `--sample` or `--fill`,
`filter` without `--list`, and `style-profile` with `--out`. Everything else under `img_` writes
a picture and needs `--write`. With `--write`, all tools run; data writes record `by` like the
CLI. (`tools/mcp_doc.py` holds the lists in this section against the server: the writes against
the handlers' own `_need_write` gate, the picture lists against `IMG_LOOK_ONLY` and the
`_img_writes` conditionals — a tool that changes sides without the prose following fails the
check.)

**Not exposed.** `run` (runs a saved ComfyUI workflow directly: runs go through actions instead, via
`job_start` or the studio), `studio` (starts the phone studio itself), `init` (scaffolds a game),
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
