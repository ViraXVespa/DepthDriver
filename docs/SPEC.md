# Studio requirements (generic)

**Built for non-technical users first.** The studio is for the artist, writer, designer or teammate who has never
opened ComfyUI or a terminal. Every screen is phone-first and in plain words; anything technical (file names,
ids, model files, JSON) stays out of sight in collapsed Details panels, and the e2e run fails a screen that leaks it.
Technical users get the `dd` command, the files and the JSON API on top of that, never instead of it.

**Subjects are outlines.** A subject is the outline of the features and assets one thing in the project needs, and
subjects link to each other so the things can interact (an outfit is worn by a character, an enemy drops an item).
**Any art style.** Nothing generic assumes pixel art; a project's style lock (and, planned, an art style pack)
decides the look, the finish pass and the sizes.

- A phone-first studio on the LAN. Two tabs: Home and Coverage. Plain words on every screen; no file names,
  ids or internal terms outside the collapsed Details panels.
- Each subject walks Start, its type's steps, then Send to the game. Steps open in order; steps in one group
  can be approved in any order, and the next step waits for the whole group.
- Step status: Not started, In progress, Needs your OK, Done. A Done step after an earlier step that changed
  again shows "Might need a look". Linked subjects that change mark the other side the same way.
- Pictures are Waiting for your OK, Approved, Rejected or Hidden, and carry a view (front, side, back, other).
  Loose pictures are placed on a step from their file names.
- Each step with prompts has an Adjust panel (description, avoid-list, seed, strength, steps, size) and an
  auto-tune toggle, off by default.
- Send to the game needs every step Done. A "needs a redo" flag can be sent anyway on purpose.
- Jobs survive a page reload; one GPU job runs at a time; jobs can be cancelled. Finished jobs notify, with a
  title flash where notifications are not allowed.
- Protected subjects, reserved ids and hidden files come from the project's config.
- Optional PIN for shared networks.

## Preview flow (important constraint)

There must be an always-accessible Preview flow that gives live feedback on anything changed: before and after
shots on demand, a review of everything waiting for approval, and heavier preview runs on demand (for example:
packing the changed resources into a separate copy of the game, running it, and capturing video of the changed
items in the game). Preview v1 (before/after and the review queue) lands in M8; the heavier run is Preview v2.

From any place a thing appears (for example an item an enemy drops), holding it should offer "Edit" and jump
straight to that thing's step, without going through its type's list.

When export is wired, the consuming project reads what DepthDriver exports as its single source of truth for art and settings.
