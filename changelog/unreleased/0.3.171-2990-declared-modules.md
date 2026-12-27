bump: patch
kind: fixed
ship: no

- The declared-deps completeness read now judges the declaration instead of the judging environment (DD #2990): a distribution that does not stand installed in the reading environment answers from the declaration's own module mapping — pyproject.toml's `[tool.depthdriver.declared-modules]` table, carrying PyYAML → yaml, Pillow → PIL, opencv-python-headless → cv2 — instead of its normalised name, which read cv2 as undeclared on any tree whose environment lacked the cv set, pristine main included. Installed metadata remains the exact answer where a distribution stands installed, and the read verifies the table against it: an entry the metadata contradicts, or a distribution whose metadata provides modules beyond its normalised name with no entry standing, is named as a problem. The guard still fails on every import no declared dep carries.
