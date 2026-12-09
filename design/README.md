# Design index

This is the design home for DepthDriver itself: the settled designs for
the tool — what it is, how its parts are shaped, and why. A design that
governs build work is written here (and its open questions answered by
Vira) before or alongside the build, and this index is the queue and
the map of those documents.

Status key: **settled** = decided and in force; **in build** = decided,
being built; **open** = questions still Vira's to answer.

Rules that apply to every doc here:

- Design docs describe DepthDriver; agent protocol docs live in
  `protocol/`. Never mix the two in one file.
- A design choice that is Vira's and unmade stays an open question in
  the doc. It is never filled in by assumption.
- This folder is the canonical home. Copies in agent workspaces are
  working detail, not the record.

## What does not live here

- **Operator and how-to docs** stay in `docs/` (the CLI reference,
  `docs/SMOKE.md`, `docs/CONFIG.md`, and the rest) — they describe how
  to use what exists, not what was designed or why.
- **The spec machinery** stays where it is: `docs/SPEC.md`. The roadmap's
  source of truth is the exception — it lives here, as
  [`roadmap.yaml`](roadmap.yaml) (GameRight's roadmap system, adopted in
  issue #587), and renders to the repo root's `ROADMAP.md`; the old
  generated `docs/ROADMAP.md` is a pointer to it.
- **The per-change decision log** stays in `docs/decisions.md` —
  short, dated, final entries. A full design that a decision grows
  into is written here and linked from the log.
- **Design notes in `docs/design/`** are the older, pre-folder-system
  notes (part-b, the MCP server spec, bricks, scenarios, and the
  rest). They stay put; new settled designs land here, and a
  `docs/design/` note that becomes a settled design is promoted here
  rather than rewritten in place.

## Foundation documents (in place)

| Doc | What it is |
|---|---|
| `studio-rebuild.md` | The complete from-scratch design for the studio UI rebuild — palette, semantics, vocabulary, navigation, every screen, the responsive system, the failings register, the extension rules, and the verification standard. Ordered by Vira 2026-12-08; build amended the same day to a hard delete + one cutover (see `protocol/studio-cutover.md`). |

## Studio

| Doc | Covers | Status |
|---|---|---|
| `studio-rebuild.md` | The studio interface layer, designed as if the old UI does not exist: §§2–6 the system (palette, colour semantics, state vocabulary, navigation, components), §7 every screen, §8 the responsive system, §9 the failings register, §10 the extension rules, §13 the verification standard. | settled — in build |
