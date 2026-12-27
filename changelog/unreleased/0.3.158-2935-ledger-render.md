bump: patch
ship: no
kind: changed

The growth ledger rendered at the landing of issue #2935
(the baselines-as-claims change, PR #2945): the sixteen
growth records that landed with it and with PR #2917 stand
in `design/baseline-growth.json`, the render of the union
of landed growth records (1,327 records). The render is
mechanical — `python tools/baseline_growth.py --write` over
the landed tree — and carries nothing else.
