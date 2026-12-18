bump: patch
ship: yes
kind: fixed

`dd glyphs render` and `dd glyphs add` no longer print a Python traceback for the two expected user mistakes (issue #1836). An unknown set id, and adopting a set into a game with no `ui` type, already had plain-words messages written for them in `resolve_set` and `adopt`; the two handlers now catch the `ValueError` those raise, print `dd glyphs: <message>` and return 1 — the CLI's normal one-line error path — instead of letting the exception escape. The sibling subcommand needed nothing: `list` collects a broken set file into its listing with the reason in plain words and never raises. CLI tests cover all three legs (render and add with an unknown set id, add into a game without a `ui` type).
