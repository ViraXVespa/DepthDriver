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
