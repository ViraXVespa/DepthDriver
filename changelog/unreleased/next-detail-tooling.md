bump: minor
ship: yes
kind: added

The programmatic detail tooling family (issue #2585): an action
notation and post-processing operators over finished clips.

The action notation (`depthdriver/style/notation.py`) is the
structured form a panel's action is written in — one step per
line: a prop declared once under its key and referred to as
`@key`, an action beat with named slots (`with`, `ends`, `at`,
`for`), a camera step in the panel camera vocabulary (issue
#2539's own maps), and a hold. Tools parse it to step data,
render it back to its canonical text, check it (every problem in
plain words — an undeclared prop key, a camera value outside the
vocabulary, a time with no unit), speak it as packet words
(`notation_words`, the neutral rendering issue #2546's per-model
derivations render from), and transform it (`scale_times`, the
time-scale compensation over every time mark). `dd check` judges
a panel row's `action` text with the same checker, the way it
judges the row's camera values. The notation is what issue
#2541's action field will hold.

The post operators (`depthdriver/ops/post.py`) are three
deterministic operators over finished clips, registered in the
ops registry as file-taking, file-making ops and invoked by name
through `dd ops run` and `dd ops chain`: `freeze` (hold the frame
at a moment for a span — the hitstop and the hold as one
mechanism, the soundtrack held with the picture), `shake` (whole
pixels on a decaying curve over a span), and `flash` (a few
frames covered with one colour, cream by default; one op is one
flash). Each reports measured facts — the output's duration and
decoded frame count, read back. `dd ops chain` now runs a chain
of file ops over files, and refuses a chain that mixes file ops
with picture ops in plain words. The design record stands at
design/detail-tooling.md; the code map and the suite map carry
the new modules' rows, and the routes map carries the family's
door (notation, post-ops).
