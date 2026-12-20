bump: minor
ship: yes
kind: added

The GPU feeder's staging pickup (issue #2638): a staged entry
may declare a keep (`staging_keep`, a named reason) under which
its job's staging survives the job — the queue runner records
the keep in the job's result file and leaves the staging
standing for the harvest. The feeder removes the staging set
the job file derives (its workdir or route stem plus the
`-dd` / `-out` / `-payload` siblings, under the sweep's
exclusion guards) once the harvest is confirmed landed through
the queue client's `harvested` record; a failed harvest keeps
the staging standing, recorded on the entry and named in the
feeder's state until a desk resolves it. The queue protocol
gains the staging-pickup section: the runners' terminal-state
removal and its `staging` result record, the keep flag, the
harvest form, and the same rule in the heavy queue's spill
reconcile and the smoke substrate's generation cleanup.
