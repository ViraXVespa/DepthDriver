bump: minor
kind: changed
ship: yes

- The scaffold template is the project template (DD #1785, piece 2 of the de-gaming rework): `depthdriver/templates/game/` is now `depthdriver/templates/project/`, every in-repo lookup moved in the same act, and the template's own copy is project-framed — the header reads "DepthDriver project config", the style lock is the project-wide lock, its default prompt opens "Project art", and the coverage comment reads "What the project already uses". No config key or value's meaning changed; existing projects' own config files are untouched.
