"""The doctor: `dd doctor`'s machine and project checks (issue #1794).

The doctor lives on the setup side of the framework, with tool
discovery (setup.discovery): the CLI handler and `dd setup`'s
finishing check both call it here, and no machinery module reaches
into the handler for it. Starts nothing and runs no model.
"""
from __future__ import annotations

import importlib.util
import socket
import subprocess
import sys
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from depthdriver import NAME, __version__
from depthdriver.config.find import GameNotFound, find_game
from depthdriver.config.host import load_host, physical_file, who
from depthdriver.config.load import load_game
from depthdriver.config.schema import validate
from depthdriver.config.uses import effective_uses
from depthdriver import shipcatalog as catalog
from depthdriver import hwprofiles as profiles
from depthdriver.setup.discovery import _blender

_FIX = [0]


def _line(ok: bool | None, text: str) -> None:
    _FIX[0] += ok is False
    mark = {True: "ok  ", False: "FIX ", None: "--  "}[ok]
    print(f"  {mark}{text}")


def _comfy_up(url: str) -> bool:
    try:
        with urlopen(url.rstrip("/") + "/system_stats", timeout=2) as resp:
            return resp.status == 200
    except (URLError, OSError, ValueError):
        return False


def _models_dir(host: dict) -> Path | None:
    if host["comfy"].get("models"):
        return Path(host["comfy"]["models"]).expanduser()
    if host["comfy"].get("root"):
        return Path(host["comfy"]["root"]).expanduser() / "models"
    return None


def _doctor_route(game):
    """The game's generation route, resolved by the run path's own
    resolver (issue #2392): the same read every run takes in
    `drivers.backends`, so the doctor's route verdict and the run's
    route can never disagree. Returns (backend, None), or
    (None, words) when the resolver refuses the declaration — the
    refusal is the doctor's to report, not to die on."""
    from depthdriver.drivers import backends

    try:
        return backends.for_game(game), None
    except backends.BackendError as exc:
        return None, str(exc)


def _route_is_local(route_read) -> bool:
    """Whether a route read leaves the local route's verdicts standing
    as fixes: no read at all (the machine half alone), or the read
    resolved to the local route itself. A refused declaration is not
    the local route either — the game declared something else, badly,
    and the route verdict carries that fix."""
    if route_read is None:
        return True
    backend, _error = route_read
    if backend is None:
        return False
    from depthdriver.drivers import backends

    return isinstance(backend, backends.ComfyBackend)


def _route_is_agent(route_read) -> bool:
    """Whether a route read resolved to the agent route (issue #2504):
    the project declared that its media work runs through an agent's
    tools, under the capabilities it names."""
    if route_read is None:
        return False
    backend, _error = route_read
    if backend is None:
        return False
    from depthdriver.drivers import backends

    return isinstance(backend, backends.AgentBackend)


def _doctor_route_verdict(route_read) -> None:
    """The declared generation route's own verdict (issue #2392),
    printed with the game's facts. The local route prints nothing:
    the machine half's ComfyUI lines are its verdict, as they have
    always been."""
    if route_read is None:
        return
    backend, error = route_read
    if error is not None:
        _line(False, f"generation route: {error}")
        return
    if backend is None or _route_is_local(route_read):
        return
    from depthdriver.drivers import backends

    if isinstance(backend, backends.AgentBackend):
        words = "generation route: the agent route"
        if backend.tool:
            words += f", tool {backend.tool}"
        if backend.capabilities:
            declared = [c for c in backends.CAPABILITIES
                        if c in backend.capabilities]
            _line(True, words + f" — declares {', '.join(declared)}")
        else:
            _line(None, words + " — no capabilities declared in the project's "
                                "[generation] section: each step names the "
                                "capability it needs at planning time")
        return
    _line(True, f"generation route: {backend.label}")


def _doctor_route_read(args):
    """The route read for the game `dd doctor` was pointed at, taken
    silently before the machine half prints (issue #2392): the
    machine half's local-route verdicts are scoped by it. Any failure
    — no game there, a game that will not load — returns None, and
    the standing flow in cmd_doctor reproduces it exactly, in its
    own order."""
    try:
        root, _how = find_game(args.game)
        return _doctor_route(load_game(root))
    except Exception:
        return None


