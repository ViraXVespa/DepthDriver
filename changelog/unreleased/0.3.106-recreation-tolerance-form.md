bump: minor
ship: yes
kind: added

Recreation verdicts gain a measures-tolerance form (issue
#2829). A manifest may now carry a top-level `recreation_forms`
record, keyed by workflow case, stating the form a case entry's
recreation is judged under. Byte-identity — the standing form,
and the form every case stands under until a record says
otherwise — holds a recreated mesh to the enrolled sha256 and
the enrolment measures exactly. Measures-tolerance, for a
generation class proved byte-nondeterministic by a determinism
read the record names, reads the sha but does not hold it, and
judges the recreation on its recorded measures (verts, faces,
pieces, largest_share) inside stated bands: relative for verts
and faces, absolute for largest_share, a count slack for
pieces. `meshset recreate plan` states each case entry's form
beside its mode, and a new `meshset recreate judge` verb judges
a home of re-run meshes and prints the verdict records whole —
the form that judged each entry, every measure's read against
its band, and the sha's standing. The standing manifest records
`workflow:hi3d-int8` under the tolerance form (verts and faces
±5%, largest_share ±0.02, pieces slack 1), earned by DD #945's
determinism run: three repeats under a fixed seed disagreed
with each other while the hunyuan control reproduced its
enrolled mesh byte-for-byte in the same job.
