bump: patch
ship: yes
kind: fixed

The two generated commit-back workflows that stood red on main are
cured (issue #2549). The GameRight auto-render workflow is deleted:
its authoring role was retired by the generator (issue #1308 in
GameRight) and its verb no longer exists, so the run failed on
every push; the surfaces it kept fresh are regenerated at commit
time and read by `gameright setup verify`, as the verify-only
adoption (issue #2478) already stands. The Triage dashboard stops
committing its rebuild back to main — branch protection declines
any direct push that does not already carry the full required
status-check set, and one required context is produced only by a
pull request, so the push-back could never land — and instead
renders at serve time: the workflow deploys the freshly rendered
site to GitHub Pages as an artifact on the board's own events,
the read-time form of GameRight #1403's question (3). The
dashboard updates again, and no check stands red on main as
background noise.
