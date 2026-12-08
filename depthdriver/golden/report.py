"""The golden archive and a check, in plain words: what was captured,
what each flow's shape is, and — for a check — where the practice
replay drifted from the live story."""
from __future__ import annotations

from . import suite


def _output_words(out: dict) -> str:
    words = out.get("kind") or "output"
    if out.get("format"):
        words += f", {out['format']}"
    if out.get("width") and out.get("height"):
        words += f", {out['width']}x{out['height']}"
    if out.get("seconds") is not None:
        words += f", {out['seconds']}s"
    return words


def render_archive(doc: dict) -> str:
    cap = doc.get("captured") or {}
    lines = [f"Golden live runs — captured {cap.get('at', 'at an unknown time')} "
             f"on {cap.get('machine', 'an unknown machine')}"
             + (f" (profile {cap['profile']})" if cap.get("profile") else "")]
    for flow in suite.FLOWS:
        shape = (doc.get("flows") or {}).get(flow)
        lines.append("")
        if shape is None:
            lines.append(f"{flow}: no golden run captured")
            continue
        lines.append(f"{flow}: {suite.describe(flow)}")
        req = shape.get("request") or {}
        facts = [f"{k} {v}" for k, v in req.items() if k not in ("look",)]
        if facts:
            lines.append(f"  request: {'; '.join(facts)}")
        res = shape.get("result") or {}
        lines.append(f"  result: ok={res.get('ok')}, keys: {', '.join(res.get('keys') or [])}")
        for out in shape.get("outputs") or []:
            lines.append(f"  output: {_output_words(out)}")
        if shape.get("seconds_band"):
            lines.append(f"  live timing: {shape['seconds_band']}")
        for note in shape.get("notes") or []:
            lines.append(f"  note: {note}")
    return "\n".join(lines)


def render_check(problems: list[str]) -> str:
    if not problems:
        return "Golden check: the practice replay matches the golden live runs."
    lines = ["Golden check: the practice story has drifted from the live one:"]
    lines.extend(f"  - {p}" for p in problems)
    lines.append("Either practice mode is wrong (fix it to tell the live story) or the "
                 "live behaviour changed on purpose (capture a fresh golden run on the "
                 "reference PC and commit it).")
    return "\n".join(lines)
