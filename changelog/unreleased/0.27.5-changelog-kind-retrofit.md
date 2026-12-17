bump: patch
ship: no
kind: changed

Every standing changelog entry now carries its `kind:` header
(issue #2284). The coupled changelog check's classification
requirement judges the whole standing pool, and this repo's chain
predates the category: 713 entries in `changelog/unreleased/` stood
without one, so every labelled landing failed the check on entries
it did not touch. Each entry was classified from its own summary —
198 added, 193 changed, 299 fixed, 14 removed, 8 security,
1 deprecated — and gained exactly that one line; no summary, bump
or ship value moved, so each edit is the check's format-only
correction shape and rides beside this entry. What the local check
still names on the landed tree is named at this change's landing
record, not absorbed here.
