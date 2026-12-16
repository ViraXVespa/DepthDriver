# Field notes index

This is the index of DepthDriver's field notes: the operational lessons the project has
already paid for — models measured on real cards, checks that bit, processes that had to
change — written down so the next worker (human or agent) does not have to learn them again
the expensive way. Every note the folder holds is listed here, grouped by area.

The layout follows the reference game repo's design index: an index with a status key
and the rules up front, one section per area, and the notes themselves in area
subdirectories. The tooling follows GameRight, the tools project that serves the game
repos: a machine-readable routes file checked against the folder in both directions —
there, its load-graph check and its route-card reader; here, the field-notes guard
in `tools/docs_check.py` and the card reader in `tools/field_notes.py`.

Status key: **current** = the lesson stands as written; **superseded** = kept for its
story — the note it defers to is named in its header, and the header is what to trust.

Rules that apply to every note here:

- **One topic per file.** Open only the file that matches the work in front of you.
- **Every note opens with the same header**: a title, a `Status:` line, and a `Read when:`
  line naming the work the note is for. The header is what the routes entry is
  generated from — edit the header, never the route.
- **A note is not a second copy of the reference docs.** Facts live where they belong —
  VRAM figures in [docs/VRAM.md](../VRAM.md), the smoke rules in [docs/SMOKE.md](../SMOKE.md),
  model licenses in [docs/MODELS.md](../MODELS.md) — and a note links there instead of
  restating numbers that would drift. A note records the *lesson*: what happened, why, and
  what to do differently.
- **Notes are about the project**, never about a machine, a person, or a moment. "Measured
  on the 16 GB reference card" is a fact of the project; whose card it was is not.

## Foundation documents (in place)

| Doc | What it is |
|---|---|
| `README.md` | This index: every note, grouped by area. |
| `routes.yaml` | The machine-readable index — one entry per note, with its file, its read-when, and its status. Generated from the notes' headers by `tools/docs_gen.py`; do not edit it by hand. `tools/docs_check.py` fails when the routes, this index, and the files disagree in any direction: a note with no route, a route with no note, or an index table that lists a different set than the routes. |

## Models (`models/`)

| Doc | Covers | Status |
|---|---|---|
| `models/models.md` | Judging or comparing models, picking sizes, a setup that "looks broken". | current |
| `models/measuring.md` | VRAM figures, hardware profiles, memory ceilings. | current |

## Practice (`practice/`)

| Doc | Covers | Status |
|---|---|---|
| `practice/verification.md` | Verifying a change, merging, a red suite. | current |
| `practice/checks.md` | Adding a check, wondering whether a check exists, planning verification that involves the reference PC. | current |
| `practice/generated-files.md` | Generated files, staleness, fingerprints, seeded data. | current |
| `practice/traps.md` | A check refusing something surprising, a client refused, odd data parsing. | current |
| `practice/working.md` | Planning or reviewing work: PR shape, audits, disagreements about what is true. | current |

## Adding a note

A lesson earns a note when it cost real time, surprised someone who knew the system, or is
the kind of thing a fresh worker would otherwise rediscover by breaking something. Keep it
short: what happened, what it taught, what to do. Put it in the area folder it belongs to,
give it the standard header, and render its route and table row with
`python tools/docs_gen.py --write` — the check fails until all three agree, and the row it
writes for a new note is a stub: write its Covers prose in the same change.
If the lesson changes a rule elsewhere (a
catalog figure, a check, a workflow), fix that place too — the note is the story, not the
fix.
