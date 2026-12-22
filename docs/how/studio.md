# How DepthDriver Works — The Studio

The Studio is DepthDriver's human surface: a plain-words, phone-first place where a person reviews the pipeline's work and stays in charge of what ships. Where the MCP surface and the CLI are how work gets done, the Studio is where a human looks at it — reviewing subjects, approving them, leaving marks, and answering the plain question "Did that work?"

## Features

- **Review and approval in plain words** — subjects are reviewed and approved here, and the approval lands on the subject's record.
- **Marks and feedback** — a reviewer can mark work and answer "Did that work?" as a recorded response, not a comment lost in a chat.
- **Phone-first** — the surface is built to be used from a phone.
- **Panels and film** — panel and film work has its own place in the Studio's tree.
- **Hosted review views** — the Studio also hosts the benchmark and smoke review views (`studio/benchmarks.py`, `studio/smoke.py`).

## How it interacts with the other systems

The Studio reads and writes the [subject store](subject-store.md) — approval given here is the approval state on the record — and it drives runs through the [generation backends](generation.md). It is also where two supporting systems surface for a human: [golden & benchmarks](golden.md) results and [smoke](smoke.md) verdicts are reviewed here, and the [health marks](health.md) are read here.

**Deeper:** [design/studio-rebuild.md](../../design/studio-rebuild.md)
