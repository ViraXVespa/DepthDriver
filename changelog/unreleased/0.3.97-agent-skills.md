bump: minor
ship: yes
kind: added

Project-aware agent skills (issue #1802): a new verb, `dd
skills`, generates a game's depthdriver/SKILLS.md from its own
setup — the resolved [uses] lines, the media routing with its
per-kind overrides, the capability declaration that stands, the
types and steps whose actions stand open under the [uses]
verdicts (issue #1780), how each kind in play is made (on this
machine, or by the agent with its own tools, brought in with
`dd ingest`), and pointers at the prompt files the Studio shows
and edits — the type files, the recipes, the style lock — never
copies of them, so a skill cannot fork the prompt it names. The
render is a pure function of the game's files, so
`dd skills --check` fails while the file is stale and a setup
change nobody regenerated is caught in CI, in the build list's
shape. Generation reads config only: a game whose media routes
to a single agent with its own tools generates its skills on a
machine with no local model stack installed.
