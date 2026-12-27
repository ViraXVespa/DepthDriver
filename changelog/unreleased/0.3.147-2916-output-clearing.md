bump: patch
kind: fixed
ship: yes

- A generation run's close now clears its own outputs from the ComfyUI server's output folder: the fetch harvests what the run's record carries, the run removes the rest of its own files from the folder, and the clearing account (or the residue it could not clear, named) rides the run's record (#2916).
