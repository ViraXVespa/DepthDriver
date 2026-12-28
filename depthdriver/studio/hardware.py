"""The Hardware page: profiles and models for this PC.

The studio's half of `dd setup` (#536, #539): this machine's card, the
profiles it can use, a form for building a new one, and the model files
behind every setup. `dd setup` already sends a person whose card is
below every shipped profile here. Everything reuses the setup core
(poll, the ±2 GB assessment, file plans, the fetcher) and the profile
module (fit, render, validate, write) — the studio adds the surface,
never a second copy of the logic. License-gated files are flagged
wherever they appear, and a download that includes them cannot start
until the person confirms, per license, that the acceptance was their
own act: DepthDriver never accepts a license for anyone.

These are the Backend's hardware methods as module functions taking
the backend (the run_refs / ref_rules pattern, #847): Backend keeps
thin delegating methods under the same names, and the seams practice
mode overrides — the machine poll, the models dir, the profiles dirs,
the active profile — are called through the backend object, so the
practice backend's overrides keep their say.
"""
from __future__ import annotations

import threading
from pathlib import Path

from depthdriver.config.host import load_host
from depthdriver import shipcatalog as catalog
from depthdriver import hwprofiles as profiles


def hw_profiles_dir(backend) -> Path | None:
    """Where a profile this studio makes is written; None = the profiles folder itself."""
    return None

def _hw_extra_dir(backend) -> Path | None:
    """An extra folder of made profiles to list (practice mode's own)."""
    return None

def _hw_machine(backend) -> dict | None:
    from depthdriver.setup import core as setup_core

    comfy = backend.host.get("comfy") or {}
    return setup_core.poll_gpu(comfy_url=comfy.get("url"))

def _hw_models_dir(backend) -> Path | None:
    comfy = backend.host.get("comfy") or {}
    if comfy.get("models"):
        return Path(str(comfy["models"])).expanduser()
    if comfy.get("root"):
        return Path(str(comfy["root"])).expanduser() / "models"
    return None

def _hw_active_id(backend) -> str:
    return profiles.active_id(backend.host)

def _hw_apply_active(backend, pid: str) -> None:
    from depthdriver.config.host import host_path, update_host

    update_host(host_path(), {("gpu", "profile"): pid})
    backend.host = load_host()
    backend.profile = profiles.active(backend.host)

def _hw_profile_row(backend, doc: dict, active_id: str) -> dict:
    picks = []
    for kind in profiles.KINDS:
        wid = (doc.get("models") or {}).get(kind)
        if not wid:
            continue
        w = catalog.workflow(str(wid))
        picks.append({"kind": kind, "workflow": str(wid),
                      "label": w["label"] if w else str(wid),
                      "fit": profiles.fit(doc, w) if w else None,
                      "why": (doc.get("why") or {}).get(kind, "")})
    left_out = [{"kind": k, "why": v} for k, v in (doc.get("why") or {}).items()
                if k not in (doc.get("models") or {})]
    return {"id": doc.get("id"), "label": doc.get("label", ""),
            "status": doc.get("status", ""), "tested": doc.get("status") == "reference",
            "measured_on": doc.get("measured_on") or [],
            "vram_gb": doc.get("vram_gb"), "ram_gb": doc.get("ram_gb"),
            "about": doc.get("about", ""), "origin": doc.get("origin", "shipped"),
            "active": doc.get("id") == active_id,
            "picks": picks, "left_out": left_out, "offload": doc.get("offload") or {}}

def _hw_setup_rows(backend, docs: list[dict], active_id: str, models_dir: Path | None) -> list[dict]:
    from depthdriver.setup import core as setup_core

    active_doc = next((d for d in docs if d.get("id") == active_id), None)
    ids = [w["id"] for w in catalog.workflows() if (w.get("models") or {}).get("files")]
    plan = {row["file"]: row for row in setup_core.plan_files(ids, models_dir)}
    out = []
    for wid in ids:
        w = catalog.workflow(wid)
        files, licenses = [], {}
        for fname in (w.get("models") or {}).get("files") or []:
            row = plan.get(fname) or {}
            src = row.get("source") or {}
            files.append({"file": fname, "state": row.get("state", "unknown"),
                          "gated": bool(src.get("gated")), "license": src.get("license"),
                          "page": src.get("page"), "has_source": bool(src)})
            if src.get("gated"):
                licenses[src.get("page") or ""] = {"name": src.get("license") or "a license",
                                                    "page": src.get("page") or ""}
        out.append({"id": wid, "label": w["label"], "kind": w["kind"],
                    "fit": profiles.fit(active_doc, w),
                    "files": files, "licenses": list(licenses.values()),
                    "gated": bool(licenses)})
    return out

def _hw_form_kinds(backend) -> list[dict]:
    """The kinds a new profile may pick for: the profile schema's own list,
    each with the setups of that kind the catalog offers (a still pick may
    also be a multi-reference setup, as profiles.problems allows)."""
    from depthdriver.config.schema import schema

    kinds = schema("profile")["properties"]["models"]["propertyNames"]["enum"]
    out = []
    for kind in kinds:
        setups = [{"id": w["id"], "label": w["label"]} for w in catalog.workflows() if w["kind"] == kind]
        if kind == "still":
            setups += [{"id": w["id"], "label": w["label"]}
                       for w in catalog.workflows() if w["kind"] == "multi-ref-still"]
        if setups:
            out.append({"kind": kind, "setups": setups})
    return out

