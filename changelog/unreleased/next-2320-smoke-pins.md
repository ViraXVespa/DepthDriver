bump: patch
kind: changed
ship: no

The smoke suite's own pins, loosened to the behaviour they
guard (issue #2320, the #1858 census carried out): the CPU/GPU
split test reads each case's agreement with the split rule off
the case's face instead of a hand-kept census of counts and
case ids; the four inline pre-move fingerprint dicts are cut —
the fingerprint records carry those pins alone, and one test
now reads every record's entries stale per move instead of one
hand-built ledger per family; the six solo-ask case families
fold into one test over their shared shape; the four cp1252
console tests fold into one over the three seats that carry
them (the two review-phase defs were one test written twice);
the hollow-pass families fold by medium; the flag text's and
the hollow reason's exact sentences loosen to ordering,
presence and which thing a reason names. One stale pin is cut
outright: no case carries the retired strip judge — a shape the
case derivation no longer produces. The file stands at 14,310
lines and 565 test defs, from 14,491 and 578.
