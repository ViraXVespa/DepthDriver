bump: patch
ship: yes
kind: fixed

Uploading a lore file that starts with a UTF-8 byte-order mark now
names the subject from its first heading, and the mark is not stored
in the lore text or the kept source file (issue #1895). A file that
is not UTF-8, such as one saved as UTF-16, is refused in plain words
— save it as UTF-8 markdown — instead of failing with a raw codec
error.
