bump: patch
ship: yes
kind: changed

The VRAM figures restated in docs/VRAM.md and the hardware profiles are no longer restated by hand (issue #2110): `python tools/vram_check.py --write` rewrites every restated MiB figure from workflows/catalog.yaml — the one place a peak lives — and recomputes the Fits cells of VRAM.md's table through the 16 GB profile's own fit computation (`depthdriver.core.profiles.fit`); the check that runs on every PR now fails on a stale Fits cell as well as on a stale figure, so a catalog measurement lands by editing the catalog and running the write, never by editing the copies. GB figures stay prose readings under the check's tolerance — they are readings of runs, not restatements of the catalog integer — and the profiles' four still lines, which stated Klein's peak as "8.73 GB", now state it in the MiB form the write owns, as their multi-ref lines already did.
