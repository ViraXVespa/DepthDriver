bump: patch
kind: changed
ship: yes

- File-cap cutback, DD #2023: `depthdriver/comfy/pairs.py` stands at 9,016 bytes, back under the 10,000 floor and out of the file-cap baseline. The graph-reading family — the model-file reading, the sampling-recipe reading and its text form, with their tables — stands verbatim in the new sibling `depthdriver/comfy/pairgraph.py` (1,898 bytes); pairs.py imports the names and behaves exactly as before — the pair guard's tests pass whole, unchanged.