# Pairs each download state's lock with the state on first use, so two
# requests share one lock even when both arrive before the state exists.
_download_publish = threading.Lock()


def _hw_download_state(backend) -> dict:
    with _download_publish:
        if not hasattr(backend, "_hw_dl_state"):
            backend._hw_dl_state = {"running": False, "lines": [], "error": None, "done": [], "failed": []}
        if not hasattr(backend, "_hw_dl_lock"):
            backend._hw_dl_lock = threading.Lock()
        return backend._hw_dl_state

def _hw_download_view(backend) -> dict:
    state = backend._hw_download_state()
    return {"running": state["running"], "lines": state["lines"][-30:],
            "error": state["error"], "done": state["done"], "failed": state["failed"]}

def hardware(backend) -> dict:
    """The Hardware page: this PC and its card, what setup can honestly
    offer it (the ±2 GB assessment, in data), every profile with its
    picks and how they fit, and every setup with its model files —
    which are here, which are missing, and which need a license first."""
    from depthdriver.setup import core as setup_core

    docs = profiles.collect(backend._hw_extra_dir())
    active_id = backend._hw_active_id()
    machine = backend._hw_machine()
    assessment = None
    if machine:
        verdict = setup_core.assess(float(machine["vram_gb"]),
                                    {str(d["id"]): d for d in docs}, card=machine)
        assessment = {"auto": verdict["auto"]["id"] if verdict["auto"] else None,
                      "near_untested": [p["id"] for p in verdict["near_untested"]],
                      "highest": verdict["highest"]["id"] if verdict["highest"] else None,
                      "below_all": bool(verdict["below_all"]), "near_gb": setup_core.NEAR_GB}
    models_dir = backend._hw_models_dir()
    return {"simulated": backend.simulated, "machine": machine, "assessment": assessment,
            "active": active_id,
            "profiles": [backend._hw_profile_row(d, active_id) for d in docs],
            "kinds": backend._hw_form_kinds(),
            "setups": backend._hw_setup_rows(docs, active_id, models_dir),
            "models_dir": str(models_dir) if models_dir else None,
            "download": backend._hw_download_view()}

def _list_of(value: object, item_type: type, words: str) -> list:
    """A list of `item_type`, or [] when the field was left out (missing or
    null). Any other shape refuses in `words`: a string is not walked
    character by character, and a null inside the list is not asked for
    `.get` — that used to be a 500 (issue #1860)."""
    from depthdriver.studio.backend import ApiError

    if value is None:
        return []
    if isinstance(value, list) and all(isinstance(item, item_type) for item in value):
        return value
    raise ApiError(400, words)


def _object(value: object, words: str) -> dict:
    """An object, or {} when the field was left out. Any other shape
    refuses in `words` (issue #1860)."""
    from depthdriver.studio.backend import ApiError

    if value is None:
        return {}
    if isinstance(value, dict):
        return value
    raise ApiError(400, words)


def hardware_create_profile(backend, body: dict) -> dict:
    """Build a new hardware profile from the form and save it, validated
    by the same problems() `dd profiles --check` runs. A made profile is
    community (untested) by construction. Nothing lands when the checks
    refuse it — the page gets the reasons, in the check's own words."""
    from depthdriver.studio.backend import ApiError

    picks = _list_of(body.get("picks"), dict, "picks must be a list of objects")
    offload_in = _object(body.get("offload"), "offload must be an object")
    doc: dict = {"schema": "dd.profile/1", "status": "community",
                 "id": str(body.get("id") or "").strip(),
                 "label": str(body.get("label") or "").strip()}
    for key, words in (("vram_gb", "the card size"), ("ram_gb", "the RAM size")):
        try:
            doc[key] = int(body.get(key))
        except (TypeError, ValueError):
            raise ApiError(400, f"{words} must be a whole number of GB") from None
    if str(body.get("about") or "").strip():
        doc["about"] = str(body["about"]).strip()
    models: dict[str, str] = {}
    why: dict[str, str] = {}
    for row in picks:
        kind = str(row.get("kind") or "")
        wid = str(row.get("workflow") or "")
        line = str(row.get("why") or "").strip()
        if kind not in profiles.KINDS:
            raise ApiError(400, f"unknown model kind {kind!r}")
        if wid:
            if not line:
                raise ApiError(400, f"the {kind} pick needs its why line — one line on why this "
                                    "setup, so the next person can judge the pick")
            models[kind] = wid
        if line:
            why[kind] = line
    if not models:
        raise ApiError(400, "pick at least one setup — a profile that picks nothing runs nothing")
    doc["models"], doc["why"] = models, why
    doc["offload"] = {"text_encoder": "gpu" if offload_in.get("text_encoder") == "gpu" else "cpu",
                      "free_between_families": bool(offload_in.get("free_between_families", True)),
                      "lowvram": bool(offload_in.get("lowvram"))}
    probs = profiles.write_profile(doc, backend.hw_profiles_dir())
    if probs:
        raise ApiError(400, "That profile was not saved:", problems=probs)
    return {"hardware": backend.hardware(), "created": doc["id"]}

