bump: patch
ship: yes
kind: fixed

The typeset step no longer renders declared lettering as silent
placeholder boxes. The standing face is Pillow's embedded subset
(it holds no CJK glyphs), and a character outside it drew as the
face's missing-glyph box with nothing in the render's account:
the CCTV clock family's declared 通道01 stood as boxes in every
typeset still (issue #3080). The rendering hand now reads each
lettering row's text against the face before drawing it — a
character is missing when its mask is the face's missing-glyph
box — and a row holding a missing character is not drawn. Its
account entry names the missing glyphs as a refusal, in the
account's standing unperformed form: the glyphs with their
codepoints, and the note that a declared character the face
cannot render is refused by name, never drawn as a placeholder
box. The read is face-agnostic, so it stands under any face the
register holds; glyphs no carried face holds are named the same
way. A face with CJK coverage for the mono register stands as
the named remainder on the issue: it builds on this refusal's
floor once a mono CJK face is landed in the product.
