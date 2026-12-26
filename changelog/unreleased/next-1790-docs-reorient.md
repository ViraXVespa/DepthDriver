---
kind: changed
bump: patch
ship: yes
---

DD #1790: the documentation reorientation around the core, completed. The subject data store and its agent surface are the core; the Studio, workflows, bricks and smoke are the supporting framework that routes the store into media outputs, games one output among several. The README, the concept docs (what-is, how-it-works) and the contributor lead already carried that framing from the earlier passes; this change reframes the surfaces that still led with the game as the default: the export contract (docs/EXPORT.md — the contract a consuming project reads, its ownership lines in project terms), the generic Studio requirements (docs/SPEC.md — a subject is what one thing in the project needs; the project's style lock and config), the contributor routes line, the architecture map's config line (find.py: which project), the output-targets cross-reference, and the concept doc's closing line (the content games and other media ship with). Genuinely game senses stand — runtime evaluation, a playthrough's save state, the panel and slot mechanics of the game output — and the roadmap's flagship showcase stays game-first, as ruled on the card. Records and the game-output designs (game data, story scenes, dialogue) are untouched: their subject is the game output itself.
