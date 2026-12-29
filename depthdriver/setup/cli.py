"""``dd setup``: set this machine up for DepthDriver, in plain words.

Default flow: poll the hardware, take the verified hardware profile that
fits it, download that profile's model files, and finish with the doctor's
checks. When no verified profile covers the card (the ±2 GB rule in
core.assess), setup says so and offers the untested profiles near the card,
or the highest tier available — each paired with the telemetry + benchmark
ask, because a volunteer's runs are how an untested profile becomes a
tested one. A card below every shipped profile is pointed at the Studio's
profile setup instead of being forced onto a profile that cannot fit.

License-gated files are flagged before any download: the license is named,
the page where the user accepts it is given, and the download only happens
after the user confirms the acceptance was their own act. DepthDriver never
accepts a license for anyone. ComfyUI itself is never installed by setup —
when it is missing, setup says so and points at installing it.

Run inside a project, setup also plans the style pack's declared local
setup (issue #1820): the workflows the pack names for its kinds join the
download plan, and the pack's declared LoRAs are read for presence (no
download source is recorded for them, so a missing one is reported as a
manual download). Missing files are shown and asked about before they
download, under the host file's [setup] setting — download, download and
stop asking, or not now; the same three choices govern opening a license
link in the browser.

Exit codes: 0 = everything chosen is downloaded and checked; 1 = something
is still missing, undecided, or refused (the output says what and why).
"""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError, URLError

from depthdriver import NAME
from depthdriver.config.find import GameNotFound, find_game
from depthdriver.config.host import host_path, load_host, update_host
from depthdriver import shipcatalog as catalog
from depthdriver import hwprofiles as profiles
from depthdriver.setup import core


def _ask(prompt: str) -> str:
    try:
        return input(prompt).strip()
    except EOFError:
        return ""


def _yes(answer: str) -> bool:
    return answer.lower() in ("y", "yes")


def _models_dir(host: dict) -> Path | None:
    if host["comfy"].get("models"):
        return Path(host["comfy"]["models"]).expanduser()
    if host["comfy"].get("root"):
        return Path(host["comfy"]["root"]).expanduser() / "models"
    return None


def _gb(value: float) -> str:
    return f"{value:g}" if value == int(value) else f"{value:.1f}"


# ---- the profile decision -----------------------------------------------------------

def _offer_telemetry(host_file: Path, profile: dict) -> None:
    """The ask that rides with every unverified pick (Vira's point 2): would
    you turn on telemetry and benchmark this setup, so your runs are the
    evidence that tests it? Telemetry is written on ONLY on an explicit yes."""
    if profile.get("measured_on"):
        print(f"The {profile['id']} profile is a community profile, measured on {', '.join(profile['measured_on'])}.")
    else:
        print(f"The {profile['id']} profile is untested: nobody has run it on a {profile['vram_gb']} GB card yet.")
    print("You can change that. Telemetry is anonymous numbers only (which models ran, how much")
    print("of the card they used, how long they took, pass/fail — never prompts, pictures or paths),")
    print("it is off unless you turn it on, and `dd telemetry preview` shows every report before it")
    print("is sent (docs/TELEMETRY.md). Benchmarking the setup is one command: `dd bench`.")
    if _yes(_ask("Enable telemetry and benchmark this setup to support development? [y/N] ")):
        update_host(host_file, {("telemetry", "enabled"): True})
        print("Telemetry is on. After setup, run `dd bench` once ComfyUI is up and your runs will count.")
    else:
        print("Telemetry stays off. You can turn it on any time in the host file ([telemetry] enabled = true).")


