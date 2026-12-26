bump: minor
ship: yes
kind: fixed

The host layer names what it reads (issue #2738). The doctor's
host-file line named only the path string — and on a Windows host
carrying a packaged Python, that one string lands on different
physical files depending on the reading process's base-interpreter
package identity, so a stale stratum stood read as the host file
through one interpreter while another read the cured file, and
nothing named which file a process had read. The host layer now
carries a physical-file read — resolved path, the route that chose
it, size and changed time — and the doctor's line names that file
and the interpreter that read it, so two interpreters on two
strata show two different lines. The training runner reads each
[train] weight's identity where the pointers are consumed, before
a run folder is written: a safetensors file's size, tensor count
and dtype census from its own header (a header that does not read
as one refuses, naming the file), standing in the run record as
the citation of what was actually consumed — and on the
flux2-klein route, whose flags quantize the publisher's plain
weights at load, a weight already standing in fp8 form refuses at
prepare time, naming the weight, its form and the cure, instead
of failing inside the trainer's loader an hour into a run.
