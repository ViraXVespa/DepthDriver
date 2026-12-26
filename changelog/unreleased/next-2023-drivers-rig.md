bump: patch
kind: changed
ship: yes

- File-cap cutback, DD #2023: `depthdriver/drivers/rig.py` stands at 7,672 bytes, back under the 10,000 floor and out of the file-cap baseline. The external auto-rigger probe family (`probe`, `probe_host`, `weight_files`, `has_python`, and the `VENV_MARKERS` / `BONES` constants) stands verbatim in the new sibling `depthdriver/drivers/rig_probe.py` (3,056 bytes); rig imports the names and behaves exactly as before. The code-map's Drivers row names the new sibling.
