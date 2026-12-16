#!/usr/bin/env python3
"""The run batching planner (issue #2030): compute the batched
execution order for a staged GPU run set, at staging time.

When a desk stages GPU runs — through the #2025 feeder's registry
or as pending laptop-queue jobs — each run's model load is paid by
the channel once per contiguous batch of that model's work. The
#797 lesson (the #2029 batching audit) is that interleaving is
otherwise discovered mid-run, hours in, when it is too expensive
to fix: the evaluation driver swapped models every three readings
because the staged order alternated them. This tool moves that
discovery to staging time, where it is free. It stages GPU runs;
it never runs one.

Input: a staged set — feeder registry entries, pending queue job
files, or any JSON list of the same shapes. Each entry declares
the model(s) its run drives in a `models` list in its payload, in
the order the run drives them — a declaration the staging desk
supplies (protocol/laptop-queue.md). A run with no declaration is
unnamed: it is named in the read, never guessed, and never grouped
with declared work.

The design point the issue left to the build, settled here:
batching is a co-key within plan order. Plan order is the feeder's
key — priority, then staged_at, then id. Priority is the dimension
a desk declares meaning in (it is how a run jumps the queue), so
batching never crosses a priority band. Within one band, arrival
order is mechanics, not meaning: entries group by their declared
model tuple, groups in first-appearance order, entries in plan
order inside a group. A run declaring several models batches only
with runs declaring the same tuple — its internal order is its
own business (the #1965 batch-job shape), and a model it shares
with another batch is named as a load paid again, never merged by
splitting a run.

The tool is a read. It submits nothing, reorders nothing, and
leaves the feeder's contract — dispatch only into a genuinely
idle queue — exactly as it stands. What it prints is the dry-run
read the desk stages by: the batches in computed order, the runs
with no declaration, and a warning for every model the staged
order would interleave, naming the runs involved.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def declared_models(entry):
    """(models, problem): the entry's declared model tuple, in the
    order the run drives them, or (None, why) when the declaration
    is missing or malformed. Unnamed is never guessed."""
    if not isinstance(entry, dict):
        return None, "entry is not an object"
    models = entry.get("models")
    if models is None:
        return None, "no models declaration"
    if not isinstance(models, list) or not models \
            or not all(isinstance(m, str) and m for m in models):
        return None, "models declaration is malformed (a non-empty list of names is owed)"
    return tuple(models), None


def plan_key(entry):
    """The feeder's plan order (gpu_feeder.order_key, widened to
    pending jobs, which carry created_at instead of staged_at)."""
    return (-entry.get("priority", 0),
            entry.get("staged_at") or entry.get("created_at") or "",
            entry.get("id") or "")


def standing(entries):
    """The proposed set: registry entries still staged (a missing
    status is a pending job's shape and stands), in plan order."""
    live = [e for e in entries if isinstance(e, dict)
            and e.get("status", "staged") == "staged"]
    return sorted(live, key=plan_key)


def _key_of(entry):
    """An entry's batch key: its priority band and declared model
    tuple. An undeclared entry's key carries its own id — it can
    never share a batch — and the band is part of the key, so a
    batch never spans two priority bands even when the model
    matches across the boundary."""
    models, _ = declared_models(entry)
    if models is None:
        return (entry.get("priority", 0), None, entry.get("id"))
    return (entry.get("priority", 0), models, None)


def _batches(order):
    """Maximal contiguous runs of one batch key in an order, as
    [{priority, models, entries}]; models is None for an
    undeclared entry's singleton batch."""
    batches = []
    for entry in order:
        key = _key_of(entry)
        if batches and batches[-1]["_key"] == key:
            batches[-1]["entries"].append(entry)
        else:
            batches.append({"_key": key, "priority": key[0],
                            "models": key[1], "entries": [entry]})
    for batch in batches:
        del batch["_key"]
    return batches


def batched_order(entries):
    """The computed order: plan order's priority bands, each band
    stably grouped by batch key (groups in first-appearance order,
    entries in plan order inside a group)."""
    out = []
    band = []
    for entry in entries:
        if band and plan_key(entry)[0] != plan_key(band[0])[0]:
            out.extend(_group(band))
            band = []
        band.append(entry)
    if band:
        out.extend(_group(band))
    return out


def _group(band):
    groups, by_key = [], {}
    for entry in band:
        key = _key_of(entry)
        if key not in by_key:
            by_key[key] = []
            groups.append(by_key[key])
        by_key[key].append(entry)
    return [entry for group in groups for entry in group]


def interleave_warnings(order):
    """One warning per model the given order leaves and revisits,
    naming the runs that carry it and the runs between its visits
    that force the extra loads."""
    visits = {}
    for index, entry in enumerate(order):
        models, _ = declared_models(entry)
        if models is None:
            continue
        for model in models:
            visits.setdefault(model, []).append(index)
    warnings = []
    for model, spots in visits.items():
        runs = [order[i] for i in spots]
        first, last = spots[0], spots[-1]
        between = [order[i] for i in range(first, last + 1)
                   if model not in (declared_models(order[i])[0] or ())]
        if between:
            warnings.append({
                "model": model,
                "carriers": [e.get("id") for e in runs],
                "between": [e.get("id") for e in between],
            })
    return warnings


def shared_model_notes(batches):
    """Models appearing in more than one batch of the computed
    order (only possible across different declared tuples): each
    is a load paid again, named, never merged by splitting a run."""
    seen = {}
    for number, batch in enumerate(batches, 1):
        if batch["models"] is None:
            continue
        for model in batch["models"]:
            seen.setdefault(model, []).append(number)
    return {m: ns for m, ns in seen.items() if len(ns) > 1}


def compute_plan(entries):
    """The whole plan over a staged set, pure: {staged, batched,
    batches, staged_batches, warnings, undeclared, shared}."""
    staged = standing(entries)
    batched = batched_order(staged)
    undeclared = []
    for entry in staged:
        models, problem = declared_models(entry)
        if models is None:
            undeclared.append({"id": entry.get("id"),
                               "title": entry.get("title"), "why": problem})
    batches = _batches(batched)
    return {
        "staged": staged,
        "batched": batched,
        "batches": batches,
        "staged_batches": _batches(staged),
        "warnings": interleave_warnings(staged),
        "undeclared": undeclared,
        "shared": shared_model_notes(batches),
    }


def _run_line(entry):
    title = entry.get("title") or "?"
    issue = f" ({entry['issue']})" if entry.get("issue") else ""
    return f"{entry.get('id')}  {title}{issue}"


def render_read(plan):
    """The dry-run read, in plain words."""
    staged, batches = plan["staged"], plan["batches"]
    lines = [f"Run batching plan — {len(staged)} staged run"
             f"{'s' if len(staged) != 1 else ''}, "
             f"{len(batches)} batch{'es' if len(batches) != 1 else ''} "
             f"in the computed order (the staged order pays "
             f"{len(plan['staged_batches'])}):"]
    band = None
    for number, batch in enumerate(batches, 1):
        if batch["priority"] != band:
            band = batch["priority"]
            lines.append(f"  priority {band}:")
        if batch["models"] is None:
            label = "undeclared (never guessed; not batched)"
        else:
            label = "model: " + ", ".join(batch["models"])
        lines.append(f"    batch {number} [{label}]")
        for entry in batch["entries"]:
            lines.append(f"      {_run_line(entry)}")
    if plan["warnings"]:
        lines.append("Warnings — the staged order interleaves:")
        for warning in plan["warnings"]:
            lines.append(
                f"  - model '{warning['model']}' is left and revisited: "
                f"carried by {', '.join(warning['carriers'])}; "
                f"between its visits stand {', '.join(warning['between'])}, "
                f"so its load is paid again.")
    for note in plan["undeclared"]:
        lines.append(f"  - undeclared: {_run_line(note)} — {note['why']}; "
                     f"it stands as its own batch and is not guessed.")
    for model, numbers in plan["shared"].items():
        lines.append(
            f"  - note: model '{model}' appears in batches "
            f"{', '.join(str(n) for n in numbers)} under different declared "
            f"sets; its load is paid in each — the runs' own shapes "
            f"prevent merging them.")
    if not plan["warnings"] and not plan["undeclared"]:
        lines.append("Warnings: none — no model interleaves in the "
                     "staged order and every run declares its models.")
    lines.append("This read proposes; it submits and reorders nothing. "
                 "Stage in the computed order to pay each model's load "
                 "once per batch.")
    return "\n".join(lines)


def read_json(path):
    """(object, error): a failed read is an error, never an empty
    set — no inventing a staged set that could not be read."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig")), None
    except (OSError, ValueError) as exc:
        return None, f"{type(exc).__name__}: {exc}"


def load_set(args):
    """The staged set from the named source, as a list of entries."""
    if args.registry:
        data, err = read_json(args.registry)
        if err is not None:
            return None, f"registry unreadable: {err}"
        entries = data.get("entries") if isinstance(data, dict) else None
        if not isinstance(entries, list):
            return None, "registry carries no entries list"
        return entries, None
    if args.pending:
        folder = Path(args.pending)
        if not folder.is_dir():
            return None, f"pending folder not found: {folder}"
        entries = []
        for path in sorted(folder.glob("*.json")):
            job, err = read_json(path)
            if err is not None:
                return None, f"pending job {path.name} unreadable: {err}"
            entries.append(job)
        return entries, None
    data, err = read_json(args.set)
    if err is not None:
        return None, f"set unreadable: {err}"
    if isinstance(data, list):
        return data, None
    if isinstance(data, dict):
        for key in ("entries", "jobs"):
            if isinstance(data.get(key), list):
                return data[key], None
    return None, "set is neither a list nor an object with entries/jobs"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--registry", help="a feeder registry file (staged.json)")
    src.add_argument("--pending", help="a folder of pending queue job files")
    src.add_argument("--set", help="a JSON file: a list of entries, or "
                                   "{entries: [...]} / {jobs: [...]}")
    ap.add_argument("--json", action="store_true",
                    help="print the plan as JSON instead of the read")
    args = ap.parse_args()
    entries, err = load_set(args)
    if err is not None:
        print(f"run batching: {err}", file=sys.stderr)
        return 2
    plan = compute_plan(entries)
    if args.json:
        print(json.dumps({
            "batches": [{"models": None if b["models"] is None
                          else list(b["models"]),
                          "priority": b["priority"],
                          "runs": [e.get("id") for e in b["entries"]]}
                         for b in plan["batches"]],
            "order": [e.get("id") for e in plan["batched"]],
            "warnings": plan["warnings"],
            "undeclared": plan["undeclared"],
            "shared": plan["shared"],
        }, indent=2))
    else:
        print(render_read(plan))
    return 0


if __name__ == "__main__":
    sys.exit(main())
