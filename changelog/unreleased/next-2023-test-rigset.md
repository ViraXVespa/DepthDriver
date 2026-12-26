bump: patch
kind: changed
ship: yes

- File-cap cutback, DD #2023: `tests/unit/test_rigset.py` stands at 8,893 bytes, back under the 10,000 floor and out of the file-cap baseline. The synthetic enrolment family (the sound enrolment, the entry and document builders and the measured-now builder) stands verbatim in the new sibling `tests/unit/rigset_fixtures.py` (1,767 bytes); the test imports the names and behaves exactly as before — its 17 tests pass whole, unchanged.