def _doctor_uses_read(args, host):
    """The game's resolved [uses] (issue #1779), taken silently before
    the machine half prints, in _doctor_route_read's form: the machine
    half's Blender and model-file verdicts are scoped by it. Returns
    (game, uses), or None on any failure — no game there, a game that
    will not load — and the machine half then judges as it always has;
    the doctor's standing flow reproduces the load in its own
    order and reports its problems there."""
    try:
        root, _how = find_game(args.game)
        game = load_game(root)
        return game, effective_uses(game, profiles.active(host))
    except Exception:
        return None


def _uses_declare_blender(game) -> bool:
    """Whether the project's own [uses] — as written, not as the
    resolver defaults them — ask Blender for anything (issue #2504):
    a bodies value that carries 3D, or an animation list carrying
    rig3d, written in the config itself."""
    raw = game.config.get("uses") or {}
    bodies = raw.get("bodies")
    if bodies is not None and str(bodies) in ("3d", "both"):
        return True
    animation = raw.get("animation")
    return animation is not None and "rig3d" in animation


def _subjects_hold_a_body(game) -> bool:
    """Whether any subject in the store holds a 3D body (issue #2504):
    the Studio's subjects surface carries the read (its holds_a_body),
    and the doctor asks it there — the store is reached through the
    Studio, never directly (issue #1794). A read that will not stand
    answers True, as the read itself does: the fix stands rather than
    hide behind a failed read."""
    from depthdriver.studio.backend import Backend

    try:
        return Backend(game).holds_a_body()
    except Exception:
        return True


def _blender_called_for(game) -> bool:
    """Whether the project calls for Blender's work under its own
    declarations (issue #2504): its [uses] as written ask for it, or
    a subject in its store already holds a 3D body to rig."""
    return _uses_declare_blender(game) or _subjects_hold_a_body(game)


