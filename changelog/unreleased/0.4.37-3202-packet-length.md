bump: minor
ship: yes
kind: fixed

A sound run planned from a scene's declared cue sheet now
renders at the length the packet declares (issue #3202).
The cue sheet carries its timeline's span — the sum of
every panel's declared length, the compile's own
arithmetic — and a bare audio plan on the scene's step
takes that span as the run's seconds where the caller
stated none, so the step request a backend receives
states the declared length and the step record's account
carries it, on the agent route and the local route alike.
Before this, the declared length reached no request: the
request carried no seconds and the workflow graph's
saved default (8.0 s) rendered against a 75.3 s design,
silently — the length reached Attempt 7's sound render
only through the answering agent's hand-fill of the
graph. A caller who states their own seconds keeps them,
and where a panel states no length the compile can stand
behind the span stands unstated and no length is taken —
no total is invented over a gap.
