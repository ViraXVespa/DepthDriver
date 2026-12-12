# End-to-end walks and the visual record

`e2e.py` walks the studio's phone surfaces in practice mode over a
fake game (the minigame) and, in the second job, over a fresh starter
game from `dd init`. Every walk writes its screenshots to the
`--shots` directory: `e2e-shots/minigame` and `e2e-shots/starter`.
Locally that directory is gitignored — the shots are a CI record,
not source.

## Where the record lives, and how long it lasts (issue #978)

Each CI and nightly run uploads both shot sets as the run's
artefacts, named `e2e-shots-minigame` and `e2e-shots-starter`
(~90 MB each). Fetch one with `gh run download <run-id>` or from the
run's page on GitHub.

Retention is **90 days**, and it is now a chosen value rather than a
default nobody had read: measured on 2026-12-12 from the artefacts
themselves (a set created 2026-12-12 expires 2027-03-12, exactly
GitHub's default span, with no workflow naming one), then pinned as
`retention-days: 90` on every upload step in `ci.yml` and
`nightly.yml`. Ninety days of runs is the durable visual history of
the studio's key surfaces: any surface's appearance on any day in
that window can be pulled back and compared. Changing the span is
changing the record's depth — edit the pinned value in both
workflows, and this file, together.
