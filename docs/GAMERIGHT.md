# GameRight tooling

DepthDriver uses [GameRight](https://github.com/ViraXVespa/GameRight) as
**installed tooling** for its roadmap, code map, design documentation,
and changelog (the adoption is issue #585). GameRight is never a DepthDriver runtime
dependency: nothing in the shipped `dd` package imports it, it is not in
`requirements.txt` or `pyproject.toml`, and the repo carries no copy of it.

## The pin

DepthDriver is a non-Godot project, so the pin follows GameRight's
non-Godot (generic) path: only the six generic toolsets, no Godot
toolsets, no metapackage. The pin lives in
[`tools/requirements-gameright.txt`](../tools/requirements-gameright.txt)
at **0.1.5**, all six dists at the matched version:

- `gameright-core` (arrives with any toolset; listed for completeness)
- `gameright-look`, `gameright-prove`, `gameright-doc`,
  `gameright-media`, `gameright-img`

The six are pinned by direct wheel URL + sha256 (from PyPI's JSON API)
because pip's simple index intermittently served a stale edge that did
not know the pinned release existed; direct URLs bypass the index for
these packages.
Their own dependencies still resolve from the index.

Install into its **own** environment — never the repo venv:

```
python3 -m venv ~/.venvs/gameright
~/.venvs/gameright/bin/pip install -r tools/requirements-gameright.txt
```

## Where the roadmap lives in the tooling split

- **Editing and rendering** the roadmap is the tooling's job:
  `gameright doc roadmap` (add / set / render / check) over
  `design/roadmap.yaml`, the single source of truth (issue #587).
- **The gate** is `tools/roadmap_check.py` (run by `tools/check_pr.py`):
  it locates the pinned install and runs `gameright doc roadmap check`,
  which validates the source and fails when the renders (root
  `ROADMAP.md`, the README progress block, `roadmap-badge.json`) are
  stale. It replaced the retired `dd build-list --roadmap --check`
  gate in issue #588.
- **Reading inside `dd`** is `depthdriver/core/roadmap.py`: the MCP
  `roadmap` / `roadmap_item` tools and the studio's Verify plan list
  read `design/roadmap.yaml` directly with PyYAML. Nothing in the
  shipped package imports GameRight.

## The changelog surface (2026-12-09, issue #592)

The changelog discipline runs from the 0.3.0 line: a root
`CHANGELOG.md` (the release record; its newest heading, 0.2.0, is
the derivation base — this repo has no `v*` tags for the fallback
to read) plus one entry file per change in `changelog/unreleased/`,
each declaring `bump:` and `ship:`. The working summary is
[`changelog/README.md`](../changelog/README.md). The version is
derived, never stamped between releases:

```
$ gameright doc changelog next --root .
base: 0.2.0 (from CHANGELOG.md)
pending entries: 6
next version: 0.3.0
ships: yes
RESULT INFO action=next base=0.2.0 base_from=changelog version=0.3.0 ships=yes
```

The six pending entries seed the surface from the 0.3.0 work that
had already landed when the discipline was adopted (the studio
rebuild, `dd setup`, the `bench_result` telemetry event, the smoke
review flow, the studio name prompt, and the adoption itself);
from here on, every change carries its own entry in its own PR.
Wiring `doc changelog check` into CI is the adoption's CI step
(issue #593).

## The 0.1.5 bump: roadmap v3 and the issue tagging integration (2026-12-09, issue #606)

The pin moved to **0.1.5** and the roadmap went onto the v3
machinery the release carries:

- **Period and pace.** `design/roadmap.yaml` declares
  `mode: milestones` and carries the roadmap's period natively —
  `start: 2026-12-08`, `deadline: 2026-12-10` (the 48-hour deadline
  window; the deadline moment is 2026-12-10 14:50 CST). `list` /
  `show` and ROADMAP.md's Pace section read expected-vs-actual
  progress against it. As rendered by this change: *"As of
  2026-12-09: 52 of 65 pieces done; the schedule expects ~32 by
  now — ahead by ~20 piece(s). At the current rate the remaining
  work lands around 2026-12-10."*
- **The GitHub tie.** Every item names the issue it tracks in an
  `issue:` field, and the issues of each milestone carry the
  `milestone:<id>` label on GitHub (labels are a human act — the
  tooling never writes to GitHub; this change created
  `milestone:M11`–`milestone:M15` and applied them to exactly the
  65 issues the milestoned items claim). The holding pen's items
  carry `issue:` fields but no label — the pen has no group.
  `gameright doc roadmap issues` is the read-only drift read;
  `sync` is the one bridge back (tag on GitHub, sync, render).
- **Stretch.** The post-sprint items (#565, #566, #567) sit in the
  holding pen with `stretch: true` (Vira's 2026-12-09 ruling):
  beyond the plan, counted only once every non-stretch item is
  done.
- **New items.** The roadmap also caught up with the board: the
  Smoke review surfaces (#581–#584, #604, #622) are items under
  M13, and the adoption steps (#586–#593) are the new milestone
  M15. The in-`dd` reader (`depthdriver/core/roadmap.py`) is
  unchanged — it reads items and milestone ids only, and the sync
  machinery supersedes no piece of it.

The RESULT lines as they came back from the pinned 0.1.5 install:

```
$ gameright doc roadmap check --root .
RESULT PASS action=check milestones=5 items=65 done=52 pen=7 problems=0

$ gameright doc roadmap issues --root .
RESULT PASS action=issues repo=ViraXVespa/DepthDriver issues=72 drift=0

$ gameright doc roadmap sync --root .
RESULT PASS action=sync repo=ViraXVespa/DepthDriver issues=72 changed=0 pulled=0 imported=0 conflicts=0 dry_run=False
```

The gate (`tools/roadmap_check.py`) reads the pinned version from
the pin file's wheel names, so the bump flows through it: with the
0.1.5 install it judges and passes; with an older install it says
so in plain words and does not judge.

## First checks on this tree (2026-12-09, issue #586)

Run from the pinned install above, against this repo. Every GameRight
command ends in a `RESULT` line; these are the lines as they came back:

```
$ gameright prove deps
RESULT PASS checked=11 missing_required=0 missing_optional=1

$ gameright prove contracts
RESULT PASS commands=37 problems=0

$ gameright look context roadmap --root .
RESULT INFO target=roadmap matches=8 missing="design/routes.yaml,design/codemap.md or design/code-map.md,generated/catalog.md,CONVENTIONS.md"
```

Notes on the three:

- `prove deps` is the machine gate: it reads GameRight's own bundled
  manifest, so it takes no `--root` in 0.1.4. On this machine every
  required program is present (Python, git, ffmpeg/ffprobe, Godot 4,
  Tesseract). The one missing item is **optional** `godot-qa`, which
  lives in the Godot toolset this pin deliberately does not install;
  the two GDScript hygiene checkers degrade to a plain-words note
  without it. The manifest is one repo-wide list (Godot/Tesseract/
  ffmpeg are `required` even on the generic path) — that seam is
  GameRight's #96, recorded on #586.
- `prove contracts` checks GameRight's own command registry (every
  handler resolves, every command is in the CLI parser); it also takes
  no `--root` in 0.1.4. 37 commands — the generic surface this pin
  installs.
- `look context` is the tree-reading check: it read this repo's
  README and `design/` docs and assembled a packet, degrading to INFO
  in plain words for the surfaces this repo does not carry yet —
  `design/routes.yaml` and the code map are later #585 steps (#589,
  #590), not failures of this one.
