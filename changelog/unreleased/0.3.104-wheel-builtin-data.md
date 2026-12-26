bump: patch
kind: fixed
ship: yes

A wheel install now ships the built-in data it reads (DD #1835): the style packs (`styles/`), glyph sets (`glyphs/`), bricks (`bricks/`) and derivations (`derivations/`) folders are mapped into the package beside `schemas`, `workflows` and `profiles`, and the package data gains the Godot trial kit (`godot/trial/*`) and the golden archive (`golden/*.json`). Before this, a package install silently listed no style packs and no glyph sets, the trial command reported its kit missing, and the golden check believed no archive had been committed. The wheel smoke in `tools/check_pr.py` now asserts the shipped data — `dd glyphs list` names a built-in set, the style-pack listing is non-empty, the trial kit stands in the installed package, and `dd golden --list` finds the archive — and the trial delivery's missing-folder message names the trial kit rather than the testbed.
