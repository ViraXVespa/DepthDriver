"""The References door's gap fills: growing the tree from the sample source.

Issue #768 (refs slice 4, design §3/§7): the fill run itself is the
driver's (`depthdriver.drivers.ref_fill.run_fills`) and the record is
the data layer's (`refs.fills` — proposed, approved, rejected, and the
attempts); this module is only the studio's reading and running of it.
The door is where the user's gate lives for fills: a fill that passed
the checks waits on its slot with its picture, and Approve / Reject are
the two words that settle it — the same verbs the CLI and MCP carry.

A run goes on a background thread, the way a benchmark batch does: the
page starts it, follows its progress lines through the fill-run status,
and can cancel it. In practice mode the run still runs — the record,
the checks machinery and the settle are all real — with the generation
and the reviewing model faked the way practice fakes every model: the
made picture is the source picture restated, and every check is
answered as a pass, so a practice fill stands proposed for the user's
word exactly like a real one, marked simulated on its record.
"""

from __future__ import annotations

import json
import re
import shutil
import threading
from pathlib import Path

from depthdriver.data import (approve_fill, auto_accept_families, fill_targets,
                              reject_fill, subject_fills)

_CHECK_ID = re.compile(r"^- ([^:]+):", re.M)

# Pairs each subject's fill-run lock with its state on first use, so two
# requests for that subject share one lock even when both arrive first.
_fill_publish = threading.Lock()


def _state(backend, subject_id: str) -> dict:
    """One subject's in-flight fill run, held on the backend (never in
    the store — the store holds the fills themselves)."""
    with _fill_publish:
        if not hasattr(backend, "_ref_fill_runs"):
            backend._ref_fill_runs = {}
        if not hasattr(backend, "_ref_fill_locks"):
            backend._ref_fill_locks = {}
        backend._ref_fill_locks.setdefault(subject_id, threading.Lock())
        return backend._ref_fill_runs.setdefault(
            subject_id, {"running": False, "lines": [], "error": None,
                         "report": None, "cancel": False})


def run_state(backend, subject_id: str) -> dict:
    state = _state(backend, subject_id)
    return {"running": state["running"], "lines": state["lines"][-30:],
            "error": state["error"], "report": state["report"]}


def fill_status(backend, subject_id: str) -> dict:
    """The small status the fills door polls while a run is in flight.

    The subject is loaded so a missing id is the same 404 as the rest of
    the door. The answer is the run — running, the recent lines, the
    error, the report — and not the subject."""
    backend._load(subject_id)
    return run_state(backend, subject_id)


def fills_payload(backend, doc: dict) -> dict:
    """The fills block of the References door: every fill on the record
    with its picture where it can be shown, the gaps worth filling now
    (each with the consumer that makes it worth it), the project's
    auto-accept reading, and this subject's run state."""
    store = backend.store
    type_id, subject_id = doc["type"], doc["id"]
    content_root = backend.layout.subjects.parent
    fills = []
    for fill in subject_fills(store, type_id, subject_id):
        row = dict(fill)
        row["name"] = Path(fill["path"]).name if fill.get("path") else None
        path = content_root / fill["path"] if fill.get("path") else None
        row["exists"] = bool(path and path.is_file())
        row["file"] = backend.rel(path) if row["exists"] else None
        fills.append(row)
    targets, _skipped = fill_targets(store, type_id, subject_id)
    accepted, warnings = auto_accept_families(backend.game)
    return {"fills": fills, "targets": targets,
            "auto_accept": sorted(accepted), "warnings": warnings,
            "run": run_state(backend, subject_id)}


def _practice_generate(*, source, prompt, adjust, dest, seed, step):
    """Practice mode's generation: the source picture restated as the
    fill — no model runs, and the fill's record says simulated."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    made = dest / "practice-fill.png"
    shutil.copy2(source, made)
    return made


def _practice_ask(picture, text):
    """Practice mode's reviewer: every check the ask names is answered
    as a pass, in the reply shape the real reviewer reads — the checks
    machinery itself (the merge, the verdict) runs for real.

    One search used to answer only the first id, so the rest stayed
    unjudged and a practice fill could not pass a role with two checks."""
    checks = [{"id": cid, "pass": True, "reason": "practice mode — no model ran"}
              for cid in _CHECK_ID.findall(text or "")]
    return json.dumps({"verdict": "pass", "checks": checks})


def start_fill_run(backend, subject_id: str, body: dict) -> dict:
    """Start a fill run for one subject on a background thread. A run
    already in flight for the subject refuses a second start; the page
    follows progress through the fill-run status."""
    from depthdriver.comfy.client import ComfyCancelled
    from depthdriver.drivers.ref_fill import run_fills
    from depthdriver.studio.backend import ApiError

    doc = backend._load(subject_id)
    state = _state(backend, subject_id)
    # The check and the flag share this subject's lock, before the
    # normalising below; a refused start gives the flag back (issue #1862).
    with backend._ref_fill_locks[subject_id]:
        if state["running"]:
            raise ApiError(409, "A fill run is already growing this subject's tree — "
                                "wait for it to finish, or cancel it.")
        state["running"] = True
    try:
        only = body.get("only")
        if isinstance(only, str):
            only = [only]
        if only is not None:
            only = [str(name) for name in only]
        state.update({"running": True, "lines": [], "error": None,
                      "report": None, "cancel": False})

        def progress(line: str) -> None:
            state["lines"].append(str(line))

        def work() -> None:
            try:
                extra = {}
                if backend.simulated:
                    extra = {"generate": _practice_generate, "ask": _practice_ask,
                             "simulated": True}
                report = run_fills(backend.game, backend.store, doc["type"], subject_id,
                                   only=only, client=backend.comfy_client,
                                   log=progress, cancelled=lambda: state["cancel"],
                                   **extra)
                state["report"] = report
                if report["errors"]:
                    state["error"] = report["errors"][0]["why"]
            except ComfyCancelled:
                state["error"] = "The fill run was cancelled; the fills it settled stand."
            except Exception as exc:  # noqa: BLE001 — the page reports it in plain words
                state["error"] = f"{type(exc).__name__}: {exc}"
            finally:
                state["running"] = False

        threading.Thread(target=work, daemon=True).start()
    except Exception:  # noqa: BLE001 — a refused start gives the running flag back
        with backend._ref_fill_locks[subject_id]:
            state["running"] = False
        raise
    return {"started": True}


def cancel_fill_run(backend, subject_id: str) -> dict:
    """Ask the subject's in-flight fill run to stop: the fill in flight
    is interrupted at the server; the ones already settled stand."""
    state = _state(backend, subject_id)
    if state["running"]:
        state["cancel"] = True
    return {"cancelling": state["running"]}


def approve(backend, subject_id: str, body: dict) -> dict:
    """The user's word on one waiting fill: it joins the pool. The
    answer is the subject's page, refreshed."""
    from depthdriver.studio.backend import ApiError

    doc = backend._load(subject_id)
    try:
        approve_fill(backend.store, doc["type"], subject_id,
                     str(body.get("name") or ""))
    except ValueError as exc:
        raise ApiError(400, str(exc)) from None
    return backend.show(subject_id)


def reject(backend, subject_id: str, body: dict) -> dict:
    """The user's word against one waiting fill, with the reason: the
    reason is kept on the slot. The answer is the subject's page."""
    from depthdriver.studio.backend import ApiError

    doc = backend._load(subject_id)
    try:
        reject_fill(backend.store, doc["type"], subject_id,
                    str(body.get("name") or ""), str(body.get("reason") or ""))
    except ValueError as exc:
        raise ApiError(400, str(exc)) from None
    return backend.show(subject_id)
