bump: patch
kind: fixed
ship: yes

A macos-6gb run that hits a Metal GPU timeout reports that timeout.
When Metal stays unavailable after that timeout, the ComfyUI start
says the device stopped answering and that a machine restart brought
it back. The start still does not fall through to CUDA.
