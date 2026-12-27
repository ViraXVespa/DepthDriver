bump: patch
kind: changed
ship: yes

- File-cap cutback, DD #2023: `tests/unit/test_guidecheck.py` stands at 9,155 bytes, back under the 10,000 floor and out of the file-cap baseline. The synthetic picture family — the figure, plate and circle builders — stands verbatim in the new sibling `tests/unit/guidecheck_fixtures.py` (1,636 bytes); the test imports the names, which resolve there exactly as they stood — the studio tests' figure-builder import from this module resolves through it, unchanged. The module's own tests pass whole, unchanged.
