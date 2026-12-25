bump: minor
ship: yes
kind: added

The smoke watcher's VL review phase is now metered to DD #2340's denominated specimen list (issue #2348): a new store beside the smoke ledger (vl-specimens.json) names the specimens by case and standing-entry fingerprint, the watcher reviews only the named entries and records every other review-owed case as metered — in its log, its lock record, and the studio's headline counts as a `metered` class beside `documented` — while the machine checks still run over the whole backlog. A missing list meters everything and a damaged list holds the standing meter, both named in the watch's log.
