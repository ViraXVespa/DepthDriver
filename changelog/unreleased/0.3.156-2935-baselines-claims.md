bump: minor
ship: no
kind: changed

Baselines stand in the claims form (issue #2935, GameRight's
landed form adopted): both size baselines' decisions are
chained records under `state/baseline-records/` — file-cap
304 entries as 1,032 records, docs 40 as 352, each bank's
fold equal to its standing payload — and the baseline JSONs
are the folds, materialized by the landing act. A branch no
longer re-saves a baseline or hand-chains a record against a
moving base: the save writes claims (the decision, no
`after`), the growth record is authored as a claim (no
`from`), and one landing act chains the claims in landing
order, assigns each growth claim its `from` from the
landing base's chain (`tools/baseline_growth.py --assemble`,
replacing the retired `--append`), and renders the ledger.
The baseline pawl is restated to judge the two shapes — a
branch's claims and append-only records; a landing judged
whole, its folds materialized and its records chaining
byte-exact across the act's moves — and the landed read
names claims left standing. The hand composition the old
form forced when branch and main both raised the same bank
(the record-by-record cures of #2896's and #2023's landings)
cannot recur: the chaining is allocated where the merge
happens, from the standing heads, by construction.
