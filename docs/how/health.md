# How DepthDriver Works — Health Marks & Telemetry

Health marks are DepthDriver's standing answer to "what's broken": every model and workflow in the pipeline is marked Working, Broken, or Untested, and run telemetry is kept beside the marks. This is the machinery behind the front door's promise that DepthDriver tells you what's broken — a broken setup is a recorded state, not something each caller has to discover for themselves.

## Features

- **A mark on every model and workflow** — Working, Broken, or Untested; "untested" is a stated state, not an absence (`depthdriver/core/check.py`, `depthdriver/core/notproven.py`, `depthdriver/core/status.py`).
- **Run telemetry** — runs leave telemetry behind them (`depthdriver/telemetry.py`).
- **Marks in the Studio** — the marks stand in the Studio's tree (`depthdriver/studio/marks.py`), where a reviewer sees them next to the work.

## How it interacts with the other systems

The marks are read by the [Studio](studio.md), where they stand beside the subjects and results a human is reviewing. And they are read by the claims checks (`tools/claims.py`, against design/front-door-claims.yaml) — the checks that keep DepthDriver's public claims tied to what the marks and the [smoke](smoke.md) verdicts actually support.

**Deeper:** [docs/TELEMETRY.md](../../docs/TELEMETRY.md)
