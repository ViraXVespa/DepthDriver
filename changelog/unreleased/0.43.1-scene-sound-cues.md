bump: patch
ship: yes
kind: added

Story scenes can name sound cues (issue #2543). The story-scene type's panels step now carries the sounds brick and the `sound` action — the npc dialog step's form — so a scene declares each cue by name with its class and what it sounds like, and the beats table gains a `cues` column placing declared cues on beats. The film compile carries each filmed panel's resolved cues on its segment as data beside its lines, naming a cue the scene does not declare in the plan's notes instead of dropping it; `dd check` judges a cue name declared twice and a beat naming an undeclared cue, and does not judge a declared cue no beat names. The export already carried any section's sounds into the contract's `audio`, so a scene's declared cues reach the game with no new delivery code.
