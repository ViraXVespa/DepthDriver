# Tests

The suite proves the system works; it is not a record of everything
ever checked. The full text of the 23 test principles — adopted by the
Author's ruling on issue #1846 (2026-12-14) — is in
[CONTRIBUTING.md](../CONTRIBUTING.md#test-principles). The short form:

**What a test proves**

1. Behaviour a user or agent depends on.
2. Contracts other code consumes.
3. A shipped bug, as the behaviour that broke — never the fix's shape.
4. Each behaviour once, at the layer closest to the user.
5. Every claim judged at the cheapest layer that can judge it exactly; the VL review only for content claims no deterministic check can carry.
6. A test must be able to fail; a judge that cannot discriminate proves nothing.

**What a test must not reach for**

7. Wording and copy, unless the text itself is the contract.
8. CSS, layout, DOM structure, class names, element order, pixel positions.
9. Private functions, internal call order, mock call counts on internals.
10. Doc phrasing, "this string must appear in this file" rules, pinned counts.

**Guards**

11. A guard is justified only when its drift has actually reached users and the second copy cannot simply be generated.
12. A guard that needs a hand edit for an ordinary change justifies that cost in its own text, or it is removed.

**Verdict integrity**

13. A verdict names its cause class; a setup failure is never recorded as `fail`.
14. A verdict is only as good as its fingerprint — everything the result depends on is inside it.
15. Every outcome traces to a record, a set-aside, or an alarm.
16. A VL verdict is stated evidence, not ground truth; its misses are ledgered so its reliability is measured.

**Failures, flakes, upkeep**

17. Genuine failures are signal, not discipline; the preventable set is gated locally before a PR opens, and a test-red PR is a normal working state.
18. A re-run pass is evidence about the flake, not the code; a flake is named, never silently re-run into a green claim.
19. If a design change breaks a test without breaking behaviour, the test was wrong — loosen or delete it in the same PR.
20. Every test file and guard opens with one line naming the user-visible break it prevents; if nobody can name one, it goes.
21. Fewer, wider scenario tests beat many single-detail ones; a PR that only removes tests is a good PR.

**Where the principles bind**

22. CI is the judge of record; a local run is the same checks consumed early, never a competing verdict.
23. Coverage reaches the promised floor: the floor leg runs at PR time, the nightly as the wider net behind it.

## The platform sweep

`design/platform_cases.yaml` declares the on-demand cross-platform
sweep. Unit modules listed there leave the per-PR selection and run
only in the sweep:

```
gameright prove platform --root . --python .venv/bin/python
```

The command is GameRight's; `--python` names this repo's interpreter.
