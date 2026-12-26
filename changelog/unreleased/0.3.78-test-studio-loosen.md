bump: patch
ship: no
kind: changed

test_studio.py stops pinning the studio's wording (issue #1857).
Fourteen tests that asserted refusal messages, report reasons and
prompt text word for word now assert the status and the key fact —
the missing input named, the reason present — reading prompt locks
and layer words from the fixture and the code that states them, so
rewording the studio's copy for the better no longer turns the
suite red while the behaviour stands. The nine real-mode wiring
tests fold into one table-driven test carrying their shared shape
(action wired, row not holding it back, run finishing clean); each
action's own output assertions stay in its own test. The bundle
test folds into the build_app guard that already proves the same
fact, and the one private-call test goes, its refusal covered
through the API beside it.