def _choose_profile(gpu: dict, host_file: Path, interactive: bool) -> dict | None:
    """The profile for this card, or None when setup cannot honestly pick one."""
    verdict = core.assess(gpu["vram_gb"], card=gpu)
    allp = profiles.all_profiles()
    if interactive:
        ids = [pid for pid, p in allp.items() if not p.get("vendor")]
        ids += [pid for pid, p in allp.items() if p.get("vendor") and p["vendor"] == gpu.get("vendor")]
        print("Hardware profiles:")
        for i, pid in enumerate(ids, 1):
            p = allp[pid]
            mark = "tested" if core.is_verified(p) else "measured" if p.get("measured_on") else "untested"
            print(f"  {i}. {p['label']} ({pid}, {mark})")
        auto = verdict["auto"]
        default = ids.index(auto["id"]) + 1 if auto else ""
        offer = f", Enter for the tested fit: {default} = {auto['label']} ({auto['id']})" if auto else ""
        answer = _ask(f"Which profile? [number{offer}] ")
        if not answer and auto:
            return auto
        if answer.isdigit() and 1 <= int(answer) <= len(ids):
            return allp[ids[int(answer) - 1]]
        print("That is not one of the numbers. Nothing was changed.")
        return None
    if verdict["auto"] is not None:
        p = verdict["auto"]
        print(f"A tested profile covers your card: {p['label']} ({p['id']}). Using it.")
        return p
    print(f"No tested profile covers a card within {core.NEAR_GB} GB of yours ({_gb(gpu['vram_gb'])} GB).")
    if verdict["below_all"]:
        print("Your card is smaller than every profile DepthDriver ships, so no shipped profile is")
        print("an honest fit. The route for a card like yours is a new hardware profile, made in the")
        print("Studio: run `dd studio` and open its hardware profile setup, where you can build a")
        print("profile around the models your card can hold. Nothing was changed.")
        return None
    options: list[dict] = []
    for p in verdict["near_untested"]:
        options.append(p)
        print(f"  {len(options)}. Use the untested {p['label']} profile ({p['id']}) — made for "
              f"{p['vram_gb']} GB cards, near yours, but never run on one.")
    highest = verdict["highest"]
    if highest is not None and highest not in options:
        options.append(highest)
        print(f"  {len(options)}. Use the highest tier available: {highest['label']} ({highest['id']})"
              + ("" if core.is_verified(highest) else " — also untested on its card size."))
    answer = _ask("Which would you like? [number, or Enter to stop] ")
    if not (answer.isdigit() and 1 <= int(answer) <= len(options)):
        print("Nothing was changed. Run `dd setup` again when you have decided.")
        return None
    return options[int(answer) - 1]


# ---- the downloads ------------------------------------------------------------------

def _print_source_conflicts(rows: list[dict]) -> None:
    """Name, in the open, every file the planned workflows record different
    download sources for (issue #1360). plan_files resolves such a row to the
    first source in plan order; before anything downloads, the user hears
    every source the catalog records for the file, which workflows recorded
    it, and that the first one listed governs — repo, license, and gated
    treatment included."""
    for row in rows:
        conflicts = row.get("source_conflicts") or []
        if not conflicts:
            continue
        print(f"  note: the catalog records {len(conflicts)} different download sources for {row['file']}:")
        for entry in conflicts:
            src = entry["source"]
            labels = ", ".join((catalog.workflow(w) or {}).get("label", w) for w in entry["workflows"])
            gated = ", gated" if src.get("gated") else ""
            print(f"    - {src['repo']} ({src.get('license') or 'license not recorded'}{gated}), recorded by {labels}")
        print("  Setup uses the first source listed; its repo, license, and folder govern the download.")


def _can_ask() -> bool:
    """Whether a person can answer a prompt at all: a terminal on
    stdin. A run without one (a script, a test, a pipe) is never
    asked — the asks are for a person at the machine, and a prompt
    nobody can answer would only eat a scripted run's input or hang
    it; such a run keeps the standing behaviour, and the settings'
    "always" is what silences an ask at a terminal."""
    try:
        return sys.stdin.isatty()
    except Exception:
        return False


