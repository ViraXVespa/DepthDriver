bump: minor
ship: yes
kind: added

Region patches gain their state-set form (issue #2308): a set of
patches can now stand as named state instead of one-off edits. A
stack record carries its patches in order, each named by its own
id, and `dd img patch --stack` renders the stack onto a picture —
the enabled patches applied in order, each judged against the
picture the patches before it left, so a patch whose ground has
moved refuses the whole render by name and nothing is written. A
patch in the stack can be disabled by name — it stays in the
stack and is skipped — or reverted by name, which takes it out;
`--add`, `--disable`, `--enable` and `--revert` edit the stack
record, and a patch enters a stack only under an id, so every
patch in a set stays addressable by name.
