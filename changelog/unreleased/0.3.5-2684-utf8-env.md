bump: patch
ship: yes
kind: fixed

Generated train job scripts now set a UTF-8 environment for the
trainer processes they launch (`PYTHONUTF8` and `PYTHONIOENCODING`
in the script's preamble, on every route the generator emits). On
a Windows host whose Python takes the console code page as its
stdout encoding, a trainer status print carrying a character
outside that code page raised `UnicodeEncodeError` inside the
print and killed the run — the #1013 acceptance leg's ninth run
died that way, at an accelerate status print after every weight
had loaded. The generated script's children now speak UTF-8
whatever the host console's code page says; a regression test
pins the environment block in the emitted text.
