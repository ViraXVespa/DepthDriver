bump: patch
kind: changed
ship: yes

- File-cap cutback, DD #2023: `depthdriver/sizes/runner.py` stands at 8,484 bytes, back under the 10,000 floor and out of the file-cap baseline. One judged run and the keeping of its made picture (`_one_run`, `_keep`) stand verbatim in the new sibling `depthdriver/sizes/keep.py` (2,613 bytes); the runner imports the two names and behaves exactly as before.
