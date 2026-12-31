bump: patch
ship: yes
kind: fixed

The composite job's result now carries the elements account
(issue #3223). The composite flow's record has carried it since
the bound state was composed from declared elements (issue
#3214) — every element performed, or named unperformed with its
cause — but the studio's composite step picked only the lays,
the treatments and the effects into the job result, so the
account was unreachable through the MCP job route and a reader
had to run the flow in-process to see it. The step now picks
the elements account beside the other three, in the record's
own form; a panel declaring no elements carries an empty
account, not no account.
