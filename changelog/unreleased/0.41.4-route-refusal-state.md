bump: patch
ship: yes
kind: added

A generation route's refusal now returns as structured panel-level
state (issue #2715). The agent route's answer protocol gains a
refusal answer form — `{"refused": {"kind": ..., "message": ...}}`,
the kind in the answering route's own vocabulary and the message
the route's own words — written by `dd run-answer --refuse` or the
MCP `generate_answer`'s refusal arguments, and named in the step
request's own answer instructions, so an answering side whose tools
decline a request (a safety check is the filed evidence) answers
the refusal instead of leaving the wait to time out. The waiting
backend raises it as a `RefusalError` carrying the panel, the kind
and the message, and the generate job's record carries the refusal
as an event with that record as data. The cure carries refusals; it
never weakens, routes around, or rewords past a check that made one.
