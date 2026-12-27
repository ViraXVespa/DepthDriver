bump: patch
kind: changed
ship: no

- The doctor, tool discovery and the starter template's root moved out of the CLI handler into setup-side machinery homes (DD #1794, move M1): the doctor stands in `depthdriver/setup/doctor.py`, Blender and Godot discovery in `depthdriver/setup/discovery.py`, and `TEMPLATE_DIR` in `depthdriver/setup/paths.py`. The four framework→`cli.main` import edges stand at zero — the drivers, the Godot trial and `dd setup`'s finishing check call the setup side directly, and `dd doctor`'s handler calls it the same way. The doctor's one direct store read (whether a subject holds a 3D body) is routed through the Studio: the subjects surface carries `holds_a_body`, and the doctor asks it there.

- The landing form, recomposed under the cured coupling (the same change): with the coupled GameRight checkout advanced to live main, the baselines derivation chained the change's claims, materialized the baselines fold in the change, and the growth claims stand assembled against the base — the shape the baseline pawl judges as a landing — and the generated surfaces (the two baselines and the GameRight workflow) stand re-rendered by the current tool, so the board's generated read and the pawl read the same form.
