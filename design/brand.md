# Brand assets coverage

Status: record

A product's brand is declared, not improvised. Before this coverage,
every marketing surface started from faked typography — the GameRight
ad's wordmark was a system font rendered in Pillow, a face the product
never chose — because no product carried a brand a surface could build
from. The coverage is three parts, all in `depthdriver/brand.py`
(package shell), behind `dd brand`.

## The declaration

A project carries `brand.yaml` (schema `dd.brand/1`, checked against
`schemas/brand.schema.json` plus the semantic rules the schema cannot
say) in its own tree — a product's repo, not necessarily a DepthDriver
game store; `dd brand` finds it by walking up from the working folder,
or by `--game`. It declares:

- the **wordmark**: its text, the face and weight that draw it, the
  token colour it renders in, optional tracking;
- an optional **mark** (the name-free form's text);
- the **brand type**: named faces, each a font file the project itself
  carries, with the weights it may be used at. A face counts only as a
  file inside the project — an absolute path, a path out of the
  project, or a file that is not there is refused, and a declared
  family must match the file's own, so a system default cannot be
  declared by accident and one face cannot be carried under another's
  name;
- the **lockup rules**: the forms that exist (`horizontal`, `stacked`,
  `wordmark`, `mark`), clear space as a fraction of lockup height, the
  heights surfaces consume, and the minimum height a lockup may be
  used at;
- the **design tokens**: colours by name, spacing, and motion timings
  (the durations a video build reads — the content side of title
  animation, #2078).

The brand's content is the product owner's call, per product. The
tooling invents none: the three products' own declarations are their
own work, filed when those calls are made. This coverage is proved
against a fixture brand only.

## Derivation

`dd brand derive` renders every declared form at every declared
height from the declaration alone and writes `brand-manifest.json`
(schema `dd.brand-manifest/1`) beside the PNGs (default folder:
`brand/` in the project): each lockup's sha256, the declaration's
sha256, each face file's sha256 and family. Regenerating on a
declaration change is the only way lockups come to exist; a manifest
whose declaration hash has moved is stale and re-derives rather than
being trusted.

## The prove check

A surface that claims the brand records what it used — a surface
record (schema `dd.brand-surface/1`): the lockup files, font files
and colours, files by sha256. `dd brand check` judges the record in
the prove family's standing classes, every failure named with its
remedy:

- a lockup whose hash no derivation produced is **drift** — hand-made
  or stale; remedy: derive and build from the derived files;
- a font file the declaration does not carry is a **claim** failure —
  a substituted or system face; the failure names the declared faces
  and the remedy is to render with one;
- a colour no token names is a **claim** failure; the remedy names
  the nearest token;
- a character the rendering face cannot draw is a **claim** failure
  (#2148): the record may carry the literal text the surface renders
  (`texts` — plain strings, or `{text, face}` entries naming the
  declared face that renders them; the same corpus can be handed to
  the check with `--text` / `--text-file`), and the check verifies
  every character against the cmap read from the face file itself.
  Text naming no face is judged against the union of the faces the
  surface used. The failure names the uncovered characters; the
  remedy is to change the notation to covered characters, or carry
  a face that has them. Before this leg, a surface passed whose
  declared faces lacked characters it printed — the GameRight ad's
  ⟨ ⟩ slot brackets in faces that do not carry them, printing as
  empty boxes — because derivation, declaration and tokens were the
  only things judged.

The acceptance shape: a surface built from the derived files passes;
the same surface with a substituted system font or an off-token
colour fails, named, with the remedy. No surface in the proof starts
from faked typography.

## The #2078 fence

Title animation (#2078) is clip-shaped rendering; its content is this
declaration's. With this coverage landed, #2078's build may assume:
the lockup forms and files exist by derivation (it animates derived
files, it does not render type itself), the motion tokens are the
timings it reads, and `dd brand check` is the judgement a finished
title's surface record answers to. What remains fenced to #2078: the
animate-type operation itself — reveal, tracking and moves over a
lockup — and its easing, which is that set's own filing. Brand
coverage derives stills and tokens; it animates nothing.
