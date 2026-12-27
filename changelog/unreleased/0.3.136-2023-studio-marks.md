bump: patch
kind: changed
ship: yes

- File-cap cutback, DD #2023: `depthdriver/studio/marks.py` stands at 3,393 bytes, back under the 10,000 floor and out of the file-cap baseline. The Verify screen's pending-checks method stands verbatim in the new sibling `depthdriver/studio/verify.py` (7,747 bytes) on its own mixin, which MarksMixin composes, so the backend meets it exactly where it did. The code-map's Studio row names the new sibling.
