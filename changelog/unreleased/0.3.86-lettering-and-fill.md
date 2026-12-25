bump: minor
ship: yes
kind: added

A story scene's detail layer gains its two authored faces (issues
#2553, #2584 — grouping 23, slice 1). Lettering now stands as
storyboard data: a lettering table on the panels step declares
typeset text as a panel's content — its key, the text itself, its
typesetting as direction (face, weight, placement, scale) and its
hold, entry and exit in the timing form. Lettering renders
deterministically: it rides the panel's film segment as data for the
legs that typeset and composite, and is never spoken into a
generation prompt — text is typeset, never generated into art. And
a panel's detail can be declared generative: a fills table states
that a panel's detail layer is invented by a generation pass, and
with what latitude, instead of being enumerated. The fill speaks in
the panel's packet under its own label — the storyboard's one
sanctioned invention — and its declaration rides the segment as
data, so the line between the detail the record holds constant and
the detail it asks the pass to invent stands in the record itself.
`dd check` judges both tables like the scene's other declarations:
declared panels, standing keys and latitudes, the entry and exit
vocabularies, one fill per panel.
