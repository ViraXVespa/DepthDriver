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
| `tag_pool` | `type`, `id` | `{tags: [{tag, from, name, rel}]}` — the subject's own tags first, then the tags of everything it links to in either direction, each named once with the subject it came from. |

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
| `catalog_workflows` | `kind?`, `state?`, `limit?`, `offset?` | `{workflows: [{id, label, kind, family, state, port, heavy, models, fit}], total, limit, offset}`. `state` is `missing` (no saved file yet) or `untested`; `models` is the plain-words model line; `fit` is how the workflow fits this machine's profile (`{state, words, peak_mib, source, why}`). Leaves out the workflow file contents and node details. |
| `catalog_types` | — | `{types: [{id, label, note, steps: [step ids], facets: [facet ids]}]}`. Leaves out each step's actions and each facet's fields: an agent that needs them reads the type file. |
| `brick` | `path` | `{brick: {...}}` — one brick file loaded and returned in the new spelling (the old `dd.subflow/1` and `blocks:` spellings load as `dd.bricks/1` and `bricks:`), refused in plain words on an unknown schema. |
| `bricks` | `limit?`, `offset?` | `{bricks: [{id, version, label, about, source, path, steps}], broken: [{path, problem}], total, limit, offset}` — the game's own bricks first (`depthdriver/bricks/<id>/`), then the in-repo ones (`bricks/<id>/`); a brick file that will not load is listed under `broken` with the reason, and never breaks the list. |
| `pack` | `ref` | `{pack: {...}}` — one art style pack by its reference (an id, or an id and version like `pixel-art@1`), refused in plain words when no pack answers it. |
| `packs` | `limit?`, `offset?` | `{packs: [{id, version, label, about, source, path, preview, sizes, chain, suggests, loras, refs, palette}], broken: [{path, problem}], total, limit, offset}` — the game's own packs first (`depthdriver/styles/<id>/`), then the shipped ones (`styles/<id>/`); a pack file that will not load is listed under `broken` with the reason, and never breaks the list. |
| `set_pack` | `ref?` | `{pack: {...} or null}` — sets the game's style pack (empty clears it). Needs `--write`; in practice mode the pick stays in practice mode. |

**Build and roadmap tools.** From the same `buildlist` generator as `dd build-list`; the generated markdown
files are never returned whole.

| tool | arguments | returns |
|---|---|---|
| `build` | — | `{counts: {working, broken, untested, missing, unwired}, sections: [{id, title, about, rows}]}` — the Build list as counts and per-section sizes. The rows themselves come from `build_section`. |
| `build_section` | `section`, `limit?`, `offset?` | `{section, title, rows: [...], total, limit, offset}`. One section of the Build list (`broken`, `untested`, `missing`, `unwired`, `seams`, `decide`, `spec`, `notes`), each row as the generator builds it. |
| `roadmap` | `milestone?`, `area?`, `status?`, `limit?`, `offset?` | `{items: [{id, title, status, milestone, area, priority, needs}], total, limit, offset, counts: {by_milestone, by_status}}`. Deliberately leaves out each item's `want` text: that is what `roadmap_item` is for. |
| `roadmap_item` | `id` | the whole spec item, all fields, as written in `spec.yaml`. |

**Check tool.** `check` (no arguments) returns the same result `dd check` prints, as structured
data: `{game, root, found_by, counts: {types, recipes, roles}, problems, notes, ok}`. The
composition lives in one shared function (`depthdriver/core/check.py`), so the CLI and the server
never hold two copies of it. It only looks.

**Status and mark tools.** The same `status.json` the studio reads and `dd status` lists.

| tool | arguments | returns |
|---|---|---|
| `status` | `scope?` | `{marks: {workflows: {...}, actions: {...}, steps: {...}}, counts: {working, broken, notes}}` — the marks file as it stands, with counts by state. `scope` narrows it to one of `workflows`, `actions`, `steps`. Untested is everything not marked, so it is not stored and not returned as a list. |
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
writes are: `set`, `set_many`, `link`, `mark`, `mark_note_delete`, `feedback_report`, `feedback_seen`,
`job_start`, `job_cancel`, and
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
