# Controller button glyphs

Input prompts in a game should show the button the player is actually
holding. DepthDriver ships that artwork as content: **glyph sets** — one
set per controller family, drawn once, approved once, and adopted into a
game as ordinary `ui` subjects, so the glyphs travel through the same
check and export contract as every other subject.

Two sets ship in the box: `xbox` (Xbox Wireless Controller) and
`playstation` (DualSense Wireless Controller). A game can add its own set,
or override a shipped one, by putting a pack at
`depthdriver/glyphs/<set-id>/glyphs.yaml` in the game folder — the game's
copy wins over the builtin one with the same id.

## The canonical prompts

A set is written against a fixed list of **canonical prompt identities** —
the prompts an input system can name, independent of any one controller.
Every set must declare every identity, either as a drawn glyph or as
`missing` with the reason in plain words. A set may not silently lack a
button, and a missing button is never faked with another platform's mark.

| Canonical prompt | Xbox | PlayStation |
|---|---|---|
| face-bottom | A button | Cross button |
| face-right | B button | Circle button |
| face-left | X button | Square button |
| face-top | Y button | Triangle button |
| bumper-left | LB | L1 button |
| bumper-right | RB | R1 button |
| trigger-left | LT | L2 button |
| trigger-right | RT | R2 button |
| stick-left | Left stick | Left stick |
| stick-right | Right stick | Right stick |
| stick-left-press | Left stick button | L3 button |
| stick-right-press | Right stick button | R3 button |
| dpad | D-pad | Directional buttons |
| dpad-up | D-pad up | Directional button up |
| dpad-down | D-pad down | Directional button down |
| dpad-left | D-pad left | Directional button left |
| dpad-right | D-pad right | Directional button right |
| centre-left | View button | Create button |
| centre-right | Menu button | Options button |
| system | Xbox button | PS button |
| share | Share button | **missing** |
| touchpad | **missing** | Touch pad button |

The two gaps are honest ones:

- **share on PlayStation** — the DualSense has no Share button (the
  DualShock 4 did). Capture lives on the Create button, so there is no
  separate glyph; a prompt for capture on PlayStation should use
  centre-left (Create).
- **touchpad on Xbox** — no Xbox controller has a touch pad, and no Xbox
  button reports a touch surface, so there is nothing honest to draw.

The DualSense MUTE button is deliberately not a canonical prompt: it is a
system function (microphone mute), not a gameplay input a prompt would
name.

## The pack format

A set is one file, `glyphs.yaml`, fitting `dd.glyphs/1`
(`schemas/glyphs.schema.json`): the set's id, label and version, the
sources that governed it, production notes, and one entry per canonical
identity. A drawn entry carries a **drawing spec** — a short list of
shapes (circle, rect, line, poly, arc, text) on a 96-unit grid, with hex
colours. A missing entry carries the reason instead. DepthDriver refuses,
in plain words, a set that names an unknown identity, declares one twice,
gives an entry both a drawing and a missing reason (or neither), or
leaves a canonical identity undeclared.

## Why the glyphs are drawn, not generated

The repo rule is workflow-first for anything that makes pixels — with a
standing exception for deterministic drawing, the same one the test card
and the smoke judges use. Button glyphs are that case, for three reasons:

- The marks are simple geometry with published identities. A drawing spec
  reproduces them exactly, every time, on every machine; a generative
  workflow would drift, and a drifted trademark is worse than no glyph.
- The spec is data a person can review in a diff — a colour or a radius
  changes in one visible line.
- Rendering needs no GPU and no ComfyUI, so the sets work everywhere
  DepthDriver does, including practice mode machines.

The renderer (`depthdriver/glyphs.py`) supersamples the spec and writes
transparent PNGs. UI discipline applies as usual: the standard square
canvas, no mipmaps expected of the reader, and no baked prose — the only
letters on a glyph are the button's own mark (A, B, LB, L3 …), which is
the glyph itself, not caption text.

## Adopting a set into a game

```
dd glyphs list                      # the sets on offer, and the coverage table
dd glyphs render xbox --out pics    # the set as PNGs + a labelled contact sheet
dd glyphs add xbox                  # adopt into the game in this folder
dd glyphs add playstation
```

`add` creates one `ui` subject per drawn glyph, named
`glyph-<set>-<prompt>` (for example `glyph-xbox-face-bottom`), with the
rendered PNG kept as its approved picture and both steps marked done.
The subject's art data records the set id and version, the canonical
identity, the platform button's own name and its position, so the game's
reader can answer "which picture is the face-bottom prompt on Xbox?"
from the export alone. Re-running `add` skips subjects that already
exist and says so.

From there the glyphs are ordinary subjects: `dd check` validates them,
and `dd data export` / the per-subject export carry their records through
the export contract (`docs/EXPORT.md`). As with sound, the contract
carries the *data*; the picture file itself lives at the subject's kept
path, which the record names.

## Sources, and the trademark position

The artwork is original — drawn to the platforms' published button
identities, never copied from platform asset files. Each pack records its
own sources and notes in full; in short:

- **Xbox** — button names, positions and the letter colours are
  Microsoft's published controller identities. Microsoft publishes no
  public geometry or clear-space spec for third-party prompt art, so the
  set follows the published identities conservatively; the hex values in
  the spec are this set's rendering of the published colours, not a
  Microsoft hex specification.
- **PlayStation** — button names and functions are from PlayStation
  Support's official DualSense documentation and Sony's published spec
  sheet; the shape colours (Triangle green, Circle red, Cross blue,
  Square pink) are the platform's long-standing published identities,
  rendered here as hex approximations for the same reason. Sony's
  depiction rules live in its partner programme and are not public. The
  Create button's mark — three separate bars radiating upward — was
  checked against Sony's own DualSense product photography. The Options
  button carries no printed icon on the hardware; the set draws the
  three-line mark Sony's own software uses for it, and the pack says so.

Button names and marks remain their owners' trademarks. The sets depict
button identities so a game can name the player's own controller in its
prompts — the nominative use every platform's prompt conventions assume.
