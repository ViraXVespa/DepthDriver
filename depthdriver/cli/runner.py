"""Shared plumbing for the tool families (``dd img``, ``dd clip``, ``dd mesh``, ``dd ops``).

A tool returns a dict. It is printed as short ``key: value`` lines, or as JSON with ``--json`` (``ok`` and ``tool``
added) for agents and scripts. A tool sets ``fail`` in its result when a check did not pass (exit code 1). Exit codes:
0 done, 1 a check failed, 2 a bad argument or unreadable input, 3 an optional program or package is missing.
"""
from __future__ import annotations

import json
import sys


def render_text(res: dict) -> str:
    lines = []
    for k, v in res.items():
        if k in ("outputs", "fail", "ok"):
            continue
        if isinstance(v, (dict, list)):
            v = json.dumps(v, separators=(",", ":"))
        lines.append(f"{k}: {v}")
    for o in res.get("outputs", []):
        lines.append(f"wrote {o}")
    return "\n".join(lines)


def run_tool(args, run, *, missing: dict | None = None, bad: tuple = (), bad_kinds: tuple = (), render=None) -> int:
    """Run `run(args)`, print its result, return the exit code. `missing` maps an exception class to the JSON error
    kind (for example NeedsOpenCV -> "needs_opencv"); those are exit 3. ValueError, OSError, KeyError and anything in
    `bad` are exit 2. `render(tool name, result)` may return the plain-text form of a result (None = key: value lines)."""
    missing = missing or {}
    as_json = bool(getattr(args, "json", False))
    try:
        res = run(args)
        failed = bool(res.pop("fail", False))
        if as_json:
            print(json.dumps({"ok": not failed, "tool": args.tool, **res}, indent=2))
        else:
            print((render(args.tool, res) if render else None) or render_text(res))
            if failed:
                print("FAILED the check", file=sys.stderr)
        return 1 if failed else 0
    except tuple(missing) as e:
        msg, code, kind = str(e), 3, next(k for cls, k in missing.items() if isinstance(e, cls))
    except (ValueError, OSError, KeyError, *bad) as e:
        msg, code, kind = str(e) or e.__class__.__name__, 2, "bad_input"
    except Exception as e:
        if any(e.__class__.__module__.startswith(m) for m in bad_kinds):
            msg, code, kind = f"cannot read the input: {e}", 2, "bad_input"
        else:
            raise
    if as_json:
        print(json.dumps({"ok": False, "tool": args.tool, "error": kind, "message": msg}, indent=2))
    else:
        print(f"error: {msg}", file=sys.stderr)
    return code
