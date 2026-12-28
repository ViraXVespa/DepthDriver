# Live smoke runs (`dd smoke`)

A smoke run checks, one component at a time, that everything is rigged up
properly for generation: it runs real workflows and real studio actions through
DepthDriver's own machinery against a real ComfyUI, and judges what comes back
with the checkers DepthDriver already has. Nobody has to eyeball the outputs
for the run to mean something.

It exists because of a bug nothing caught: the seamless-tile decode cropped
the wrong axes, tiles came out grayscale with their height unpadded, and every
existing check still passed — nothing measured the pictures. A smoke case
measures them.

## Running it

```
dd smoke                # run every case that is missing or stale
dd smoke --all          # run every case, fresh passes included
dd smoke klein-base-4b tile   # named cases only (a full case id, or a bare workflow id / action name)
dd smoke --cpu          # run only the cases that need no ComfyUI (see below)
dd smoke --coverage     # print the coverage report; run nothing
dd smoke --why klein-base-4b   # for one case: which part of what it tests changed since its recorded run; run nothing
dd smoke kept-run klein-base-4b   # for one case: its kept runs in one read — packet, outputs, card and graph; run nothing
dd smoke --vram         # print the catalog's peaks next to this machine's measured peaks; run nothing
dd smoke --generations  # print the generation accounting report (issue #1111); run nothing
dd smoke --review       # run only the VL review follow-up over results that are owed one; run no cases
dd smoke --watch        # stay resident: work through the owed cases whenever ComfyUI is idle
```

The full flag set:

- **Selection** — the positional case names (a full id like
  `workflow:klein-base-4b`, or a bare name when exactly one case carries
  it; a bare name two cases share — `guide-redraw` is both a workflow
  and an action — is refused and the matching full ids are printed),
  `--all`, `--missing` (never run), `--stale` (changed since their last
  run), `--force` (re-run even fresh passes), `--cpu` (only the cases
  that need no ComfyUI: the op and command cases, and the action cases
  that exercise no workflow, load no model, and neither are nor walk
  through a GPU step — 41 of the 122 today; the nightly CI runs exactly
  this selection).
- **The reads** — `--coverage`, `--why CASE`, `--vram`,
  `--kept-run CASE` (also spelled `dd smoke kept-run CASE`: one read
  assembling a case's kept runs — the packet, the kept outputs, the
  card the run was fed, and the filled workflow graph from the request
  record — with every artefact location resolved from the kept store
  and a missing artefact named as a gap, never silently skipped), and
  `--generations`, which prints the generation accounting report and
  takes `--route ID`, `--subject ID`, `--since WHEN` and `--until WHEN`
  (ISO dates or datetimes). The four are refused without
  `--generations`, a date that is not an ISO date is refused in plain
  words, and a window whose `--since` is after its `--until` is refused
  rather than reported as empty.
- **The queue** — `--wait SECONDS` (how long to wait for a busy ComfyUI
  queue before skipping a case; default 900) and `--no-wait` (refuse to
  run while the queue is busy, exit 2). ComfyUI is only probed when a
  selected case needs it: a `--cpu` run, or a run naming only CPU
  cases, works with ComfyUI down.
- **The review follow-up** — a run normally sends what it just made to
  the VL review model; `--no-review` skips that (the reviews stay
  owed), and `--review` runs only the follow-up, over every result
  owed one or the named cases.
- **The watch** — `--watch` stays resident and works through the owed
  cases whenever ComfyUI is idle; `--idle-seconds SECONDS` sets how
  much continuous quiet it needs before a case starts or resumes
  (default 150), and `--review-timeout-seconds SECONDS` sets how
  long one VL review may run before the watch calls it timed out
  (default 1920; see "Reviews are bounded too" below).

Exit codes: 0 = everything selected passed (or ran unjudged), 1 = a
case failed, was blocked by a busy queue, or was flagged by its VL
review, 2 = usage trouble (an unknown or ambiguous case name, a bad
flag value) or ComfyUI unreachable when a selected case needs it.

`dd smoke` is a local tool: run it when the studio and the card
are otherwise idle. (The one CI exception is the nightly's `--cpu`
selection above — the cases that need no ComfyUI run there, against a
throwaway ledger.) It goes one case at a time, waits politely while the
ComfyUI queue is busy (it never interrupts a studio session), and writes each
result to the ledger as it finishes — stop it halfway and the finished cases
still count. A case that passed is not re-run while it is fresh; `--force`
re-runs anyway.

Before running, the sweep orders its cases by model footprint: cases that
share a base model run together (and, inside a group, cases that share their
auxiliary models — VAE, encoders, ControlNet patches), so the card is not
unloading and reloading weights case by case. The order depends only on each
case's own footprint, so filtering to the missing or stale cases keeps their
relative order — an interrupted sweep resumes where the ordering left off,
never re-scrambled. The run summary reports how many base-model swaps the
ordering actually caused, against what the selection order would have cost.

Runs happen in a scratch game DepthDriver builds for itself from the starter
template, so a smoke run never touches a real game's subjects. The pictures it
feeds in (a colour test card, a mask, a guide silhouette, the same figure
drawn from four sides, two material pictures, a small mesh and a mesh of the
figure itself) are synthetic and made fresh each sweep. What a run makes
does not stay in the scratch game — see "Kept outputs" below.

