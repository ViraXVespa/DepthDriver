# How DepthDriver Works — Smoke

Smoke is DepthDriver's verification system: case-based, end-to-end checks that run the pipeline the way its callers use it, with the verdicts recorded. It exists so that claims about the pipeline rest on runs that happened and were judged — its verdicts are the proof the front-door claims cite.

## Features

- **Case-based checks** — the pipeline is exercised through named cases, each with a stated purpose (`casepurposes` / `casescenarios`).
- **A runner and recorded verdicts** — cases are run by the smoke runner, and each run's verdict is recorded (`verdicts.py`, `ledger.py`).
- **A watcher** — smoke has a watch side (`watch.py`; protocol/smoke-watcher.md) alongside the runner.
- **A tuning corpus** — the checks keep a corpus for tuning (`tuningcorpus.py`).

## How it interacts with the other systems

Smoke exercises the surfaces the pipeline's callers use — the [MCP surface](mcp.md), the [CLI](cli.md), the [imaging toolkit](imaging.md), and the [generation backends](generation.md) — end to end, rather than testing pieces in isolation. Its verdicts surface for review in the [Studio](studio.md), and they are the proof DepthDriver's front-door claims stand on.

**Deeper:** [docs/SMOKE.md](../../docs/SMOKE.md) · [protocol/smoke-watcher.md](../../protocol/smoke-watcher.md)
