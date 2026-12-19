bump: patch
ship: yes
kind: fixed

The mesh evaluation harness's reviewer now runs under a fixed
protocol (issue #2526), one fix for each of the three counted
miss classes the #2340 tuning line's ledger carries. Grounded
absence: the synthesis prompt instructs the reviewer to ground
every absence claim per panel — where the part should appear and
what stands there instead — and the judging voids an absence
claim whose sentence carries no such grounding, so it does not
count as a reading. Per-view observation with separate
synthesis: the harness first takes an observation ask over the
sheet (what each panel shows, one segment per panel, no
judgement), the synthesis verdict rests on that record under a
stated rule, and the judging voids a duplication claim that no
single cited view's observation supports — a cross-view sum no
longer counts. The dedicated detachment pass: a separate read
asks only whether every part is connected to the body, and its
claims settle through the standing mesh check and merge into
the reading under their own source, so detachment is asked
directly instead of depending on the general narration raising
it. The protocol lives in tools/meshset/protocol.py, wrapped
around the production reviewer construction; judged records
carry the voided claims, the pass's verdict, and the
observations each reading rests on. Whether the fixes count is
the proof re-run's to show — the class counts on the known
material under the bar discipline — and that proof is staged
behind the running mesh bar.
