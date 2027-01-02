"""Seam execution as a job of record (issue #1808): a run on a named
backend, started in the one job registry, with its artifacts
registered back on the subject's record when it lands.

The surfaces the agentic workflow drives — `dd run --backend` and the
MCP `generate` family — come through here, so a substituted run is a
job like any other: it stands in the same registry file the studio
and the MCP server share (`core/jobs.py`), it is watched and
cancelled through the standing job surfaces, and its result carries
the run's whole account. The studio's own job bodies keep their own
start path; this layer is the run driver's.

Register-back: when a run with a subject lands, every artifact it
made is registered on the subject's picture registry (the one
registry, #1951 — its rows carry every artifact kind) as a step
output, carrying the step record #1808 names: the route actually
used, the tool, the artifact's sha256 (computed here, at filing —
never reported by the backend), the references the run was fed, the
prompt it was made from, and the cost when the route reported one,
beside the standing provenance (seed, settings, workflow, job, step).
Registration is by file, the registry's own rule.

An audio run's record also carries its level account (issue #3203):
the finishing pass (issue #2703) pointed at the register-back seam —
the saved sound leveled to the cue sheet's bed declaration before
it is filed, so the sha256 is the delivered file's, and the
delivered loudness stands in the record beside the declared target.
A sheet that states no bed target is measured only: no target is
invented for it.
"""
from __future__ import annotations

import hashlib
import time
from pathlib import Path

from depthdriver.jobs import ACTIVE, Job, Registry
from depthdriver.drivers import backends
from depthdriver.drivers import run as runner


def registry_for(game) -> Registry:
    """The one job registry for a game — the file the studio server
    and the MCP server open for the same game."""
    return Registry(game.wip / "_studio" / "jobs.json")


def session_dir(game, job_id: str) -> Path:
    """Where one job's agent-route session stands."""
    return game.wip / "agent-runs" / job_id


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def step_record(game, plan, *, route: str, job_id: str) -> dict:
    """One run's step record (issue #1808, step 4 of its pattern): the
    fields every registered artifact of the run carries."""
    record = {"route": route,
              "tool": plan.provenance.get("tool"),
              "prompt": plan.sent.get("prompt", plan.composed.get("prompt")),
              "negative": plan.sent.get("negative", plan.composed.get("negative")),
              "seed": plan.used.get("seed"),
              "settings": {k: v for k, v in plan.used.items() if k != "seed"},
              "workflow": plan.workflow.get("id"),
              "job": job_id}
    if plan.refs_used:
        record["refs"] = [dict(r) for r in plan.refs_used]
    if plan.provenance.get("cost") not in (None, ""):
        record["cost"] = plan.provenance["cost"]
    if plan.provenance.get("level") is not None:
        # The run's level account (issue #3203): the declared target
        # and the delivered loudness the register-back pass measured
        # — or leveled to — beside it, defects named.
        record["level"] = plan.provenance["level"]
    if plan.provenance.get("outputs") is not None:
        # The run's clearing account (issue #2916): what its close
        # cleared from the server's output folder, or the residue it
        # named — the record carries the discipline's own evidence.
        record["outputs"] = plan.provenance["outputs"]
    if plan.streams_excluded:
        record["streams_excluded"] = list(plan.streams_excluded)
    if plan.composed.get("scoped"):
        record["scoped"] = plan.composed["scoped"]
    if getattr(plan, "panel", None):
        # The panel row this run was for (issue #2513): the registry
        # entry carries it, and the step's per-panel count reads it.
        record["panel"] = plan.panel
    return record


