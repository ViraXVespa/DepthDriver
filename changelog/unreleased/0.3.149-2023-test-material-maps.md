bump: patch
kind: changed
ship: yes

- File-cap cutback, DD #2023: `tests/unit/test_material_maps.py` stands at 3,735 bytes, back under the 10,000 floor and out of the file-cap baseline. The material-map function family — the disc builder and the height, roughness, emissive and lit-preview tests — stands verbatim in the new sibling `tests/unit/test_material_maps_functions.py` (7,163 bytes); the suite record names the new module beside the old. The tests pass whole across the two modules, unchanged (16 tests).