The cases also say exactly what to ask for — each kind in its own words,
never the still-life ask sent to every model unchanged. A still case never
sends a bare "object" the model is free to invent: stills all ask for one
canonical picture (a single red glass potion bottle with a round body and a
cork stopper, on a plain white background), so different models' results
compare apples-to-apples; the edit and inpaint cases get an instruction tied
to the test card they receive (change exactly one named shape, keep the
rest) — except the edit workflows that are not instruction editors. The SD
family's edits are img2img repaints; they cannot follow "keep everything
else exactly", so their cases describe the card itself instead, feed it at
the model's working size, and are judged on the output's regions — each
shape's centre and the ground must read as the card's own colours, the
repaint come back redrawn but unchanged. (Probed live 2026-12-07: on the
flat card no described change takes at the saved strength — the circle's
colour, the ground's colour and an added shape all hold from 0.75 to
0.92, and at full strength the model regenerates and misbinds the change
— so composition-keeping is what the card can honestly prove for them;
their verdicts say so.) The variant action answers that limit instead of
inheriting it: when a variant's words ask for one pure colour change and
the run would be an SD repaint, the action makes the change exactly, as
a recolour of the start picture, and no model runs — and when a variant
does go to the model and its colours come back much the same as the
picture it started from, the result says so plainly rather than
silently succeeding. The variant action case proves the exact path on
this same card: the blue circle asked yellow, judged region by region
with the change named. Krea's edit generates a fresh picture from its
input as a reference, so its case feeds a subject picture (the
silhouette) and describes the target picture — the reference's own
figure, unchanged in pose, proportions and placement, with a long
red cloak as the named change — judged as a generation against that
preservation. The Wang workflow case gets a concrete blend instruction over two
different material pictures. The tile case asks for a texture (a named
material, edge to edge, nothing centred), the audio case names a sound, and
the video case gets the silhouette as its first frame with a motion ask in
production's video words. The guide-redraw case's ask describes the guide
fixture's own figure — the pattern the Batch 5 confirmation proved (a prompt
describing the guide's subject scored 0.901 against it; the inherited
still-life ask scored down at the no-conditioning baseline) — and the
frames-2d case asks for a strip of frames the way the flatanim handler asks,
and is judged as an animation strip. The generate and icon action subjects name the
same bottle in their Look, and the tile action's ask names the material it
is making (the handler composes it in), so a subject's grass and stone are
made from different asks. The wording lives in the case layer
(`depthdriver/smoke/cases.py`, with the action subjects' descriptions in
`depthdriver/catalog/smoke.yaml`) and is part of each case's fingerprint —
change an ask and that case's earlier results read stale and re-run. Cases
whose workflows take no text prompt at all (mesh, refine, SCUNet denoise)
have no ask to give; their inputs carry the same discipline instead (a
multi-view build gets four genuinely different views, a refine gets a
picture and a mesh of the same figure, and the denoise case feeds a
deliberately noised card — noise added at a known level — never the clean
card: denoising a clean picture proves almost nothing, so its judge
measures the flat areas' noise before and after).

## The watch: smoke in the background (`dd smoke --watch`)

```
dd smoke --watch                    # resident; Ctrl-C stops
dd smoke --watch --idle-seconds 300 # a longer quiet window before starting
```

The watch is the long-running form: it stays resident on the machine that
hosts ComfyUI and works through what is owed — the cases awaiting a run
(never run, out of date, interrupted, timed out — and, at the very back
of the queue, cases owed a redo because their last run recorded no
prompt), the
failed verdicts it re-runs once a session, and last the reviews awaiting
judgement — whenever nothing else is using the card, so coverage fills
in on its own while the machine would otherwise sit idle.

- **Idle-gated starts.** A case starts only after ComfyUI has been
  continuously quiet — empty queue, and no new foreign prompts appearing in
  history — for a whole idle window (150 seconds by default). The gate
  applies at startup and after every yield. Between two of its own cases,
  when nothing foreign was seen, it goes straight on.
- **Yield, never fight.** While a case runs, the watch keeps an eye on the
  queue and the history. Any prompt it did not submit itself is foreign
  work: the case's own prompt is interrupted, the models are freed so the
  other work starts with a clean card, and the case is recorded as
  **interrupted** — a verdict of its own, distinct from fail. Nothing was
  proven, so the case simply goes back to owed and runs again after the
  next quiet window. The watch never interrupts, deletes or otherwise
  touches a job it did not submit: a cancel is only ever allowed to fire
  while one of the watch's own prompts is the running one.
- **Status in plain words.** The watch says what it is doing as it goes:
  waiting (and why), how long until it resumes, which case is running, and
  when it has yielded. When nothing is owed it says so and checks again
  later — new cases appear on their own when a model or workflow changes.
- **One watch per machine.** A lock file (`smoke-watch.lock`, beside the
  ledger) names the holder's pid; a second watch refuses, in words that
  name the holder. A lock whose pid no longer exists is stale and is
  taken over.
- **Clean stops.** Ctrl-C (SIGINT) or SIGTERM stops the watch: the case
  in flight is interrupted the same way a yield interrupts it, every
  finished case is already in the ledger, and the lock is released.
- **It restarts itself when its code goes stale.** The watch notes the
  checkout's HEAD when it starts and re-reads it between cases (never
  mid-case: the case in flight finishes on the code it started with).
  If the checkout has moved — new DepthDriver code pulled onto the
  machine — the running process is old code by definition, so the
  watch stops and restarts itself into the same command, logging in
  plain words that it detected stale code and restarted, with the old
  and new HEADs named. A watch whose code did not come from a readable
  git checkout cannot check; it says so at startup and then runs until
  restarted by hand.
- **It refuses a stale start.** A watch that starts on a checkout
  already behind current main would never see a "move" — its loaded
  stamp is the stale HEAD itself — so the start is checked against
  origin/main too: a positive mismatch refuses, in the words "the
  checkout is stale", and not one case runs (issue #833). The
  holder's lock also records the stamp of the code it is running, so
  the surfaces that report on the watch can name its code.
