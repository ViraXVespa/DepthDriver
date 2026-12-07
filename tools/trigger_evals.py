#!/usr/bin/env python3
"""Run the MCP trigger evals offline and print the report.

    python tools/trigger_evals.py

Scores description-only tool selection over depthdriver/mcp/trigger_evals.yaml
with the term-matching proxy in depthdriver.mcp.evals (a smoke proxy for
agent selection, not an LLM judge). Exits non-zero when any prompt misses,
so it can gate by hand; the unit test asserts the accuracy floors instead.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from depthdriver.mcp.evals import evaluate, format_report, load_evals, tool_descriptions  # noqa: E402


def main() -> int:
    result = evaluate(tool_descriptions(), load_evals())
    print(format_report(result))
    return 1 if result["misses"] or result["uncovered"] else 0


if __name__ == "__main__":
    sys.exit(main())
