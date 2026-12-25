bump: patch
ship: yes
kind: changed

Every door in design/routes.yaml now carries its `jobs:` key, in the
form GameRight carries (issue #2463, plan step 27). A job names a
part of the door's system and the design doc that carries that part:
91 jobs stand named across 18 doors, each read from its own door's
doc, and five doors whose doc is one indivisible body of work —
index, code-map, cutout-rig, style-packs, region-patches — state
`jobs: {}` with their reason at the entry, rather than inventing
parts. The file's preamble records the schema, so an omitted key is
no longer a form a door can take. Until this change only
region-patches carried the key (empty), and an omitted job set was
indistinguishable from an undeclared one. The tools that read the
file line-wise (tools/route.py, tools/issue_sort.py) read the filled
map exactly as they read the unfilled one; GameRight's load-graph
counts 23 doors and 91 jobs with no problems.
