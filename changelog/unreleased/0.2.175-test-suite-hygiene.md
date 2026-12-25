bump: patch
ship: yes
kind: changed

The unit suite stops reading source, testing the CI selector, and
re-running guard steps (issue #1861, the test-suite sanity sweep's
remaining-area disposition). Four tests are cut: the pose-variant
source read that pinned a private helper's name (the file's CLI tests
already judge the parsing), the repo-wide grep that pinned the
finished subflow rename, and the two tests that coupled product
suites to the CI test selector's mapping (the selector runs
everything for unmapped paths, and its own suites own it). Five
guard-duplicating tests are removed where the guard step owns the
judgement — the roadmap render's freshness and the milestone
derivation (the roadmap gate and its landing regeneration), the
committed minigame list's currency (the build-list guard step), and
the shipped files' VRAM agreement (the vram check step) — while the
checkers' own logic tests stay. Three tests are loosened onto
behaviour: the op registry's CLI fields are judged against the built
dd img parser instead of a regex over the imaging CLI's source; the
smoke watch command's stale-start wiring is exercised at its
construction seam (the probe argument keeps no default, so an
omitting construction still fails at call time) instead of an AST
scan of all production code; and the machine-author names are served
from the API — the smoke payload now carries `machine_authors` from
smoke/review.py, the single source (issue #929) — with the frontend
source scan dropped and the pages' consumption of the served names
standing as issue #2300.
