bump: patch
ship: no
kind: fixed

The smoke fingerprint records' numbering rides the landing act (issue #2470). A fingerprint-moving change numbers its records inside its own pull request — `tools/fingerprint_records.py land` run on the landing branch, its assignment read exactly by the gate over the merge-base's standing chain — instead of landing its records in flight form for a follow-up numbering pull request to complete. In the same act as its numbering, a record that stands in flight at the base may be re-recorded on the merged tree (its authored half carried unchanged), which is the lawful cure for the #2390/#2391 pair: the later record stood written against the wrong base, the fold refused it on every tree, and no standing route could re-record a merged in-flight record. The pair is re-recorded and numbered 103/104 in this change, and the fold folds whole again.
