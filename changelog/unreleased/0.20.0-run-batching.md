bump: minor
ship: yes

Run batching at staging time (issue #2030): the new
`tools/run_batching.py` computes the batched execution order for
a staged GPU run set before anything is submitted — runs grouped
so each model's work executes as one batch and its load is paid
once per batch, not per run. Each staged entry declares the
model(s) its run drives in a `models` list in its payload
(`laptop-queue.py stage --models`, likewise `submit --models`);
the planner reads a feeder registry, a pending-jobs folder, or a
set file and prints the dry-run read: the batches in computed
order, any run whose declaration is missing (named, never
guessed), and a warning for every model the staged order would
interleave, naming the runs involved. The composition is settled
as a co-key within plan order — batching groups inside a
priority band and never crosses one — and the feeder's contract
(dispatch only into a genuinely idle queue) is untouched: the
tool submits and reorders nothing. The staging surface is
documented in protocol/laptop-queue.md, and the planner is
covered by tests over synthetic staged sets (single-model,
two-model interleaved, missing and malformed declarations,
priority bands, multi-model runs, both input shapes).
