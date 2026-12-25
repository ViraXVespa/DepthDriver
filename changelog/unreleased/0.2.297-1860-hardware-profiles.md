bump: patch
ship: yes
kind: fixed

Saving a hardware profile now refuses a body whose picks are not a list of objects, or whose offload is not an object, with a 400 in plain words (issue #1860). A download's setups and accepted must each be a list of strings, checked the same way. A string, a list, or a null in the wrong place used to raise an error inside the handler, and the client got a bare 500 — or a string was split into characters and answered as unknown setup names.
