bump: patch
ship: yes
kind: fixed

A cutout part whose name folds to rest or stack is refused in the same words as two parts that would share a layer file, so the rig never writes that part over its own rest.png or stack.png (issue #1877).