def _doctor_machine(host, route_read=None, uses_read=None) -> dict | None:
    """The doctor's machine half: every check that needs no game folder.
    Returns the active hardware profile (the game half reads it).

    `route_read` is the game's generation-route read (issue #2392)
    when the caller holds one: the local route's verdicts below —
    the ComfyUI server and its model files — are fixes only for a
    game that runs on the local route, and read as notes for a game
    that declares another. No read (setup's no-game caller) judges
    the local route as it always has.

    `uses_read` is the game's resolved [uses] (issue #1779) when the
    caller holds one: the model-file leg judges only the kinds the
    project uses, and a missing Blender is a fix only for a project
    whose uses ask Blender for anything."""
    print("This machine")
    # The physical file, not the path string (issue #2738): on a host
    # with a packaged Python the one string lands on different files by
    # the reading interpreter's package identity, so the line names the
    # file this interpreter read — its resolved path, size and changed
    # time — and the interpreter that read it. Two interpreters on two
    # strata show two different lines. The read stands here, not in
    # load_host: load_host's source stands inside judge identities'
    # source closures (smoke/judgeid.py), so a line added to it would
    # stale every reviewed case's fingerprint for a diagnostic line.
    physical = physical_file()
    if host["_exists"]:
        _line(True, f"host file: {physical['resolved']} "
                    f"({physical['size']} bytes, changed {physical['changed']}, "
                    f"via {physical['via']}; read by {sys.executable})")
    else:
        _line(False, f"host file: {host['_path']}  (dd init writes one, or copy docs/CONFIG.md's example)")
    for problem in host.get("_problems") or []:
        _line(False, problem)
    if host["_exists"]:
        clean = {k: v for k, v in host.items() if not k.startswith("_")}
        for p in validate(clean, "host", "host file"):
            _line(False, p)
    for mod in ("yaml", "PIL"):
        ok = importlib.util.find_spec(mod) is not None
        _line(ok, f"Python package {mod}")
    up = _comfy_up(host["comfy"]["url"])
    local = _route_is_local(route_read)
    if local:
        _line(up, f"ComfyUI at {host['comfy']['url']}" + ("" if up else " is not answering (start ComfyUI for real runs; practice mode does not need it)"))
    else:
        _line(None, f"ComfyUI at {host['comfy']['url']}" + (" is answering" if up else " is not answering") + " — this project's generation route does not use it, so it is not a fix here")
    models = _models_dir(host)
    managed = profiles.active(host)
    managed = managed if managed and managed.get("comfy") else None
    if models is None:
        _line(None, "ComfyUI models folder: not set in the host file")
    elif not local:
        _line(None, f"ComfyUI models folder: {models} — its files are not judged: this project's generation route does not use the local route's models")
    else:
        _line(models.is_dir(), f"ComfyUI models folder: {models}")
        if models.is_dir():
            names = {p.name for p in models.rglob("*") if p.is_file()}
            judged = catalog.workflows()
            if uses_read is not None:
                # The project's [uses] scope the leg (issue #1779):
                # the files of a kind the project does not use, routes
                # to an agent, or the active profile leaves out are
                # not judged — setup never fetches them either.
                game, uses = uses_read
                judged = [w for w in judged
                          if uses.kind_used(w["kind"], profiles.active(host), game.models)]
            if managed is not None:
                # A profile that installs its own ComfyUI installs a closed
                # set (issue #3035): only that set's files are judged.
                own = set(profiles.installs(managed))
                judged = [w for w in judged if w["id"] in own]
            for w in judged:
                spec = w.get("models") or {}
                downloads = spec.get("download") or {}
                for m in spec.get("files") or []:
                    # A file whose download entry names a folder is only
                    # present in that folder — the loader that reads it
                    # looks nowhere else (issue #1745). The any-folder
                    # base-name match is the fallback for files with no
                    # recorded folder.
                    folder = (downloads.get(Path(m).name) or {}).get("folder")
                    if folder:
                        have = (models / folder / Path(m).name).is_file()
                    else:
                        have = Path(m).name in names
                    _line(have, f"model file {m} (for {w['label']})")
    _doctor_optional()
    _doctor_ops_host(host)
    blender = _blender(host["blender"].get("path") or "")
    if blender is None and managed is not None and profiles.left_out("mesh", {}, managed) is not None \
            and not (uses_read is not None and _uses_declare_blender(uses_read[0])):
        _line(None, f"Blender: not found — the {managed['id']} profile leaves 3D out, so it is not a fix here")
    elif blender is None and uses_read is not None and not uses_read[1].uses_blender():
        # The project's [uses] scope the verdict (issue #1779): a
        # project with no 3D bodies and no 3D rig animation never asks
        # Blender for anything, so its absence is a note, not a fix.
        _line(None, "Blender: not found — this project uses no 3D bodies or 3D rig "
                    "animation ([uses] bodies / animation), so it is not a fix here")
    elif (blender is None and uses_read is not None
          and not _blender_called_for(uses_read[0]) and _route_is_agent(route_read)):
        # The resolved [uses] ask Blender for something only through
        # the resolver's defaults (issue #2504): the project runs on
        # the agent route under the capabilities it declares, itself
        # declares no 3D bodies or 3D rig animation, and no subject
        # in its store holds a 3D body — a stills-only agent-route
        # project is the standing specimen. A machine capability the
        # project never exercises is a note, not a fix, in the form
        # issue #2392's cure established for ComfyUI. An unscoped
        # project on the local route keeps the fix: nothing it
        # declares bounds its work (issue #1779's standing read).
        _line(None, "Blender: not found — this project runs on the agent route, declares "
                    "no 3D bodies or 3D rig animation ([uses] bodies / animation stand "
                    "undeclared), and no subject holds a 3D body, so it is not a fix here")
    else:
        _line(bool(blender), f"Blender: {blender or 'not found (needed from M5: rigging and animation)'}")
    _doctor_rig(host, bool(blender))
    # The detected card is a fact the fit checks below compare against
    # (issue #1849): doctor used to print memory.total and never read
    # it, so the profile's word was the only one. The read is setup's
    # shared poll (issue #1950): ComfyUI's /system_stats or the vendor
    # tools — NVIDIA, AMD or Apple — and every card it sees is printed.
    from depthdriver.setup import core as setup_core
    gpu = setup_core.poll_gpu(runner=subprocess.run, comfy_url=host["comfy"]["url"])
    detected_gb = None
    if gpu is not None:
        _line(True, f"GPU: {gpu['name']}, {gpu['vram_mib']} MiB")
        for other in gpu.get("others") or []:
            _line(True, f"GPU: {other['name']}, {other['vram_mib']} MiB")
        detected_gb = gpu["vram_gb"]
    else:
        _line(None, "GPU: no supported GPU answered (NVIDIA, AMD or Apple)")
    port = int(host["studio"]["port"])
    with socket.socket() as s:
        free = s.connect_ex(("127.0.0.1", port)) != 0
    _line(free, f"studio port {port} " + ("is free" if free else "is in use (a studio may already be running)"))
    _line(None, "studio PIN " + ("is set" if host["studio"].get("pin") else "is off (anyone on this network can open the studio)"))
    prof = _doctor_profile(host, detected_gb)
    me = who(host)
    if me:
        _line(True, f"marks and notes will be signed as {me}")
    else:
        _line(None, "your name is not set in the host file ([me] name). Marks and notes will have no name until you add one.")
    return prof, detected_gb