def _ask_downloads(plain: list[dict], host: dict, host_file: Path | None,
                   *, can_ask: bool | None = None) -> bool:
    """The missing-files ask (issue #1820 — the Author's three choices):
    download them, download them and stop asking, or not now. The host
    file's [setup] downloads setting governs: "ask" (the default) asks;
    "always" never does — and answering "stop asking" is what writes
    "always" there. The ask stands only where a person can answer it
    (a terminal); a run without one downloads unasked, as setup always
    has. Gated files are not governed here: their ask is the
    license-acceptance confirmation, which stands whatever this says."""
    setting = ((host or {}).get("setup") or {}).get("downloads", "ask")
    if setting == "always" or not plain:
        return True
    if not _can_ask() if can_ask is None else not can_ask:
        return True
    print("These model files are missing:")
    for row in plain:
        print(f"  {row['file']}")
    answer = _ask("Download them now? [y = yes, a = yes and stop asking, n = no] ").lower()
    if answer in ("a", "always"):
        if host_file is not None:
            update_host(host_file, {("setup", "downloads"): "always"})
        print("Downloading from now on without asking — the host file's [setup] downloads now says \"always\".")
        return True
    if _yes(answer):
        return True
    print("Not downloaded. Run `dd setup` again when you want them.")
    return False


def _open_license_link(page: str, host: dict, host_file: Path | None,
                       *, can_ask: bool | None = None) -> None:
    """The graceful license-link ask (issue #1820): the link stands
    printed above; under the host file's [setup] license_links setting
    the user is then asked whether to open it in the default browser,
    with the downloads ask's three choices. The ask, like the downloads
    ask, stands only where a person can answer it — a run without a
    terminal leaves the link printed, unopened. Opening is a
    convenience only — the acceptance confirmation after it is the
    governing act, and it stands whatever this setting says."""
    if not page:
        return
    setting = ((host or {}).get("setup") or {}).get("license_links", "ask")
    if setting != "always":
        if not _can_ask() if can_ask is None else not can_ask:
            return
        answer = _ask("  Open the license page in your browser? [y = yes, a = yes and stop asking, n = no] ").lower()
        if answer in ("a", "always"):
            if host_file is not None:
                update_host(host_file, {("setup", "license_links"): "always"})
        elif not _yes(answer):
            return
    import webbrowser

    webbrowser.open(page)


def _download_rows(rows: list[dict], models_dir: Path, *, host: dict | None = None,
                   host_file: Path | None = None) -> dict[str, list[dict]]:
    """Download what can be downloaded; return the rows grouped by outcome.
    Gated files are flagged and confirmed before any of them is fetched."""
    outcome: dict[str, list[dict]] = {"downloaded": [], "failed": [], "waiting": [], "manual": [], "wrong-size": []}
    token = core.hf_token()
    todo = [r for r in rows if r["state"] == "missing"]
    outcome["wrong-size"] = [r for r in rows if r["state"] == "wrong-size"]
    gated = [r for r in todo if r["source"] and r["source"].get("gated")]
    plain = [r for r in todo if r["source"] and not r["source"].get("gated")]
    outcome["manual"] = [r for r in todo if not r["source"]]
    if not _ask_downloads(plain, host or {}, host_file):
        outcome["waiting"].extend(plain)
        plain = []

    def fetch_row(row: dict) -> None:
        try:
            core.fetch(row["source"], row["dest"], token=token)
            print(f"  downloaded {row['file']}")
            outcome["downloaded"].append(row)
        except HTTPError as exc:
            if exc.code in (401, 403) and row["source"].get("gated"):
                print(f"  {row['file']}: Hugging Face refused the download ({exc.code}). The license "
                      f"acceptance may not be in place, or the download needs you signed in: set HF_TOKEN "
                      f"to your Hugging Face token after accepting at {row['source'].get('page')}")
            else:
                print(f"  {row['file']}: download failed (HTTP {exc.code})")
            outcome["failed"].append(row)
        except (URLError, OSError) as exc:
            print(f"  {row['file']}: download failed ({exc})")
            outcome["failed"].append(row)

    for row in plain:
        fetch_row(row)
    groups: dict[tuple[str, str], list[dict]] = {}
    for row in gated:
        groups.setdefault((row["source"].get("license") or "a license", row["source"].get("page") or ""), []).append(row)
    for (license_name, page), grows in groups.items():
        print(f"License check before downloading: {', '.join(r['file'] for r in grows)}")
        print(f"  License: {license_name}")
        print(f"  Accept or check it yourself here: {page}")
        _open_license_link(page, host or {}, host_file)
        print("  DepthDriver never accepts a license for you. Downloading starts only after you")
        print("  confirm the acceptance is done and is your own act.")
        if _yes(_ask("  Have you accepted this license yourself? [y/N] ")):
            for row in grows:
                fetch_row(row)
        else:
            print("  Skipped. Accept the license, then run `dd setup` again — finished files are")
            print("  skipped, so the run picks up where this one stopped.")
            outcome["waiting"].extend(grows)
    return outcome


