bump: patch
ship: yes
kind: fixed

The art_needs map now states a subject's art state in the
state's own terms. A filled step no longer carries the flow
gate as blocked_by — on an agent-authored scene the gate
pinned every step to the never-finished Start step, so
finished storyboards read as blocked-by-start — and a step
that declares no need and asks for no required field (a
single-version film's variants step) reads as a new state,
empty: empty by design, with no blocker named and nothing
owed on it. The counts gain steps_empty. A step that
declares a need and stands unwritten still reads blocked,
naming why it cannot proceed.
