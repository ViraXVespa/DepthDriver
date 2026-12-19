bump: minor
ship: yes
kind: added

The panels step's per-panel planning now runs on the shared run
composer (issue #2512): a run that names a panel row composes that
row's own packet — the row's description as the prompt's core under
the type's lock, the row's framing, and the row's cast subjects' lent
approved pictures as references with their role records — and the
same packet is served through `subjects prompt`, `generate_start`,
and `art_needs` alike, so the agent route and the studio plan the
same per-panel runs. The composition itself moved into
`depthdriver/style/panels.py`, spoken by the composer and the studio
both; the studio's panel jobs now take the composer's feed as their
own (their parallel cast-feed computation is removed, and the used
entry's cast note is read off the plan's cast records), and behave
as they did. A generate-kind
plan on a panels step that names no panel now refuses in plain words
and names the step's panels, and `art_needs` attaches one packet per
missing panel row to a panels step in gap state, where a single
step-level packet used to stand. Cast entries are read in both
standing reference forms — the bare id the studio's tables write and
the `type/id` form links and authored panel tables use.
