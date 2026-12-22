bump: patch
ship: yes
kind: fixed

`python -m depthdriver` run from a game's own folder no longer fails
with an ImportError. The game's content tree is also named
`depthdriver/`, and `python -m` was importing that folder instead of
the installed package (issue #1867). The entry points step past that
folder and load the package. `dd` stays the entry point.
