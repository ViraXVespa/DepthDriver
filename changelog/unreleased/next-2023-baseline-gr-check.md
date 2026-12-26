bump: patch
kind: changed
ship: yes

- File-cap cutback, DD #2023: `tools/baseline_gr_check.py` stands at 7,803 bytes, back under the 10,000 floor and out of the file-cap baseline. The locate-and-name family (`find_gameright`, `coupling_stamp`, `tooling_version`) stands verbatim in the new sibling `tools/gameright_locate.py` (3,142 bytes); the gate imports the three names and behaves exactly as before. The gate's test follows the moved code: its no-install case patches the locator's own `shutil`/`Path` namespace, the verdict unchanged.
