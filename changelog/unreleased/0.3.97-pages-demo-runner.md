bump: patch
kind: fixed
ship: yes

- The served demo's click-through (`tests/e2e/pages_demo.py`) joins the e2e runners (DD #2523): it stood in the tree since the served-demo landing with no runner invoking it, so a demo regression could land green. `tools/check_pr.py`'s `plan_e2e` plans it as a third chain beside the minigame and starter chains, and CI gains an `e2e-demo` job in the standing gated form (the #894 affected gate, the #1002 skip verdict) in `ci.yml` and its ungated counterpart in `nightly.yml`. The suite record (`design/suite-map.md`) names the same three-suite population the runners run.
