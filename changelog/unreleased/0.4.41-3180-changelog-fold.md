bump: patch
kind: changed
ship: no

The changelog check no longer stands as its own job in the
generated checks workflow: it runs inside the surfaces job,
as an ungated step on pull requests, so the coupled setup —
two checkouts and the install — is paid once for the small
checks instead of once per check (issue #3180, on the census
of issue #2843). The surfaces job's checkout now stands at
full history, the form the check's three-dot diff needs.
The check's verdict is posted as a companion check run under
its own name, `changelog`, so the required context the merge
gate reads is carried unchanged; the fold is declared in
design/ci-deviations.toml.