def _pick_workflows_interactive(profile: dict, uses=None) -> list[str] | None:
    """The pick-and-choose list: every setup that has model files, numbered."""
    rows = []
    for w in catalog.workflows():
        files = (w.get("models") or {}).get("files") or []
        if files:
            rows.append(w)
    picks = set(core.profile_workflows(profile, uses))
    print("Model setups (the ones your profile picks are marked *):")
    for i, w in enumerate(rows, 1):
        print(f"  {i:>2}. {'*' if w['id'] in picks else ' '} {w['label']} ({w['id']})")
    answer = _ask("Which setups? [comma numbers, 'profile' for the profile's picks, 'all'] ")
    if answer.lower() in ("profile", ""):
        return core.profile_workflows(profile, uses)
    if answer.lower() == "all":
        return [w["id"] for w in rows]
    chosen = []
    for part in answer.split(","):
        part = part.strip()
        if not part:
            continue
        # '0' and negatives are real indexes in Python (the end of the
        # list). Only the numbers the list printed are a choice.
        if not part.isdigit() or not 1 <= int(part) <= len(rows):
            print("That list does not parse. Nothing was downloaded.")
            return None
        chosen.append(rows[int(part) - 1]["id"])
    return chosen or None


# ---- the command --------------------------------------------------------------------

def _project_uses(profile: dict):
    """The resolved [uses] of the game this run stands in, if any
    (issue #1779): setup scopes its download plan to the project it
    was run in. Outside a game — the canonical first run — there is
    no project to read, and the plan is the profile's picks whole.
    A game that will not load reads as no project here; the doctor's
    finishing check below reproduces the load and reports it."""
    try:
        root, _how = find_game(None)
        from depthdriver.config.load import load_game
        from depthdriver.config.uses import effective_uses
        return effective_uses(load_game(root), profile)
    except Exception:
        return None


def _project_pack() -> dict | None:
    """The active style pack of the game this run stands in, if any —
    the same standing as `_project_uses`: outside a game, or a game
    that will not load, there is no pack to read."""
    try:
        root, _how = find_game(None)
        from depthdriver.config.load import load_game
        return load_game(root).pack
    except Exception:
        return None


def _named_profile(pid: str) -> dict | None:
    profile = profiles.all_profiles().get(pid)
    if profile is None:
        print(f"There is no hardware profile {pid!r}. The profiles are: {', '.join(profiles.all_profiles())}.")
    return profile


def _install_managed(profile: dict, host_file: Path, host: dict, root_arg: str | None) -> Path | None:
    """Install the ComfyUI a profile carries and record its folder."""
    from depthdriver.setup import managed

    root = Path(root_arg or host["comfy"].get("root") or managed.default_root()).expanduser().resolve()
    try:
        managed.install(profile, root)
        managed.install_packs(profile, root)
    except managed.ManagedError as exc:
        print(f"ComfyUI could not be installed: {exc}")
        return None
    update_host(host_file, {("comfy", "root"): str(root)})
    return root


