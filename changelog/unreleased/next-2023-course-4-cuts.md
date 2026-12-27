bump: patch
kind: changed
ship: yes

- File-cap cutback, DD #2023 (course 4, resumed and batched): three files stand back under the 10,000 floor and out of the file-cap baseline. `tests/unit/test_smoke_signals.py` stands at 6,539 bytes; the primitive fold family stands verbatim in the new sibling `tests/unit/test_smoke_signals_primitive.py` (4,545 bytes), and the two modules' tests pass whole (20 tests). `depthdriver/blender/rig_judge_measure.py` stands at 9,669 bytes; the pieces family stands in the new sibling `depthdriver/blender/rig_judge_pieces.py` (1,829 bytes) as `measure_pieces()`, proved equal to the in-line form on synthetic data. `tests/unit/test_hardware.py` stands at 6,866 bytes; the request-shape contract family stands verbatim in the new sibling `tests/unit/test_hardware_shapes.py` (4,379 bytes), and the two modules' tests pass whole (15 tests). The suite and code-map records name the new modules beside the old.
