bump: minor
kind: added
ship: yes

Region patches land for the agent route (issue #2091, design in
design/region-patches.md): `dd img patch` applies a small patch
record that declares the one region it may touch — a box, a sheet
cell, or a named part — before the edit, and either lands whole or
refuses by name and writes nothing. A patch may carry the region's
hash as an `expect:` precondition, so an edit written against a
stale asset fails as `stale-base`, naming the hash the region reads
now and returning the corrected line. The ops are the deterministic
ones — fill, colour-word swap (the standing recolour confined to
the region), copy from another region, and stamp from a source
picture — and every application reports the counted audit:
changed_inside and the changed_outside that is zero by construction
and proven by the count. An op redefining something shared (a
palette, a style, a lock) is refused as `global-effect`; an op
naming its own region is refused as an escape. A patch travels in
two forms with one semantics: a quote-free line whose restricted
alphabet is its shell safety (a character outside it refuses as
`shell-mangled`, with the diagnosis that a shell corrupted the
quoting and the pointer at stdin), and the same patch as JSON on
stdin or from a file — the form a stored record takes, and the
only form a stamp's source path rides. `dd img patch --region`
reads a region's hash; `--verify BEFORE` judges a before/after
pair against a declared region by the same counts. The format is
DepthDriver's own, designed from the contract the #2091 insight
pass recorded (declared region, precondition, atomic apply,
counted audit); the adversarial suite proves the line form
round-trips through a real shell byte-exact, that menagerie
content rides stdin as data with nothing executed, and that a
refused patch leaves a standing output file untouched. Wiring the
format's contract to more of the edit class as patch ops,
store-resolved part addressing, and the state-set form are
denominated follow-on work on the issue. The verb rides the MCP
route as it stands: the server's img root serves every dd img
operation, and its regenerated inventory names patch among its
84 operations.