- **No spinning on a failure.** A case that records a fresh `fail` is set
  aside for the rest of that watch session: the ledger still shows it
  owed, and the watch moves on to the next case instead of retrying the
  failure at full speed. The set-aside lifts on its own when the case's
  fingerprint changes (a fix changes its inputs, so it reads `stale`)
  or when the watch restarts.
- **No spinning on a block either.** A `blocked` verdict records
  nothing, so a case whose block is permanent would otherwise be
  retried at the head of the queue forever, starving every case
  behind it (issue #1979: the OCR case, blocked on a missing
  Tesseract, was attempted 309 times in a day while 95 cases waited).
  A setup block — the runner's reason names the missing pack, model
  or local extra — is set aside on its first verdict; a queue that
  stays busy sets its case aside after three consecutive blocks.
  The server going away is neither: nothing is counted and nothing
  is set aside, so every case is still owed when the server comes
  back. Blocked set-asides lift the same way fail set-asides do —
  fingerprint change or restart — and the Smoke page counts the
  setup-blocked ones in its headline counts, so the next stall of
  that species announces itself instead of presenting as frozen
  counts. Fixing the setup (installing the extra, setting the env
  var the reason names) and restarting the watch returns the case.
- **Reviews are bounded too.** A review's waits are each bounded —
  the review model is asked at most twice, an ask waits at most
  twice, one wait gives up after 480 seconds — but a review whose
  collection never lands (its prompt gone from the server's
  history, say) used to burn every wait to its full timeout in
  turn and sit in `reviewing` for an hour with nothing outstanding
  anywhere, presenting as ordinary activity while the card idled
  (issue #2018). A review now carries a deadline of its own —
  1920 seconds by default, that same arithmetic
  (2 × 2 × 480), settable with `--review-timeout-seconds`. At the
  deadline the wait the review is in is cancelled, the timeout is
  recorded on the case's entry (its review reads could-not-run, so
  the case stays owed), and the case is set aside for the session
  the way a review that could not run is — it returns when the
  review code changes or the watch restarts. A yield or a stop
  inside the bound keeps its standing meaning.

To run it in the background, start it detached with its output going to a
log file — on Windows, a scheduled task running
`python dd.py smoke --watch` with output redirected works well, and the
log plus `dd smoke --coverage` are how you see what it has been doing.
Stop it by ending that task or process (or deleting nothing: a stopped
watch leaves a stale lock the next start takes over).

## Cases

Cases come from the catalogs, so coverage is automatic:

- **Every saved workflow gets a case.** It runs the workflow through the run
  driver at the smallest sane size that does not change what is being tested
  (a model with a recorded native pool runs at that pool; anything else that
  takes a size runs at 512). A workflow with no saved file has no case — the
  coverage report lists it as missing, like the Build list does.
- **Actions get cases where a workflow case does not cover the action's own
  wiring** — registration, seam measurement, the tileset a Wang run writes,
  the keep rules. Those are declared by hand in
  `depthdriver/catalog/smoke.yaml`, one data file, next to the other catalogs.
  The same file holds per-workflow overrides (a size, a skip with its reason,
  a colour waiver for a case whose correct output is near-grayscale — the
  guide redraw's silhouette drawing, declared the way the animation family's
  clay cases declare theirs).
  Two cases cover handlers no workflow case reaches: flatanim (its strip ask
  is the handler's own composition, not the frames workflow's) and i2v (the
  video-seed preparation).
- **An action may carry territory cases.** The first declaration for an
  action is the action's own case, with the id `action:<name>`. A later
  declaration for the same action — the same action exercised on another
  type or step — is a territory case, with the id
  `action:<name>@<type>/<step>` and a ledger entry of its own. (The first
  territory case is generate on the customization type's piece step,
  `action:generate@customization/piece`.) The action's own case keeps the
  plain id however many territory cases follow, so a ledger entry recorded
  under an existing id keeps meaning what it meant; two declarations that
  would derive the same id are refused at derivation. On the command line
  a territory case is named by its qualified name
  (`dd smoke generate@customization/piece`); the bare action name is the
  action's own case, as it always was. The body pipelines carry territory
  cases on every body type — body and smooth on npc, enemy, sub-boss and
  boss beside the character's own cases — and generate carries them on
  the building's views step and the story-scene's panels step, the linked
  sets those steps exist to make.
