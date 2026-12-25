bump: patch
ship: yes
kind: fixed

The meshset eval runner's ending is denominated (issue #2324): a
live run now counts its readings against the run's own denomination
— every model × representation × entry cell owes the run's reading
count — and a run that ends short of it is a partial run, named as
one in the written record (a `run` block: readings completed of
denominated, and each incomplete cell with the count it reached),
in the printed summary, and in the exit state (3), instead of
reporting success on the readings that happen to stand. When
ComfyUI died mid-run on 2026-12-16, job p8bm exited reporting
success on 24 of 78 readings, and the missing 54 were invisible to
every reader downstream. A complete run exits success as before;
recorded mode — evidence being re-scored, its omissions the file's
own facts — is unchanged.
