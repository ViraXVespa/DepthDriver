bump: patch
ship: no

The file-cap cutback opens (issue #2023, #913's doctrine): the
grown files in the growth record come back toward the 10,000-byte
floor at zero behaviour change, one file per PR, cheapest first.
First is `depthdriver/smoke/docissues.py` — 10,005 bytes, born
over the cap in #2043's landing — whose GitHub issue-state read
(`github_repo`, `issue_state`) now stands in a new sibling,
`depthdriver/smoke/ghstate.py`, moved verbatim; docissues
re-exports both names, so the watcher's deferral and the studio
count keep their one import and every standing call site is
untouched. docissues stands at 8,351 bytes and leaves the file-cap
baseline; ghstate stands at 2,321. The remaining grown files stay
denominated on #2023 for the staged pass's next PRs.