- **Ops no workflow or action reaches get op cases.** The layout bricks
  behind the `layout-rules` op and the marching-squares dressing are
  exercised by no saved workflow and no studio action, so derivation from
  those catalogs could never case them; they are declared by hand in the
  same file's `ops:` list. An op case's id names the op — `op:<op-id>` —
  and a case that runs the op on one named thing carries that name as the
  territory cases' `@` qualifier: `op:layout-rules@<brick>`, one case per
  brick, plus `op:marching-squares`. An op case runs in-process (no model,
  no ComfyUI job): the runner feeds the case's planted grid
  (`smoke/fixtures.py`'s GRIDS, in brick notation) to the op as a
  one-pixel-per-cell region map and judges the returned grid by exact
  grid equality — the ops are deterministic from the recorded seed, so
  the expected grid is part of the case's definition and its fingerprint,
  alongside the declaration, the op's registry row and, for a brick case,
  the brick's own files. The marching-squares case also writes the wang
  TileSet file the dressed grid feeds. Coverage reports op cases as
  their own rows in their own section, with their own covered count,
  under the headline counts' rule for territory cases.
- **Ops reached only by a manual tool surface get op cases on planted
  pictures.** The remaining built-in ops are reached by `dd img` /
  `dd ops` / the MCP `img_*` tools and by nothing else, and no case
  invoked those surfaces (issue #1078), so a break in an op's registry
  row, parameters or wrappers passed the whole smoke system green.
  Their cases stand on the grid footing with planted pictures: a case
  names a fixture from `smoke/fixtures.py`'s PICTURES — token rows
  decoded to a small picture, a short frame list, or an auxiliary
  picture a path setting points at (`@other`, `@planted`) — the runner
  runs the op through the registry in-process, and the op judge holds
  the outcome exact: the returned pictures pixel for pixel, the
  returned data fact for fact on the keys the fixture declares. The
  expected outcome is part of the case's definition and fingerprint, as
  a grid case's is. `anim-qa` and `guide-check` are cased the same way:
  the judges reach their imaging modules directly, never the registry,
  so their op cases are the only proof of their registry rows and
  wrappers. Two of the cases are program-gated — `ocr` runs where
  tesseract is installed, `sharpness` where OpenCV is — and derive
  everywhere.
- **A data command no workflow, action or op reaches gets a command case.**
  `dd data export-dataset` is that command (issue #1080): it writes a
  dataset from a game's approved pictures, and nothing in the smoke
  system touched it. The case is declared in the same file's `commands:`
  list, with the id `command:export-dataset`. It runs in-process on the
  scratch game (no model, no ComfyUI job): the runner plants one approved
  picture and one rejected picture, writes the dataset, and the judge
  checks the manifest — the approved picture went in, the rejected one
  is named with its reason, every left-out row has a reason, and the
  manifest is schema `dd.dataset/1`. Coverage reports command cases as
  their own rows in their own section, with their own covered count,
  and they do not move the headline. This is a case, not a decision
  that dataset export sits outside smoke.
- **The programmatic picture operations get cases of their own** — pixel,
  frame, majority-vote, palette-snap, unfake, lone-cleanup, outline,
  shade-steps, normal-map, correct and proportion. Each feeds a picture
  whose properties are known (a fixture defined with the case: a card with
  lone pixels planted in it, a blown-up fake pixel picture, a ramp of
  tones, a seeded review file) and is judged on the operation's own
  effect — the recovered grid, the palette adherence, the exact cleaned
  count, the patched workflow's new prompt text. A declaration may name
  `inputs` (a fixture, or a saved workflow file, fed to a job argument),
  `offer: true` (the action is lent to the case's step for the run — the
  starter template offers most finish actions on no step) and `palette`
  (the type's style-lock palette for the run); the runner puts all three
  back when the run ends. A case whose step sits deep in a type's chain is
  walked there the way a person walks it — earlier steps filled and finished,
  and a step that finishes on an approved mesh gets one built and approved
  by the walk. The character chain crosses the body step's measure gates:
  the cases that are judged by them (body, smooth) declare sane ranges of
  their own (see their declarations), and a walk that merely crosses the
  step (i2v) is judged against the sample fill — whose band pairs the
  sampler widens into real ranges rather than pinning both ends to 1.
- **Every action carries a case.** The last actions without one —
  animate, overlay, rig, keyframes, sheet, mesh, edit, guide-redraw,
  tune, review, reference, export, ingest — are declared in the same
  file, each at the level its action honestly runs at. Some are judged
  on what they make: the animation family's sheets, the mesh checker's
  numbers, the document an export writes. Some are judged on a report
  rather than a file: rig reports on the host's external riggers and,
  when the subject has a kept body, on the built-in build it ran — so
  a completed report is its pass, a blocked rigger included, and the
  verdict records the build's measurements when there are any. The
  vision-driver cases (review, tune, reference) are judged on the
  answer coming back and landing where it belongs — the review written,
  the tune loop's picture passing, the description stored on the
  subject's record. The edit case chains: its setup generates the front
  picture, approves it and builds the body, and the judged run refines
  the mesh that build produced — the suite's one refine exercised on a
  generated mesh rather than the figure fixture the workflow refine
  cases feed (issue #388). A declaration may also name `reference:` (a fixture
  uploaded as the subject's reference picture, through the same route a
  person's upload takes, before the walk), `color: false` (the output
  is not expected to be coloured — clay renders waive the saturation
  floor), `pick: best` (the run makes a spread of pictures in one pass —
  the generate action's own `count` — and the case is judged on the best
  of them, picked and approved the way a person's pick is; see Verdicts)
  and `skip:` with its reason (the case is declared but not run,
  and the coverage report shows it as skipped rather than owed). No
  case stands declared as a skip today: preview-run's case — the
  filming of the running game on a person's machine — stood as the
  suite's one skip until the game's content checklist landed and the
  filming path was made whole; it runs on every sweep now.

## Verdicts

Each case ends in one of these verdicts:

- **pass** — the run finished and the output passed its checks.
- **fail** — the run failed, or the output failed a check, with the reason in
  plain words.
- **unjudged** — the run finished and saved output, but no automatic check
  judges that kind of output yet (sound, today). An unjudged case says so;
  it never counts as covered.
- **interrupted** — the watch stopped the run on purpose (other work
  arrived, or the watch itself was stopped). Nothing was proven; the case
  goes back to owed. Only a watch run can end this way.
- **timeout** — the run's job passed its time limit (1800 s by default)
  and the runner cancelled it at the deadline. Nothing was proven; the
  case goes back to owed. The cancel is what keeps the abandoned job
  from holding its model and the card against the cases behind it
  (issue #1872).

A case can also be reported without running, which is not a verdict
on the case at all: **not for this setup** — the case does not fit
the setup the run stands on (issue #1781). Its kind is one the
active hardware profile leaves out on purpose (the 8 GB and 12 GB
profiles leave kinds out by design), or it is a workflow the
`macos-6gb` profile does not install, or the game's [uses] switch
that kind — or the case's action — off, or route its generation to
an agent. The run lists each such case with its reason in plain
words and counts them in its summary; the case is not run, not
failed, and not written to the ledger — it did not run, so there is
no run to record. On a bigger card, or with the use switched back
on, the same case is picked up and judged as usual.

Picture checks reuse what exists: the output decodes, its dimensions are what
was asked for, it is not blank, it is not one flat colour (a field a model
returned empty can shimmer enough to clear the blank line — if almost every
pixel sits at the single most common colour, nothing was drawn), and its mean
saturation clears a floor when colour is expected — the grayscale bug is the
founding example. Tiles add the
seam score, guide redraws add the guide checker, meshes are parsed and
measured with the one-body judge's numbers recorded — and on the
workflow mesh/refine cases the one-body result is part of the verdict:
a mesh that comes back in pieces fails, the largest piece holding under
60% of it, because nothing else judges those routes' output. (The
body/smooth action cases keep the numbers as measurements; their
drivers already gate the shape they build.) A frames strip is
judged as a strip first: the picture checks on the whole canvas, then it
must slice into the asked-for frames with a figure in every one — and then
the deterministic animation QA runs over the frames themselves (foot-slide,
palette and accent drift against the first frame, neighbour agreement,
stray islands, collage grids, and readability downscaled to the 64/128 px
sizes the art will be played at), the model-free complement to the VL
review layer. Guide-keeping stays the guide-redraw case's proof, with the
guide checker's bars unmoved.
A case that declares `pick: best` runs its action for a spread of
variants in one pass and is judged on the best of them, not the first:
every variant gets the picture checks, and the best is ranked on the
judge's own readings — a pass before a fail, then the most actually
drawn (the flat-field measure above: an empty field reads under a
percent or two of pixels differing from its most common colour, a real
drawing far above it), then the widest brightness spread. The verdict
is the picked variant's, the picked variant is approved on the subject
the way a person picking from the same spread approves theirs, and the
entry's measurements record the whole spread — how many variants, each
one's verdict and drawn share, and which was picked — so a pass that
rode on one good variant of four says so. If every variant fails, the
case fails on the best of them. The piece case
(`action:generate@customization/piece`) is the first pick case: its
single ask provably came back as the empty field (issue #467), and
pieces are made as spreads with a pick (issue #487) — at the size the
piece recipe declares, the size the ask draws at.
The review case's answer is checked against the test card's known content:
a reply that never names the card's shapes and colours has not seen the
card, however fluent it reads (the check reads the words named, not whether
each colour is paired with the right shape — that stays in its `notProven`).
The picture-operation cases are checked against their inputs the same way:
a majority downscale may not invent a colour or keep one that is in no
block's majority, a palette snap may only use the palette's colours, a
shade-step repaint may only use colours already in the picture, and a
normal map must carry the flat normal over its flat areas with the alpha
untouched. Where only a weak check exists, the case still runs and its
`notProven` says plainly what it does not prove.
The masked cases are judged on the mask, not the look. The inpaint case's
verdict is mask adherence: outside the mask the output must be the input
card again (a pixel counts as changed only past a re-encode tolerance, and
more than a small share of changed unmasked pixels fails), and inside it
what the mask covered must be gone — the ground under the fill was already
the fill's colour, so the proof is the covered shapes' pixels changing,
not the region's whole area. The Wang blend case is judged on placement:
the second material's colour family (the stone fixture's near-grey) must
cover the mask's core and the first's (the grass fixture's green) the
core outside it, with the band around the mask's edge left out of both
samples — the workflow blends across the edge, so placement is what the
cores say. The segment judge's coverage check is a different claim (how
much of the picture a mask claims, not where anything landed) and stays
as it is.
The flatanim case is judged on the sheet the handler packed, against the
handler's own record of the packing: the handler returns the strip spec
its packing step computed (frame count and cell size), the sheet must
pack exactly the frames the case asked for at that cell size, and the
anim judge then reads the sheet as the strip it is. The raw strip is not
registered to be judged instead — the generation it came from is the
frames-2d workflow case's proof; this case proves the handler's slicing,
aligning and packing.
Every verdict carries its `notProven` list: a passing smoke proves the
rigging works, never that a picture looks right.

## The ledger and coverage

Results live in `smoke.json` beside this machine's host file (never in a
repo; the `DD_SMOKE_FILE` environment variable points it elsewhere):
per case, the time, the machine, the server build the run ran
against — the ComfyUI version and the node packs it had loaded, read
once per sweep, each left unknown when the server states nothing —
the verdict, the key measurements, the wall time, the peak
VRAM when the poll completed, and a fingerprint of what was tested —
the workflow file, its catalog row, the fixture material the case
feeds, the judge that will read the result, the driver the run
travels, and the case definition. (The judge joined the fingerprint
with the mask and sheet judges: a case judged by a different judge is
a different test of the same run, so a judge change re-proves its
case — every case re-proved once when the component was added, the
currency cost of one that was missing. The driver joined it later
(issue #1754): a pass was proved under the code that turned the saved
workflow into the graph ComfyUI received, so the fingerprint carries
that code's identity for the case's driver kind — the source closure
of `drivers.run`'s plan and run (the review kind's also walks the
review driver's asker), with `drivers/run.py`, `comfy/workflows.py`
and `comfy/client.py` hashed whole, so an edit no closure reaches
stales the case too. The op and command cases travel no ComfyUI path
and carry no driver part.) An action case's fingerprint covers more
of what its run runs through: its action's catalog row (the
run-relevant parts), the recipe and type template the scratch subject
is built from, and the bytes of any workflow file it feeds.
The shape is declared in `schemas/smoke.schema.json` and checked on write
and on read; entries are additive, so a ledger written before the schema
existed — entries with no prompt record, no kept outputs — still loads.

A case is **stale** when its fingerprint no longer matches what is on disk:
the workflow changed, the catalog row changed, a fixture it feeds was
redrawn, its recipe or type template changed, the driver code the run
travels changed, or the case definition changed since its last pass.
The fingerprint covers what the case tests —
the workflow's bytes, the row's run-relevant parts, the run the case
derives, the drawn content of the fixtures in that run, the run path's
code — so administrative edits do not stale a case: rewording a label,
a display name or a skip reason, recording a VRAM figure, or reordering
the catalog or the declarations file all leave a pass exactly as fresh
as it was (the principle is pinned per component in
`tests/unit/test_smoke.py`, `FingerprintPrincipleTests`). `dd smoke --coverage` (and the MCP
`smoke_coverage` tool) report, per workflow, per action and per model:
covered, failed, unjudged, stale, never run, or no case — so implementing a
new model and seeing exactly what is untested is the same screen. The
report also names the code it was computed with: the checkout stamp of
the running code stands under the coverage text's header (and in the
report's `code` field, which the studio Smoke page prints under its
verdict), so two reports from different code can never again present
as one contradiction with no visible cause (issue #833). Territory
cases are reported as their own rows (in the text report, the studio page's
Territory cases category, and the coverage `cases` map), with their own
states, entries and notes; an action's own row always reads its own case,
and the headline counts count workflows and actions exactly as they did
before territory cases existed — a territory case is extra proof for an
action already counted, not another unit in the total.

Every case carries a **purpose**: a plain-words statement of what it
takes in, what it proves, and what would make its result wrong — the
intent a reviewer judges its result against. The two multi-reference
workflow cases carried one first (their label alone never said what
giving a model several reference pictures is meant to check); the pass
that followed (issue #1076) wrote one for every case, and the smoke
tests pin that every case states one. An action case's purpose states
what the case proves — never the catalog's description of the feature,
which describes what the feature does, not what running it here
checks. A territory case likewise carries its own scenario and
purpose, written for its territory: it never inherits its action's
own-case texts, whose ask names the own case's subject and objects.
The purpose is declared with the case's definition, rides its coverage
row beside the ask, and stands on the Smoke page on the case's face.
Like the review scenario, it is reader material, not run material: it
is no part of the fingerprint, so rewording it never stales a run.

When a case reads stale, `dd smoke --why <case>` says which part moved.
Each entry also records the parts the case's fingerprint was made of —
its declaration, the workflow file, the catalog row, the derived run,
the driver the run travels (an action case: its declaration, the
workflows it can pick, their models, its declared inputs, the contents
of any workflow files it feeds, the fixture material it consumes, the
action's own catalog row, the recipe and type files it runs through,
the driver its run travels, what its judge expects) — and the read
compares the recorded parts against the case as it stands now, naming
each part that differs, what it was and what it is, and the commits
that touched the files behind the part since the run, where git can
tell. The read also names the server build the recorded run ran
against — its ComfyUI version and its node packs — beside the run,
when the entry records one; an entry from before the field existed,
or a run whose server stated nothing, carries no build to name. A
fresh case says so; a run recorded before parts were kept says that
too, rather
than guessing — re-running it records the parts, and from then on the
read can name them. The read is read-only and needs no GPU, so it works
against the laptop's ledger exactly like the coverage read.

One more state: **prompt not recorded — redo queued**. A run also records
what was asked (see "Kept outputs"), and a fresh entry without that record
— every entry from before recording landed — is owed a redo even when it
passed, so its result can be judged against its prompt. The redo sits at
the back of the queue by design: the scheduler ranks never-run,
interrupted and timed-out cases first, then failed and stale, and
prompt-redos last, in both a plain sweep and the watch. Once the redo
runs, the new entry carries its prompt and the state clears on its own.
(A failing, interrupted or timed-out run keeps its own state — it is
already owed a re-run, and that re-run records the prompt too.)

The accounting itself has one vocabulary, shared by the coverage read,
the watch's log and the studio Smoke page (issue #811): a case that
still needs a run is **awaiting a run**, with its parts always named
(never run, out of date, interrupted, timed out, prompt not recorded); a case whose
current run failed carries a **failed verdict** — the verdict stands,
and the watch re-running it once a session is the watch's work list, not
the case's state; and a current judged run that takes a VL review
carries one review standing — **judged**, **awaiting judgement**,
**failed to judge** (the review ran and no verdict could be read from
it), or **review could not run** (the attempt errored; the entry's
review-error trace is the record). Every figure names its parts, and
the parts sum to the total they are counted from, on any surface: the
coverage report's closing lines enumerate every state present, and its
reviews line splits the current runs a review applies to across the
four standings. A failed verdict names its source the same way: a
**machine fail** is the checkers' verdict; a **person fail** (issue
#849) is a person's outstanding note on a passed run, standing as her
fail verdict on that run — in the Failed band, the Reviewed pool, and
the failed count, with the person as its source — while the run state
itself stays pass, so the run-state accounting still sums to the case
total.

The same report names judge identities that fewer than two cases
exercise (issue #1081). An identity is the hash of the verdict code
(`judgeid`). A skipped case does not count: it does not run the judge.
A judge that one case exercises, or none, is a line in the report, with
its identity, so retiring or skipping that case cannot leave the judge
shipping unrun with nothing to show it.

The ledger's peaks have a landing step, too: `dd smoke --vram` prints, per
workflow, what the catalog says (`vram_mib`, or the estimate while nothing is
measured) next to what this machine's smoke runs measured, and flags where
they differ. The catalog is the one place a peak lives, so a difference is a
candidate one-line edit there — the report itself never writes it.

## Kept outputs

A verdict is only as checkable as the output it was based on, and the scratch
game is rebuilt by the next sweep — so each run's judged outputs are copied
out of the scratch game into a kept store beside the ledger:

```
smoke-artifacts/<case>/latest/          the most recent run's outputs
smoke-artifacts/<case>/failing/         the most recent failing run's outputs
smoke-artifacts/<case>/inputs/          the most recent run's inputs
smoke-artifacts/<case>/failing-inputs/  the most recent failing run's inputs
```

The retention rule is deliberately small — a case keeps at most two runs:

- `latest` is replaced by every run that produced output.
- `failing` is replaced by a failing run, and removed when a pass
  supersedes it. An unjudged run neither supersedes nor is kept as one:
  the failing outputs stay until a pass says the rigging works again.
- A run that produced nothing (it crashed before making anything) replaces
  nothing.

A review case's output is the model's answer, kept as a text file. Ledger
entries reference the kept files by paths relative to the ledger's home, so
older readers are unaffected — the references are additive fields.

## What it was given

An output can only be judged against what the model was sent, and for
most cases that includes media: the card an edit rewrote, the guide a
redraw had to follow, the views a mesh was built from, the materials a
Wang blend joined. So each run also records its inputs in its ledger
entry (`inputs`, with `fail_inputs` kept for the failing run under the
same rule as the failing outputs): copies of the very files it consumed,
each with its `role` — the plain words for what the file was to the run
("The test card", "The guide it had to follow", "The first frame"). For
workflow cases the inputs are the fixture files the case's definition
feeds, captured as the run is set up; for action cases they are what the
case's setup jobs made and fed forward (the tile pictures a Wang run
blends, the still a body is built from). The copies matter: the fixtures
live in the sweep's scratch area and an action's pictures in its scratch
game, so a reference to the original would show whatever a later sweep
rebuilt, not what this run ate. A case that is fed no media (a still, a
sound) records an empty list — a recorded fact, distinct from an entry
with no `inputs` field at all, which predates input recording and says
nothing: the Smoke page words that plainly ("The reference media wasn't
recorded for this run") and never reconstructs an input from the case
definition, whose fixtures may have changed since.

## What was asked

A kept output can only be judged against the request that produced it, so
each run also records the request in its ledger entry (`request`, with
`fail_request` kept for the failing run under the same rule as the failing
outputs): the prompt and negative prompt **verbatim as sent**, plus the
seed, size, workflow and model files, and the other settings that reached
the workflow. For workflow cases the record comes from the run driver's
plan — what compose() actually composed — and for action cases from the
handler's own record of what it sent (the composed prompt, not the recipe
text it was derived from; setup jobs' requests ride along). A review
case's request is its question. Runs that send no text prompt (a mesh
build, a seamless Wang) record their action and arguments instead — that
is what was asked, for those.

Nothing is reconstructed after the fact: the record is captured at send
time or not at all. Entries recorded before this landed carry no request,
and the Smoke page says so plainly next to their outputs — it never
guesses a prompt from the workflow file, whose text may have changed
since. Those entries are the ones coverage flags for a redo (above).

## The studio page

The studio's **Smoke** page (in the console row next to Build, Coverage and
Verify) shows the same ledger as a page: coverage at a glance, then every
workflow and action case with its state, its last run (when, by whom, on
which machine, how long, the peak card memory), its measurements and
problems in plain words, what the run does not prove — and the kept outputs
themselves. Pictures are shown in the page, meshes open in the 3D viewer,
sound and video play in place, a review answer can be read, and anything
else downloads. A kept file that has been removed by hand shows as a note,
not a broken picture.

Beside each run's outputs sits **What was asked**: a fold, closed by
default, holding the recorded request — the prompt (and negative) and the
seed, size, setup and settings behind it. It stays folded until someone
opens it; no part of the prompt shows in a summary line. The failing run
keeps its own fold. A run with no recorded request gets a plain line
saying the prompt wasn't recorded for it, and the case wears the
"prompt not recorded — redo queued" badge until its redo lands.

And beside the outputs sit the run's **inputs** — "What it was given":
the recorded reference media, each under its role, at a size where the
input and the output can be compared by eye. In a comparison group
(same ask, several models) the inputs are the group's own — every member
was fed the same media — so they show once, at the group, not once per
model. The failing run keeps its inputs beside its outputs the same way.

The page is a viewer: runs still start from `dd smoke` (or the background
watcher), because a run needs the card to itself in a way a page visit
should not have to arrange. Practice mode never reads the machine's real
ledger — its Smoke page lists the cases with nothing run.

The same ledger also annotates the Build page's model picker: each setup
carries a smoke badge (passed, with when; failed; stale; never run; ran,
unjudged; interrupted; timed out; skipped — and "No smoke case" for a setup whose
workflow is not saved yet). The badge is read from the ledger every time
the picker loads; nothing about testing is stored on the setup or in the
catalog, so the ledger stays the one record and the picker is never out
of date with it.

## Notes and flags: what a person saw

The checkers judge what they know how to measure. A person looking at a
kept output can see a result is wrong that every checker passed — so each
case on the Smoke page takes notes: free-text comments, and a flag,
"flagged for a look", for a result that needs human attention. Flagged
cases carry a badge on their row, and the page's header counts the flags.

Notes are human judgment, so they never go in the ledger (the ledger is
machine proof, and stays machine-written). They live in their own file
beside it — `smoke-notes.json` next to `smoke.json`, one document in the
ledger's own style. Each note records the run it was made on (its time,
fingerprint and verdict), so a flag stays attached to that run when the
case runs again: a later pass does not quietly clear an objection. A note
leaves only when its author edits or removes it. Notes are signed with
the host file's `[me]` name when one is set, and unsigned when it is not.

A note is closed out deliberately, by resolving it: whoever addressed
what it pointed at marks it done and records a resolution — who, when,
and a short account of what was done (the fix, or the verdict that it is
answered and why). The account is required; a note cannot be marked done
without one. A resolved note stops counting as flagged everywhere and
stays on its entry as history, resolution showing; nothing is deleted,
and no later run can un-resolve it.

A worded note on a result the checkers passed is the person's verdict
on that run — a **person fail**: the case stands in the Failed band and
the Reviewed pool, and coverage's failed figure counts it with the
person named as the source, while the run's state stays `pass` (the
ledger is the machine's record, and a person's judgement rides beside
it, never inside it). The verdict is the words, flagged or not — the
notes a person had already written as plain comments count the same —
and a flag by itself still only asks for another look, never fails
anything. The verdict speaks for the run the note was written on, like
every verdict record in the store: a fresh run is judged on its own
merits, and the note rides forward only as what it also is — a flag,
if it was flagged — asking for a look at the new evidence. Resolving
the note lifts the verdict and the case's machine standing is all
that remains. On a passed case the page's note form carries no flag
tick for this reason: adding the note is the act.

Agents read the flags where they already read coverage: `dd smoke
--coverage` marks flagged rows and counts them, and the MCP
`smoke_coverage` tool carries each row's notes and flagged count.
Resolving is the one write: agents use the MCP `smoke_note_resolve`
tool (it needs `--write`), and a person resolves from the page. Practice
mode's notes are kept in memory only and never reach the real file.

One more author writes flags: the VL review follow-up below signs its
flags "VL review", so a coverage count can say how many flags are a
person's and how many are the review model's.

## The VL review: a model's second opinion

The checkers measure; they cannot say whether a picture actually did
the work it was asked to do. That is the gap a person's flags kept
finding on passing results — a melted edit card, a texture that is not
a tile. So generation has a follow-up step: the review model (the
catalog's review workflow, asked through the review driver's own path)
is sent a case's kept pictures, plus the reference media the run was
given, and asked — in a fixed prompt — what the test was (a plain-words
scenario from the case definition), what prompt was sent (the run's
recorded request, verbatim), and three Yes/No questions: did the test
perform the requested work, does the result look correct, is the image
clear of generation errors and evidence of model failure? A No needs
an explanation. The review workflow takes one picture per ask, so a
run's results and references are composed into one numbered contact
sheet — the prompt's attachment numbers are the sheet's panels,
results first, and a caption band under each panel says what it is
(RESULT, or REFERENCE and what of): without the captions a reviewing
model can mistake the reference for the result and judge the wrong
picture, which is exactly what the first live proof did.

The review is a layer over the verdict, never a replacement: the entry
keeps the checkers' verdict and gains a `review` record — the three
answers, the explanation, the reviewing workflow and model, the time,
and the fingerprint of the run it judged, so a re-run makes the review
stale with everything else. A reply with no readable three answers is
recorded as `unparseable` — the review failed to judge — not as a
pass — with one exception: a reply that opens with a bare overall
"No." is a failed review on its face (a flag needs any No, and an
overall No is one), recorded as a fail with the answers left unread
rather than invented; a bare overall Yes is not taken as a pass.
Any No adds a flagged note to the case, authored "VL review",
carrying the answers and the explanation: it lands in the same triage
flow as a person's flag and leaves the same way. One flag per failed
review; a re-review after a re-run is a new run and may flag again.
The Smoke page shows the outcome as a badge on the row, with the
answers and explanation in a fold on the entry.

Reviews cost card time, so they are the lowest-priority owed work: a
case is owed a review when its freshest run is fresh, judged, has its
prompt on record and kept the result its judge produced — and carries
no review of that run. Only the review case's own text answer is
skipped, plainly — and so are the programmatic picture operations,
which are not generation results: their checkers judge exactly,
against exact expectations. The denoise workflow is not one of those
— its output is a model's rendering of the card, so it is reviewed
like the other picture workflows. In the watch, reviews
run only when no generation is owed, under the same idle gate and
yield. A manual `dd smoke` reviews what it just generated;
`--no-review` skips that (the reviews stay owed), and `dd smoke
--review` runs only the review step, over everything owed one or the
named cases; `--review --force` re-reviews results that already carry
a review — the re-ask after the review step's own sheet or words
change. A flagged review makes the command exit 1, like a failed
case.

### Meshes, video and audio

The review model sees pictures and only pictures, so a result in
another medium is reviewed through a picture the step makes of it
(the smoke media module) — the sheet's result panels, captioned as what
they are, under a scenario that says what the picture shows:

- **A mesh** is drawn in plain grey clay from five sides — front,
  left, right, back and above — flat-shaded from its own geometry,
  every view in one shared frame (one centre, one scale). The
  review can judge the body's shape against the reference: one
  coherent body, the right form and proportions, nothing missing,
  extra or melted. Clay has no colour, texture or fine surface, so
  those stay unproven, and the case's `notProven` says so.
- **A video** is sampled by difference: frames are pulled across the
  clip, each compared against the last kept frame, and
  near-duplicates — frames showing nothing new — are dropped; the
  survivors are thinned evenly to at most six, so the set spans the
  movement instead of clustering on a still stretch. The review can
  judge what those frames show (the subject performing the asked
  motion, whole and centred, no melted or blank frames); the motion
  between sampled moments — smoothness, timing — and any sound stay
  unproven. Sampling needs ffmpeg, the clip tools' optional program:
  without it the review records itself as one that could not run and
  the case stays owed. The shipped review graph takes one still, so
  feeding it a clip natively is not a route the current workflow
  offers; a native video review would need a video-capable graph and
  a live proof, and is recorded as owed work, not claimed here.
- **A sound** is drawn as one picture: its waveform (loudness over
  time) over its spectrogram (pitch content over time, low pitches
  at the bottom, levels absolute so silence draws white). The review
  can catch gross faults — silence, a waveform pinned to its rails
  (clipping), a stub. It cannot listen, so whether the sound matches
  what was asked, or sounds any good, stays unproven: the audio
  cases' machine verdict remains `unjudged` by design, and the
  review is a second pair of eyes over the drawing, not a hearing.
