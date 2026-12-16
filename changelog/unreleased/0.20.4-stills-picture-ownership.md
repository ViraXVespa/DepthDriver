bump: patch
ship: yes

Studio: a subject's picture list no longer claims another subject's
pictures by file-name prefix. A scratch file settles on the longest
subject id its name carries, so `mara-vell-front.png` is mara-vell's
alone; and a picture registered to one subject is never another
subject's candidate, however it is named — judging it on the wrong
subject is refused, naming its owner. (#1953)
