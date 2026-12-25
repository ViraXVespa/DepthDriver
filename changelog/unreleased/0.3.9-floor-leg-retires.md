bump: patch
ship: no
kind: changed

The per-PR floor leg is retired (issues #2692, #2694): ci.yml no longer runs the 17 tool-test modules on the 3.11 floor interpreter at PR time, and `floor` is no longer a required check on pull requests. Floor conformance is part of the release process instead — the release test pass (release.yml) carries the same 17 modules on 3.11 as a named floor leg beside its full-suite runs on 3.11 and 3.13, and the pass does not read green unless the floor leg passes with the rest. The static floor guard in the PR guards job, which names catalogued newer-than-floor calls anywhere in the tree, is unchanged.
