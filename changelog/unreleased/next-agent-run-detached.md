bump: minor
ship: yes
kind: fixed

A generation run on the agent route, started through the MCP
surface, is now owned by a detached worker process whose lifetime
is the run's — not the starting session's. A session that ends,
ordinarily or in a restart, no longer takes its standing jobs with
it: the run's step request, heartbeat and filing publish from the
worker, and any later session reads the run back and answers it as
before. Where no worker can be started, generate_start refuses in
plain words naming the lifetime binding, before any work is
accepted.
