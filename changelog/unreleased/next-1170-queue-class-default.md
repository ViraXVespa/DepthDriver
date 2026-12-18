bump: patch
ship: no
kind: fixed

The laptop queue's job classifier no longer assigns any lane by
default (GameRight issue #1170). A job declaring no class was
stamped GPU-class in effect — "no class declared — GPU by
default" — and serialized onto the scarcest channel in the house
(GR #1091's Postgres proof, a job that never touches the GPU,
held the lane by classification while DepthDriver #2340 stood
unstaged); a `cpu` declaration carrying a declared or derived
touch was likewise promoted onto the GPU lane. Both promotions
are removed: an undeclared job is refused at submit/stage,
naming the cure, and a declared `cpu` lands in the CPU lane
whatever touches stand — touches are recorded on the payload and
named in the stamp's reason, never decisive. GPU-class in effect
now follows a `gpu` declaration only. The protocol's Job classes
section states the flipped rule.
