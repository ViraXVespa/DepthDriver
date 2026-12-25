bump: patch
ship: no
kind: fixed

The package version now reads from the tree it is running in. Before, a source checkout read the installed package metadata whenever a distribution was installed, and that metadata is a snapshot of whenever the install happened — after the 0.3.0 line opened, the repo venv's stale 0.2.0 install shadowed the project's own pyproject.toml indefinitely, and the version-source test failed in any environment carrying a stale install (issue #2486). A checkout now reads its own project file — the one source the test names — and the installed metadata governs only a true installed layout, where it is that same file's content carried by packaging. The version is still never restated as a literal.
