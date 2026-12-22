bump: patch
ship: yes
kind: fixed

Studio model downloads, benchmark batches, and reference fills can no longer start twice from one double tap (issue #1862). Each run's state has its own lock, and the check that a run is already going and the flag that says it is going now happen together, before the slow planning, and the flag is given back if the start is refused.
