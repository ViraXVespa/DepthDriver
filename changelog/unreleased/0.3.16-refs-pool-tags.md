bump: patch
ship: yes
kind: added

A subject's reference pool entries now carry tags (issue #2561): free-form
words a classification of the pool is recorded in — by form, by treatment,
by any dimension a packet would select on. The words are the game's own
vocabulary, open by design. Tags are written at filing (refs_add's tags
argument, `dd data refs-add --tag`) or onto a standing entry through the
new refs_tag verb (the MCP operation, `dd data refs-tag`: add, remove, or
set the whole list) — the verb a sort of a pool is recorded with, entry
by entry. The run read carries each entry's tags (a
video entry's derived frames carry the video's), and a run's pick or drop
can now name a tag: the pick is fed every current entry carrying it, in
pool order, so "seed this panel from the film-design entries" is a
selection the tooling honors. An entry's own path or file name still wins
over a tag, and a pick naming nothing at all still refuses in plain words.
The subject schema and the store's write-path check both state the shape:
a list of words.
