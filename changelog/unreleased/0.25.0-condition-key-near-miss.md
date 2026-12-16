bump: minor
ship: yes

`dd check` now names a mistyped condition key (issue #2121). Content
names a declared condition by key — a dialog line's, decision's or
option's `when`, a scene beat's or variant set's `when`, a scene's
trigger — and a key matching no declared condition stays the game's
own, exactly as before: undeclared keys are legal and draw nothing.
But a key one letter from a declared condition (or differing from
one only in letter case) is that condition mistyped, and as written
the content could never fire on it, silently. Such a key is now
reported as a note — never a problem — naming the content's home,
the key as written, and the declared condition it nearly names.
Games declaring no conditions hear nothing.