def doctor_machine() -> int:
    """The doctor's machine half alone, for callers that cannot promise a
    game folder (setup's finishing check owes these checks even on a fresh
    machine, before any game exists). 1 when anything needs fixing."""
    _FIX[0] = 0
    host = load_host()
    print(f"{NAME} {__version__} on Python {sys.version.split()[0]}")
    prof, _detected = _doctor_machine(host)
    _doctor_nodes(host, None, prof)
    print("OK" if not _FIX[0] else f"{_FIX[0]} thing(s) to fix")
    return 1 if _FIX[0] else 0


def cmd_doctor(args) -> int:
    """Checks this machine and the project. Starts nothing and runs no model."""
    _FIX[0] = 0
    host = load_host()
    print(f"{NAME} {__version__} on Python {sys.version.split()[0]}")
    route_read = _doctor_route_read(args)
    uses_read = _doctor_uses_read(args, host)
    prof, detected_gb = _doctor_machine(host, route_read, uses_read)
    print("This project")
    try:
        root, how = find_game(args.game)
    except GameNotFound as exc:
        _line(False, str(exc))
        return 1
    game = load_game(root)
    _line(not game.problems, f"{game.name}: {root} (found by {how}), {len(game.type_ids())} types")
    for p in game.problems:
        _line(False, p)
    for label, path in (("content", game.content), ("scratch", game.wip), ("export", game.export_dir)):
        _line(path.is_dir() or None, f"{label} folder: {path}" + ("" if path.is_dir() else " (made on first use)"))
    from depthdriver.ops import plugins as ops_plugins
    if ops_plugins.game_folder_key(game):
        _line(None, ops_plugins.GAME_FOLDER_NOTE)
    if route_read is None:
        route_read = _doctor_route(game)
    _doctor_route_verdict(route_read)
    # The [uses] clamps, in the resolver's plain words (issue #1779):
    # a toggle the agent's declared capabilities turn off in effect is
    # a note here, never a fix — the declaration is the project's own.
    for clamp in effective_uses(game, prof).clamps:
        _line(None, clamp)
    _doctor_picks(game, prof, detected_gb)
    _doctor_pack(game, host)
    _doctor_nodes(host, game, prof, route_read)
    _doctor_bricks(game)
    missing = [w["label"] for w in catalog.workflows() if catalog.workflow_file_state(w) == "missing"]
    _line(None, f"{len(missing)} of {len(catalog.workflows())} saved workflows are not in {NAME} yet (they arrive with later milestones)")
    print("OK" if not _FIX[0] else f"{_FIX[0]} thing(s) to fix")
    return 1 if _FIX[0] else 0


