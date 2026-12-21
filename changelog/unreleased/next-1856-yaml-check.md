bump: patch
ship: yes
kind: fixed

`dd check` reports an unparseable style/filters.yaml, relations.yaml, streams.yaml or progression.yaml in plain words and keeps checking the rest, instead of crashing with a parser traceback (issue #1856). `dd ops presets` says what is wrong with the filters file and still lists the shipped presets.
