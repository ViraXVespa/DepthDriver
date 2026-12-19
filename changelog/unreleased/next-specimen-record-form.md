bump: patch
ship: yes
kind: changed

The VL specimen list's record form (issue #2475) gains the
declaration the enrolment form already states: schema
dd.smoke-specimens/2. A record now carries, beside the case, the
fingerprint and the known answer, the specimen's `decisive`
property in the chain's measure vocabulary, its `settles` route
(a measure, a claim class, the reads a pass rests on — or
`residue`), and its `material` class (reproduced, or drawn with
its pinned artifact). `settles.kind: "residue"` is the unreached
mark: the record declares that no read in the chain reaches its
decisive property, and the mark does mechanical work — the meter's
`named` no longer names a residue record's pair for review, so a
residue specimen stands in the list for the programme's read-back
(through the new `residue` reader) and out of the review phase,
counted in no denominator. The writer enforces the form:
`record_specimen` and `add_specimen` refuse a declaration that
states less — no decisive property, a route outside the
vocabulary, a measure or reads route naming nothing, drawn
material with no pin (a residue record's unpinned draw is the one
stated exception) — so the next broken test is caught at the door,
not at the bar. Lists written in the /1 form still read whole:
their records carry no declaration (`declaration` returns None),
name their pairs exactly as /1 read them, and keep their fields
as carried through a /2 save; a missing list is still an empty
list and a damaged one still raises, so the watcher's standing
meter holds unchanged.