def _doctor_rig(host: dict, blender_found: bool) -> None:
    """Rig readiness as one answer: the built-in rig step (Rig the 3D body)
    runs on Blender alone and needs no [rig] entries; the [rig] keys name
    only the optional external auto-riggers, whose probe verdict rides
    along. A note, never a fix — when Blender is missing, the Blender line
    above already carries that fix."""
    from depthdriver.drivers import rig as rig_driver

    probe = rig_driver.probe_host(host)
    built_in = ("the built-in rig step (Rig the 3D body) can run" if blender_found
                else "the built-in rig step (Rig the 3D body) cannot run — it needs Blender")
    _line(None, f"rig step: {built_in}; external auto-riggers: {probe['status']} — {probe['reason']}")


def _doctor_ops_host(host: dict) -> None:
    """Project-folder ops are a host-file switch (never a project-repo one). A note, never a fix."""
    on = bool(((host or {}).get("ops") or {}).get("folder"))
    _line(None, "project-folder ops: " + (
        "on (this machine loads the current project's <content>/ops/*.py)"
        if on else
        "off (set [ops] folder = true in the host file to load a project's ops/*.py; a project repo cannot turn this on)"
    ))


STUDIO_PACKAGES = ("fastapi", "uvicorn", "websockets")


def _missing_studio_packages() -> list[str]:
    """Which of the [studio] extra's packages this install does not have."""
    return [name for name in STUDIO_PACKAGES
            if importlib.util.find_spec(name) is None]


def _doctor_optional() -> None:
    """The optional helpers behind some image and clip tools. Never a fix: each only unlocks a few tools."""
    from depthdriver.clip import have_ffmpeg
    from depthdriver.imaging import HAVE_CV2
    from depthdriver.imaging.ocr import have_tesseract
    _line(None, "OpenCV (optional extra: dd img find, edges, sharpness, rim; a better keyer): " + ("installed" if HAVE_CV2 else 'not installed (pip install "depthdriver[cv]")'))
    _line(None, "Studio server (optional extra: dd studio): " + ("installed" if not _missing_studio_packages() else 'not installed (pip install "depthdriver[studio]")'))
    _line(None, "ffmpeg (optional: dd clip): " + ("found" if have_ffmpeg() else "not found (install ffmpeg, or set DD_FFMPEG)"))
    _line(None, "Tesseract (optional: dd img ocr): " + ("found" if have_tesseract() else "not found (install tesseract, or set DD_TESSERACT)"))


def _doctor_profile(host: dict, detected_gb: float | None = None) -> dict | None:
    """The hardware profile line: which profile the host file picks and whether it ships."""
    pid = profiles.active_id(host)
    prof = profiles.active(host)
    if prof is None:
        have = ", ".join(profiles.all_profiles())
        _line(False, f"hardware profile {pid!r} is not in profiles/ (set [gpu] profile to one of: {have})")
        return None
    _line(True, f"hardware profile {pid}: {prof['label']}, {prof['ram_gb']} GB RAM ({'[gpu] profile' if host['_exists'] else 'default'})")
    measured = prof.get("measured_on") or []
    if measured:
        _line(None, f"profile {pid} was measured on: {', '.join(measured)}")
    if prof["status"] != "reference" and measured:
        _line(None, f"profile {pid} is a community profile with its own measurements: the official baseline is 16 GB.")
    elif prof["status"] != "reference":
        _line(None, f"profile {pid} is a community recommendation, untested: the official baseline is 16 GB. Your peaks are wanted (CONTRIBUTING.md).")
    card = (host.get("gpu") or {}).get("vram_gb")
    if isinstance(card, int) and card < int(prof["vram_gb"]):
        _line(False, f"[gpu] vram_gb = {card} is smaller than profile {pid} ({prof['vram_gb']} GB). Pick a smaller profile.")
    # The detected card outranks both written figures (issue #1849): a
    # profile or a host-file number bigger than the card in the machine
    # is a fix, named here, instead of fit lines that promise this PC
    # what it does not have.
    if detected_gb is not None:
        shown = f"{detected_gb:g}"
        if int(prof["vram_gb"]) > detected_gb:
            _line(False, f"profile {pid} is sized for {prof['vram_gb']} GB, but the detected card has {shown} GB. Pick a smaller profile, or the first big run will run out of memory.")
        if isinstance(card, int) and card > detected_gb:
            _line(False, f"[gpu] vram_gb = {card} is bigger than the detected card ({shown} GB). `dd setup` writes the polled figure.")
    return prof


