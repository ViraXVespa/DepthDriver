bump: patch
ship: yes
kind: fixed

The standing size baselines stand re-saved whole under the
prove judges' widened scope. In the GR #1942 restoration the
file-cap judge came to measure every .py/.gd file the repo
carries and the docs-size judge to sweep protocol/ and state/
(GameRight PRs #1980, #1981 and #1982), so the committed
baselines no longer read current: 128 newly in-scope files
stood unrecorded in the file-cap baseline, five standing
protocol pages unrecorded in the docs baseline, and
ROADMAP.md's entry stale where the layout resolver no longer
enumerates it. The machinery's whole-set re-save banks both
baselines at the tree's measured sizes, each raise recorded
on its entry under this issue with its growth record beside
it, so the prove and guards contexts read the standing
baselines current again (DD #2810).
