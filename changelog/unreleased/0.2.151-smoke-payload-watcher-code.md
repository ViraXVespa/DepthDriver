bump: patch
ship: yes
kind: fixed

Smoke payload: staleness is no longer judged by the serving
process's own checkout (issue #2322). The watch's lock now records
the checkout its code lives in beside the code stamp, and while a
live watch stands the studio derives the Smoke page's cases with
the watch's code — read fresh from the watch's checkout — so a case
the watch completes under current code reads with its recorded
verdict on the next read and the counts move when the drain moves.
The payload names the serving process's own code standing behind
the watch's (code_behind_watcher), and when the watch's code
cannot be read fresh the serving code's figures stand with the lag
named against the watch's code (code_lag) instead of silently
judging the record by the wrong code. Gate 3's clear and the
recheck fire condition read these counts; both were unmeasurable
while the derivation was the serving checkout's.
