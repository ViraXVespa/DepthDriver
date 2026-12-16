bump: patch
ship: yes

The subject store has a cross-process concurrency contract. Every record carries a revision that rises by one on each save, and a save states the revision its writer read: if the record moved since then, the two edits merge field by field against the version the writer read, and only a field both writers changed to different values refuses the save — with a message naming the field and telling the later writer to reload, so no change is ever silently overwritten. The files backend writes a record and its index row under a cross-process lock and compares the revision inside it; the SQLite backend compares the revision inside its write transaction. Temp files are unique per writer.
