bump: patch
ship: no
kind: fixed

The laptop queue's runners now sweep a job's scraps at
completion, and the GPU lane's smoke-fallback signal reads
tenancy from job records instead of folder contents (issue
#2353, blind-hook cure). A step process's output `.tmp` pair and
wrapper were removed at the job's end with failures silenced: a
process the job spawned could inherit the output handle and
hold the pair past the job's exit (the GR #1091 postmaster's
shape), leaving orphan scraps standing in `running\` — where
the signal, parsing the queue status text's file listing, read
them as a live productive tenant for six polls while the lane
stood empty. The completion act now retries the removal and
names any surviving scrap in the job's log, and each runner
sweeps its lane's running folder between jobs, naming what it
takes in `runner.log`. The signal's tenancy evidence is the
queue's own records, read over ssh: a job stands iff its job
file stands in `running\`, its last-activity is the newest of
the job file's and its output streams' mtimes, and a standing
job silent past 1800 seconds is named stalled, never a tenant.
The protocol's "Scraps and tenancy" section states the rule.