def _doctor_picks(game, prof: dict | None, detected_gb: float | None = None) -> None:
    """Which workflow each kind uses here, down the pick ladder (issue
    #1820): the game's [models] pick, then the style pack's declared
    setup, then the profile's pick, then the catalog — and whether the
    pick fits. Where a [models] pick stands over a pack setup that names
    another workflow for the kind, the line names it: the standing-over
    is the project's own word, never a silent one."""
    if prof is None:
        return
    hint = (game.config.get("gpu") or {}).get("profile")
    if hint and hint != prof["id"]:
        _line(None, f"the project's [gpu] profile is {hint!r} (the size its [models] picks were tuned on); this machine uses {prof['id']!r}")
    # The fit is judged against the card when one was detected (issue
    # #1849): the smaller of the profile and the card is the truth the
    # first run meets. The words stay the shared FIT_WORDS either way —
    # the studio picker speaks them too, and the doctor's machine
    # section above names the detected card on its own line.
    fit_prof = prof
    if detected_gb is not None and int(detected_gb) < int(prof["vram_gb"]):
        fit_prof = {**prof, "vram_gb": int(detected_gb)}
    kinds = sorted({w["kind"] for w in catalog.workflows()}, key=profiles.KINDS.index)
    uses = effective_uses(game, prof)
    for kind in kinds:
        if not uses.gate_open(kind):
            # The project's [uses] scope the leg (issue #1779): a kind
            # the project does not use is a note naming the setting,
            # never a fit verdict for a workflow it will not run.
            _line(None, f"{kind}: {uses.gate_why(kind)}")
            continue
        from depthdriver.style import packs as packs_mod

        setup = packs_mod.setup_for(game.pack, kind)
        tiers = [("game", game.models.get(kind)), ("pack", (setup or {}).get("workflow"))]
        wid, by = profiles.pick_tiered(kind, tiers, prof, game.models)
        w = catalog.workflow(wid) if wid else None
        if w is None:
            why = profiles.left_out(kind, game.models, prof)
            if why is not None:
                _line(None, f"{kind}: no setup — your {prof['id']} hardware profile leaves {kind} out: {why}")
            continue
        f = profiles.fit(fit_prof, w)
        ok = True if f["state"] in ("fits", "tight") else None
        peak = f", {f['peak_mib']:,} MiB {f['source']}" if f["peak_mib"] else ""
        words = profiles.FIT_WORDS[f["state"]]
        _line(ok, f"{kind}: {w['id']} ({by} pick): {words}{peak}")
        if by == "game" and setup and setup.get("workflow") and setup["workflow"] != wid:
            _line(None, f"{kind}: the project's [models] pick stands over the style pack's "
                        f"setup ({setup['workflow']}) — the project's word wins")


def _doctor_bricks(game) -> None:
    """Included bricks whose `requires` this machine has not met
    (bricks.md §1.2): the Build list's "Bricks not set up" read, spoken
    here — each unmet brick is a thing to fix, named with what it still
    needs and the types that include it. Silent when the game includes
    no bricks at all."""
    from depthdriver.catalog import bricks as bricks_mod

    rows = bricks_mod.setup_rows(game)
    for row in rows:
        _line(False, f"brick {row['id']!r} ({row['label']}) is not set up yet: "
                     + "; ".join(m["words"] for m in row["missing"])
                     + f" — included by {', '.join(row['types'])}")
    if game.brick_uses and not rows:
        _line(True, "bricks: every included brick's requires are set up")


