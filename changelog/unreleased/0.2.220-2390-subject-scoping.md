bump: minor
ship: yes
kind: added

A subject can scope its step's staging to its own ask (issue #2390).
Composition carried the type's staging and the recipe's prompt into every
subject of the type, so a full-bleed tile composed with "one prop,
centered, plain background" and a wordmark composed against a negative
naming `text` and `letters` — contradictions the author had to resolve by
hand on every run. Two declarations in the subject's step record now
scope them, in the house's standing forms: a shared `framing` field
(`plate` / `full`, default `plate`; the starter `decoration` and `ui`
art steps carry it) set to `full` stands the per-type style and the
recipe's prompt down — the pack and game style words stay and the
subject's own words carry the ask — and a `negative_drop` list removes
named entries from the composed negative, the form the views rows
already use. Both are data and are never spoken into a prompt; a subject
that declares neither composes exactly as before, and when a declaration
fires the run's record carries a `scoped` note of what stood down, what
dropped, and what drop named nothing present.
