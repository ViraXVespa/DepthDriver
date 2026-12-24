# DepthDriver Studio — the rebuild design

Status: current plan — the complete design for the from-scratch studio UI rebuild, ordered by
Vira 2026-12-08 04:05 CST and synthesised from the four UX best-practices audits
of the same night (clusters A: core loop, B: Smoke/Verify, C: Build/config,
D: chrome/visual system). The backend and its API contracts stay; everything the
user sees is designed here as if the old UI does not exist.

**How to read this document.** Sections 2–6 are the system: palette, semantics,
vocabulary, navigation, components. Section 7 specifies every screen. Section 8
is the responsive system. Section 9 is the failings register — every "Lessons
from our failings" rule from the four audits, with how this design honours it.
Section 10 is the extension rules, the part that keeps the new UI from becoming
the old one. Section 11 records where the audits conflicted and how the conflict
was resolved. Section 12 slices the build. Section 13 is the verification
standard every slice is checked against.

**The user, always:** a solo game developer steering AI generation from her
phone, in short glances, sometimes half-asleep — and, on desktop, the same
person at a desk with room to spread out. Every screen must answer its question
in two seconds, state nothing untrue, and put the next decision where the thumb
(or cursor) already is.

---

## 1. The design at a glance

The new studio is called, as a design, **the Forge** — a night workshop where
things are made, judged, and sent to the game. Its headline decisions:

- **A chosen palette, not an accreted one.** Deep plum-black surfaces, warm
  ember-gold as the maker's mark, jewel-tone meaning colours. Dark, cinematic,
  warm — a place that looks like making something. (§2)
- **Colour is meaning, never decoration.** One semantics table assigns every
  state its word and colour; components name a meaning and receive the colour.
  Brand gold never colours a state; a state colour never colours an action.
  (§3)
- **One vocabulary.** Fifteen canonical state words, used identically in
  badges, toasts, notifications, and summaries. Screens reference states; they
  do not name them. (§4)
- **A navigation model with a complete map.** Three primary destinations in the
  bar (Home, Build, Smoke); a menu that lists *every* destination with the
  current place marked; back only inside drill-downs; a header composed as one
  fixed inventory with a written collapse order, so the title never starves
  again. (§5)
- **Every page has one population and one accounting.** Counts live on the
  controls that act on them. A fact appears once, in the place it is used, or
  it does not appear. (§§6–7)
- **The default view is the work, not the catalogue.** Home is an inbox;
  Smoke lands on the review queue; Build lists the plan instead of describing
  it. (§7)
- **Two form factors, both designed.** Phone is the glance instrument; desktop
  is the workbench — same facts, same words, layouts drawn separately for
  each, shifting at stated breakpoints. (§8)
- **Extension is designed, not improvised.** A new screen, state, count, or
  component joins by rules written in §10 — the accretion failure mode is the
  enemy this design is built against.

---

## 2. The visual system

### 2.1 The palette — "Ember Forge"

The old scheme (flat charcoal, one gold) was never chosen; it accumulated.
This one is chosen, for stated reasons:

- **The studio is used at night, in a dark room, to judge pictures.** The
  background must be near-black so generated art carries the colour in the
  room — but pure grey-black is dead. The base is a **deep plum-black**
  (#131020): warm-dark, faintly violet, so skin tones, firelight, and the
  game's own art sit naturally on it, and long night sessions don't read as
  staring into a terminal.
- **Gold is the maker's mark.** Ember gold (#eec04f, gradient to #dd8f2a on
  the primary action only) is the colour of the forge: the one thing on a
  screen that *makes* something wears it. It is warm against the plum dark,
  it photographs beautifully in screenshots and the public demo, and — held
  to §3's discipline — it finally means exactly one thing: *the action that
  moves the work forward, and where you are.*
