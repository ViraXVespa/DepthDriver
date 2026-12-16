bump: patch
ship: yes

Subject saves no longer read every record in the store to propagate link flags. Each backend now keeps a reverse-link index — a links table beside the records on the SQLite backend, maintained in the same transaction as each save, and a derived links file on the files backend that is only trusted when its stamp matches the standing records — so a save touches the saved subject and its linked neighbours only, however large the store grows. The files backend also reads a single record by id in O(1) instead of walking the whole index. Link propagation flags exactly the same subjects as before.
