bump: patch
ship: yes
kind: changed

Suite-scale verification's placement is stated where seats read it, and enforced where the act happens (issue #2603). The worker-discipline record's verification statement now carries the suite law in its own words: the suites CI carries as board jobs are verified by opening the PR and reading the board's result through the watcher, never by a local suite run, and a suite run against a live failure is diagnosis — a different act that declares itself. The enforcement stands in the house's heavy queue, outside this repo: its suite class takes a `--diagnostic` declaration, stamped on the job's record, and refuses an undeclared suite submission at submit, in plain words that name the board route instead.
