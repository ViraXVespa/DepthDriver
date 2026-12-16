bump: patch
ship: yes

The Studio's subject list no longer rescans the whole picture folders for every subject: the scratch folders are listed once per request and each file is settled on its subject from that single pass, and the picture registry's owners are read in one pass over the store, so the list's cost grows with the store instead of with the store times itself (it took 27.7 s at 800 subjects). The rows the list returns are unchanged, including subjects whose ids share a prefix and pictures the registry assigns to another subject.
