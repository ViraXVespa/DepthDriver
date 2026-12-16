"""The kept-run read's rendering (keptrun.py, issue #2037): the
assembled report as plain words, one section per artefact the issue
names, every gap stated where its section stands."""
from __future__ import annotations

import json


def _short(value: object) -> str:
    text = json.dumps(value, sort_keys=True, default=str)
    return text if len(text) <= 200 else text[:197] + "..."


def render(report: dict) -> str:
    """The assembled report as plain words, one section per artefact the
    issue names, every gap stated where its section stands."""
    if not report.get("found"):
        return str(report.get("text_hint") or "No smoke case matches.")
    lines = [f"{report['case']} — {report['label']}" if report.get("label")
             else str(report["case"])]
    packet = report.get("packet")
    lines.append("packet:")
    if packet is None:
        lines.append("  gap: no run is recorded for this case")
    else:
        lines.append(f"  last run {packet.get('at') or '?'}, verdict {packet.get('verdict') or '?'}"
                     + (f", fingerprint {packet['fingerprint']}" if packet.get("fingerprint") else ""))
        for key in ("by", "machine", "profile", "seconds", "vram_mib"):
            if packet.get(key) is not None:
                lines.append(f"  {key}: {packet[key]}")
        if packet.get("measurements"):
            lines.append(f"  measurements: {_short(packet['measurements'])}")
        review = packet.get("review")
        if isinstance(review, dict):
            lines.append(f"  review: {review.get('outcome') or '?'}"
                         + (f" — {review['explanation']}" if review.get("explanation") else ""))
            if review.get("packet_prompt"):
                lines.append(f"  packet prompt: {_short(review['packet_prompt'])}")
            sheet = review.get("packet_sheet")
            if isinstance(sheet, dict):
                lines.append(f"  packet picture: {sheet['path'] or 'gap — ' + str(sheet['ref']) + ' is not in the store'}")
        elif packet.get("review_error"):
            lines.append(f"  review: could not run — {_short(packet['review_error'])}")
    lines.append("outputs:")
    if report["outputs"]:
        for item in report["outputs"]:
            lines.append(f"  [{item['run']}] {item['name']} ({item['kind']}, slot {item['slot']}): "
                         f"{item['path'] or 'gap — named in the record but not in the store'}")
    else:
        lines.append("  gap: no kept outputs are recorded for this case")
    lines.append("card:")
    if report["card"]:
        for item in report["card"]:
            lines.append(f"  [{item['run']}] {item.get('role') or 'The card'} — {item['name']}: "
                         f"{item['path'] or 'gap — named in the record but not in the store'}")
    else:
        lines.append("  gap: no kept card for this case (see gaps)")
    if report["inputs"]:
        others = [i for i in report["inputs"] if i not in report["card"]]
        for item in others:
            lines.append(f"  also fed [{item['run']}] {item.get('role') or item['name']}: "
                         f"{item['path'] or 'gap — named in the record but not in the store'}")
    lines.append("graph:")
    if report["graph"]:
        for graph in report["graph"]:
            req = graph["request"]
            lines.append(f"  [{graph['run']}] workflow {req.get('workflow') or '?'}"
                         + (f", seed {req['seed']}" if req.get("seed") is not None else "")
                         + (f", size {req['size']}" if req.get("size") else ""))
            if req.get("prompt") is not None:
                lines.append(f"    prompt: {_short(req['prompt'])}")
            if req.get("models"):
                lines.append(f"    models: {', '.join(str(m) for m in req['models'])}")
            if graph.get("workflow_file"):
                lines.append(f"    saved workflow file: {graph['workflow_file']}"
                             + ("" if graph.get("workflow_file_exists") else " (gap — not in this checkout)"))
    else:
        lines.append("  gap: no request was recorded for this case (see gaps)")
    if report["unreferenced"]:
        lines.append("also in the store, named by no reference in the freshest entry:")
        for item in report["unreferenced"]:
            lines.append(f"  {item['name']} (slot {item['slot']}): {item['path']}")
    # The closing list carries every gap once, in full.
    seen: list[str] = []
    for gap in report["gaps"]:
        if gap not in seen:
            seen.append(gap)
    if seen:
        lines.append("gaps:")
        lines += [f"  - {gap}" for gap in seen]
    return "\n".join(lines)


