bump: patch
ship: yes

Story scenes: `dd check` now validates the panel graph. Panel ids must be unique within a scene, and every panel named by a script beat or a variant set must be a panel the scene declares — the same treatment the decision graph already had, extended to the scene's panels, and applied whether or not the scene carries any decisions.
