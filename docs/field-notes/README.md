# Field notes

Status: index
Read when: you are starting work here and want the lessons the project has already paid for

This folder is the project's operational memory: lessons learned by running DepthDriver for real —
models measured on real cards, checks that bit, processes that had to change — written down so the
next worker (human or agent) does not have to learn them again the expensive way.

It is **not** a second copy of the reference docs. Facts live where they belong — VRAM figures in
[docs/VRAM.md](../VRAM.md), the smoke rules in [docs/SMOKE.md](../SMOKE.md), model licenses in
[docs/MODELS.md](../MODELS.md) — and a field note links there instead of restating numbers that
would drift. A note records the *lesson*: what happened, why, and what to do differently.

## How this folder is organised

- **One topic per file.** Open only the file that matches the work in front of you.
- **Every note opens with the same header**: a title, a `Status:` line, and a `Read when:` line
  naming the work the note is for.
- **[routes.yaml](routes.yaml) is the machine-readable index** — one entry per note, with its
  file, its read-when, and its status. `tools/docs_check.py` fails when the routes and the files
  disagree in either direction: a note with no route, or a route with no note. Add the route when
  you add the note.
- **Notes are about the project**, never about a machine, a person, or a moment. "Measured on the
  16 GB reference card" is a fact of the project; whose card it was is not.

## Adding a note

A lesson earns a note when it cost real time, surprised someone who knew the system, or is the
kind of thing a fresh worker would otherwise rediscover by breaking something. Keep it short:
what happened, what it taught, what to do. If the lesson changes a rule elsewhere (a catalog
figure, a check, a workflow), fix that place too — the note is the story, not the fix.

## Topic map

| When the work is about… | File |
|-------------------------|------|
| Judging or comparing models, picking sizes, a setup that "looks broken" | [models.md](models.md) |
| VRAM figures, hardware profiles, memory ceilings | [measuring.md](measuring.md) |
| Verifying a change, merging, a red suite | [verification.md](verification.md) |
| Generated files, staleness, fingerprints, seeded data | [generated-files.md](generated-files.md) |
| A check refusing something surprising, a client refused, odd data parsing | [traps.md](traps.md) |
| Planning or reviewing work: PR shape, audits, disagreements about what is true | [working.md](working.md) |
