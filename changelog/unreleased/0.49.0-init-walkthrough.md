bump: minor
kind: added
ship: yes

- `dd init` gains the walkthrough (DD #1783): `--walk` asks the setup questions in order — what the project is for, who makes its media, its bodies, animation, delivery and the rest of the `[uses]` lines — and writes the project's `[uses]`, `[export]` targets, storage backend and style lock from the answers; `--answers <file>` with `--set` overrides runs the same tree from a script, and `--ask` prints what a given answer set leaves open. The flags-only form stands untouched. Every distinct tree path is scaffolded and loaded in the test suite, which stands as the scaffold-vs-schema agreement check (DD #2491): a scaffold the config schema refuses is a test failure, not a doctor finding later.
