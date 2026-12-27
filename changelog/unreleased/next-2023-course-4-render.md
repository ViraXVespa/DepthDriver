bump: patch
ship: no
kind: changed

The growth ledger rendered at the landing of issue #2023
(course 4's three cuts, PR #2966): the three growth records
that landed with it stand in `design/baseline-growth.json`,
the render of the union of landed growth records (1,330
records). The render is mechanical — `python
tools/baseline_growth.py --write` over the landed tree —
and carries nothing else.
