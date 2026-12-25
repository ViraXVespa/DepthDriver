bump: minor
ship: yes
kind: added

Generation gains a second route (issue #1808, the route-neutral step
contract; design in design/generation-backends.md). A run is planned
once by the one composer and executed by a registered backend
(`depthdriver/drivers/backends.py`): `comfyui`, the local route —
the execution the run path always performed, moved behind the
contract unchanged — or `agent`, an agent's own image/video tools
standing in for the GPU system. The agent route writes the step
request (schema `dd.step-request/1`: the composed prompt and
negative, the reference pictures with their role records, the
output spec) into a session folder and waits; the agent generates
from it and answers with the artifact files, through `dd run-answer`
or the new MCP `generate` family (`generate_start`,
`generate_answer`, `generate_status`). Execution through the seam
is a job of record in the one job registry (`drivers/execute.py`),
so a substituted run is watched and cancelled through the standing
job surfaces, and when it lands, every artifact — still, clip,
sound or mesh — is registered on the subject's picture registry
carrying the step record: the route actually used, the tool, the
artifact's sha256 computed at filing, the references used, the
prompt, and the cost when the route reported one.

A game declares its route at project setup in a new `[generation]`
section of `depthdriver.toml` (schema updated; the `dd init`
template shows it): the backend, and for the agent route its tool
name and the capabilities its tools hold, from the closed vocabulary
(text-to-image, image-edit, multi-reference, image-to-video,
first-last-frame, audio). What a step requires is derived from its
plan, and a step the declared backend cannot satisfy is refused in
plain words at planning time — on a live run and on a dry one —
naming the missing capability and where the declaration lives; an
agent route with no declaration holds no capabilities. `dd run`
gains `--backend`; with no backend named anywhere, a run takes the
local route exactly as before.