def _doctor_pack(game, host: dict) -> None:
    """The active pack's declared local setup, read for presence
    (issue #1820): per kind the setup names, the workflow standing and
    its model files' state on this machine (judged the way `dd setup`
    judges them), and the pack's declared LoRAs present in the models
    folder's loras. A missing LoRA is a fix line — the run would name it
    unapplied only after planning around its absence. A pack with no
    setup reads as one note: its suggestions stand and the profile's
    picks rule, exactly as before the setup existed."""
    from depthdriver.setup import core as setup_core
    from depthdriver.setup.cli import _models_dir
    from depthdriver.style import packs as packs_mod

    pack = game.pack
    if not pack:
        return
    setup = pack.get("setup") or {}
    if not setup:
        _line(None, f"style pack {pack['id']}: no declared setup — its suggestions stand, "
                    f"the profile's picks rule")
        return
    print(f"Style pack {pack['id']} — its declared local setup")
    models_dir = _models_dir(host)
    for kind in sorted(setup):
        entry = packs_mod.setup_for(pack, kind) or {}
        wid = entry.get("workflow")
        if wid:
            w = catalog.workflow(str(wid))
            state = catalog.workflow_file_state(w) if w else "unknown"
            rows = setup_core.plan_files([str(wid)], models_dir) if models_dir else []
            absent = [r["file"] for r in rows if r["state"] != "ready"]
            files = (f"model files: {', '.join(absent)} not in place" if absent
                     else "model files in place") if rows else "no model files recorded"
            _line(state == "saved", f"  {kind}: {wid} ({state}) — {files}")
        for lora in entry.get("loras") or []:
            name = str(lora["name"])
            present = bool(models_dir) and (
                (models_dir / "loras" / name).is_file() or any(
                    (models_dir / "loras" / name).with_suffix(suffix).is_file()
                    for suffix in (".safetensors", ".ckpt", ".pt", ".bin")))
            _line(present, f"  {kind}: LoRA {name}" + ("" if present else
                  " — not in the models folder's loras; download it by hand and put it there"))


def _doctor_nodes(host: dict, game, prof: dict | None, route_read=None) -> None:
    """The picked workflows' node classes against the running server
    (issue #1747): when ComfyUI answers, its /object_info names every
    class it can run, and a picked workflow whose class is absent fails
    at queue time unless the pack that provides it is installed. Each
    missing class is a fix line naming the pack and its pinned source;
    a server that is not answering is a note, never a fix — the class
    check simply was not made. A game whose generation route is not
    the local route (issue #2392) never calls the server at all, so
    the check is not made for it either, and reads as the same kind
    of note."""
    if not _route_is_local(route_read):
        _line(None, "node packs: not checked — this project's generation route does not use ComfyUI's node packs")
        return
    if prof is None:
        return
    from depthdriver.comfy.client import Client, ComfyError

    try:
        info = Client.from_host(host).object_info()
    except ComfyError:
        _line(None, "node packs: ComfyUI is not answering, so the picked workflows' node classes were not checked")
        return
    kinds = sorted({w["kind"] for w in catalog.workflows()}, key=profiles.KINDS.index)
    uses = effective_uses(game, prof) if game is not None else None
    seen: set[str] = set()
    missing = 0
    for kind in kinds:
        if uses is not None and not uses.gate_open(kind):
            continue  # a kind the project does not use (issue #1779): its packs are not judged
        wid, _by = profiles.pick(kind, game.models if game is not None else {}, prof)
        w = catalog.workflow(wid) if wid else None
        if w is None or wid in seen:
            continue
        seen.add(wid)
        for cls, pack in catalog.missing_node_classes(w, info):
            missing += 1
            if pack is not None and pack.get("path"):
                _line(False, f"{kind}: {wid} needs node {cls}, which is not installed — it ships "
                             f"with {NAME} in {pack['path']}; copy that pack into ComfyUI's custom_nodes/")
            elif pack is not None and pack.get("pack"):
                platform = f" ({pack['platform']} only)" if pack.get("platform") else ""
                _line(False, f"{kind}: {wid} needs node {cls}, which is not installed — install "
                             f"{pack['pack']} from {pack.get('repo')} (pinned at {pack.get('rev')}){platform}")
            else:
                _line(False, f"{kind}: {wid} needs node {cls}, which is not installed, and its "
                             f"catalog entry declares no pack for it")
    if not missing:
        _line(True, "node packs: every picked workflow's node classes are installed")
