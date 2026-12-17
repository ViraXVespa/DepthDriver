bump: patch
ship: yes
kind: fixed

A hardware profile's left-out kinds are honoured now (issue #1775).
The community profiles leave kinds out on purpose — a [why] line with
the reason and no [models] pick — because no setup of that kind fits
the card, but picking fell back to the catalog's first workflow of the
kind, so a run of a left-out kind queued exactly the over-budget setup
the profile was written to exclude, and the doctor reported that pick
as a too-big note while nothing at run time refused it. profiles.pick
now returns no pick for a kind the active profile leaves out
(profiles.left_out names the omission and its reason); a run of such a
kind refuses in plain words with the profile's own reason ("your 12gb
hardware profile leaves review out: Left out: …"); the doctor names
the kind as left out instead of showing the catalog pick; the studio
shows no setup for the kind; and a smoke case of such a kind records
blocked with the profile's reason rather than failing. Pinning the
kind in the game's [models] still overrides the omission on purpose,
and a kind the profile neither picks nor leaves out still falls back
to the catalog as before.
