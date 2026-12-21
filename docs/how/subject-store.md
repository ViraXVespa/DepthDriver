# How DepthDriver Works — The Subject Store

The subject store is DepthDriver's centre: one record per subject, stored in the project repo. A subject record carries the subject's features, its style lock, and its references, together with its approval state — so the subject an agent generates today is the same subject it generates next week, because both generations start from the same record.

## Features

- **One record per subject** — features, style lock, and references held together in a single record, not scattered across prompts and folders.
- **Approval state on the record** — what has been reviewed and approved is a fact of the record itself.
- **Stored in the project repo** — the records live with the project they belong to.
- **A stated schema, with migrations** — the record's shape is defined in the schema, and changes to that shape are carried by migrations.

## How it interacts with the other systems

Almost everything in DepthDriver reads or writes this store. The [Studio](studio.md) reads and writes it as the human reviews; the [MCP surface](mcp.md) fronts it for agent callers; [export](export.md) reads it to pack approved work out. The [generation routes](generation.md) produce into it — a generation run's results land as part of the subject's record — and [clip, video & audio](clip.md) authors its story scenes as records in the store.

**Deeper:** [docs/STORAGE.md](../../docs/STORAGE.md) · [docs/SPEC.md](../../docs/SPEC.md)
