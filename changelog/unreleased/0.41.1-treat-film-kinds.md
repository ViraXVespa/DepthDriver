bump: patch
ship: yes
kind: added

The treatment kinds cover the grammar the films use (issue #2718):
`block-glitch`, a seeded block-corruption form — whole blocks
displaced or flattened, unrecoverable, and never splitting channels,
so a monochrome frame stays monochrome where the slice form of
`glitch` could not speak that grammar (the standing `glitch` kind is
unchanged); `posterise`, each channel quantised to a level count
that shrinks with strength; and `negative`, the frame inverted,
mixed in by strength. The new kinds stand in the treatment
vocabulary's registry beside the applier's list, in the fixed
application order. The `img treat` result now names its output by
the absolute path it landed at, instead of a relative path under
the caller's working directory.
