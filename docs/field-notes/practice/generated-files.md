# Generated files and staleness

Status: current
Read when: generated files, staleness, fingerprints, seeded data

## Generated files are regenerated, never edited

Several files in this repo are outputs: the roadmap (from the catalogs, by `dd build-list`), the
CLI table, the MCP tool inventory, the Pages demo snapshot, the changelog assembly. Editing one
by hand makes a copy that drifts from its source the next time anyone regenerates — and the
release check will refuse it anyway. Change the source, run the generator, commit both. The same
discipline covers seeded and demo data: it is built by a tool from the fixtures, not maintained
by hand.

## Generated output must not depend on the machine that built it

The demo snapshot once embedded the generating machine's local date, inside a rendered string no
scrub pass could reach. Regenerated in one timezone it read stale to a checker in another, and
"current" depended on where the builder sat. Seeded data is pinned to fixed values, and a
snapshot must come out byte-identical on any machine, in any timezone — if a generator reads the
wall clock or the locale, that is a bug in the generator, not a fact about the snapshot.

## A fingerprint covers what a case tests — nothing else

The smoke ledger's rule is stated in [docs/SMOKE.md](../../SMOKE.md): a case goes stale exactly when
what it tests changed. The lesson that bought the rule: a fingerprint once hashed a case's whole
declaration, including its skip note. A measurement change removed a skip that measurement had
just proven false — and instantly reclassified the fresh passes as stale, because an
administrative field had moved. Rewording the skip would have done the same.

So: fields that change what a run does or what it is judged against belong in a fingerprint;
fields that merely describe, label, or excuse do not. When a result reads stale and nothing real
changed, suspect the fingerprint before suspecting the work — the diagnosis is a component-by-
component comparison of what the fingerprint covers against what actually changed.
