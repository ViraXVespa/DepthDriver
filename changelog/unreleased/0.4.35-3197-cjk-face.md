bump: minor
ship: yes
kind: added

The typesetter gains a CJK face as an optional download:
Noto Sans Mono CJK SC (© 2014–2021 Adobe, SIL Open Font
License 1.1), fetched by the new `dd style fetch-face` act
from the Noto project's own distribution into the machine's
asset home beside the host file — verified against the
SHA-256 recorded in the product, its licence text placed
beside it — and wired as the rendering hand's fallback face
(issue #3197). The face is never carried in the repo. A
lettering row's character the standing face cannot render
is drawn from the downloaded CJK face where it stands — in
a mono row at its own full cell beside the Latin fixed
advance, so the CCTV clock rows (`…PM 通道01`) render
whole, their glyphs standing as glyphs and their tabular
grid intact — while the row's Latin stands in the declared
face as before, and the account names the glyphs the CJK
face drew. Where the download does not stand, or a
character neither face holds, the row still refuses by name
under issue #3080's form — the undownloaded refusal naming
the download act: no silent boxes, no drawn substitutes,
and no system font resolved in the face's place.
