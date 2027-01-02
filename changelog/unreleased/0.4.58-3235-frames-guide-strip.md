bump: patch
kind: fixed
ship: yes

The frames-2d smoke case now feeds a strip-shaped guide (issue #3235): a new `guide_strip` fixture lays the guide figure out once per frame cell at the case's run geometry (four 256x256 cells in a 1024x256 strip), and the case feeds that strip as its control picture instead of the single square guide. The workflow's one control image spans the whole strip, so the square guide fed whole stood stretched across every cell and no frame was conditioned on the pose the frames judge reads it against — the fresh diagnostic run read frame 1 at 2% against the 80% line on exactly that feeding. The guide fixture and the judge are unchanged; the case's fingerprint moves with its fed material, so the watch's re-run is owed on the landing.
