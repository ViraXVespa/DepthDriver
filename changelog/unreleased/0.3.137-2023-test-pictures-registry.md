bump: patch
kind: changed
ship: yes

- File-cap cutback, DD #2023: `tests/unit/test_pictures_registry.py` stands at 6,489 bytes, back under the 10,000 floor and out of the file-cap baseline. The legacy-fold family — the `legacy_doc` fixture and the two tests that consume it (the fold on load, and conflicting standings merging by the latest stamp) — stands verbatim in the new sibling `tests/unit/test_pictures_registry_legacy.py` (5,073 bytes); the suite record names the new module beside the old.
