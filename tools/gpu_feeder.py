#!/usr/bin/env python3
"""The GPU channel feeder (issue #2025): staged productive work
dispatches itself into the laptop queue.

Desks stage buildable needs:gpu work in the queue's feeder registry
(queue\\feeder\\staged.json, written by laptop-queue.py's stage
command) instead of hand-submitting it. This closes the starvation
shape of 2026-12-13->14 — #797 and #802 unfed for 36h17m while the
resident watcher saturated the card with background verification.
The feeder runs on the laptop as the Muse\\GpuFeeder cadence task
(substrate family; protocol/laptop-queue.md has the story).
Every cycle, when the queue stands genuinely idle — nothing
running, nothing pending — it dispatches the plan-ordered next
staged entry into pending\\ as a job file in the runner's own
shape; the runner picks it up on its poll and the watcher yields
to it by design. It executes the staging order, never decides it;
at most one dispatch per cycle, only into an idle queue — never
jumping the FIFO, never touching the watcher. Malformed entries
are skipped and named in gpu-feeder.log, never dropped.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import string
import sys
from datetime import datetime
from pathlib import Path

DEFAULT_QUEUE_ROOT = r"C:\Users\Vira\Muse\queue"  # release-check: allow (the laptop queue's fixed home)
CHECKOUT_MODES = ("as-is", "main", "branch")


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "job"


def new_job_id(title: str) -> str:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    rand = "".join(random.choices(string.ascii_lowercase + string.digits, k=4))
    return f"{stamp}-{slugify(title)}-{rand}"


PAYLOAD = {"command": ("command", str), "dd": ("args", list),
           "script": ("script", str)}

_SUBCOMMANDS_UNSET = object()


def dd_subcommands():
    """The dd CLI's subcommand names, derived live from its parser —
    never a copied list, so a renamed or added subcommand is judged
    by the CLI that would run it. None when the set could not be
    read: an unreadable set refuses dd entries, never passes them
    silently."""
    try:
        from depthdriver.cli.main import build_parser

        parser = build_parser()
    except Exception:
        return None
    for action in parser._actions:
        choices = getattr(action, "choices", None)
        if choices:
            return set(choices)
    return None


def entry_problem(entry) -> str | None:
    """Why this staged entry can never dispatch, or None if it can."""
    if not isinstance(entry, dict):
        return "entry is not an object"
    for field in ("id", "title", "staged_at"):
        if not isinstance(entry.get(field), str) or not entry[field]:
            return f"missing {field}"
    if not isinstance(entry.get("priority"), int):
        return "priority is not an int"
    kind = entry.get("kind")
    if kind not in PAYLOAD:
        return f"bad kind {kind!r}"
    field, kind_type = PAYLOAD[kind]
    if not isinstance(entry.get(field), kind_type):
        return f"{kind} entry carries no {field}"
    if kind == "command" and not entry["command"].strip():
        return "command entry carries blank command text"
    if kind == "dd":
        if not entry["args"]:
            return "dd entry carries no args"
        if not all(isinstance(arg, str) for arg in entry["args"]):
            return "dd entry args are not all strings"
    co = entry.get("checkout")
    if co is not None and (not isinstance(co, dict)
                           or co.get("mode") not in CHECKOUT_MODES):
        return "bad checkout"
    prep = entry.get("prep_check")
    if prep is not None and (not isinstance(prep, str) or not prep.strip()):
        return "prep_check is not a command string"
    return None


def order_key(entry):
    return (-entry["priority"], entry["staged_at"], entry["id"])


def plan_cycle(entries, pending, running, script_exists,
               subcommands=_SUBCOMMANDS_UNSET):
    """One cycle's decision, pure: {skips, dispatch, why}. Malformed
    entries are named for skipping whether or not the queue is idle;
    dispatch itself requires a genuinely idle queue. A dd entry is
    judged against the CLI's subcommand set: `subcommands` injects
    that set (a set of names, or None when it could not be read);
    left unset, the set is derived lazily through dd_subcommands()
    the first time a dd entry needs it."""
    standing = [e for e in entries if isinstance(e, dict)
                and e.get("status", "staged") == "staged"]
    skips, candidate = [], None
    for entry in sorted(standing, key=order_key):
        problem = entry_problem(entry)
        if problem is None and entry["kind"] == "script" \
                and not script_exists(entry["script"]):
            problem = f"script file not on the laptop: {entry['script']}"
        if problem is None and entry["kind"] == "dd":
            if subcommands is _SUBCOMMANDS_UNSET:
                subcommands = dd_subcommands()
            if subcommands is None:
                problem = "dd subcommand set could not be read"
            elif entry["args"][0] not in subcommands:
                problem = (f"dd entry names no real dd subcommand: "
                           f"{entry['args'][0]!r}")
        if problem is not None:
            skips.append((entry, problem))
        elif candidate is None:
            candidate = entry
    if candidate is None:
        why = "no staged work standing" if not standing \
            else "every staged entry is malformed (named above)"
        return {"skips": skips, "dispatch": None, "why": why}
    if running:
        return {"skips": skips, "dispatch": None,
                "why": f"channel holds running job {running[0]}"}
    if pending:
        return {"skips": skips, "dispatch": None,
                "why": f"queue holds pending job {pending[0]}"}
    return {"skips": skips, "dispatch": candidate, "why": "queue idle"}


def build_job(entry, job_id, when):
    """The job file for an entry, in the runner's own shape (the
    fields laptop-queue.py's submit writes)."""
    job = {
        "id": job_id, "title": entry["title"],
        "submitted_by": "gpu-feeder", "created_at": when,
        "priority": entry["priority"],
        "timeout_minutes": entry.get("timeout_minutes", 240),
        "checkout": entry.get("checkout") or {"mode": "as-is"},
        "kind": entry["kind"], "feeder_entry": entry["id"],
        "staged_by": entry.get("submitted_by", "unknown"),
    }
    if entry.get("issue"):
        job["issue"] = entry["issue"]
    if entry.get("prep_check"):
        # The entry's declared prep check (issue #2334): the stage
        # route already ran it, before the entry registered; the
        # job file carries the denomination so the run's record
        # names the check its staging stood on. The feeder does
        # not re-run it — stage time is where it runs.
        job["prep_check"] = entry["prep_check"]
    if entry["kind"] == "command":
        job["command"] = entry["command"]
    elif entry["kind"] == "dd":
        job["args"] = entry["args"]
    else:
        job["script"] = entry["script"]
        job["args"] = entry.get("args") or []
    return job


