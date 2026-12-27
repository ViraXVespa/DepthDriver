bump: minor
kind: added
ship: yes

Delivered pictures carry their anchors (issue #2323): the
plain-files delivery's manifest — the export record of the one
route that ships production pictures — now carries, on each file
row, the picture registry entry's `anchors` object verbatim (the
crown, shoulder, hip, sole, grip and contact points staging reads,
each measured with its basis or named absent with its reason), and
names in its `anchors_absent` list every delivered picture whose
entry holds no anchors, so the absence stands stated in the record
rather than silently empty. The sidecar form is the named form: no
consumer reads metadata embedded in a PNG, and the delivery's
bytes stay the store's own, hash-named as before. Until now the
anchor points the registry and the gates held stopped at the
store, and a production picture that left DepthDriver carried
none of them.
