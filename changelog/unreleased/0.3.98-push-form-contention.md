bump: patch
ship: no
kind: fixed

The served demo's click-through walk stops failing under push-suite load: its menu step judges the rows' settled heights instead of a live read taken in the menu's opening ticks, and its Did-that-work step waits on the serve's own record of the answer — polling the job until the answer stands in it — before proving the page shows it, instead of racing the page's generic 15-second clock over the answer's two round-trips. Both verdicts stand: a row settled under the tap floor still fails, and an answer the serve never records, or the page never shows, still fails (issue #2831).