def hardware_set_active(backend, body: dict) -> dict:
    """Make one of this machine's profiles the active one: the host
    file's [gpu] profile, written by the shared host writer."""
    from depthdriver.studio.backend import ApiError

    pid = str(body.get("profile") or "")
    known = {str(d["id"]) for d in profiles.collect(backend._hw_extra_dir())}
    if pid not in known:
        raise ApiError(400, f"no profile {pid!r} on this machine")
    backend._hw_apply_active(pid)
    return {"hardware": backend.hardware()}

def hardware_download(backend, body: dict) -> dict:
    """Download the chosen setups' missing model files, on a background
    thread (the page follows through hardware()). The license gate is
    checked before the thread starts: a gated file whose license page
    is not in the body's confirmations refuses the whole start, so no
    download of anything begins ahead of an acceptance."""
    from depthdriver.studio.backend import ApiError

    from urllib.error import HTTPError, URLError

    from depthdriver.setup import core as setup_core

    wanted = _list_of(body.get("setups"), str, "setups must be a list of strings")
    accepted = set(_list_of(body.get("accepted"), str, "accepted must be a list of strings"))
    state = backend._hw_download_state()
    # The check and the flag share this state's lock, before the planning
    # below; a refused start gives the flag back (issue #1862).
    with backend._hw_dl_lock:
        if state["running"]:
            raise ApiError(409, "A download is already running — wait for it to finish.")
        state["running"] = True
    try:
        if not wanted:
            raise ApiError(400, "pick at least one setup to download")
        bad = [s for s in wanted if catalog.workflow(s) is None]
        if bad:
            raise ApiError(400, f"no model setup {bad[0]!r}")
        models_dir = backend._hw_models_dir()
        if models_dir is None:
            raise ApiError(400, "ComfyUI's models folder is not set in the host file, so nothing "
                                "can be downloaded yet. Set [comfy] root in the host file first — "
                                "`dd setup` in a terminal walks through it.")
        if not models_dir.is_dir():
            raise ApiError(400, f"ComfyUI's models folder does not exist: {models_dir}. That usually "
                                "means ComfyUI is not installed there — setup never installs it.")
        rows = setup_core.plan_files(wanted, models_dir)
        gated = [r for r in rows if r["state"] == "missing" and r["source"] and r["source"].get("gated")]
        unaccepted: dict[str, dict] = {}
        for r in gated:
            page = r["source"].get("page") or ""
            if page not in accepted:
                unaccepted[page] = {"name": r["source"].get("license") or "a license", "page": page}
        if unaccepted:
            names = "; ".join(f"{v['name']} ({v['page']})" for v in unaccepted.values())
            raise ApiError(400, f"License check first: {names}. Open each license page, accept it "
                                "yourself, then confirm here — no download starts before that, and "
                                "DepthDriver never accepts a license for you.",
                           licenses=list(unaccepted.values()))
        todo = [r for r in rows if r["state"] == "missing" and r["source"]]
        state.update({"running": True, "lines": [], "error": None, "done": [], "failed": []})
        token = setup_core.hf_token()


        def line(msg: str) -> None:
            state["lines"].append(str(msg))

        def work() -> None:
            try:
                for r in [r for r in rows if r["state"] == "missing" and not r["source"]]:
                    line(f"{r['file']}: no download source is recorded for it yet — get it by hand "
                         "from docs/MODELS.md and put it in the models folder.")
                    state["failed"].append(r["file"])
                for r in [r for r in rows if r["state"] == "wrong-size"]:
                    line(f"{r['file']}: the file here is not the size the catalog records — left "
                         "alone; replace it by hand if it is the wrong file.")
                    state["failed"].append(r["file"])
                for r in todo:
                    try:
                        setup_core.fetch(r["source"], r["dest"], token=token)
                        line(f"downloaded {r['file']}")
                        state["done"].append(r["file"])
                    except HTTPError as exc:
                        if exc.code in (401, 403) and r["source"].get("gated"):
                            line(f"{r['file']}: Hugging Face refused the download ({exc.code}). The "
                                 f"license acceptance may not be in place, or the download needs you "
                                 f"signed in: set HF_TOKEN after accepting at {r['source'].get('page')}")
                        else:
                            line(f"{r['file']}: download failed (HTTP {exc.code})")
                        state["failed"].append(r["file"])
                    except (URLError, OSError) as exc:
                        line(f"{r['file']}: download failed ({exc})")
                        state["failed"].append(r["file"])
            except Exception as exc:  # noqa: BLE001 — the page reports it in plain words
                state["error"] = f"{type(exc).__name__}: {exc}"
            finally:
                state["running"] = False

        threading.Thread(target=work, daemon=True).start()
    except Exception:  # noqa: BLE001 — a refused start gives the running flag back
        with backend._hw_dl_lock:
            state["running"] = False
        raise
    return {"hardware": backend.hardware()}
