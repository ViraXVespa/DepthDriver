bump: patch
ship: yes
kind: fixed

Ops read the style lock's palette rule whole (issue #1924): `Context.for_game` now takes the palette from `Game.style_for` — the type's palette, then the game's, then the pack's (style-packs.md §6.3) — instead of reading only the game's raw `[style] palette`. A palette carried by a style pack, or set for one type under `[style.types.<id>]`, now reaches `snap` and `snap-seq` in `dd ops`, recipe chains and review `prepare` views, exactly as it already reached the Studio actions that ask `style_for` themselves; recipe chains and review prepare pass the subject's type, and the Studio's tile frame chain passes its subject's type. Callers that know no type get the game-then-pack fallback, and a game whose only palette is the game's reads exactly as before. The snap errors now name the style lock's three palette homes instead of telling the person to set a game palette that may already resolve through the type or the pack.