def cmd_setup(a) -> int:
    named = getattr(a, "profile", None)
    chosen = _named_profile(named) if named else None
    if named and chosen is None:
        return 1
    host_file = host_path()
    host = load_host()
    if not host["_exists"]:
        from depthdriver.config.host import write_template
        write_template(host_file)
        host = load_host()
        print(f"Wrote this machine's host file: {host_file}")
    gpu = core.poll_gpu(comfy_url=host["comfy"]["url"])
    if gpu is None:
        print("No supported GPU answered, so setup cannot poll your hardware. DepthDriver supports")
        print("NVIDIA, AMD and Apple GPUs: it reads the card through ComfyUI when ComfyUI is")
        print("running, and through the vendor's own tool (nvidia-smi, rocm-smi, or the macOS")
        print("system report) when it is not. If this machine has a supported card, check its")
        print("driver — or start ComfyUI and run `dd setup` again.")
        return 1
    memory = "unified memory (shared with the CPU)" if gpu.get("unified") else "video memory"
    print(f"Your card: {gpu['name']} — {_gb(gpu['vram_gb'])} GB of {memory}.")
    for other in gpu.get("others") or []:
        print(f"Note: {other['name']} ({_gb(other['vram_gb'])} GB) is also in this machine. Setup profiles "
              "for the card with the most video memory, so that card is not used.")
    profile = chosen or _choose_profile(gpu, host_file, a.interactive)
    if profile is None:
        return 1
    managed_root = None
    if chosen is not None and profile.get("comfy"):
        if profile.get("vendor") and gpu.get("vendor") != profile["vendor"]:
            print(f"The {profile['id']} profile is for {profile['vendor']} GPUs, and this machine's card is "
                  f"{gpu['name']}. Nothing was changed.")
            return 1
        managed_root = _install_managed(profile, host_file, host, getattr(a, "comfy_root", None))
        if managed_root is None:
            return 1
    update_host(host_file, {("gpu", "profile"): profile["id"], ("gpu", "vram_gb"): int(round(gpu["vram_gb"]))})
    print(f"Host file: profile set to {profile['id']}.")
    note = core.measured_note(profile, gpu)
    if note:
        print(note)
    if not core.is_verified(profile) and chosen is None:
        _offer_telemetry(host_file, profile)
    host = load_host()

    # The project this run stands in scopes the download plan to what
    # it uses (issue #1779): kinds it turns off, or routes to an
    # agent, are named here and never fetched.
    uses = _project_uses(profile)
    if a.interactive:
        workflow_ids = _pick_workflows_interactive(profile, uses)
        if workflow_ids is None:
            return 1
    else:
        workflow_ids = core.profile_workflows(profile, uses)
    if uses is not None:
        for kind in profiles.KINDS:
            if kind not in (profile.get("models") or {}):
                continue
            if uses.gate_open(kind) and uses.kind_routed_local(kind):
                continue
            why = uses.gate_why(kind) or (
                "the project's [uses] media routes it to an agent, so there are no files to download for it")
            print(f"  not downloading the {kind} setup: {why}")

    # The style pack's declared setup joins the plan (issue #1820): the
    # workflows the active pack names for its kinds get their files
    # planned beside the profile's picks. The pack's declared LoRAs are
    # read for presence below — they carry no recorded download source,
    # so a missing one is reported as a manual download, in the open.
    pack = _project_pack()
    if pack is not None:
        from depthdriver.style import packs as packs_mod

        for kind in sorted(pack.get("setup") or {}):
            entry = packs_mod.setup_for(pack, kind) or {}
            wid = entry.get("workflow")
            if wid and str(wid) not in workflow_ids:
                workflow_ids.append(str(wid))
                print(f"  the style pack {pack['id']} sets up {wid} for {kind} — its files join the plan")

    models_dir = _models_dir(host)
    comfy_url = host["comfy"]["url"]
    if models_dir is None and profile.get("comfy"):
        print(f"The {profile['id']} profile installs its own ComfyUI: run `dd setup --profile {profile['id']}`.")
        return 1
    if models_dir is None:
        print("ComfyUI's models folder is not set in the host file, so nothing can be downloaded yet.")
        print("If ComfyUI is not installed, install it first (https://www.comfy.org or the ComfyUI")
        print("project page) — setup does not install it for you. Then set [comfy] root in the host")
        print(f"file ({host_file}) to the ComfyUI folder and run `dd setup` again.")
        return 1
    if not models_dir.is_dir():
        print(f"ComfyUI's models folder does not exist: {models_dir}")
        print("That usually means ComfyUI is not installed there. Install ComfyUI")
        print("(https://www.comfy.org or the ComfyUI project page) — setup does not install it")
        print("for you — then check [comfy] root in the host file and run `dd setup` again.")
        return 1
    if managed_root is None and not core.comfy_up(comfy_url):
        print(f"Note: ComfyUI is not answering at {comfy_url} right now. Downloads do not need it")
        print("running, but generation does — start ComfyUI before running models.")

    rows = core.plan_files(workflow_ids, models_dir)
    ready = [r for r in rows if r["state"] == "ready"]
    for row in ready:
        print(f"  already here: {row['file']}")
    _print_source_conflicts(rows)
    if managed_root is not None:
        # Naming the profile is the ask: its files download without a second question.
        host = {**host, "setup": {**(host.get("setup") or {}), "downloads": "always"}}
    outcome = _download_rows(rows, models_dir, host=host, host_file=host_file)

    # The pack's declared LoRAs, read for presence (issue #1820): no
    # download source is recorded for them, so a missing one is a
    # manual download — named here and counted in the report below.
    pack_loras: list[tuple[str, str, bool]] = []
    if pack is not None:
        from depthdriver.style import packs as packs_mod

        for kind in sorted(pack.get("setup") or {}):
            entry = packs_mod.setup_for(pack, kind) or {}
            for lora in entry.get("loras") or []:
                name = str(lora["name"])
                present = (models_dir / "loras" / name).is_file() or any(
                    (models_dir / "loras" / name).with_suffix(suffix).is_file()
                    for suffix in (".safetensors", ".ckpt", ".pt", ".bin"))
                pack_loras.append((kind, name, present))

    print("Setup report")
    after = {r["file"]: r for r in core.plan_files(workflow_ids, models_dir)}
    still = 0
    for row in rows:
        now = after[row["file"]]["state"]
        label = ", ".join(catalog.workflow(w)["label"] for w in row["workflows"])
        if now == "ready":
            print(f"  ready: {row['file']} (for {label})")
        else:
            still += 1
            why = {"missing": "not downloaded", "wrong-size": "the file here is not the size the catalog records — left alone; replace it by hand if it is the wrong file",
                   "unknown": "no models folder to check"}[now]
            if not row["source"]:
                why = "no download source is recorded for it yet — get it by hand from docs/MODELS.md and put it in the models folder"
            print(f"  missing: {row['file']} (for {label}) — {why}")
    for kind, name, present in pack_loras:
        if present:
            print(f"  ready: {name} (the style pack's LoRA for {kind})")
        else:
            still += 1
            print(f"  missing: {name} (the style pack's LoRA for {kind}) — no download source is "
                  f"recorded for a pack's LoRAs; get it by hand and put it in the models folder's loras")
    code = 1 if still else 0
    if managed_root is not None:
        from depthdriver.setup import managed

        if getattr(a, "no_start", False):
            print(f"ComfyUI is installed and not started. `dd setup --profile {profile['id']}` starts it.")
            return code
        try:
            managed.start(profile, managed_root, comfy_url)
        except managed.ManagedError as exc:
            print(exc)
            return 1

    # The finishing check runs even outside a game folder — that is the
    # canonical first run, and exit 0 promises "downloaded and checked".
    # Outside a game only the doctor's machine half can run; the game
    # half waits for a game folder, and the note below says exactly that.
    from depthdriver.setup.doctor import cmd_doctor, doctor_machine
    print("Doctor's check:")
    try:
        find_game(None)
    except GameNotFound:
        if doctor_machine():
            code = 1
        print("That was the machine half of the check. Run `dd doctor` inside a game for the game half.")
    else:
        if cmd_doctor(SimpleNamespace(game=None)):
            code = 1
    return code


def add_parser(sub) -> None:
    s = sub.add_parser("setup", help="set up this machine: poll the hardware, pick its profile, download its models")
    s.add_argument("--interactive", action="store_true",
                   help="pick the profile and the model setups yourself instead of taking the profile's picks")
    s.add_argument("--profile", metavar="ID",
                   help="use this hardware profile; a profile that carries its own ComfyUI "
                        "(macos-6gb) also installs and starts it")
    s.add_argument("--comfy-root", metavar="FOLDER",
                   help="where --profile installs ComfyUI (default: the host file's [comfy] root, "
                        "else ~/.local/share/depthdriver/ComfyUI)")
    s.add_argument("--no-start", action="store_true",
                   help="with --profile, install everything but leave ComfyUI stopped")
    s.set_defaults(fn=cmd_setup)