def read_json(path):
    """(object, error): a failed read is an error, never an empty
    state — no inventing a registry that could not be read."""
    try:
        return json.loads(path.read_text(encoding="utf-8-sig")), None
    except (OSError, ValueError) as exc:
        return None, f"{type(exc).__name__}: {exc}"


def write_json_atomic(path, obj):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def job_ids(folder):
    if not folder.is_dir():
        return []
    return sorted(p.name[:-5] for p in folder.glob("*.json"))


def run_cycle(queue_root, dry_run=False, script_exists=None,
              subcommands=_SUBCOMMANDS_UNSET):
    """One feeder cycle over a queue root; returns the state dict
    it wrote (or would write, under dry_run)."""
    if script_exists is None:
        script_exists = lambda p: Path(p).is_file()  # noqa: E731
    feeder_dir = queue_root / "feeder"
    feeder_dir.mkdir(parents=True, exist_ok=True)
    registry_path = feeder_dir / "staged.json"
    state_path = feeder_dir / "gpu-feeder-state.json"
    state = {"checked_at": now_iso()}

    def finish():
        if not dry_run:
            write_json_atomic(state_path, state)
        return state

    entries = []
    if registry_path.exists():
        registry, err = read_json(registry_path)
        got = registry.get("entries") if isinstance(registry, dict) else None
        if err is not None or not isinstance(got, list):
            state.update({"last_action": "registry unreadable; cycle no-op",
                          "registry_error": err or "entries missing/not a list"})
            return finish()
        entries = got

    pending = job_ids(queue_root / "pending")
    running = job_ids(queue_root / "running")
    plan = plan_cycle(entries, pending, running, script_exists,
                      subcommands=subcommands)
    mutations, log_lines = {}, []
    for entry, reason in plan["skips"]:
        mutations[entry["id"]] = {"status": "skipped", "skip_reason": reason,
                                  "skipped_at": now_iso()}
        log_lines.append(f"{now_iso()} skip {entry['id']} "
                         f"({entry.get('title', '?')}): {reason}")

    dispatched = None
    if plan["dispatch"] is not None:
        entry = plan["dispatch"]
        job = build_job(entry, new_job_id(entry["title"]), now_iso())
        dispatched = {"entry": entry["id"], "job": job["id"],
                      "at": job["created_at"]}
        mutations[entry["id"]] = {"status": "dispatched",
                                  "dispatched_job_id": job["id"],
                                  "dispatched_at": job["created_at"]}
        log_lines.append(f"{now_iso()} dispatch {entry['id']} "
                         f"({entry['title']}) as job {job['id']}")
        if not dry_run:
            stage = queue_root / f"{job['id']}.tmp"
            stage.write_text(json.dumps(job, indent=2) + "\n", encoding="utf-8")
            os.replace(stage, queue_root / "pending" / f"{job['id']}.json")

    if mutations:
        # Merged onto a fresh read: entries staged mid-cycle survive.
        base = entries
        if not dry_run:
            fresh, err = read_json(registry_path)
            got = fresh.get("entries") if err is None \
                and isinstance(fresh, dict) else None
            base = got if isinstance(got, list) else entries
        by_id = {e.get("id"): e for e in base if isinstance(e, dict)}
        for entry_id, fields in mutations.items():
            if entry_id in by_id:
                by_id[entry_id].update(fields)
        entries = base
        if not dry_run:
            write_json_atomic(registry_path, {"entries": entries})

    if log_lines and not dry_run:
        with open(feeder_dir / "gpu-feeder.log", "a", encoding="utf-8") as f:
            f.write("\n".join(log_lines) + "\n")

    standing = [e["id"] for e in entries if isinstance(e, dict)
                and e.get("status", "staged") == "staged"]
    action = f"hold: {plan['why']}"
    if dispatched:
        action = f"dispatched {dispatched['entry']} as job {dispatched['job']}"
    state.update({
        "staged": standing, "staged_count": len(standing),
        "channel": {"running": running, "pending": pending},
        "last_dispatch": dispatched, "last_action": action,
    })
    return finish()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--queue-root", default=DEFAULT_QUEUE_ROOT)
    ap.add_argument("--dry-run", action="store_true",
                    help="compute and print the cycle; write nothing")
    args = ap.parse_args()
    state = run_cycle(Path(args.queue_root), dry_run=args.dry_run)
    print(state["last_action"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
