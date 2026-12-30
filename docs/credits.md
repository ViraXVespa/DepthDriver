# Credits and thanks

The one place DepthDriver says thank you. DepthDriver is
built by its own author and agents, but it does not stand
alone: other people's published work runs underneath it, was
studied while it was designed, and is borrowed from where a
licence allows. Each entry names the work, its author, and
what it is thanked for. A credit that stands anywhere else in
the tree stands here too, consolidated; the other surfaces
carry pointers to this page. The wiki's Credits page is one
of those pointers — this file is the credit.

## The substrate

- **ComfyUI** — by comfyanonymous and contributors
  ([github.com/comfyanonymous/ComfyUI](https://github.com/comfyanonymous/ComfyUI)).
  Thanked for the node-graph engine every DepthDriver
  workflow runs on: the local AI route *is* ComfyUI
  workflows, saved and driven by the tooling around them.
  DepthDriver exists because this engine does.
- **Noto Sans Mono CJK SC** — by Google and Adobe
  (© 2014–2021 Adobe), SIL Open Font License 1.1
  ([github.com/notofonts/noto-cjk](https://github.com/notofonts/noto-cjk)).
  Thanked for the monospace CJK face the typesetter takes
  as its optional download (`dd style fetch-face` fetches
  it from the project's own distribution into the machine's
  asset home beside the host file, its licence text placed
  beside it; it is never carried in this repo): a lettering
  row's CJK characters render in it as glyphs, on the same
  fixed grid as the row's Latin, where the download stands —
  and refuse by name where it does not (issues #3080, #3197).

## Prior art studied

The Author's own introduction to this list, carried verbatim
from the wiki's Special Thank You page where these thanks
first stood:

> While outlining and designing the DepthDriver system, I
> spent quite a bit of time searching and reviewing various
> open-source repos to research how other peoole have
> approached different parts of the workflow(s) DepthDriver
> seeks to solve. Since I believe an ideal open-source
> development environment is founded on acknowledging the
> works and efforts of the people who came before you, I'd
> like to document and thank the creators of the following
> repos for sharing their work with the interwebs.
>
> Thank you for producing work that generated useful
> insights and saved me a lot of trial and error in
> developing this content pipeline! It would have taken much
> more trial and error work to set up this DepthDriver
> system if they had not been kind enough to publicly share
> their own efforts:

- **agent-sprite-forge** — by 0x0funky
  ([github.com/0x0funky/agent-sprite-forge](https://github.com/0x0funky/agent-sprite-forge)).
  Thanked for showing an agent-driven sprite workflow in the
  open, studied while DepthDriver's own was designed.
- **awesome-gamedev-agent-skills** — by gamedev-skills
  ([github.com/gamedev-skills/awesome-gamedev-agent-skills](https://github.com/gamedev-skills/awesome-gamedev-agent-skills)).
  Thanked for gathering gamedev agent skills in one public
  list, read as a map of the neighbourhood.
- **GameAssetStudio** — by JaySpiffy, MIT
  ([github.com/JaySpiffy/GameAssetStudio](https://github.com/JaySpiffy/GameAssetStudio)).
  Thanked as a reference project for game-asset generation,
  studied from outside the repo — and named as prior art
  for the patterns DepthDriver takes up from it, each
  recorded where its work lives: the OKLab palette lock on
  its stills pipeline (for #1816, set-level tone drift);
  the Character Hub's frame-level repair forms,
  Single-Frame Reroll and Span Repair, with views checked
  before animating (for the character and animation flow's
  next design act); atomic world-kit exports, which
  withhold the whole export when a required piece is
  missing or changed (for the export-contract work in the
  #2313 family); and its MCP surface's organization —
  127 tools on a zero-dependency stdio server with bundled
  agent skills — with its named per-class camera profiles,
  studied as art for DepthDriver's own surfaces.
- **MarkovJunior** — by mxgmn
  ([github.com/mxgmn/MarkovJunior](https://github.com/mxgmn/MarkovJunior)).
  Thanked for probabilistic programming as a generation
  method — the idea that a system's rules can be learned and
  grown rather than only written.
- **WaveFunctionCollapse** — by mxgmn
  ([github.com/mxgmn/WaveFunctionCollapse](https://github.com/mxgmn/WaveFunctionCollapse)).
  Thanked for the constraint-collapse generation algorithm
  itself: DepthDriver's tile work (the `wfc` and `wfc-sample`
  image operations) descends from this line.
- **GameFactory-3A** — by OpenDCAI
  ([github.com/OpenDCAI/GameFactory-3A](https://github.com/OpenDCAI/GameFactory-3A)).
  Thanked for publishing a whole game-generation factory to
  study the shape of.
- **pixel-art-fixer** — by Retro-Diffusion
  ([github.com/Retro-Diffusion/pixel-art-fixer](https://github.com/Retro-Diffusion/pixel-art-fixer)).
  Thanked for pixel-art cleanup as a published practice, the
  neighbourhood of DepthDriver's grid-recovery work.
- **spritecast** — by Sunghwan0112
  ([github.com/Sunghwan0112/spritecast](https://github.com/Sunghwan0112/spritecast)).
  Thanked for sprite generation shared in the open, studied
  alongside the other sprite tooling here.
- **SpriteKiln** — by brunocpf, GPLv3
  ([github.com/brunocpf/spritekiln](https://github.com/brunocpf/spritekiln)).
  Thanked for ideas, studied and borrowed as ideas only —
  its licence is GPLv3, and no code or workflow of its
  stands in this repo.
- **Spine-AI-Generator** — by funsanity
  ([github.com/funsanity/Spine-AI-Generator](https://github.com/funsanity/Spine-AI-Generator)).
  Thanked for AI-generated skeletal animation shared
  publicly, read while DepthDriver's rigging and animation
  work took shape.

## A special thank-you

- **H3 Director Kit** — by King Stanky, MIT
  (© 2026 King Stanky).
  Thanked in a section of his own, apart from the list
  above: a working agent film pipeline — a head-director
  agent running a crew of department skills over tools
  that board, lint, gate, render, check and mix an
  episode — given to this house by its author with his
  permission to use however, and MIT-licensed besides.
  DepthDriver's film and video direction work is mined
  against it: its storyboard compiler, its prompt and
  board rules, its transition vocabulary, its
  mouth-drift check, and its per-model guides are the
  prior art the direction set reads before it builds
  (#2539–#2546, #2550).
