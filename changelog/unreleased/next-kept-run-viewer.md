bump: patch
ship: yes

Smoke gains a one-read viewer for a case's kept runs: `dd smoke kept-run <case>` (also `dd smoke --kept-run <case>`) assembles the packet, the kept outputs, the card the run was fed, and the filled workflow graph from the request record in a single read. Every artefact location is resolved from the kept store beside the ledger — including kept files sitting in slots the freshest entry no longer references — and a missing or unrecorded artefact is named as a gap in the read rather than silently skipped, so a diagnosis never again has to be assembled by hand from wherever a case's artefacts happen to live.
