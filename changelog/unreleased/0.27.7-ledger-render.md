bump: patch
ship: no
kind: changed

The baseline growth ledger stands current, whole (issue #2256): this closing render carries the three denominations PR #2277 (issue #2018) landed in the same window as the first-use render (363 → 366 records; every standing record untouched, 0 lost or altered), so the pawl's landed read on main reads the ledger CURRENT against every standing denomination — the render route's ordinary step, run by the landing desk as the last step of issue #2256's landing sequence.