- **Meaning colours are jewel tones, tuned as a family.** Green, orange, red,
  and blue are all drawn at the same saturation and lightness register as the
  gold, so a screen full of states reads as one composed picture, not a
  traffic light that wandered in. Warn is a true **orange** (#f07f2e), a full
  hue-step from brand gold — the old gold/amber collision is designed out at
  the palette level, not patched per badge.
- **Depth comes from light, not borders.** Panels are lit from above by a
  whisper of gradient (panel top 4% lighter than its base), the primary
  action carries a soft ember glow, live elements (a running job, the server
  ticker's working dot) pulse gently. Everything else is flat and calm. The
  wow is in restraint plus two or three moments of light — not in noise.

| Token | Value | Job |
|---|---|---|
| `--bg` | #131020 | App background (with a faint radial ember glow top-centre, 3% gold, desktop only) |
| `--panel` | #1f1a2e | Card / raised surface (top-lit gradient to #241e35) |
| `--panel-2` | #2a2340 | Surface on a surface: rows in cards, wells, tracks |
| `--line` | #3c3355 | Borders, dividers, bar tracks |
| `--ink` | #f4f0fa | Primary text |
| `--ink-2` | #ada4c4 | Secondary text, labels |
| `--ink-3` | #726a8c | Disabled, placeholder, timestamps |
| `--brand` | #eec04f | The primary action; the current-place marker; links. **Not a state.** |
| `--brand-deep` | #dd8f2a | The primary action's gradient foot / pressed state |
| `--ok` | #45c87c | Passed, approved, done-and-good |
| `--warn` | #f07f2e | Needs a look, needs your OK, out of date — the caution family |
| `--fail` | #ef6157 | Failed, rejected, broken, destructive |
| `--fail-deep` | #3a1716 | The fail family's deep ground: an error well a message stands in |
| `--run` | #6ea9ec | In progress right now: running, queued |
| `--unknown` | #8d86a6 | Unknown, couldn't judge, not run yet — always paired with its word |

Rules: hex values appear **only** in this table and in the token file it
generates. A component names a meaning and receives the colour (§3). Filled
(solid) state colour is reserved for the single most important state element
on a screen; states otherwise wear the tint form (colour at ~16% background +
coloured word), so a screenful of badges reads calm. The primary action is
the only filled brand element in its screen region.

### 2.2 Type

System-ui stack (the phone's own font, fast and native-feeling), five steps,
no others:

| Step | Size / weight | Use |
|---|---|---|
| Display | 24 / 750 | A screen's verdict line (one per screen, where a screen has one) |
| Title | 17 / 700 | Header title, card headings |
| Body | 15 / 400 | Default text, rows, buttons |
| Small | 13 / 400 | Secondary lines, metadata, provenance |
| Micro | 11.5 / 600, uppercase, +.05em | Badges, state words, eyebrows — nowhere else |

Line-height 1.35 body, 1.15 headings. Counts use tabular figures where the
platform offers them. Words are sentence case everywhere except Micro.

### 2.3 Spacing, shape, motion

- Spacing scale: 4 / 8 / 12 / 16 / 24 / 32. No other values.
- Screen padding: 12 phone, 24 desktop.
- Radii: card 14, control 10, badge 6, sheet 18 (top corners).
- Elevation: three shadows — card (soft, close), raised, sheet (deep, wide).
- Motion: 120 ms state change, 200 ms screen enter, 380 ms sheets; one
  ease-out curve; `prefers-reduced-motion` collapses all to ~0. Live elements
  animate only while their state is live. The combined bar's segments ease
  when counts change — the one piece of ambient motion in the system, because
  it is the app's heartbeat made visible.
- Layout tokens: `--tap: 44px` (a floor, not a suggestion — every interactive
  element, chrome included), `--header-h: 56px`, `--banner-h: 30px`,
  `--tabbar-h: 62px` (+ safe-area), `--rail-w: 232px`. All chrome geometry
  derives from these tokens; no component hard-codes another's dimensions.

---

## 3. Colour semantics — the single table

Every state in the app renders from this table (cluster D §3.3, adopted whole,
with the fit rows added under §11's resolution). A state not in the table does
not ship. A component rendering a state looks the state up; it never picks a
colour. Tint form unless stated.

| State | Canonical word | Colour | Appears as |
|---|---|---|---|
| Passed / approved / done-and-good | Passed · Approved · Done | `--ok` | badges, ticks, bar segments |
| Failed / rejected | Failed · Rejected | `--fail` | badges, bar segments |
| A job that ran and failed its checks | Did not pass | `--fail` | job badge, toast, notification — same words everywhere |
| Running | Running | `--run` | badges, jobs indicator ring, bar fill while live |
| Queued | Queued | `--run` at 60% + dashed edge | badges |
| Waiting for the user | Needs your OK | `--warn` | badges, jobs indicator dot, Home count |
| Needs a look (flagged, doubted) | Needs a look | `--warn` | badges, notes, bar segments |
| A result whose inputs changed | Out of date | `--warn` | result badges, bar segments |
| Not run yet / couldn't judge / unknown | Not run yet · Couldn't judge · Unknown | `--unknown` | badges, ticker — always with its word |
| Stopped by the user | Cancelled | `--unknown` | job badge (not a failure) |
| Stopped by error | Stopped | `--fail` | job badge |
| Practice / simulated | Practice | `--warn` tint | the banner (chrome); in-content chips per §7 |
| Server not connected | Not connected | `--fail` dot + words | ticker |
| Server state unreadable | Unknown (+ age of last good read) | `--unknown` | ticker |

**Fit** (Model setups, §7.8) is a property, not a case state, and renders in
words with its consequence: *Fits* — neutral ink, no colour (it is the norm);
*Tight — runs, some work moves to the CPU* — `--warn` word; *Doesn't fit* —
`--fail` word. A fit claim with no measured size behind it is not rendered
(§7.8's Measure rule).

**The aggregate bar pattern** — the system's one way of showing "how is the
whole set doing," generalising Vira's combined bar (2026-12-08 04:01): one
track, one denominator, segments in table order — `--ok` passed, `--warn`
needs a look / out of date, `--fail` failed — the uncompleted remainder as the
empty track, and the counts stated **once**, in words or on the legend chips
beside it, never inside the bar and never restated in a headline above it.
Two bars for one set, segments on different denominators, or a lone fill
echoing its own number are prohibited everywhere in the app.

---

## 4. Canonical state vocabulary

One word per state, identical in badges, toasts, notifications, job lists,
and spoken summaries:

**Waiting · Running · Done · Did not pass · Stopped · Cancelled ·
Needs your OK · Needs a look · Out of date · Not run yet · Couldn't judge ·
Passed · Failed · Approved · Rejected**

A screen may add a noun ("Make pictures: Did not pass") but never change the
state word. System bookkeeping (interrupted, prompt-not-recorded, ran under
an older shape) is **not** vocabulary: it appears, when it matters, as a note
inside the record it belongs to — never as a badge, never in a count. A new
state enters this list first, with its word, colour (§3), and the decisions
it changes, or it does not ship (§10, rule E2).

---

## 5. Navigation model and the header

### 5.1 Two tiers, one complete map

- **Primary bar** — exactly the daily loop: **Home, Build, Smoke**, each an
  icon + its word. Phone: bottom bar. Desktop: left rail (§8). The current
  destination is marked with brand colour + a marker bar, and stays lit on
  every drill-down inside it (a subject, step, picture, or job keeps its
  section lit; a job's section is the section it was opened from, named in
  its eyebrow).
- **The menu** (☰, top-left) lists **every** destination — the three
  primaries first, carrying the same current-place marking, then Verify,
  Coverage, Benchmarks, Model setups, Jobs, Feedback — each row 48 px, word
  + a one-line plain description for the non-obvious ones ("Model setups —
  which model makes what"). From any screen, one tap shows the whole app
  with "you are here" marked. The backdrop dims like a sheet's; Escape,
  backdrop, selection, and navigation all close it.
- **Back** exists only inside a section's drill-down (subject → step →
  picture → job) and goes to the parent the user came through, named by the
  header eyebrow. Section landings have no back button; the bar and the menu
  are how you leave a section.

### 5.2 The header — a fixed inventory, composed once

Left → right, each element with one job, nothing else admitted (§10, rule E5):

1. **☰ menu button** (44 px). Opens the complete map.
2. **Back** (44 px, drill-downs only). Returns to the named parent.
3. **Title block** — an eyebrow (Micro, `--ink-2`: the parent context — the
   game name on sections; "Sim Slime › Body" inside a subject) over the
   title (Title step). The title is guaranteed **≥ 40% of header width**.
4. **Activity cluster** (right), in priority order:
   - **Jobs indicator** — present only while jobs are active or a finished
     job is unacknowledged. Running: a `--run` ring with the active count,
     or one job's percent. Finished-unacknowledged: a `--warn` dot with the
     count of jobs waiting for the user's verdict, persistent until she
     looks. (This replaces both the old vanishing pill and the red Home-tab
     count.)
   - **Server ticker** — dot + up to three words: Idle / Working · *what* /
     N waiting / Not connected / Unknown (+ age). In practice mode the
     ticker is **absent** — the banner owns that fact. A failed read renders
     "Server unknown" in `--unknown` with the last good read's age — never
     silence, never stale words worn as fresh. The ticker is a **popout
     expander** (Vira, 2026-12-08, issue #581): tapping it opens the detail
     behind its words — what the server is doing now, how much is waiting
     on it, when it was last read — and tapping again, tapping elsewhere,
     navigating, or Escape closes it. The words remain the ticker; the
     popout is depth on demand, not a second status. The popout
     carries facts the ticker's words cannot (issue #654): the
     named work with how long it has been running, what waits
     behind it on the server and in the studio's own job queue,
     and what ran last and how it came out — never the ticker's
     own words restated ("Doing now: Working" is not information).
   - **🐛 bug button** (44 px). Report from anywhere, location prefilled.

**Collapse rule** (tested at 360 px and 412 px with every element present):
when space runs out, elements shed in this order — ticker words → dot only;
jobs percent → count only; eyebrow → hidden. The menu button, the bug
button, and the title's 40% floor never shed.

**The practice banner** — one slim bar, `--warn`-tinted (caution is the
caution colour), words "Practice mode — nothing here is real." It is the
only practice statement in the chrome; a screen may add at most one
in-content statement, in its verdict position, and only where the screen's
own results are simulated (Smoke, Benchmarks).

**The PIN gate** renders no chrome at all: no header, no menu, no ticker, no
bug button. A gate screen's only job is to be a gate.

### 5.3 Toasts — three voices

One toast at a time (a second replaces the first), words always canonical:

- **Done** — ink on panel, `--ok` edge. Times out.
- **Needs attention** — `--warn` edge. Times out slowly.
- **Failed** — `--fail` edge, **persists until dismissed or the screen
  changes**. A failure never looks like a confirmation and never vanishes
  on a timer.

Feedback appears where the tap happened (§7.3's in-place rule is the
screen-level expression of this); toasts are for outcomes of work the user
has already left, not for form refusals.

---

## 6. Component vocabulary

Anything not in this list does not get built. A new component enters the
list with its rule first (§10, rule E4).

- **Button** — one primary (brand gradient fill, ember glow) per screen
  region, for the action the user most likely wants; secondary (panel fill)
  for the rest; `danger-quiet` for destructive (text in `--fail`, no fill;
  arms to a filled confirm on first tap). Min height `--tap`. Always a verb
  phrase. A button whose meaning changes changes its words (§7.3).
- **Chip** — a toggle or filter the user taps (picker choices, filter rows).
  Selected = brand fill. Chips never display state; a chip you cannot tap
  does not exist.
- **Badge** — a state display, never tappable, always the canonical word +
  its §3 colour, Micro step. If it looks tappable it is wrong.
- **Count badge** — a number attached to a nav item or button; wears the
  colour of what it counts (Needs-your-OK counts wear `--warn`; failures
  wear `--fail`; a routine count wears `--panel-2` with ink text). Red is
  never a default.
- **Bar** — progress of one thing (a job, an upload): track `--line`, fill
  `--run` while running, `--ok` when done, its numbers in words within one
  line. The aggregate variant is §3's pattern — the only other bar.
- **Verdict line** — a screen's one-sentence answer to its question,
  Display step, computed from the screen's single population (§7). Where a
  screen has one, nothing else on the screen restates any part of it.
- **Fold** — one chevron system (right = shut, down = open), the whole
  summary row tappable ≥ 44 px, and the summary always carries the fact that
  decides whether to open it (a count, a state, a name). A fold whose
  summary says only "Details" is prohibited.
- **Sheet** — bottom sheet (phone) / centred dialog (desktop) for decisions
  and short forms: report, choose, ask, the words-and-settings panel (§7.6).
  One anatomy everywhere: title, context line, body, actions; one primary
  action; dims the page; closes on backdrop / Escape / its own buttons.
- **Toast** — §5.3.
- **Menu** — §5.1. One menu in the app.
- **Card / Row** — card = a grouped thing; row = a tappable line to a thing.
  Rows that are not tappable do not wear the row style. A row's label names
  its destination honestly; if tapping starts a flow, the label says so.
- **Comparison grid** — one card per shared ask; a grid of cells, one per
  maker, each cell the member itself (output, name, verdict edge + word,
  run facts); tapping a cell expands that cell in place into the full
  record. There is no second representation of a member anywhere (§7.10).
- **Comparison table** — one row per measured thing, shared columns, the
  current pick marked, sortable by the deciding columns (§7.10). Admitted
  to the vocabulary by this design under rule E4: its rule is that a
  result that cannot be placed beside its rivals is not yet information.
- **Eyebrow** — the Micro context line over a title. The only place small
  caps appear outside badges.


---

## 7. Screen by screen

Every spec states: the screen's one question, its layout at phone and desktop
widths, its hierarchy, its states with their exact words, and **fact
ownership** — where each fact lives, and therefore where it does not. The
general laws from §§3–6 apply to all of them and are not restated per screen.

### 7.1 Home — "what needs me, and what am I making?"

**Layout (phone):** one column, in this order, always:

1. **Attention list** — headed by its own total: "**4 things need you**"
   (Display step; absent entirely when zero, replaced by one line: "Nothing
   waiting."). Every row is one decision, in the owner's words: *Sim
   Character · Body — 2 pictures waiting* / *Sim NPC — 1 picture waiting* /
   *Sim Customization — 1 picture to file*. Rows are ordered by wait, oldest
   first. The Home tab's count badge is this list's length, computed from
   this list, wearing `--warn` — the same computation, the same number,
   nowhere else.
2. **Your work** — every in-progress subject, always, waiting or not,
   ordered by most recent activity. Each card: name, type, where it stands
   in words ("Body — 2 waiting", "Model — ready to run"), and its progress
   as a single quiet fraction ("3 of 9 steps"). A subject never leaves this
   list because it needs attention; the attention list is a view of the
   same facts, not a move. A card speaks only about its own subject —
   cross-subject effects are stated at the action that causes them (§7.3),
   never pinned on another subject's card.
3. **Start something new →** — one row, opening the type catalogue as its
   own screen (17 types, each with its count). Creation is a destination,
   not a third of Home.

**Desktop:** two columns — attention + a "continue" hero (the most recently
worked subject, its current step expanded as on §7.2) on the left; Your work
as a card grid on the right. Same order of importance, same words.

**States:** empty game (no subjects): the catalogue door becomes the
primary action, with one line of welcome. Nothing else changes shape —
sections appear in their reserved places as content arrives (cluster A,
rule 5).

**Fact ownership:** "what needs you" lives here and on the tab badge (same
computation). Subject progress lives on the card and on the subject page's
header line — computed once, worded once.

### 7.2 The subject page — "where does this stand, and what's next?"

**Layout (phone):** a pipeline, drawn once, always the same shape:

1. Header line: name, type, standing in one line — "Step 3 of 9 — Body,
   2 pictures waiting."
2. **The current step, expanded in place at the top** — its waiting
   pictures, its primary action — because nine times out of ten she came to
   do exactly that. There is no separate Continue button; the current step
   *is* the top of the page.
3. The full step list in stage groups (Idea / Shape / Make / Finish), each
   row one line: name + state word, and — the chain made visible — the
   step's own thumbnail: the picture the chain currently holds for it. Done
   steps collapse to that one line; a locked step says what unlocks it
   when tapped, and only then.
4. At the very bottom, small labelled doors: Art · Links · the record
   (folded). Below the work, never between the user and it.

**Desktop:** the step list becomes a horizontal pipeline across the top
(stage groups left→right, thumbnails on the nodes), the current step's
workbench below it full-width. Same content, drawn for the wide glance.

**States:** a step's state word is derived from the same data the page
renders — a step being filled in is "In progress" from the first keystroke
(§7.3), never lagging the screen's own contents.

### 7.3 Step pages — the workbench

**One template per kind of step, not one template for all.** Form steps,
gate steps, and generation steps share the skeleton below; a section that
is empty for a step's kind does not exist on that step's page.

**Layout (phone), always in this order:**

1. **Standing line** — one line: "Body — front picture approved; the 3D
   body can be built."
2. **The primary slot** — one full-width primary button, a verb, always the
   single most likely next act (Approve this step / Build the 3D body /
   Make pictures). The slot never holds a setting, a section header, or a
   status.
3. **What waits** — pictures needing OK, each a thumbnail with its view
   name, tapping into the judging queue (§7.5) at that picture.
4. **The step's fields** (form steps) — the fields, then — at the bottom,
   after them — the Approve button. A refusal marks each missing field in
   place, scrolls to the first, and the button's own line says what's
   missing ("Two things to fill in first"). Feedback lives where the tap
   happened; nothing floats, nothing follows her to another screen.
5. **The other actions** — a plain list of verbs. A blocked action states
   its blocker once, on its own row, and nowhere else on the page.
6. **Notes**, folded — only on steps where notes are the work.

**The confirm rule:** if approving has side effects, the first tap changes
the button into the warning itself — "This also changes Sim NPC and Sim
Customization — approve anyway?" — same slot, new words, one deliberate
second tap. An unchanged label never hides a two-step commit.

**Settings are settings:** automation like "check new pictures before they
reach me" is a labelled switch in a settings row, written as its current
state — never styled as the primary action, never a section header with a
checkbox.

**The game's measurements** (proportions) are a folded reference card —
"The game's measurements for bodies" — that opens when she asks, in every
state of the step; its openness never flips as a side effect of approving
something.

**No raw records.** There is no "Edit as text" anywhere in the loop. Every
field the user can change exists as a labelled control; anything else is
not on the page. Machine text (paths, JSON, `{}`, internal names) appears
nowhere in the user's path; a value with no plain-words rendering is not
shown.

**Marks leave the work list.** Action rows carry no per-row mark pills. A
broken action, once marked, shows its state — because it changes what she
should do — and the "did that work?" question is asked on the job's
completion (§7.13), where the answer is known. The boilerplate instructions
paragraph does not exist; instructions are written once, where a feature is
first used.

**Desktop:** two columns — the workbench (standing, primary, waiting,
actions) left; the step's fields / reference card right. The primary slot
stays first in reading order.

### 7.4 The run form — a pre-flight card

A sheet (§6) that states the whole commitment before its button:

- **What:** "2 front pictures of Sim Character" — count and product in one
  sentence, the count editable in place.
- **With what words:** the actual words in a quoted block, two lines with
  the rest behind "Show all"; "Change the words" opens the words panel
  (§7.6) *here*, and saving returns to this card with the scope stated as a
  choice: "For this run only / For this step from now on."
- **With what setup:** "Flux 2 Klein · 256 × 256" — model and size only,
  from the same record the run will use. No time segment stands on the
  card until a measured record of run durations exists to carry it
  (the Author's ruling on #493, 2026-12-08 21:53 CST; landed as #2318).
- **The button** completes the sentence and is the card's only primary:
  "Make 2 pictures."

Nothing is revealed after the run that was knowable before it. The screen's
title and its button never repeat each other.

### 7.5 The picture screen — the judging queue

The old screen's judging core was near-ideal and survives essentially
unchanged: the picture large and immediate, Approve / Reject / Regenerate
in one thumb row, "The checker missed this" as the plain-words escape
hatch. Around it, the rebuild changes the frame:

- **Judging is a queue.** It opens at the first waiting picture; Approve /
  Reject moves to the next; the position always reads ("2 of 3") with the
  remaining count visible. No navigation is needed to reach the next item.
- **Identity on the picture:** each picture arrives labelled with what it
  is — "Front — made just now" — on the surface, not in a fold.
- **Provenance in plain words, one line, on the surface:** "Made by Make
  pictures · Flux 2 Klein · words: the step's standard words · 4 min ago."
  Deeper detail (the exact words, the settings that differed) expands from
  that line, rendered as words. No state of this line renders a path or
  `{}`.
- **The side is the pipeline's claim:** the picture states the view it was
  made as ("Front"). Correction lives behind "Wrong side?" — present when
  needed, absent from the judgement path otherwise. The system states what
  it believes and offers correction; it does not ask the user to supply
  metadata it already has.
- **Nothing floats over a picture.** No notices about other subjects, ever.
- When the queue empties, it says one word — "Done" — once.

**Desktop:** the picture centred at full height, the queue as a filmstrip
down the right edge (thumbnails with view names and verdict edges), the
thumb row become a key row (Approve / Reject / Regenerate as full buttons
under the picture). Same queue, same order, same words.

### 7.6 Adjust — the words-and-settings panel

Not a screen: a **sheet** (§6) summoned wherever words matter — from the
pre-flight card (§7.4) and from a picture's provenance line ("words: … —
change them"). One panel, one scope line at its head, kept from the old
Adjust because it was right: "These settings apply to new pictures on Body
for Sim Character only."

- **One save model for the whole product:** the panel (and every form in
  the loop) saves as she types; the standing line reads "Saved," and the
  **What-changed summary** — the old Adjust's other good bone — is the
  receipt: "Nothing changed. The standard settings are used." No Save
  button exists anywhere in the loop. "Reset to standard" remains, plainly
  secondary.
- **Groups, in her vocabulary:** *The words* (describe / avoid) · *How much
  it may vary* (variation number, change amount) · *The picture* (size,
  detail passes). Creative intent and output geometry are never one fold.
- **No errands:** if the style lock is empty the panel says "No style
  lock" and nothing more. A form never sends the user to another page to
  complete it; missing prerequisites are stated, not assigned.
- Scope is stated at the moment of change (§7.4's for-this-run choice).

### 7.7 Build — "what needs doing?"

**Layout (phone):** the first element is the answer.

1. **Readiness line** (verdict line, one denominator): "36 of 36 setups
   unmarked · 4 actions missing recipes · nothing broken." Counts live
   here and nowhere else on the page — section headings never repeat them.
2. **What needs doing** — one list, worst first, every item present and
   tappable: broken things, missing recipes, unmarked setups (name +
   kind), each row going to the work itself. The unmarked setups are
   listed *here* — a planning surface shows the plan; a page may link
   onward for the work, never for the sight of the work.
3. **Sections exist only when non-empty.** A healthy area is silent. When
   everything is done, the page is the readiness line and "Nothing
   outstanding." — a short page is the reward state.
4. A missing-action row expands in place: what the action is, which step
   offers it, what its default recipe means, and the deepest available
   action (open the step; open the recipe). A row that can do nothing
   wears plain text, not a card.
5. One vocabulary end to end: the summary's words are the sections' words
   ("Not built" and "Missing workflows" are the same thing said once).

**Desktop:** the needs-doing list as a table-like grid (item, kind, state,
action) at full width; the readiness line becomes a summary strip.

### 7.8 Model setups — "what runs each kind of work, and is it safe here?"

**Layout (phone):**

1. **The PC in one line:** "This PC: 16 GB — all picks fit, 2 tight."
   Fit detail lives on the rows it describes, not in a card of essays.
2. **A kind index + search** — 14 kinds is a directory, not a scroll. The
   index is a chip row of kind names (jump, not filter); search appears
   by the same threshold rule as everywhere (§10, rule E6).
3. **Each kind is one collapsed row:** kind — picked setup's short name —
   fit word ("Pictures — Flux 2 Klein — Fits"). Expanding shows the
   candidates as a **radio list**: name, fit with its consequence ("Tight
   — runs, some work moves to the CPU"), and only the state that *differs
   from the norm*. The picked candidate is the checked radio; there is no
   separate "Picked:" line restating it.
4. **Background-uniform states are stated once, at the top** — "Nothing
   here is marked yet; marks live on Verify" — never chipped onto twenty
   rows. A state is printed where it differs, or where a decision turns
   on it.
5. **Unmeasured is an action or silence:** "Size not measured" is a
   "Measure" button or it is not shown. Never a dead label.
6. Style pack and LoRAs are kinds in the same list shape — a current pick,
   alternatives that look tappable because they are.

**Desktop:** kinds as a two-column card grid, each card the collapsed row
grown wider (pick + fit + top candidates visible); search pinned top.

### 7.9 Coverage — "which of the game's slots are filled?"

1. **First line is the state, in words:** "0 of 2 slots filled." No bar —
   a lone fill echoing its own number is prohibited (§3); with two or
   three slot states the words carry it, and at scale the §3 aggregate
   pattern (segments that mean something) is the only permitted visual.
2. **Furniture at scale only:** search and filters appear when the list
   earns them (more than a screenful of slots); a 2-slot game gets two
   rows, immediately.
3. **Each row answers the next-action question:** slot name, what the game
   needs it for in the game's words, its state (Empty / In progress —
   with the subject's name / Sent), and one primary action whose label
   matches what happens: "Start Gold coin" (→ the creation flow, arriving
   with the slot visibly attached) or "Open Sim Coin."
4. "What counts as done?" lives behind a one-line disclosure. The
   zero-slot state keeps its explanation (slots defined, config named) —
   explanation belongs where data is absent, not in front of data present.

**Desktop:** rows become a grid of slot cards with the same content.

### 7.10 Benchmarks — "which setup should I pick, measured how?"

1. **The page opens with the latest batch as a comparison table** (§6):
   one row per measured setup, columns for the few numbers that decide
   picks — speed, peak memory, accuracy / adherence — the current pick
   marked, sortable by the column she cares about. A result that cannot
   be placed beside its rivals is not yet information, so prose metric
   strings do not exist here.
2. **Provenance is one quiet line** under the table ("Batch of 2026-12-07
   · this PC · seeds fixed"), expandable for the rest. What a benchmark
   proves lives behind the same disclosure pattern as everywhere else —
   never in front of the data. Practice mode's statement sits in this
   line's position, once.
3. **Run is a sheet, not half the page:** task toggles, then setup
   selection starting from the smart default (the picked setup per kind +
   any named challenger), with one-tap sets — "Picks only" / "Unmarked" /
   "All". The exhaustive batch is one tap away, never the starting state.
4. **Exclusions are one folded line** — "11 setups can't be benchmarked
   (their results aren't single pictures)" — expandable, in plain words,
   out of the checklist. Every number carries its unit and its comparison
   basis on its row; no "(s)" placeholders; no fit verdicts against
   profiles the page hasn't introduced.

**Desktop:** the table takes the full width and gains its second-rank
columns (consistency, style accuracy); the Run sheet is unchanged.

### 7.11 Smoke — "is everything the game relies on proven on this PC, and what needs my eyes?"

**The header, in this order** (amended by Vira's notes of 2026-12-08,
issue #581 — the status and the fields are hers; the one-population
accounting below is unchanged in spirit and stricter in fact):

1. **One-glance status** — the run's state as one canonical word:
   **Running** (the watch's activity names the case it is on),
   **Waiting** (a live watch between cases), **Complete** (nothing is
   owed a run), or **Blocked** (work is owed and nothing can move it:
   no live watch, or one case holding the watch past the stuck
   threshold). It is derived from the watcher payload and the counts,
   never asserted, and it shapes the page: Blocked puts its remedy at
   the top of the body; the other states let the queue lead.
2. **Verdict line** (Display), computed from the single case population
   (every case: workflows, actions, territory — one set, named once):
   - All clear: "All clear — 85 of 85 cases passing."
   - Otherwise: "Not proven yet — 41 of 85 passing · 3 need your eyes ·
     41 still to run."
   Every clause is a count from the one partition (below), so the
   numbers add back to the total the first clause names. The
   passing clause is also the door to the passed cases (issue
   #655): tapping it selects Passed in the fields' selection and
   stands the browse view on them — the biggest, healthiest set
   on the page is reachable from the number that names it, not
   only from a chip behind the bar.
3. **One combined bar** — §3's aggregate pattern over that same
   population: one segment per category, the not-run-yet share
   included — a progress bar shows what is queued too. The bar
   carries no numbers. **Tapping the bar expands or hides the fields
   beneath it** (item 4), which are hidden by default: the top of the
   page is the status and the verdict; the accounting is one tap away.
4. **The fields** (hidden by default): the bar's legend and the page's
   only accounting. The colour buttons are **toggleable visibility
   categories** — Passed · Failed · Needs a look · Out of date · Not
   run yet · Skipped · Can't run — each with its §3 colour dot and its
   count, all counted from the same case set: the categories are one
   partition of the population, so their counts sum to the total with
   no overlaps. **Completed and Everything are not categories** — they
   are select/deselect actions over the categories (Completed selects
   the ones with a current result; Everything selects all), and their
   counts are their sets' sizes. (The older Completed/Queued chips
   overlapped the buckets — a failed case counted in both — and are
   gone as chips; Queued returns as a figure in the row, per the
   amendment below, and the watcher's owed set is the watcher's own
   count, carried by the status and the heartbeat, worded as owed a
   run.) Practice, in practice mode, is one
   clause in the verdict line ("Practice — nothing here ran on a PC")
   and nowhere else on the page. The **watcher heartbeat** (Small,
   muted, real mode only) stands in the fields: "Watcher: last case
   ran 12 min ago · 84 owed a run." If the watcher owes work and has not
   run in a long while, this line wears `--warn`. A dead watcher is
   visible on the page whose numbers depend on it — as Blocked, at the
   top.

**Body:** the default view is the **review queue** — cases needing eyes
(failed, needs a look, couldn't judge) first as one list, then out of
date. The browse arrangement (method groups, comparison groups) is one
selection away — a category toggle, or the Completed / Everything
actions in the fields — and is not the landing state: everything else
is its own view, not a band on this one (amended by issue #584, below).

**The review node** (amended by Vira's notes of 2026-12-08, issue
#582 — the queue above is the landing; this is where the queue is
worked; the shape corrected by her direction of 2026-12-09, issue
#650): review is not a separate page, and not a mode the page
swaps into — it is a **node in this page's composition**, standing
above the pools while the queue is non-empty, and absent when the
queue empties: its visibility is determined by whether anything
needs review, and there is no entering it or leaving it. Inside
the node, the one queue order (unskipped first, skipped at the
back) is worked two ways, switchable, with the last-used
arrangement remembered. The node is a **streamlined judging
surface**, not the record standing open: **one at a time** — the
standing case leads with its pictures, large (the given/made pair
in the item view's standing arrangement, §7.11's item view below),
its name and verdict state in one line, and the working controls
immediately to hand — the flag/comment box standing open, mark
reviewed, skip (to the bottom of the queue) — a verdict or a skip
advancing to the next case. The full record (the request, the VL
review, the notes history, the timing and settings, the failing
runs, what the run does not prove) is present but folded away
behind its fold, opened on demand; nothing beyond the judgement
stands open. **In groups**, cases gathered by method or by model:
the group's pictures stand in a glanceable grid (the members'
made pictures; the given shown once where the members share it),
one flag/comment applies to every member at once (each member
gets its own note in the store, naming the group — no group-only
state), and the whole group can be skipped or marked reviewed at
once; each member's own record stays behind its fold below. An
expandable browser inside the node lists the whole queue for
finding things — names, state, and, in the grouped arrangement,
the group structure itself: groups stand under their headings
with their member counts, members under their group — so any
item is one tap away. Which arrangement is the default is Vira's
open choice, held open on the issue until she has seen both; the
node opens one at a time meanwhile.

The node's own shape (Vira's direction of 2026-12-09, issue #698):
the node is **one singular node in one order** — the Reviewing
banner, then the working area (the standing case, or the groups),
then the Browse the queue row — and it is hidden whole when
nothing needs review; the working area stands *between* the
banner and the browser, never below a card that holds both. The
item view's settings (issue #583: the pair's arrangement, the
reference images, the same sizing) are **global toggles on the
Reviewing banner**, not controls inside each case's area; they
apply in both arrangements, and their choices remain the reader's
own, surviving a reload (issue #659). The **reference-images
toggle governs the media headings too**: off, it hides the given
media and every header that labels media ("What it was given",
"What it made", "The test card", and the group views'
equivalents), and the results stand alone, unlabelled. The given
and made areas are **not collapsible**: the given area's
visibility is the reference toggle alone, and the results are
never hideable — reviewing them is the entire point of the menu.
The standing ask (issue #691) is not a media heading: it stays in
the working area with the reference images off, since it labels
no media.

**Known issues** (Vira's direction of 2026-12-09, issue #622): a
queue case whose problem is already understood and filed does not
keep asking for eyes. From its record — in the node, one at a time
or inside its group — one or more GitHub issues attach to the case
(by number; the record carries who attached each, and when), and
with at least one attached the case can be **parked as a known
issue**: out of the active queue, into a Known issues pool on the
landing, and named in the verdict line ("· 2 known issues") — the
queue's split of the failed/needs-a-look categories is then eyes +
reviewed + known, still reconciling with the one partition, the
parked case still counting in its category. A group attach/park
lands as per-case records, like the other group acts. The park is
reversible two ways: un-parking returns the case to the queue with
its issues still attached, and detaching the last issue removes
the record whole. And it is not forever: the payload reads each
attached issue's state where the page data is built (from the host
file's `[github] repo`, when one is set), and a parked case with an
attached issue read as closed **resurfaces** into the queue — the
fix it was waiting on needs a fresh look. With no repo set, states
read unknown and nothing resurfaces on its own; the park then lifts
only by hand.

**Queued** (Vira's ruling of 2026-12-09, issue #604): the fields
carry a Queued figure again — "there should still be a Queued; it
should just actually show things that are waiting to be run."
Queued is the partition's still-to-run subset — Not run yet + Out
of date — counted from the one bucketing: not an eighth category
(the partition still sums to the total without it), not a toggle,
and never the watcher's whole owed set, whose re-runs of failed
cases are what made the old chip read the same number as Failed.
It stands in the fields' row at every count, zero included —
"Queued · 0" when nothing waits. The watcher's wider owed count
keeps its own wording ("owed a run") in the status and the
heartbeat, so no two numbers on the page share the name.

**Out of date waits for its run, not a review** (Vira's catch of
2026-12-09, issue #646 — her first review session opened on a
queue of nothing but out-of-date cases): a stale case does not
stand in the review queue, however its last run ended. Its
evidence is superseded — the watcher already owes it a fresh run —
so a verdict now would land on a run that no longer stands, and
the fresh run would need reviewing again anyway. In the one
bucketing, staleness is decided before any flag is read: a stale
case counts as Out of date (and in Queued, the still-to-run
figure), never as Needs a look, and it stands in none of the
queue's pools — the split of the failed/needs-a-look categories
stays eyes + reviewed + known (and dispositioned, below). Nothing
about the case is lost:
its flags and notes are keyed to the case and ride forward, its
review/skip/park records stay visible in its record as the
superseded run's history, and when the fresh run lands and still
needs eyes — a flag still outstanding, a review still failing —
the case enters the queue then, on evidence that is current.

**Dispositioned cases stand down** (Vira's question of 2026-12-09,
issue #695 — "if these are known things with open issues, why are
they still popping up in my review list?"): a case whose current
run already carries a verdict does not keep asking for eyes. The
burn-down and judging passes answer the queue's objections with
verdicts — a fault filed with its fix in flight, a fail judged on
its take, a measurement overturning the flag — and record each one
as the resolution on the flag the VL review raised against that
run; the queue now reads that record. A run is **dispositioned**
when the VL review's flag note for it (matched to the run by time
and fingerprint, the identity the review step itself uses) carries
a resolution no newer review supersedes, and no flagged note on
the case is still outstanding — anyone's outstanding flag, a
person's own open question above all, keeps the case in the queue
regardless. The store carries no machine-readable disposition
kind (a resolution is a free-text account; the burn-down's
category words live in its prose), so the resolution's presence
on that note is the signal: recording one at all requires the
account of what addressed the flag. The dispositioned case leaves
the queue for a **Dispositioned pool** on the landing, named in
the verdict line ("· 2 dispositioned") — the queue's split of the
failed/needs-a-look categories is then eyes + reviewed + known +
dispositioned, still reconciling with the one partition, the case
still counting in its category and standing in the browse view
with its disposition on its face and the account quoted in its
record: standing down is not hiding. The stand-down is a snapshot
of its run, like the review, the skip and the park: when the fix
lands the case re-runs, the fresh run carries no disposition, and
it enters the queue on its own merits. An unjudged-by-design case
whose review passed raised no flag, so no record can stand it
down — it waits for a person's review, as it always has.

**The item view** (amended by Vira's notes of 2026-12-08, issue
#583 — the record one case opens into, in the review mode and in a
row's fold alike): the run's bookkeeping — when it ran, who and
what machine ran it, how long it took, its peak card memory, and
the checkers' measures — stands behind one fold at the record's
end ("Timing, machine and measures"), never at the top and never
open by default; the verdict's own evidence (the problems, the
review) stays in the open. What the run was given and what it made
stand as a pair, in one of two arrangements — **side by side** or
**top and bottom** — switchable where the pair stands; the choice
is the item view's own, remembered across every item view until
changed. The reference pictures (what it was given) can be
switched off and back on from the same controls; while they are
off, no given section stands in the record. When two or more
pictures show, they are sized the same by default — one height,
each picture contained whole — with a switch to let each picture
take its natural size instead.

**The browse view** (amended by Vira's notes of 2026-12-08, issue
#584 — everything that is not the review queue, as its own view):
Everything Else is not a band on the landing. While a category
selection stands in the fields, the body is the browse view: a
browser for whatever the selection selects, under a head that names
the view and the selection it is browsing. It is **grouped by method
type** — the workflow kinds in the studio's one kind order, then
Studio actions, Territory cases and Op cases — the same method
grouping the review mode's By method arrangement reads; grouping by
method is a requirement in both views, not an optional extra. The
view is **glance-first**: a method group is one fold carrying its
counts; a case inside it is its face (name, verdict badges, when it
last ran) and, in a comparison grid, the first of what its last run
kept — the rest of a multi-output run is counted in small print, not
stacked in the grid. Everything beyond the glance — the whole of
what a run made, what it was given, the request, the review, the
notes — is the case's full record, behind its fold, opened on
demand; expanded detail is never the standing presentation.
A **find** stands in the browse view's head — Verify's pattern
(§7.12) carried to the page with the longer list: a labelled
control ("Find in the list") with its count on the control
itself, narrowing the catalogue by a case's name, method or
model as she types; while a find stands, the folds holding
matches say how many they hold and stand open on them. When the
selection is a **single category**, the method folds stand open
— the reader asked for one set to look over, and glance-first
means she can — while a many-category catalogue keeps its folds
shut past the first, so it stays a page of headings she can
scan.

- **Comparison groups are §6's grid:** one card per ask, the shared
  prompt/feed line once at the top, one cell per model — output at a size
  where outputs can be told apart, model name, verdict as the cell's
  colour edge + state word, small-print run facts (time, memory, when).
  Tapping a cell expands that cell in place into the full record: inputs
  given, output made, the recorded request, the VL review (questions,
  answers, reasoning — the old record layer was the strongest part of
  either review surface and carries in unchanged in substance), notes
  about that run with their resolve flow. A member whose inputs differ
  from the group's says so in its own expansion; the group never shows one
  member's inputs as everyone's.
- **Single cases** are one-line rows (verdict colour, name, state word,
  when) expanding in place to the same record. Flagging is one tap on the
  row ("Flag for a look"); words are optional and addable after — a flag
  is an act, not a form. A flag's words are offered only where a run
  exists.
- **Reader states only** (§4): Passed / Failed / Needs a look / Out of
  date / Not run yet / Skipped (its reason on its face) / Can't run (no
  workflow saved, not wired — with where to fix it). Bookkeeping is a note
  inside the record.
- **Model files are not on this page.** At most one line in the header
  area when changed files have staled cases ("2 model files changed —
  their cases read Out of date"), linking to Model setups.
- **Fresh state:** verdict line, empty bar, chips, heartbeat, collapsed
  categories — a short page that says the true thing once, not 85 rows
  announcing their own emptiness.

**A case's face, anywhere on the page** (issue #661): one badge —
the case's **current** state, the reader word for its category in
the one bucketing — and at most one qualifier, as words beside
the badge, where a second fact genuinely coexists with the state
(it is back because its tracked issue closed; the VL review on
the current run is why it needs a look; a person's flag is still
outstanding; the checks could not judge it). A face never stacks
the states a case has held: that it was flagged, reviewed, or
proven by the checks is the record's to say, and the record says
it. The same face names the case on a row, in a comparison cell,
in the queue browser, and in a group's pictures.

**Desktop:** the review queue and the catalogue sit side by side (queue
left, catalogue right) or the grid widens to 4–6 cells per row; the header
is identical in content, drawn on one line. (As built, issue #663:
while the review node stands it takes the left column and the
pools the right; in the browse view the comparison grids widen
to desk density.)

### 7.12 Verify — "let me clear what only a human can confirm"

**Header:**

1. **One line + its bar:** "128 of 396 marked" and a single-proportion bar
   (one population, one proportion — coherent, kept). The remainder is the
   bar's unfilled share; no third statement of it.
2. **Reports as a line, not a card:** "2 new reports →". Reporting itself
   lives behind the chrome's one bug button; Verify keeps no second door.
3. **The honest-limits line, visible, one sentence:** "A mark means it ran
   and looked right when someone ran it — it is not approval of the art."
   The full list stays one fold below it ("What these checks do not
   prove"). No instruction paragraph.

**Body:**

- **Search is a first-class control:** labelled ("Find in the list"), a
  clear button, its result count on the control itself ("23 of 396"),
  pinned above the list outside the redrawn region.
- **Groups** fold as the reader left them; each summary carries its
  progress: "Pictures · 3 of 8 marked" with the same single-proportion
  fill. A group with nothing left leaves the page (the list is
  pending-only — the page *is* the remaining work). After a mark, the next
  unmarked row is simply next; no re-finding.
- **Rows are deltas, not templates:** title; the one thing special about
  this item, if anything (the LoRA note, the hardware note) as the row's
  only prose; a link that takes you to run it ("Open a step that uses
  this" / "Open the setup"); then **It works** / **It's broken**. The
  generic instruction appears once — at the top of the first group — never
  per row. One "More" fold per row holds full description and specs
  together. Marking broken opens the capture sheet; the confirmation says
  where the mark landed ("On the Build list as Broken").
- **Waiting on hardware** stays last, folded, buttonless, plain about why.

**Desktop:** groups in two columns; search and the header line span both.

### 7.13 Jobs — "what is the machine doing for me?"

A menu destination; the menu's Jobs row stays marked while here. A job's
own screen lights no bar item — its eyebrow names its parent (the step it
came from, or "Jobs").

- **Job rows:** canonical badge (§3/§4) + what is running, in the action's
  own words, + stage words while running. Identity is never compressed
  away: two jobs are two rows with two names.
- **The job screen** hands over its pictures into the judging queue
  (§7.5), labelled, and when none are left unjudged says "Done" — once.
  "Did that work?" is asked **once, here, after the last picture of the
  run is judged** — the machinery-feedback question collected where it
  doesn't compete with the task (cluster A, rule 21). Its answers feed the
  same mark the Build list reads.
- **Actions ordered by likely intent:** back to the work (primary), Run
  again (secondary), Cancel (`danger-quiet` — quiet until armed).

### 7.14 Feedback — the report sheet

The bug button's sheet, kept in substance (it was right): location
prefilled ("Where you were: Sim Slime › Start"), a plain statement of
where reports go, one primary action. Its kind selection is chips (§6),
never the primary button's dress. Reports are read on Verify (§7.12) —
the one door in, the one place they're counted.


---

## 8. The responsive system — two designed form factors

The UI dynamically shifts between phone and desktop; neither is a stretch
of the other. The shift is designed at three breakpoints:

| Width | Form | What changes |
|---|---|---|
| < 700 px | **Phone** | Bottom primary bar; single column; sheets rise from the bottom; the header per §5.2 with its collapse rule |
| 700–999 px | **Tablet / large phone** | Single column widens (padding 24, content capped at 720 px, centred); comparison grids go 3-across; sheets become centred dialogs |
| ≥ 1000 px | **Desktop** | Left rail (all primary destinations + the menu's full list visible in the rail's lower section — the map is simply open); two-column layouts per §7; judging gains the filmstrip; dialogs centred |

Rules of the shift:

- **Same facts, same words, same order of importance** at every width.
  Only the drawing changes: columns, grid density, rail vs bar. A fact
  that exists at one width exists at all widths.
- **State survives the shift.** Rotating, resizing, or moving between
  devices mid-task keeps the reader's place — open folds, the judging
  queue's position, filter selections, drafts — the live-beat preservation
  the old UI learned, kept as a requirement.
- **The header composition is one system at all widths:** on desktop the
  rail takes navigation's weight, the header keeps title block + activity
  cluster with the same collapse order, and the title's floor becomes a
  measure (max 40ch) instead of a percentage.
- **Desktop is designed for the desk jobs:** comparing (grids widen,
  tables gain columns), clearing Verify (two-column groups), and watching
  work (Jobs + Smoke queue side by side). Phone is designed for the
  glance and the judgement. Neither pretends to be the other.

---

## 9. The failings register

Every "Lessons from our failings" rule from the four audits, listed with
the mechanism in this design that honours it. (A = core loop, B =
Smoke/Verify, C = Build/config, D = chrome/system; numbering follows each
report's own list.)

**Cluster A — core loop**

- **A1. Design-by-issue-text.** Changes specified as the experience they
  must produce; §13 makes the walked loop, read aloud, part of every
  change's verification.
- **A2. One template, every job.** §7.3: one skeleton, sections existing
  only for the step kinds that have them; uniformity earned per element.
- **A3. Furniture repeated until noise.** §6/§7: an element that says the
  same thing everywhere says it once, where it is acted on (marks asked on
  the job, §7.13; instructions once, §7.12).
- **A4. States that lag, split, or sum differently.** §4 + §7.1: one
  computation per fact; a list's total is that list's own sum; two
  accountings → one is deleted (§10, E3).
- **A5. Warnings without a home.** §7.3: a warning exists only attached to
  the action it guards, with its remedy in the same glance — the confirm
  *is* the button's new words.
- **A6. Confirmations that don't change their words.** §6 Button rule +
  §7.3 confirm rule.
- **A7. Machine text at the seams.** §7.3/§7.5: no paths, JSON, or `{}`
  anywhere in the user's path; a value with no plain-words rendering is
  not rendered.
- **A8. Local patches on a shared template.** §10/E7: a fix that
  contradicts the template changes the template; a template is re-audited
  whole when any of its screens is found lying.
- **A9. Verification by fidelity, not by use.** §13: the walk is part of
  the change, not a later audit.

**Cluster B — Smoke / Verify**

- **B1. Design-by-issue-text (the red bar built as asked).** §10/E7 +
  §13: whoever builds owns the whole surface and pushes back on the
  literal ask when the whole suffers.
- **B2. Removal by literal reading.** §13's glance questions: a complaint
  names a symptom; the fix addresses the tangle, then re-reads the whole
  surface.
- **B3. Counts accreted, never reconciled.** §7.11: one population; chip
  counts and the bar derive from the same set by construction; §13
  requires recounting the rendered page after any change to it.
- **B4. A new population updated only some accountings.** §10/E3: when a
  feature changes what a page counts, every accounting changes in the
  same change.
- **B5. Filters accreted.** §10/E3: a new cut states what it replaces or
  why existing cuts cannot express it ("Not passed yet" is the cautionary
  example, designed out in §7.11).
- **B6. Boilerplate invisible to its author.** §7.11: per-row generated
  text is read at full population before it ships; the second instance
  that adds nothing moves the text to once-per-page or kills it.
- **B7. Tidy states hid every disease.** §13: audit and screenshot with
  populated, mixed, mid-flight data — manufactured if necessary.
- **B8. Tests pinned the furniture.** §13: tests pin invariants (counts
  agree, one denominator, a flagged case is findable), never elements.
- **B9. No single owner for a surface.** §12: every build slice names its
  surface's owner, who reads the whole rendered surface before it lands.

**Cluster C — Build / config**

- **C1. State printed because the data had it.** §7.8: state prints where
  it differs or where a decision turns on it; uniform states are stated
  once at the top.
- **C2. Explained before shown.** §§7.7–7.11: data first; explanation
  behind a disclosure; teaching belongs to empty states (§7.9).
- **C3. The same fact in every container.** §7.7: one fact, one place —
  Build's counts live in the readiness line only; headings never repeat
  them.
- **C4. Furniture built unconditionally.** §10/E6: controls appear at
  stated thresholds, uniformly (search on Setups and Verify by the same
  rule; none over a 2-item Coverage list).
- **C5. Bars substituting for conclusions.** §3's aggregate pattern is the
  only multi-state bar; a lone fill echoing its own number is deleted on
  sight (§7.9's Coverage line).
- **C6. Internal vocabulary shipped as copy.** §4 + §13's read-aloud rule;
  error states are designed states, never an exception's text (the demo's
  Benchmarks error is the standing example; §12 slice 1 includes walking
  the demo end-to-end).
- **C7. Rows that look actionable but aren't; labels that lie about
  destinations.** §6 Card/Row rule + §7.9: if it looks tappable it acts;
  its label names the destination honestly.
- **C8. "What's missing" answered with a handoff.** §7.7: a planning
  surface shows the plan; links are for the work, never for the sight of
  it.
- **C9. Defaults set to the maximal action.** §7.10 (Benchmarks): defaults
  are the common case — picks + a named challenger; the exhaustive option
  is one tap away (§7.10's Run sheet).

**Cluster D — chrome / system**

- **D1. Chrome accreted control by control.** §5.2: the header is one
  composition with a fixed inventory and a written collapse order; §10/E5
  governs any addition.
- **D2. Colour picked per component.** §3: colours assigned by meaning,
  once, in the table; components name meanings.
- **D3. Navigation reorganised by patch.** §5.1 + §13/rule 1: the
  orientation invariant (one glance answers "where am I"; one menu shows
  the whole map, current place marked) is re-proven at every navigation
  change, with screenshots on every destination.
- **D4. Fixes verified against the brief's words.** §13's glance
  questions (where am I? is anything running? is anything wrong? is this
  real?) are the acceptance test for chrome changes.
- **D5. State words coined per surface.** §4: one vocabulary; screens
  reference states, they do not name them.
- **D6. Status lying by silence.** §5.2 ticker + §3: every status element
  has an explicit unknown/stale form; absence never encodes information.
- **D7. Hand-synced constants.** §2.3: chrome geometry derives from
  layout tokens set in one place.
- **D8. Decoration impersonating system.** The two "registers" are cut:
  one palette, everywhere (§2.1). A visual distinction ships only with a
  user-facing meaning stated in the UI's own terms, or it is cut.
- **D9. Destructive dressed loudest.** §6 Button rule: loudness follows
  likely intent; destructive is `danger-quiet` until armed (§7.12).
- **D10. Tap targets below the app's own token.** §2.3: `--tap` is a
  floor; the chrome makes room by composition (§5.2's collapse order),
  never by shrinking targets.

---

## 10. Extension rules — how the new UI stays new

The old UI did not fail all at once; it accreted. These rules govern every
future addition. They are part of the design, not advice.

- **E1. A new screen joins through the map first.** It states its tier
  (primary bar — expected to stay at three; menu; or a drill-down inside a
  section), its eyebrow parent, and its one question (the sentence its
  verdict line answers). The orientation invariant (§13 rule 1) is
  re-proven with it present before it lands.
- **E2. A new state enters the vocabulary first.** Word (§4), colour (§3),
  and the decisions it changes are written into the tables in the same
  change that first renders it. A meaning without a table row does not
  render; bookkeeping never becomes a badge.
- **E3. One population per page, enforced at change time.** Any feature
  that changes what a page counts changes every accounting of that thing
  on that page in the same change — the generated-files discipline applied
  to numbers on a screen. A new filter cut states what it replaces or why
  the existing cuts cannot express it.
- **E4. Reuse before existence.** A new component is admitted only by
  naming the existing components that cannot do its job, and it enters §6
  with its honesty rule in the same change. (This design admits exactly
  one new component that way: the comparison table, §6.)
- **E5. The chrome inventory is fixed.** Nothing joins the header or the
  bars without a stated job, a stated cost to the other elements, a place
  in the collapse order, and the removal of something else if the
  inventory is full. The title's floor is not negotiable.
- **E6. Controls appear at stated thresholds, uniformly.** Search,
  filters, and indexes appear when content size demands them, by the same
  threshold on every page (default: more than a screenful of items), and
  are absent below it — on every page alike.
- **E7. A fix that contradicts the system changes the system.** If a
  change cannot be made within §§2–6, the change is to §§2–6 — reviewed
  as a design change — never a local exception. Local exceptions are how
  the old UI happened.
- **E8. Every addition is read at full population in its worst state**
  before it lands (§13), and its surface's owner re-reads the whole
  rendered surface, not the diff.

---

## 11. Where the audits conflicted, and the resolutions

Resolved throughout toward the stricter honesty rule, as instructed.

1. **Coverage's bar.** Cluster C says no bar under "0 of 2 slots filled";
   cluster D's aggregate pattern legitimises bars. *Resolution:* both —
   the §3 pattern is the only permitted multi-state bar, and Coverage's
   single proportion doesn't meet it (a lone fill echoing its number is
   prohibited). Coverage is words-only until slot states give a bar
   segments that mean something. (§7.9)
2. **Verify's bar vs the bar scepticism.** Cluster B keeps Verify's
   single-proportion bar; cluster C's rule 5 is bar-hostile. *Resolution:*
   B stands — the bar was always coherent (one population, one
   proportion); C's rule is aimed at fills that echo their labels, and
   §7.12 keeps the number *as* the bar's label, stated once, satisfying
   both.
3. **Fit is a state D's table doesn't have.** Cluster C needs fit rendered
   with consequences; cluster D's table is binding and closed.
   *Resolution:* fit is specified as a property with its own rendering
   rule in §3 (words + consequence; colour only where a decision turns),
   not smuggled into the state table — the table stays closed, the need
   is met honestly.
4. **Smoke's "Completed" chip.** Cluster B's own finding B-S2 calls the
   old Completed duplicative, yet its ideal keeps the chip. *Resolution:*
   the duplication was against the covered *line*, which the new header
   deletes; against the bar alone, Completed (= has a current result) is
   a cut neither Passed nor Queued expresses — and it is one of Vira's
   own stated asks. It stays, counted from the one population. (§7.11)
5. **Home's count: badge vs list.** Cluster A wants the attention total
   as the section's own heading; cluster D assigns nav count badges the
   colour of what they count. *Resolution:* both, as one computation —
   the heading states it in words, the tab badge wears `--warn`
   (Needs-your-OK colour), and the old solid-red routine count is
   designed out. (§7.1, §3)
6. **Adjust: screen vs sheet.** Cluster A specifies Adjust as a summoned
   panel; cluster D's sheet anatomy governs all sheets. *Resolution:*
   A's panel, built as D's sheet — one anatomy, summoned from both doors
   A names. (§7.6)

---

## 12. Build order

Slices land in this order; each is independently landable, carries the
demo snapshot regenerated, and is deployed to the laptop studio on merge
(the standing rule). Each slice names a surface owner (B9) and passes §13
before it lands. The old UI keeps running until its replacement slice
lands; no slice patches the old UI.

1. **Tokens + chrome shell.** §2 tokens, §5 header/menu/bars/banner/
   ticker/toasts, §3/§4 state rendering (badges resolve through the
   table). Includes walking the demo end-to-end and fixing what the walk
   finds (C6 — the Benchmarks error class). *Acceptance: §13 rules 1–8
   on the chrome alone.*
2. **Home + subject page.** §7.1–7.2: the inbox accounting, the pipeline
   page. *Acceptance: the badge is the list's sum, provable from the
   rendered page.*
3. **The loop: step, pre-flight, judging, words panel.** §§7.3–7.6 — the
   heart. *Acceptance: the full loop walked at phone width, read aloud
   (A9); no machine text on any screen it touches.*
4. **Smoke.** §7.11: header, queue-first body, grid-as-members.
   *Acceptance: every count on the rendered page reconciles to the one
   population, checked against the API payload (B3/B7 — with populated,
   mixed data).*
5. **Verify.** §7.12: delta rows, run-links, group progress.
6. **Build + Model setups.** §§7.7–7.8: the plan on the page; kinds as
   collapsed rows; fit with consequences.
7. **Coverage + Benchmarks + Jobs.** §§7.9, 7.10, 7.13: words-first
   Coverage; the comparison table; Jobs with the once-asked feedback.
8. **Responsive pass + demo.** §8 verified at all three breakpoints on
   every destination; the demo walked end-to-end as a stranger would.

---

## 13. Verification standard

No UI change is done until all of these pass. They replace
verification-by-fidelity everywhere in the studio.

1. **Orientation:** from any screen, the lit nav item + eyebrow name
   where you are; every destination reachable in ≤ 2 taps; the menu shows
   the whole map with the current place marked. Proven with screenshots
   at 412 px on every destination, menu open and closed.
2. **The glance questions,** answered from the rendered surface, not the
   diff: *Where am I? Is anything running? Is anything wrong? Is this
   real?*
3. **One denominator:** every count on a rendered page reconciles with
   every other and with the payload behind the page. Recount the page
   after any change to it.
4. **Worst state, full population:** the surface is read at its real
   scale in its worst state (396 unmarked, 85 never-run, mid-burn-down,
   everything waiting) — manufactured data if necessary — never only at
   the tidy seeded state.
5. **Read aloud:** every string on the touched surfaces is read as the
   user; internal vocabulary, placeholders, and exception text fail the
   read.
6. **Unknown states exist:** every status element's unknown/stale form is
   rendered and exercised (ticker with the server down *and* with the API
   itself failing).
7. **Tests pin invariants, not furniture:** counts agree; one
   denominator; a flagged case is findable; the orientation invariant
   holds. An element may be redesigned; an invariant may not be violated.
8. **Targets and tokens:** every interactive element ≥ 44 px; no literal
   pixel offsets between chrome components; loudness follows likely
   intent, destructive quiet until armed.
