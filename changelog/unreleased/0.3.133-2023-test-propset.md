bump: patch
kind: changed
ship: yes

- File-cap cutback, DD #2023: `tests/unit/test_propset.py` stands at 6,711 bytes, back under the 10,000 floor and out of the file-cap baseline. The drawn fixture family (the palette, both declared specs, the piece drawings and the two whole-set composites) stands verbatim in the new sibling `tests/unit/propset_fixtures.py` (3,984 bytes); the test imports the names and behaves exactly as before — its 14 tests pass whole, unchanged.
