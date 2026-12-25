bump: minor
ship: yes
kind: fixed

Two agent-route frictions from the Attempt 4 resumed run are cured
(issues #2716, #2717). The answer wait no longer ends a job on an
answer file caught mid-write: a file that stands but does not parse
yet — zero bytes, or partial JSON — is not an answer, and the poll
keeps waiting and re-reads it, the way it already waited on a
missing file, inside the same deadline; an answer still
unparseable at the deadline ends the job with the read's own error
named, and a complete answer that is wrong in shape, family, files
or panel is still refused at once. And every MCP root tool's
surface now states each operation's arguments beside its purpose —
the required names plain, the optional ones bracketed, composed
from the operation's own schema — so a caller can form a call (a
generate_status call's one argument is `job`) from the surface
alone, without learning the shape from a refusal.
