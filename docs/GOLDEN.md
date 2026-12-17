# Golden live runs (`dd golden`) — the practice story, held against the real one

Practice mode (`dd studio --simulate`) fakes every job, so the studio
can be exercised anywhere — but a fake that quietly tells a different
story from the real run is worse than no fake: features carried a
"confirmed on the PC" tail for weeks (preview-v2's live proof was the
standing example, issue #354) because nothing compared the two stories
until a human noticed on the laptop.

The golden runs close that gap. A small, curated archive of **real**
runs — captured live on the reference PC and checked into this repo at
`depthdriver/golden/archive.json` — records the **shape** of two
load-bearing studio flows. A check (a unit test in CI, or
`dd golden --check` anywhere) replays the same flows in practice mode
and holds the replay's shape against the archive's. Drift fails the
check, in plain words, instead of waiting for a human to notice.

```bash
dd golden            # check practice mode against the archive (default)
dd golden --report   # print the archive; run nothing
dd golden --list     # the flows and the archive's path; run nothing
dd golden --capture  # run the flows LIVE on this machine and rewrite the archive
```

`--capture` is the reference PC's act: it needs that machine's real
ComfyUI and Godot, and it is run through the laptop queue like every
live job. It writes the archive into the working tree; the capture is
then reviewed and committed like any other change. Everywhere else,
`dd golden` never touches real machinery. The `DD_GOLDEN_FILE`
environment variable overrides the archive's path — for a capture
that writes elsewhere before the file is committed.

## The flows

Two, deliberately — a golden set is curated, not a data lake. Both run
end to end through the studio's own API on a fresh scratch game (the
starter template inside a minimal Godot project — the capture recipe),
and they share one subject, because the loop they prove is the
product's own: make a change, then watch it in the game.

- **generate** — an item subject walked to its art step, the fixed
  Look set (the smoke action case's potion words), and the `generate`
  action run once. The setup is resolved the production way (the
  profile's still pick).
- **preview** — the still that generate just made, approved, and the
  subject walked to its export step, where the `preview-run` action
  films it in a copy of the game (the real driver: pack, export,
  deliver the testbed, run Godot, film, convert).

## What a shape is — and is not

A run's shape records:

- **the request** — the action, subject type and step, the fixed
  words and args, the setup that served the run; for the film, the
  view it showed, the driver's frame count and rate, and the capture
  game's window;
- **the result contract** — whether the job result was ok, and the
  keys it carries;
- **the outputs** — each registered output's kind and format, its
  pixel size, and a film's length;
- **the live timing band** — how long the live flow took, in a wide
  human band ("10 seconds to a minute"), so machine speed never
  masquerades as drift.

The check compares: the request, the result contract, the outputs'
kinds, formats and counts, and **the film's length** — the one size
the flow itself fixes (the preview driver's frames at its rate).
Recorded but **not** compared: output pixel sizes (a still's come
from its setup, a film's frame from the game it was shot in — facts
of the capture, kept for the reader), the timing band (a practice
run's clock is theatrical), and the used entries' keys (a live run's
diary carries the composed prompt and workflow; practice mode never
composes them, so the archive keeps them as a fact instead).

Generated pictures are **never** byte-compared. This is shape-checking
only: if practice mode starts returning a thinner result, a different
format, or a shorter film than the real run does, the check says so —
which is exactly the drift that let preview-v2 sit unproven.

Each shape carries the suite's **fingerprint** — a hash of the flow
definitions and the capture recipe. Change what a flow does (its
words, its step, the recipe's window) and the fingerprint changes:
the check then refuses to compare against the stale capture and asks
for a fresh one, rather than failing on a story nobody tells anymore.

## Capturing a fresh golden run

On the reference PC, through the laptop queue (never by driving the
laptop directly), with the checkout on the branch or main that carries
the current `dd golden`:

```
dd golden --capture
```

The capture refuses in plain words when ComfyUI does not answer or
Godot is not set up — a capture on the wrong machine says so instead
of recording a broken shape. When it succeeds it prints the archive
it wrote; commit `depthdriver/golden/archive.json` with the change
that made the old capture stale (or on its own, when only the live
behaviour moved).

## Reading a check failure

The check names the flow and the difference, e.g. "preview: the
practice result is missing keys the live result has: seconds". Two
honest readings, and the failure text says both: either practice mode
is wrong (fix it to tell the live story — that was the outcome for
preview-run's first check, whose practice result lacked `after`,
`view` and `seconds` and whose film ran 1 second against the real
stage's 5), or the live behaviour changed on purpose (capture a fresh
golden run and commit it, so the archive tells the new story).
