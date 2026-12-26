bump: minor
ship: yes
kind: added

The Studio's capability layer, designed in the open (issue
#2875): a new design record, `design/studio-capability-layer.md`,
stating how the Studio knows which consumer is calling — the
Author at her surface, a named agent through the agent surface,
the local AI by class — and what follows from the answer. The
declaration's two halves: the project's standing declaration (the
[uses] resolver and the agent route's capability list, adopted
where they stand) and the Author-set consumer record (issue
#1946's per-agent approval permissions, and the tunability and
contribution grants). The restriction matrix over the Studio's
operations: writes and step lifecycle open to every consumer
under the one rule set; approvals the Author's, or an agent's
only where her per-agent permissions grant them; setup and
hardware the machine owner's alone. The local AI's tunability
stands exposed as parameters on the same run operations, open
under the tunability grant, with a refused parameter spoken in
plain words — never silently dropped, and never a second surface.
The contribution side: prompt pre-tuning for the local AI
designed end to end — the tuned prompts' home in the project at
depthdriver/prompts/, written by a consumer carrying the
contribution grant through the Studio's operations, read by the
run's composer, and proved the judging line's way, against
known-verdict material, under the prompt's own fingerprint. The
design names its build pieces — the capability verdict (#2883),
the tunability grant (#2884), the tuned-prompt home (#2885),
with #1946's approvals build named and not re-filed — and what
it refuses: any route to the store except through the Studio,
and the legacy prompts block as the tuned prompts' home. The
record supersedes design/subject-operations.md's layer premise,
which fell with issue #1792's disposition under the Author's
layering ruling of 2026-12-26.
