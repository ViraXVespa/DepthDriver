bump: patch
ship: yes
kind: fixed

Composed film cue sheets now carry each placed cue's timestamp for
a scene whose panels state their lengths in their framing (issue
#3116). The cue sheet's timeline is the scene's declared timeline:
every panel occupies its span in it, in table order, whether or
not the panel asks for a clip — a panel the film has not reached
yet is a gap in the film, not a hole in the timeline, and the cues
standing in it are timed across it. A panel's length is its stated
`seconds` first, the designed carriage; where the row states none,
the compile reads the length the framing declares, as one whole
segment that is exactly a number of seconds — a framing carrying
none, or carrying the shape twice over, still leaves its panel
unstated, and the sheet's note names the first such panel instead
of naming each cue's own panel for it. Attempt 6's scene, which
compiled with every cue's `at` null, now compiles with all 45
placed cues timed against its declared 75.3 s.
