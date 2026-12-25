bump: patch
ship: no
kind: fixed

The laptop queue's job classifier no longer promotes a cpu
declaration over an absent touches list (issue #2353, cure). Under
the job-classes build, a job declaring `class: "cpu"` without a
`touches` list was stamped GPU-class in effect — "an absent list
is not an empty list" — and serialized onto the GPU lane (the
GR #1091 seat's cpu-declared verification job held the lane by
classification). The declaration is the act: a declared cpu with
no touches declared and none derived now stamps cpu, its
class_reason saying so. A declared or derived touch still rides
GPU in effect, an undeclared job's derivation is unchanged, and
the touches-[] stamp's reason is byte-identical, so every reader
of the stamp reads the same contract as before. The protocol's
Job classes section states the cured rule.