def _level_account(plan) -> dict | None:
    """An audio run's level account (issue #3203): the finishing pass
    over the run's saved sounds, run at register-back — the one audio
    seam that filed its artifacts unmeasured, where the studio's own
    sound path has accounted since issue #2703.

    The declaration is the cue sheet's bed: the sheet the plan carries
    (`composed["cues"]`) stands its bed apart, and the bed class's
    stated loudness target is the level the track is declared at.
    With a target standing, each saved sound is finished to it in
    place — measured, leveled under the true-peak cap (the pass's
    dynamics stage standing in where the cap binds on the linear
    gain, issue #3212), re-measured — before it is filed, and the
    account carries the delivered measures beside the target, the
    cap's defect named where it still binds. With no bed target standing,
    no target is invented (the sound-class table's own rule): the
    sounds are measured only, and the account carries the measured
    loudness against a target of None. A pass that cannot run on a
    sound names itself as that sound's defect inside the account and
    never fails the filing — the run's verdict is its artifacts'.

    None for a run that is not an audio run, or saved nothing."""
    if (getattr(plan, "workflow", None) or {}).get("kind") != "audio":
        return None
    if not plan.saved:
        return None
    from depthdriver import audio_measures, sound_finish

    sheet = plan.composed.get("cues") or {}
    target = None
    for bed in sheet.get("bed") or []:
        stated = bed.get("stated") or {}
        if stated.get("loudness_lufs") is not None:
            target = float(stated["loudness_lufs"])
            break
    files = []
    for path in plan.saved:
        entry: dict = {"file": Path(path).name}
        try:
            if target is not None:
                fin = sound_finish.finish(path, target_lufs=target)
                entry.update({"loudness_lufs": fin["loudness_lufs"],
                              "true_peak_dbtp": fin["true_peak_dbtp"],
                              "gain_db": fin["gain_db"],
                              "cap_dbtp": fin["cap_dbtp"],
                              "defect": fin["defect"],
                              "provenance": fin["provenance"]})
                if fin.get("dynamics") is not None:
                    # The dynamics stage ran on this sound (issue
                    # #3212): the account names what the pass did —
                    # its settings and its measured effect — beside
                    # the delivered measures.
                    entry["dynamics"] = fin["dynamics"]
            else:
                m = audio_measures.measure_audio(path)
                entry.update({"loudness_lufs": m["integrated_lufs"],
                              "true_peak_dbtp": m["true_peak_dbtp"],
                              "gain_db": 0,
                              "defect": None,
                              "provenance": m["provenance"]})
        except (ValueError, RuntimeError, OSError) as exc:
            entry["defect"] = f"the level pass could not run ({exc})"
        files.append(entry)
    return {"target_lufs": target, "files": files}


def register_back(game, store, subject: str, plan, *, route: str,
                  job_id: str, step: str) -> list[dict]:
    """Register a landed run's artifacts on its subject's record, each
    carrying the run's step record plus its own sha256. Returns the new
    registry rows in the presentation shape the studio's register
    returns. A subject the store does not hold registers nothing —
    the run's outputs still stand in its folder, and the job record
    says where.

    A saved file a standing row already holds files nothing new when
    the row's claimed sha256 matches the bytes — the same take,
    registered once. When the claimed sha256 disagrees with the bytes
    on disk, the bytes under a registered name changed without a
    filing of their own: the filing fails, naming the disagreement,
    rather than leaving the row claiming its hash over another
    take's bytes and the job reading done over an empty added list
    (issue #3251)."""
    from depthdriver.core import pictures as picreg
    from depthdriver.drivers.run import RunError
    from depthdriver.grammar import now

    if not subject or not plan.saved or not store.exists(subject):
        return []
    doc = store.load(subject)
    panel = getattr(plan, "panel", None)
    if panel:
        # A named panel files against a row of the step's own table
        # (issue #2513): a row the table does not hold, or a step
        # holding no panels table at all, refuses in plain words —
        # the artifact is never filed against a row that does not
        # stand. This is the validation the answer-only path reaches
        # without the composer's own refusal in front of it.
        from depthdriver.style import panels as panel_comp

        fields = ((doc.get("sections") or {}).get(step) or {}).get("data") or {}
        rows = panel_comp.panel_rows(fields)
        if not rows:
            raise RunError(f"panel {panel} is named for the {step} step, but "
                           "that step holds no panels table — a panel files "
                           "only against a row of a panels step")
        if panel_comp.panel_row(fields, panel) is None:
            ids = ", ".join(str(r.get("id")) for r in rows if r.get("id"))
            raise RunError(f"There is no panel called {panel} on this step. "
                           f"Its panels are: {ids}.")
    if (getattr(plan, "workflow", None) or {}).get("kind") in ("still", "multi-ref-still", "edit"):
        from depthdriver.ops import chains

        chains.finish_files(game, doc["type"], step, plan.saved)
    level = _level_account(plan)
    if level is not None:
        # The level pass stands on the plan's provenance before the
        # record is built (issue #3203): the step record carries it,
        # here and in the job result's own record alike — and it runs
        # before filing, so a leveled sound's sha256 is the delivered
        # file's.
        plan.provenance["level"] = level
    record = step_record(game, plan, route=route, job_id=job_id)
    added = []
    for path in plan.saved:
        try:
            rel = Path(path).resolve().relative_to(Path(game.root).resolve()).as_posix()
        except (ValueError, OSError):
            rel = str(path)
        held = picreg.find_by_file(doc, rel)
        if held is not None:
            claimed = held.get("sha256")
            actual = sha256_file(Path(path)) if claimed is not None else None
            if claimed is not None and claimed != actual:
                raise RunError(
                    f"the run's saved file {rel} cannot be filed: the "
                    f"subject's record already holds that file under a "
                    f"row claiming sha256 {claimed}, but the file on "
                    f"disk hashes to {actual} — the bytes under a "
                    f"registered name changed without a filing of "
                    f"their own, and filing this run would leave the "
                    f"row claiming its hash over another take's bytes")
            continue
        entry = picreg.add_picture(doc, {"file": rel, "cmd": "generate",
                                         "args": {}, "at": now(),
                                         "simulated": False, "step": step,
                                         "sha256": sha256_file(Path(path)),
                                         **record})
        row = {k: v for k, v in entry.items() if k not in ("file", "subject")}
        row["path"] = rel
        added.append(row)
    if added:
        # The studio's history on the record (its UI block, key
        # "studio") gains the run, the way its own register records it.
        ui = doc.setdefault("studio", {})
        ui["history"] = (ui.get("history") or [])[-29:] + [
            {"job": job_id, "cmd": "generate", "at": now(), "status": "done"}]
        store.save(doc, propagate=False)
    return added


