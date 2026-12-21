# How DepthDriver Works — The Brand System

The brand system holds a project's visual identity as stated data: a brand declaration — the project's palette and type — that lockups are derived from and checked against. Instead of a look being re-decided in every artifact, the declaration states it once, and what gets built from it can be checked back against it.

## Features

- **A brand declaration** — a project's palette and type, stated as data (`depthdriver/brand.py`).
- **Derived lockups** — lockups are derived from the declaration, not drawn freehand each time.
- **Checks** — built material can be checked against the declaration.
- **Glyph coverage** — the type side carries its glyph set with it (`depthdriver/glyphs.py`, `glyphs/`).

One honesty this page carries from the inventory: the brand *system* stands in this repo — but no brand *declaration* (`brand.yaml`) stands committed for DepthDriver itself. A declaration is per-project data; the system is what a project uses, not a declaration this repo has made for itself.

## How it interacts with the other systems

The brand system's CLI face is `dd brand`, one of the [CLI's](cli.md) named families. Its declarations and lockups are consumed by the [Studio](studio.md) and by the showcase builders (`tools/build_showcase.py`) — the surfaces where a project's identity has to show up consistently.

**Deeper:** [design/brand.md](../../design/brand.md) · [docs/GLYPHS.md](../../docs/GLYPHS.md)
