bump: minor
ship: yes
kind: added

The clip tools gain animated type (issue #2078): `dd clip title` renders a
title card whose type moves — before tonight a title in a video was a still
card or animation an agent hand-rolled outside the tools, because `dd glyphs`
renders static sets and nothing in the family animated a line of type. The
caller supplies the content (the words, `--fg`/`--bg` colours, `--font`), so
brand lockups and type stay the brand side's to declare (issue #2084) and this
tool only renders. One line is drawn with Pillow, one sprite per letter, and
animated by one named move: `reveal` fades the letters in left to right,
staggered across the move; `tracking` opens the letter gaps from nothing to
`--tracking` px; `slide` raises the line from below its resting place as it
fades in. The move runs over `--dur` seconds through a named easing curve —
the stills side's own names (`linear`, `smooth`, `in`, `out`), the one
vocabulary the easing filing (#2074) brings to the clip moves as well — and
the finished card then holds for `--hold`. The result carries the render's
account: the move, the curve, the frames, the font size and the final
tracking. An empty title, a second line, an unknown move or curve, and a
move of no length are refused by name.
