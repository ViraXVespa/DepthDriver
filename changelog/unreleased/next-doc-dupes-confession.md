bump: patch
ship: no
kind: changed

The docs-size dupes read stands resolved (issue #2685): every
sentence of 60+ characters that stood in two or more docs is now
either cut to one canonical home or confessed in the new
`design/doc-dupes-allow.json`, each confession carrying its why.
The dominant class — 325 sentences — is `docs/INDEX.md`, the
generated index, mirroring its sources (the MCP server design,
the CLI doc, the feature tour) verbatim, as its generator builds
it; those stand confessed as the by-design mirror. Six further
repeats stand confessed with their own whys: the part-b split
provenance stamp, the workflow-first rule restated in the design
that keeps it, the style lock's definition at the front door, the
license warning at the front door and the models page, the claim
command in both doors, and the notProven doctrine at both score
docs' heads. One repeat was cut instead: the build-list
done-definition now lives only in docs/BUILD-SESSIONS.md, and
CONTRIBUTING.md points to it. The read now reports 331 confessed,
0 unconfessed, 0 stale.
