bump: patch
ship: yes
kind: fixed

Catalog YAML no longer reads the YAML 1.1 boolean words as booleans
(issue #1902). PyYAML's resolver turned unquoted yes, no, on and off
into booleans, so the documented option id `yes` — the starter npc
type's own help example — loaded as a bool, and `dd check` refused
progression.yaml with 'should be string, got bool' and no word as to
why; a flag named `on`, a stage `no` or an interaction `yes` failed
the same way. yamlio's loader now resolves only true/false as
booleans (the YAML 1.2 set): the 1.1 words load as the strings the
author wrote, in id positions and everywhere else a catalog is read,
and a boolean meant as a boolean still loads as one.
