bump: minor
ship: yes
kind: added

The clip tools gain their loudness master (issue #2073): `dd clip master`
brings a clip's soundtrack to a named loudness for posting — the last audio
step before export, which nothing in the family took before tonight (a clip
could pass `audiocheck` entire and still post quiet, loud or uneven against
the platform's target). The soundtrack is measured first (BS.1770 integrated
loudness, true peak and loudness range, through the house measure in
`depthdriver.audio_measures`), one linear gain takes the integrated loudness
to `--target` LUFS (default -14, the posting target) with the true peak held
under `--ceiling` dBTP (default -1), and the delivered file is re-measured,
so the result carries the measured account, audiocheck-style: loudness, true
peak and loudness range before and after, the gain applied, whether the
ceiling limited it, and the miss against the target. The gain is linear —
the dynamics stay the mix's own — and when the ceiling binds, the gain stops
there and the shortfall is named in the result, never absorbed quietly; a
delivered file measuring more than 0.5 LU from its target is still written,
and the tool exits 1 and names the miss, the way an export over its limits
does. The picture is stream-copied: a master changes the soundtrack, not a
frame. A clip with no soundtrack is refused by name, and so is a silent
soundtrack — silence has no loudness to bring to a target.
