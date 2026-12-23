bump: patch
ship: yes
kind: added

The laptop queue's protocol record states two contracts in the open. A feeder job script's ending is conditional (DD #2335): a RUN-COMPLETE job-result stands only when every denominated run produced — a judged exit, and the case's entry advanced past the job's standing snapshot — and the other branch writes RUN-TROUBLE naming the state and exits non-zero; the stage-time preflight refuses a script whose completion claim carries neither mark. And a dispatched feeder entry's record carries its job identity in the field dispatched_job_id, written by the dispatch act itself in the registry write that marks the entry dispatched (DD #2560), so a reader walks entry to job to the job's own outcome.