def start_run(game, store, kind: str, *, backend_name: str | None = None,
              dest: Path | None = None, timeout: float = 3600,
              registry: Registry | None = None, job_id: str | None = None,
              **plan_kw) -> Job:
    """Start one step's run on a backend, as a job in the registry.

    `timeout` is the wait's absolute ceiling (3,600 s, issue #2928), the
    same bound `drivers.run` states: the wait follows the server's word
    below it, and a ceiling expiry reaches the job's record as the
    client's timeout error, in those words.

    The backend resolves from the game's `[generation]` declaration
    unless a name is given. The job's body runs the run driver on that
    backend — the agent route waits inside it for its answer — and
    registers the artifacts back when it lands. Planning refusals (a
    capability the route does not hold, a workflow not set up) fail
    the job with the refusal's own words. `registry` is the caller's
    own registry on the game's jobs file when it holds one (the MCP
    server does); the file is the same either way. `job_id` names the
    job in advance when the start was announced before this process
    took it up — a detached agent-route run's worker starts the job
    under the id its start call already returned (issue #2720)."""
    backend = backends.for_game(game, backend_name)
    registry = registry or registry_for(game)
    subject = plan_kw.get("subject")
    step = str(plan_kw.get("step") or "")
    job = Job("generate", subject,
              {"kind": kind, "type": plan_kw.get("type_id"), "step": step,
               "backend": backend.id},
              gpu=backend.id == "comfyui", simulated=False)
    if job_id:
        job.id = job_id
    job.step = step or None
    session = session_dir(game, job.id)

    def body(job: Job) -> dict:
        try:
            plan = runner.run(game, kind, backend=backend, dest=dest, timeout=timeout,
                              cancelled=lambda: job.cancel_requested,
                              emit=job.emit, session_dir=session,
                              store=store, **plan_kw)
        except backends.RefusalError as exc:
            # The route refused the step (issue #2715): the refusal
            # stands on the job's record as structured state — the
            # panel, the kind, the route's own message — before the
            # job fails with the refusal's own words.
            job.emit("refusal", str(exc), refusal=exc.record)
            raise
        for warning in plan.warnings:
            job.emit("log", warning)
        added = register_back(game, store, subject, plan, route=backend.id,
                              job_id=job.id, step=step)
        outs = []
        for path in plan.saved:
            try:
                outs.append(Path(path).resolve().relative_to(
                    Path(game.root).resolve()).as_posix())
            except (ValueError, OSError):
                outs.append(str(path))
        return {"ok": True, "outs": outs, "added": added,
                "route": backend.id, "tool": plan.provenance.get("tool"),
                "record": step_record(game, plan, route=backend.id, job_id=job.id)}

    return registry.start(job, body)


def run_to_end(game, store, kind: str, **kw) -> Job:
    """Start a seam run and wait for its job to finish — the CLI's
    shape: the caller blocks, the job record stands in the registry
    the whole while, and another process can watch or answer it."""
    job = start_run(game, store, kind, **kw)
    while job.status in ACTIVE:
        time.sleep(0.1)
    return job
