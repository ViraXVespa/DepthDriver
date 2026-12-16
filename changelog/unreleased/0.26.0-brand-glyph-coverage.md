bump: minor
ship: yes

Brand check glyph coverage (issue #2148): `dd brand check` now judges
whether the faces a surface renders with can actually draw the text
the surface prints. A surface record may carry its rendered text
(`texts`: plain strings, or {text, face} entries naming the declared
face that renders them), and the check verifies every character
against the cmap read from the face file itself — text naming no face
is judged against the union of the faces the surface used, and the
same corpus can be handed in with `--text` / `--text-file`. A
character no rendering face carries fails as a claim, named by
character and codepoint, with the remedy: change the notation to
covered characters, or carry and declare a face that has them.
Before this, the check verified derivation, declaration and tokens
only, so a surface passed whose declared faces lacked characters it
rendered — the GameRight ad's slot brackets printing as empty boxes
in faces that do not carry them.
