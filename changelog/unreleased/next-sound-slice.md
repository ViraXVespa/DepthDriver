bump: minor
ship: yes
kind: added

Sounds gain a classification, and generated sounds are finished before
they ship (issues #2702, #2703 — one slice). A cue now states its sound
class — footstep, swing, impact, mechanism, pickup, interface, or the
general default a classless cue migrates under — and the class's fields
stand as data in one shipped table: how long a sound of the kind lasts,
how loud it should sit, and whether its cues are the repeated kind that
wants variations. The cue form offers the class as a choice, the sound
action can be asked by class, and the export contract states each
delivered cue's class and its fields, so a length outside the class's
range is a named defect on the generation's record rather than a
surprise of issue #610's shape. And a generated sound no longer ships
at whatever loudness the model happened to give it: a finishing pass
measures it with the ingest side's own loudness instruments (LUFS and
true peak, ffmpeg's ebur128 read), levels it to its class's target
under a −1 dBTP true-peak cap, and records the delivered loudness and
true peak on the sound's record — a sound that cannot be leveled
inside the cap carries that as a named defect on its record, not a
silent pass-through.
