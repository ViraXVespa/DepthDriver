bump: patch
kind: changed
ship: yes

- File-cap cutback, DD #2023: `tests/unit/test_env_check.py` stands at 7,401 bytes, back under the 10,000 floor and out of the file-cap baseline. The fake-machine family (the tool loader, the fake runner and the fake world) stands verbatim in the new sibling `tests/unit/env_check_fakes.py` (3,231 bytes); the test imports the names and behaves exactly as before — its 16 tests pass whole, unchanged.
