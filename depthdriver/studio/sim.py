"""Practice mode (dd studio --simulate): the real store calls on a separate store root, fake long jobs.

The store root is <wip>/_sim with its own subjects, scratch and export folders, so a simulated
subject, picture, mesh or export never lands in the real records or the project's export folder.
Every action runs, including ones not ported yet, so the whole flow can be tried before anything
real is set up. Long jobs walk through staged progress (DD_SIM_DELAY seconds per stage).
"""
from __future__ import annotations

import json
import os
import zlib
from pathlib import Path

from depthdriver import shipcatalog as catalog
from depthdriver.jobs import Job
from depthdriver.core.store import Layout
from depthdriver.grammar import now

from depthdriver.data.suggest import fake_ask

from . import fakes
from .backend import ApiError, Backend, mesh_layout


def sim_delay() -> float:
    raw = os.environ.get("DD_SIM_DELAY", os.environ.get("WDB_PIPELINE_SIM_DELAY", "0.8"))  # old name until M9. release-check: allow
    try:
        return max(0.0, float(raw))
    except ValueError:
        return 0.8


class SimBackend(Backend):
    simulated = True

    def __init__(self, game) -> None:
        super().__init__(game)
        self._setup()

    def _smoke_doc(self) -> dict:
        """Practice mode has no smoke runs of its own and never reads the
        machine's real ledger: every smoke surface (the page, the Build
        page's setup annotations) sees an empty ledger, so everything reads
        never run. (This also keeps the public demo snapshot deterministic —
        no builder machine's name or results leak into it.)"""
        return {"schema": "dd.smoke/1", "cases": {}}

    def resolve_smoke_file(self, key: str, slot: str, name: str) -> Path:
        raise ApiError(404, "practice mode keeps no smoke outputs")

    def _bench_doc(self) -> dict:
        """Practice mode never reads the machine's real benchmark store: the
        Benchmarks page shows a canned practice batch (made-up scores, no
        pictures) so the page can be tried out, and the demo snapshot stays
        deterministic — no builder machine's results leak into it."""
        def run(seed: int) -> dict:
            return {"seed": seed, "verdict": "pass", "seconds": 10.0 + seed % 7,
                    "vram_mib": 8730, "measurements": {"saturation": 0.42},
                    "problems": [], "notProven": [], "request": None, "artifacts": []}

        def task(seeds, **scores) -> dict:
            base = {"runs": len(seeds), "judged": len(seeds), "passed": len(seeds),
                    "accuracy": 1.0, "median_seconds": 12.0, "peak_vram_mib": 8730}
            base.update(scores)
            return {"runs": [run(s) for s in seeds], "scores": base}

        return {"schema": "dd.benchmarks/1", "batches": [{
            "id": "bench-practice", "at": "2026-01-01T00:00:00+00:00", "by": None,
            "machine": "practice", "profile": "16gb", "fingerprint": "practice",
            "seeds": [101, 202, 303],
            "setups": {
                "klein-base-4b": {
                    "make": task([101, 202, 303], consistency={"off_palette_worst": 0.12,
                                                               "accent_retention": 0.9}),
                    "style": task([101, 202, 303], adherence=0.61)},
                "klein-base-4b-edit": {
                    "make": task([101, 202, 303]),
                    "tune": {"runs": [{**run(101), "measurements": {"tune_status": "pass",
                                                                    "tune_turns": 2}}],
                             "scores": {"status": "pass", "turns": 2, "limit": 4}}},
            }}]}

    def bench_run(self, body: dict) -> dict:
        # 409, not 400: a deliberate refusal the page asks for on purpose,
        # the status the studio's other on-purpose refusals use (a 400 is
        # treated as a defect by the e2e harness's response watch).
        raise ApiError(409, "Practice mode can't run a benchmark — a batch needs a real "
                            "ComfyUI. The scores above are a made-up practice batch.")

    # ---- hardware (practice): a made-up card below every shipped profile, so
    # the page's whole errand — build a profile for a card nothing covers —
    # can be walked. Made profiles land in the practice store's own profiles
    # folder and the practice active pick is practice state; the machine's
    # real profiles folder and host file are never touched, and the demo
    # snapshot stays deterministic (no builder machine's card leaks in).

    def hardware(self) -> dict:
        """The practice payload: the real one's shape, with file states read
        as missing — practice has no models folder to check, and "not here
        yet" is the state the page's download flow is walked in."""
        doc = super().hardware()
        for setup in doc["setups"]:
            for f in setup["files"]:
                if f["state"] == "unknown":
                    f["state"] = "missing"
        return doc

    def _hw_machine(self) -> dict:
        return {"name": "Practice graphics card", "vram_mib": 5120, "vram_gb": 5.0}

    def _hw_models_dir(self) -> None:
        return None

    def hw_profiles_dir(self) -> Path:
        return self.layout.subjects.parent / "profiles"

    def _hw_extra_dir(self) -> Path:
        return self.hw_profiles_dir()

    def _practice_profile_path(self) -> Path:
        return self.layout.subjects.parent / "profile.json"

    def _hw_active_id(self) -> str:
        try:
            data = json.loads(self._practice_profile_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return super()._hw_active_id()
        return str(data.get("profile") or super()._hw_active_id())

    def _hw_apply_active(self, pid: str) -> None:
        self._write_practice_doc("profile.json", {"profile": pid})

    def hardware_download(self, body: dict) -> dict:
        # 409, on purpose, like bench_run above: the page asks for the
        # refusal and shows its words.
        raise ApiError(409, "Practice mode can't download models — a download needs a real "
                            "ComfyUI models folder. The file states above are made up to show the page.")

    def resolve_bench_file(self, batch: str, setup: str, task: str, name: str) -> Path:
        raise ApiError(404, "practice mode keeps no benchmark pictures")

    def _smoke_notes_doc(self) -> dict:
        """Practice comments live in memory only: the note-taking on the
        Smoke page can be tried out, but nothing reaches the machine's
        real smoke notes file — the same boundary as the ledger."""
        if not hasattr(self, "_sim_smoke_notes"):
            self._sim_smoke_notes = {"schema": "dd.smoke-notes/1", "cases": {}}
        return self._sim_smoke_notes

    def _save_smoke_notes_doc(self, doc: dict) -> dict:
        self._sim_smoke_notes = doc
        return doc

    def _layout(self) -> Layout:
        return Layout.sim(self.game)

    def _setup(self) -> None:
        root = self.layout.subjects.parent
        root.mkdir(parents=True, exist_ok=True)
        (root / "SIMULATED.txt").write_text(
            "DepthDriver practice-mode store. Nothing here is real output. Safe to delete.\n", encoding="utf-8")
        if not self.store.list_subjects():
            self._seed()
        self.write_build()

    def _seed(self) -> None:
        """A few sample subjects from the first types in the project's order."""
        made: list[tuple[str, str]] = []
        for t in self.game.type_ids()[:3]:
            label = self.game.types[t]["label"]
            sid = "sim-" + t.replace("_", "-")
            doc = self.store.create(t, f"Sim {label}", sid)
            first = self.game.steps(t)[0] if self.game.steps(t) else None
            if first and any(f["key"] == "notes" for f in self.game.step_spec(t, first)["fields"]):
                doc["sections"][first]["data"] = {"notes": "Simulated sample subject."}
            # Each sample subject starts with a picture of its own, so the first
            # screen a practice run (and the public demo, snapshotted from one)
            # opens on shows art instead of black cards. It waits for an OK
            # like any fresh picture; nothing is approved on the user's behalf.
            pic = self._gen(f"{sid}-sim-seed-front-seed01.png")
            fakes.still_png(pic, label=f"Sim {label}", view="front", seed=1)
            from depthdriver.core import pictures as picreg
            picreg.add_picture(doc, {"file": self.rel(pic), "cmd": "generate", "job": "seed",
                                     "args": {}, "at": now(), "simulated": True, "step": None})
            self.store.save(doc, propagate=False)
            made.append((sid, t))
        # The seed's links go through the Studio's typed link operation's
        # body, like every route's (DD #2872): stored once, on the first
        # sample's record, and nothing is flagged by the write.
        from depthdriver import data as data_mod
        for sid, t in made[1:]:
            data_mod.add_link(self.store, made[0][1], made[0][0], "uses", f"{t}/{sid}")

    # ---- seams that differ in practice mode ---------------------------------------
    def cancel(self, job: Job) -> None:
        job.cancel_requested = True

    def tag_ask(self):
        """Practice tag suggestions are faked deterministically; no model runs."""
        return fake_ask

    def _practice_doc(self, name: str, kind: type, default):
        """A practice-state JSON file beside the subjects: the parsed
        value when it is there and of the expected kind, else the
        caller's default — a missing or damaged file is a fresh state,
        never an error."""
        try:
            data = json.loads((self.layout.subjects.parent / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return default
        return data if isinstance(data, kind) else default

    def _write_practice_doc(self, name: str, data) -> None:
        path = self.layout.subjects.parent / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    def _practice_models(self) -> dict:
        return self._practice_doc("models.json", dict, {})

    def _set_practice_model(self, kind: str, wid: str | None) -> None:
        models = self._practice_models()
        if wid is None:
            models.pop(kind, None)
        else:
            models[kind] = wid
        self._write_practice_doc("models.json", models)

    def _practice_loras(self) -> list[dict] | None:
        return self._practice_doc("loras.json", list, None)

    def _set_practice_loras(self, loras: list[dict]) -> None:
        self._write_practice_doc("loras.json", loras)

    def _practice_pack(self) -> dict | None:
        return self._practice_doc("pack.json", dict, None)

    def _set_practice_pack(self, ref: str | None) -> None:
        self._write_practice_doc("pack.json", {"pack": ref})

    def body_for(self, cmd: str, subject_id: str | None, args: dict):
        fn = getattr(self, f"_sim_{cmd.replace('-', '_')}", None)
        if fn is None:
            raise ApiError(400, f"no practice version of {cmd}")
        return lambda job: fn(job, subject_id, args)

    # ---- helpers -------------------------------------------------------------------------
    def _seed_of(self, job: Job) -> int:
        return zlib.crc32(job.id.encode())

    def _still_seed(self, job: Job, tag: str, seed: int | None = None) -> int:
        """The seed one fake picture was made with: an explicit seed wins, else one derived
        from the job and the picture's tag, so two pictures from one run differ."""
        return int(seed) if seed is not None else zlib.crc32(f"{job.id}:{tag}".encode())

    def _gen_seed(self, job: Job, sid: str, tag: str) -> int:
        """The seed a generation on this step runs with: the step's saved seed setting when
        the adjust panel set one, else the derived seed — the same rule as the real run,
        where a settings seed replaces the rolled one."""
        saved = (self.overrides_for(sid, job.step or "").get("settings") or {}).get("seed")
        return int(saved) if saved is not None else self._still_seed(job, tag)

    def _gen_settings(self, job: Job, sid: str, kind: str | None = None) -> dict:
        """The step's saved numeric settings apart from the seed: the settings the run was made with.

        Plus the style lock's LoRA when the step's model setup takes DD:lora — the same rule as the
        real run, where the LoRA only reaches a workflow that takes that input."""
        settings = {k: v for k, v in (self.overrides_for(sid, job.step or "").get("settings") or {}).items()
                    if k != "seed"}
        if kind is not None:
            settings.update(self._gen_loras(job, sid, kind))
        return settings

    def _run_words_mark(self, job: Job, sid: str, args: dict) -> dict:
        """The used-record fragment for a job that carried its own words:
        {"words": "run"} when the job's prompt/negative spoke for this run
        (§7.4's for-this-run scope — the same resolution the real backend
        makes in Backend.run_words), else nothing."""
        return {"words": "run"} if self.run_words(sid, job.step or "", args)[2] else {}

    def _gen_loras(self, job: Job, sid: str, kind: str) -> dict:
        """The run's LoRA stack, as the run records it: the pack setup's
        stack for the kind ahead of the lock's list, filling the
        workflow's LoRA slots in order (DD:lora, DD:lora2, ...) — empty
        when the setup takes no LoRA (issue #1820)."""
        wid = self.setup_for(kind)
        if not wid:
            return {}
        loras = self._sim_loras(sid, kind)
        if not loras:
            return {}
        inputs = catalog.workflow(wid).get("inputs") or []
        out: dict = {}
        for i, entry in enumerate(loras, 1):
            slot = "lora" if i == 1 else f"lora{i}"
            if f"DD:{slot}" not in inputs:
                break
            out[slot] = entry["name"]
            out[f"{slot}_strength"] = entry["strength"]
        return out

    def _sim_loras(self, sid: str, kind: str) -> list[dict]:
        """The LoRA list a simulated run of this kind carries: the pack
        setup's stack for the kind ahead of the lock's list for the
        subject's type, first-wins on a repeated name — the run path's
        pack tier, without its subject tier (a simulation holds no
        subject record's own LoRA)."""
        from depthdriver.config.load import normalize_loras
        from depthdriver.style import packs as packs_mod

        loras = self.effective_loras(self._load(sid)["type"])
        setup = packs_mod.setup_for(self.active_pack(), kind)
        if setup is None:
            return loras
        return normalize_loras(list(setup["loras"]) + list(loras))

    def _step(self, job: Job, msg: str, pct: float, factor: float = 1.0) -> None:
        job.emit("stage", msg, pct)
        job.emit("log", f"[simulated] {msg}")
        job.sleep(sim_delay() * factor)

    def _gen(self, name: str) -> Path:
        return self.wip() / "gen" / name

    def _still(self, job: Job, subject_id: str | None, view: str, tag: str, seed: int | None = None) -> Path:
        name = f"{subject_id or 'sim'}-sim-{tag}-{view}-{job.id[:6]}.png"
        return fakes.still_png(self._gen(name), label=subject_id or "sim", view=view,
                               seed=self._still_seed(job, tag, seed))

    def _checks(self, role: str) -> list[dict]:
        spec = (self.game.checks.get("roles") or {}).get(role)
        if not spec:
            raise ApiError(400, f"unknown checklist role {role}")
        return spec["checks"]

    def _write_review(self, image: str, role: str, doc: dict) -> Path:
        dest = self.wip() / "review" / f"{Path(image).stem}-{role}.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps({**doc, "role": role, "image": image}, indent=2) + "\n", encoding="utf-8")
        return dest

    def _autotune(self, job: Job, sid: str, made: list[Path], used: list[dict]) -> tuple[list[Path], list[dict]]:
        """One review-and-edit pass per picture, re-running from the picture's own recorded seed."""
        doc = self._load(sid)
        if not ((doc.get("studio") or {}).get("steps") or {}).get(job.step or "", {}).get("autotune"):
            return made, used
        out, out_used = [], []
        for i, _still in enumerate(made):
            self._step(job, f"Auto-tune picture {i + 1}: review and edit", 70 + 20 * i / max(1, len(made)), 0.5)
            seed = used[i]["seed"] + 1  # the edit moves the seed on by one, as the real tune does
            tag = f"{job.step}-tuned{i + 1}"
            still = self._still(job, sid, "front", tag, seed)
            out.append(still)
            out_used.append({"path": self.rel(still), "seed": seed, "settings": used[i]["settings"],
                             **({"words": used[i]["words"]} if used[i].get("words") else {})})
        job.emit("log", "[simulated] auto-tune is on for this step")
        return out, out_used

    def _clip(self, job: Job, sid: str, clip: str, note: str) -> dict:
        self._step(job, note, 40, 1.2)
        strip = fakes.still_png(self._gen(f"{sid}-sim-anim-{clip}-{job.id[:6]}.png"), label=f"{sid} {clip}", view="front", seed=self._seed_of(job))
        return {"ok": True, "clip": clip, "added": self.register(sid, [strip], job, {"clip": clip}), "simulated": True}

    # ---- checks and fixes --------------------------------------------------------------------
    def _sim_review(self, job: Job, sid: str | None, args: dict) -> dict:
        self._step(job, "Freeing the GPU", 10, 0.5)
        self._step(job, "Loading the vision model", 25)
        checks = self._checks(args["role"])
        for i in range(0, len(checks), 4):
            self._step(job, f"Checks {i + 1}-{min(i + 4, len(checks))} of {len(checks)}", 30 + 60 * i / max(1, len(checks)), 0.5)
        doc = fakes.review(checks, seed=self._seed_of(job))
        path = self._write_review(args["image"], args["role"], doc)
        self._step(job, "Unloading the vision model", 95, 0.3)
        return {"ok": doc["verdict"] == "pass", "verdict": doc["verdict"], "failed": doc["failed"], "review": self.rel(path), "simulated": True}

    def _sim_correct(self, job: Job, sid: str | None, args: dict) -> dict:
        self._step(job, "Reading the review", 20)
        failed = []
        if args.get("from"):
            try:
                failed = json.loads(self.resolve_file(args["from"]).read_text(encoding="utf-8")).get("failed") or []
            except (ApiError, ValueError):
                failed = []
        self._step(job, "Restating the misses as prompt changes", 60)
        out = self.wip() / "gen" / Path(str(args.get("out") or f"{sid or 'sim'}-sim-retry-{job.id[:6]}.json")).name
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({"simulated": True, "adds": [f"fix {f}" for f in failed]}, indent=2) + "\n", encoding="utf-8")
        return {"ok": True, "action": "prompt" if failed else "pass", "failed": failed, "out": self.rel(out), "simulated": True}

    def _tune_seed(self, job: Job, sid: str | None, args: dict) -> int:
        """The seed a tune re-runs from: the seed recorded on the still being tuned, else the
        step's saved seed, else the derived seed."""
        if sid and args.get("image"):
            for s in self.stills(self._load(sid)):
                if s["path"] == args["image"] and isinstance(s.get("seed"), int):
                    return s["seed"]
        if sid:
            return self._gen_seed(job, sid, "tune")
        return self._still_seed(job, "tune")

    def _sim_tune(self, job: Job, sid: str | None, args: dict) -> dict:
        turns = max(1, min(int(args.get("turns") or 4), 6))
        checks = self._checks(args["role"])
        base_seed = self._tune_seed(job, sid, args)
        made, used, verdict, review_path = [], [], "fail", None
        for turn in range(1, turns + 1):
            base = 100 * (turn - 1) / turns
            self._step(job, f"Turn {turn}/{turns}: making a picture", base + 5)
            seed = base_seed + (turn - 1)  # turn 1 re-runs the recorded seed, then moves on by one
            still = self._still(job, sid, "front", f"tune{turn}", seed)
            made.append(still)
            used.append({"path": self.rel(still), "seed": seed,
                         "settings": self._gen_settings(job, sid, "still") if sid else {}})
            self._step(job, f"Turn {turn}/{turns}: checking it", base + 60 / turns)
            doc = fakes.review(checks, seed=self._seed_of(job) + turn, force_pass=turn == turns or turn >= 2)
            review_path = self._write_review(self.rel(still), args["role"], doc)
            verdict = doc["verdict"]
            job.emit("log", f"turn {turn} {verdict.upper()} failed={','.join(doc['failed']) or 'none'}")
            if verdict == "pass":
                break
        return {"ok": verdict == "pass", "verdict": verdict, "turns": len(made), "review": self.rel(review_path) if review_path else None,
                "seed": base_seed, "used": used,
                "added": self.register(sid, made, job,
                                       extras=[{"seed": u["seed"], "settings": u["settings"]} for u in used]),
                "simulated": True}

    def _sim_frame(self, job: Job, sid: str | None, args: dict) -> dict:
        self._step(job, "Keeping the largest solid shape", 50)
        dest = fakes.still_png(self._gen(Path(str(args["out"])).name), label=f"{sid or 'sim'} framed", seed=self._seed_of(job))
        return {"ok": True, "out": self.rel(dest), "height": 930, "canvas": 1024, "added": self.register(sid, [dest], job), "simulated": True}

    def _sim_proportion(self, job: Job, sid: str | None, args: dict) -> dict:
        self._step(job, "Measuring proportions", 50)
        return {**fakes.proportion(self._seed_of(job)), "target": args.get("image") or args.get("glb")}

    def _sim_mesh(self, job: Job, sid: str | None, args: dict) -> dict:
        self._step(job, "Reading the 3D model", 40)
        self._step(job, "Checking height bands", 80, 0.5)
        report = fakes.mesh_report(self._seed_of(job))
        # The real mesh job always names a proportion sentence, empty when the
        # asset listed no measures. Practice used to omit the key.
        return {**report, "glb": args.get("glb"), "proportion": ""}

    # ---- 3D --------------------------------------------------------------------------------------
    def _sim_smooth(self, job: Job, sid: str | None, args: dict) -> dict:
        made = []
        for i, view in enumerate(fakes.VIEWS):
            self._step(job, f"T-pose {view}: make and tune", 5 + i * 18)
            made.append(self._still(job, sid, view, "tpose"))
        self._step(job, "3D body from the front", 80, 1.5)
        glb = fakes.tpose_glb(self._gen(f"{sid}-sim-body-{job.id[:6]}.glb"))
        return {"ok": True, "glb": self.rel(glb), "front": self.rel(made[fakes.VIEWS.index("front")]),
                "added": self.register(sid, made + [glb], job), "simulated": True}

    def _sim_turnaround(self, job: Job, sid: str | None, args: dict) -> dict:
        self._step(job, "Making the turnaround sheet", 20)
        sheet = self._still(job, sid, "front", "sheet")
        self._step(job, "Splitting the sheet into its views", 70)
        made = [self._still(job, sid, view, "tpose") for view in fakes.VIEWS]
        return {"ok": True, "sheet": self.rel(sheet),
                "views": {view: self.rel(path) for view, path in zip(fakes.VIEWS, made)},
                "added": self.register(sid, made, job,
                                       extras=[{"view": view} for view in fakes.VIEWS]),
                "simulated": True}

    def _sim_body(self, job: Job, sid: str | None, args: dict) -> dict:
        spec = mesh_layout(args.get("mesh"))
        self._step(job, f"Loading {spec['label']}", 15)
        if spec["views"] == ("front",):
            self._step(job, "Building the shape", 45, 1.5)
        else:
            self._step(job, "One run from front, left, back and right", 45, 1.5)
        self._step(job, "Surface", 75)
        glb = fakes.tpose_glb(self._gen(f"{sid}-sim-body-{job.id[:6]}.glb"))
        self._step(job, "Shape and proportion checks", 90, 0.5)
        return {"ok": True, "glb": self.rel(glb), "verts": 3024, "added": self.register(sid, [glb], job), "simulated": True}

    def _sim_edit(self, job: Job, sid: str | None, args: dict) -> dict:
        self._step(job, "Drawing the change on a whole-body picture", 20)
        still = self._still(job, sid, "front", "edit")
        self._step(job, "Checking the picture", 45)
        if str(args.get("refiner") or "hi3d") == "direct3d":
            self._step(job, "Direct3D-V3 detail pass", 70)
        else:
            for i, res in enumerate(str(args.get("passes") or "512,1024,1536").split(",")):
                self._step(job, f"Detail pass {res.strip()}", 55 + i * 12)
        glb = fakes.tpose_glb(self._gen(f"{sid}-sim-body-edit-{job.id[:6]}.glb"))
        return {"ok": True, "still": self.rel(still), "glb": self.rel(glb), "text": args.get("text"),
                "added": self.register(sid, [still, glb], job), "simulated": True}

    # ---- reference -------------------------------------------------------------------------------
    def _sim_reference(self, job: Job, sid: str, args: dict) -> dict:
        doc = self._load(sid)
        ref = (doc.get("studio") or {}).get("reference")
        if not ref:
            raise ApiError(400, "Add a reference first.")
        self._step(job, "Fetching the reference" if ref.get("url") else "Reading the upload", 15)
        if ref.get("path"):
            image = self.root / ref["path"]
        else:
            image = fakes.still_png(self.wip() / "ref" / sid / f"sim-extracted-{job.id[:6]}.png", label="reference", seed=self._seed_of(job))
        self._step(job, "Describing shape and traits", 55, 1.5)
        ingest = {
            "image": self.rel(image),
            "description": "(simulated) One figure, full body, three-quarter view, long dark hair, light armor.",
            "base": ["(simulated) slightly longer legs than the base body", "(simulated) narrower shoulders"],
            "traits": ["hair: long, dark", "eyes: green", "outfit: light armor, belt pouches"],
            "simulated": True,
        }
        doc = self._load(sid)
        doc.setdefault("studio", {}).setdefault("reference", ref)["ingest"] = ingest
        self.store.save(doc, propagate=False)
        return {"ok": True, **ingest, "added": self.register(sid, [image], job)}

    # ---- pictures --------------------------------------------------------------------------------
    def _sim_panel(self, job: Job, sid: str, args: dict) -> tuple[str | None, str | None]:
        """(panel, layer) a practice picture belongs to: the run's own picks,
        or the panel and layer of the picture a variant changes — the same
        rules as real mode (_panel_for and _panel_layer_for), minus the cast
        and prompt work practice mode fakes. A slot panel's layers are faked
        under the same rules, so practice approves nothing real mode would
        not make."""
        panel = str(args.get("panel") or "").strip() or None
        doc = self._load(sid)
        if panel is None and args.get("image"):
            panel = self._panel_of(doc, str(args["image"]))
        if panel is None:
            return None, None
        fields = ((doc.get("sections") or {}).get(job.step or "") or {}).get("data") or {}
        row = self._panel_row(fields, panel)
        if row is None:
            return panel, None
        return panel, self._panel_layer_for(job, doc, panel, row, args)

    def _sim_finish(self, job: Job, sid: str, args: dict, panel: str | None,
                    layer: str | None, made: list, used: list) -> dict:
        """The shared tail of the picture-making practice runs: the panel,
        layer and view the run was for ride along as registration extras,
        and the result carries the made pictures and their settings."""
        extra = {}
        if panel:
            extra["panel"] = panel
        if layer:
            extra["layer"] = layer
        if args.get("view"):
            extra["view_for"] = str(args["view"])
        return {"ok": True, "outs": [self.rel(p) for p in made],
                "added": self.register(sid, made, job, extra=extra or None,
                                       extras=[{"seed": u["seed"], "settings": u["settings"],
                                                **({"words": u["words"]} if u.get("words") else {})} for u in used]),
                "used": used, "simulated": True}

    def _sim_generate(self, job: Job, sid: str, args: dict) -> dict:
        panel, layer = self._sim_panel(job, sid, args)
        mark = self._run_words_mark(job, sid, args)
        count = max(1, min(int(args.get("count") or 2), 6))
        made, used = [], []
        for i in range(count):
            self._step(job, f"Picture {i + 1} of {count}", 10 + 50 * i / count)
            tag = f"{job.step}-{i + 1}"
            seed = self._gen_seed(job, sid, tag)
            made.append(self._still(job, sid, "front", tag, seed))
            used.append({"path": self.rel(made[-1]), "seed": seed, "settings": self._gen_settings(job, sid, "still"), **mark})
        made, used = self._autotune(job, sid, made, used)
        return self._sim_finish(job, sid, args, panel, layer, made, used)

    def _sim_variant(self, job: Job, sid: str, args: dict) -> dict:
        panel, layer = self._sim_panel(job, sid, args)
        self._step(job, "Changing the picture", 40)
        tag = f"{job.step}-variant"
        seed = self._gen_seed(job, sid, tag)
        still = self._still(job, sid, "front", tag, seed)
        made, used = self._autotune(job, sid, [still],
                                    [{"path": self.rel(still), "seed": seed, "settings": self._gen_settings(job, sid, "edit"),
                                      **self._run_words_mark(job, sid, args)}])
        return self._sim_finish(job, sid, args, panel, layer, made, used)

    def _sim_used_still(self, job: Job, sid: str, args: dict, tag: str, kind: str) -> dict:
        """One generated still with its used record — the result the icon
        and tile fakes share: the picture, registered with the seed and
        settings it was made with riding in the extras."""
        seed = self._gen_seed(job, sid, tag)
        still = self._still(job, sid, "front", tag, seed)
        used = [{"path": self.rel(still), "seed": seed, "settings": self._gen_settings(job, sid, kind),
                 **self._run_words_mark(job, sid, args)}]
        return {"ok": True, "added": self.register(sid, [still], job,
                                                    extras=[{"seed": seed, "settings": used[0]["settings"],
                                                             **({"words": used[0]["words"]} if used[0].get("words") else {})}]),
                "used": used, "simulated": True}

    def _sim_icon(self, job: Job, sid: str, args: dict) -> dict:
        size = int(self.game.export.get("icon_px") or 128)
        self._step(job, f"Icon at {size} on clear", 50)
        return self._sim_used_still(job, sid, args, f"{job.step}-icon", "still")

    def _sim_tile(self, job: Job, sid: str, args: dict) -> dict:
        self._step(job, f"Seamless {args.get('kind')} tile", 50)
        return self._sim_used_still(job, sid, args, f"{job.step}-tile-{args.get('kind')}", "tile")

    def _sim_wang(self, job: Job, sid: str, args: dict) -> dict:
        kind, a, b = str(args.get("kind") or "wang-corner-16"), str(args.get("from") or "a"), str(args.get("to") or "b")
        size = int(args.get("size") or 128)
        self._step(job, f"{kind}: {a} to {b}, every tile", 30, 0.6)
        tag = f"{sid}-sim-{job.step}-wang-{kind}-{job.id[:6]}"
        sheet, count, cols = fakes.wang_sheet(self._gen(f"{tag}-sheet.png"), kind=kind, a=a, b=b, size=size, seed=self._seed_of(job))
        self._step(job, "Preview on a random map", 70, 0.4)
        preview = fakes.wang_preview(self._gen(f"{tag}-preview.png"), kind=kind, seed=self._seed_of(job))
        out = {"ok": True, "kind": kind, "tiles": count, "columns": cols, "size": size, "layout": args.get("layout") or "sheet",
               "added": self.register(sid, [sheet, preview], job), "simulated": True}
        if args.get("layout") in ("terrain", "both"):
            out["tileset"] = "not written in practice mode"
        return out

    def _sim_overlay(self, job: Job, sid: str, args: dict) -> dict:
        made = []
        for i, facing in enumerate(("down", "left", "up", "right")):
            self._step(job, f"{args.get('body')} {facing}", 10 + i * 20, 0.4)
            made.append(self._still(job, sid, "front", f"{job.step}-overlay-{args.get('body')}-{facing}"))
        return {"ok": True, "added": self.register(sid, made, job), "simulated": True}

    # ---- animation and sound -----------------------------------------------------------------------
    def _sim_keyframes(self, job: Job, sid: str, args: dict) -> dict:
        made = []
        for i in range(3):
            self._step(job, f"{args['clip']}: key picture {i + 1}", 20 + i * 25, 0.5)
            made.append(self._still(job, sid, "front", f"{job.step}-key-{args['clip']}-{i + 1}"))
        return {"ok": True, "clip": args["clip"], "added": self.register(sid, made, job), "simulated": True}

    def _sim_animate(self, job: Job, sid: str, args: dict) -> dict:
        return self._clip(job, sid, str(args["clip"]), f"{args['clip']}: pose and render each facing")

    def _sim_rig(self, job: Job, sid: str | None, args: dict) -> dict:
        # The real report's shape (Backend._rig), the way _sim_preview's
        # is, so the smoke report judge reads a practice run as it reads
        # a real one (issue #1642): practice starts no riggers — and
        # never reads the machine's host file — so the probe is blocked
        # on no facts, and a practice store keeps no body at the path
        # the rig bridge reads, so the build leg names that state, in
        # the real handler's own words.
        self._step(job, "Looking for the riggers", 40)
        self._step(job, "Riggers were not started", 80)
        build: dict = {"status": "no subject",
                       "reason": "rigging builds one subject's body — pick a subject to rig"}
        if sid:
            build = {"status": "no body",
                     "reason": f"no kept 3D body for {sid} yet — nothing to rig. "
                               "Build the 3D body first (the body step keeps it); "
                               "the posed blend animate renders from is rigged from it."}
        return {"ok": True, "status": "blocked",
                "reason": "the riggers were not started in practice mode",
                "mia": False, "skin": False, "bones": False, "build": build,
                "blend": None, "added": [], "simulated": True}

    def _sim_cutout(self, job: Job, sid: str, args: dict) -> dict:
        from depthdriver.drivers.cutout import parse_parts, slug

        parts = parse_parts(args.get("parts")) or ["body"]
        made = []
        for i, part in enumerate(parts):
            self._step(job, f"Finding the {part}", 10 + int(70 * i / len(parts)), 0.4)
            self._step(job, f"Completing the {part}", 15 + int(70 * i / len(parts)), 0.4)
            made.append(self._still(job, sid, "front", f"{job.step}-cutout-{slug(part)}"))
        self._step(job, "Stacking the layers back together", 90, 0.3)
        return {"ok": True, "parts": [{"name": p, "completed": True} for p in parts],
                "added": self.register(sid, made, job), "simulated": True}

    def _sim_i2v(self, job: Job, sid: str | None, args: dict) -> dict:
        self._step(job, "Writing the video start picture", 40)
        self._step(job, "The clip was not made", 80)
        return {"ok": True, "simulated": True, "summary": "not-run"}

    def _sim_film(self, job: Job, sid: str, args: dict) -> dict:
        """Practice filming: one made-up clip per panel that asks for
        one (or the named panel), registered against its panel the way
        the real job registers its takes — so the step's flow counts
        practice clips exactly as it counts real ones. Practice fakes
        the making, approval included: a wanting panel is filmed
        whether or not its picture stands approved yet, the way
        practice generate makes pictures without a recipe."""
        from depthdriver.style import film as film_comp

        doc = self._load(sid)
        fields = ((doc.get("sections") or {}).get(job.step or "") or {}).get("data") or {}
        named = str(args.get("panel") or "").strip() or None
        rows = [r for r in (fields.get("panels") or []) if isinstance(r, dict) and r.get("id")]
        want = [str(r["id"]) for r in rows
                if named == str(r["id"]) or (named is None and film_comp.row_wants_clip(r))]
        made, used = [], []
        for i, pid in enumerate(want):
            self._step(job, f"Filming panel {pid}", 10 + 80 * i / max(1, len(want)))
            seed = self._gen_seed(job, sid, f"{job.step}-film-{pid}")
            strip = fakes.still_png(self._gen(f"{sid}-sim-film-{pid}-{job.id[:6]}.png"),
                                    label=f"{sid} panel {pid} clip", view="front", seed=seed)
            made.append(strip)
            used.append({"path": self.rel(strip), "seed": seed,
                         "settings": self._gen_settings(job, sid, "video"),
                         "panel": pid, "take": 1, "route": "simulated"})
        return {"ok": True, "outs": [self.rel(p) for p in made],
                "segments": [{"panel": pid, "takes": 1} for pid in want],
                "added": self.register(sid, made, job,
                                       extras=[{"seed": u["seed"], "settings": u["settings"],
                                                "panel": u["panel"], "clip": u["panel"],
                                                "take": 1, "route": "simulated"} for u in used]),
                "used": used, "simulated": True}

    def _sim_composite(self, job: Job, sid: str, args: dict) -> dict:
        """Practice compositing: one made-up still for the named panel
        (or the step's first), registered against its panel the way
        the real job registers its composite — so the step's flow
        counts practice composites exactly as it counts real ones.
        Practice fakes the making: the panel is composited whether or
        not its declared art stands yet, the way practice generate
        makes pictures without a recipe."""
        doc = self._load(sid)
        fields = ((doc.get("sections") or {}).get(job.step or "") or {}).get("data") or {}
        rows = [r for r in (fields.get("panels") or []) if isinstance(r, dict) and r.get("id")]
        named = str(args.get("panel") or "").strip() or None
        pid = named or (str(rows[0]["id"]) if rows else "panel")
        self._step(job, f"Compositing panel {pid}", 40)
        seed = self._gen_seed(job, sid, f"{job.step}-composite-{pid}")
        dest = fakes.still_png(self._gen(f"{sid}-sim-composite-{pid}-{job.id[:6]}.png"),
                               label=f"{sid} panel {pid} composite", view="front", seed=seed)
        return {"ok": True, "outs": [self.rel(dest)],
                "added": self.register(sid, [dest], job, extra={"panel": pid}),
                "simulated": True}

    def _sim_flatanim(self, job: Job, sid: str, args: dict) -> dict:
        return self._clip(job, sid, str(args.get("clip") or "play"), f"{args.get('frames') or 6} frames from the key picture")

    def _sim_guide_redraw(self, job: Job, sid: str, args: dict) -> dict:
        # The whole guide loop with fakes, but the REAL checker: render the
        # guide, fake the redraw over it, fit the drawing back onto the
        # guide and check it. A failure would ask for a redraw, never a warp.
        from PIL import Image

        from depthdriver.imaging import guidecheck
        facing = str(args.get("facing") or "down")
        view = {"down": "front", "up": "back", "left": "left", "right": "right"}.get(facing, "front")
        self._step(job, f"Render the guide for {facing}", 30)
        guide = self._still(job, sid, view, f"{job.step}-guide")
        self._step(job, "Redraw over the guide", 60)
        frame = self._still(job, sid, view, f"{job.step}-redraw")
        self._step(job, "Check the drawing against its guide", 85)
        result = guidecheck.check_guide(Image.open(guide), Image.open(frame))
        return {"ok": True, "added": self.register(sid, [frame], job), "simulated": True,
                "guide": str(guide), "verify": result, "next": result["next"]}

    def _sim_one_still(self, job: Job, sid: str, msg: str, tag: str) -> dict:
        """One fake picture, registered — the result the still-only
        practice actions share (pixel, palette snap, normal map, …):
        a stage line, the picture, nothing else claimed."""
        self._step(job, msg, 50)
        return {"ok": True, "added": self.register(sid, [self._still(job, sid, "front", f"{job.step}-{tag}")], job), "simulated": True}

    def _sim_pixel(self, job: Job, sid: str, args: dict) -> dict:
        from depthdriver.studio.tiles import pixel_size

        size = pixel_size(self.game, args)
        return self._sim_one_still(job, sid, f"Shrink to {size} and keep the palette", "pixel")

    def _sim_palette_snap(self, job: Job, sid: str, args: dict) -> dict:
        doc = self._load(sid) if sid else None
        spec = (self.game.style_for(doc["type"], pack=self.active_pack()).get("palette") if doc else None) or None
        if not spec:
            raise ApiError(400, "no palette to snap to — set one in the style lock first")
        return self._sim_one_still(job, sid, "Snap to the palette", "snap")

    def _sim_normal_map(self, job: Job, sid: str, args: dict) -> dict:
        return self._sim_one_still(job, sid, "Make the normal map", "normal")

    def _sim_material_maps(self, job: Job, sid: str, args: dict) -> dict:
        self._step(job, "Make the material maps", 50)
        roles = ("height", "roughness", "emissive", "lit")
        paths = [self._still(job, sid, "front", f"{job.step}-{role}") for role in roles]
        added = self.register(sid, paths, job, extras=[{"map": role} for role in roles])
        return {"ok": True, "added": added, "simulated": True}

    def _sim_unfake(self, job: Job, sid: str, args: dict) -> dict:
        return self._sim_one_still(job, sid, "Recover the real pixel grid", "unfake")

    def _sim_majority_vote(self, job: Job, sid: str, args: dict) -> dict:
        return self._sim_one_still(job, sid, "Downscale by majority vote", "majority")

    def _sim_lone_cleanup(self, job: Job, sid: str, args: dict) -> dict:
        return self._sim_one_still(job, sid, "Clean lone pixels", "lone")

    def _sim_outline(self, job: Job, sid: str, args: dict) -> dict:
        return self._sim_one_still(job, sid, "Add the derived outline", "outline")

    def _sim_shade_steps(self, job: Job, sid: str, args: dict) -> dict:
        return self._sim_one_still(job, sid, "Make the shade steps", "shades")

    def _sim_ingest(self, job: Job, sid: str, args: dict) -> dict:
        """Practice ingest: the slicing and registering are the real ones (they
        are file work, not model work — the same split as the guide-redraw
        fake); only the sheet is made up when the run names no stored upload,
        as a grid of flat colours, one per cell."""
        from PIL import Image

        from depthdriver import ingest as ingest_mod

        try:
            cols, rows = ingest_mod.check_grid(int(args.get("cols") or 1), int(args.get("rows") or 1))
        except (TypeError, ValueError) as exc:
            raise ApiError(400, str(exc)) from None
        clip = str(args.get("clip") or "").strip()
        if clip and not self._CLIP_NAME.match(clip):
            raise ApiError(400, "clip name is letters, digits, - and _")
        self._step(job, "Reading the sheet", 30)
        picture, name = None, "practice-sheet.png"
        if args.get("source"):
            try:
                src = self.resolve_file(str(args["source"]))
                with Image.open(src) as im:
                    picture = im.convert("RGBA")
                    picture.load()
                name = src.name
            except (ApiError, OSError, ValueError):
                picture = None
        if picture is None:
            cell = 64
            picture = Image.new("RGBA", (cols * cell, rows * cell), (0, 0, 0, 0))
            px = picture.load()
            for i in range(cols * rows):
                colour = (60 + (i * 53) % 180, 80 + (i * 31) % 150, 160, 255)
                for x in range((i % cols) * cell, (i % cols + 1) * cell):
                    for y in range((i // cols) * cell, (i // cols + 1) * cell):
                        px[x, y] = colour
        try:
            out = ingest_mod.slice_grid(picture, cols, rows)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        self._step(job, f"Slicing into {len(out['frames'])} frames", 60)
        return {**self._register_ingested(job, sid, name, cols, rows, clip, out), "simulated": True}

    def _sim_sheet(self, job: Job, sid: str, args: dict) -> dict:
        size = int(self.game.export.get("canvas_px") or 128)
        self._step(job, "Packing approved clips", 50)
        clips = sorted({s.get("clip") for s in self.stills(self._load(sid)) if s.get("kind") == "clip" and s["state"] == "approved"})
        return {"ok": True, "frames": {c: {"count": 8, "columns": 8, "w": size, "h": size, "origin": [0, 0]} for c in clips}, "simulated": True}

    def _sim_sound(self, job: Job, sid: str, args: dict) -> dict:
        self._step(job, "Sound placeholder", 50)
        dest = fakes.silent_wav(self._gen(f"{sid}-sim-sound-{args.get('cue')}-{job.id[:6]}.wav"))
        return {"ok": True, "cue": args.get("cue"), "placeholder": True, "added": self.register(sid, [dest], job), "simulated": True}

    # ---- the game ----------------------------------------------------------------------------------
    def _sim_preview(self, job: Job, sid: str, args: dict) -> dict:
        """The practice sheet, in the real result's shape: the changed
        picture is picked the shared way (_pick_changed), the before
        side is the newest approved picture for the same step and view
        (an empty panel when the slot has none yet), the pair is
        composed with the same compare montage, and the result carries
        the same keys the real preview's does — before, after, out,
        added — so every consumer (the smoke preview judge among them)
        reads practice and real runs the same way."""
        from PIL import Image

        from depthdriver.imaging import compare

        self._step(job, "Composing the before and after", 50, 1.5)
        doc = self._load(sid)
        rows = [r for r in self.stills(doc) if r.get("kind") == "still"]
        pool = [r for r in rows if r.get("cmd") != "preview"]
        picked = self._pick_changed(doc, args, rows, pool)
        slot = (picked.get("step"), self._still_view(picked))
        before = next((r for r in pool if r["path"] != picked["path"]
                       and r.get("state") == "approved"
                       and (r.get("step"), self._still_view(r)) == slot), None)

        after_im = self._row_picture(picked)
        if before is not None:
            before_im = self._row_picture(before)
            before_rel: str | None = before["path"]
        else:
            before_im = Image.new("RGBA", after_im.size, (0, 0, 0, 0))
            before_rel = None
            job.emit("log", "preview: nothing approved for this slot yet — the before side is empty")
        sheet = compare.montage([before_im, after_im], labels=["Before", "After"])
        dest = self._gen(f"{sid}-sim-preview-{job.id[:6]}.png")
        dest.parent.mkdir(parents=True, exist_ok=True)
        sheet.save(dest)
        return {"ok": True, "before": before_rel, "after": picked["path"], "out": self.rel(dest),
                "added": self.register(sid, [dest], job), "simulated": True}

    def _sim_preview_run(self, job: Job, sid: str, args: dict) -> dict:
        """The practice film, in the real result's shape: the changed
        picture is picked the shared way (_pick_changed), the film is
        the preview driver's own length (its frame count at its rate),
        and the result carries the same keys the real run's does — the
        golden check (docs/GOLDEN.md) holds the two to one contract."""
        from depthdriver.clip import edit as clip_edit
        from depthdriver.drivers import preview_run as preview_driver

        self._step(job, "Copy of the game, pack, launch, capture", 50, 1.5)
        doc = self._load(sid)
        rows = [r for r in self.stills(doc) if r.get("kind") == "still"]
        pool = [r for r in rows if r.get("cmd") != "preview"]
        picked = self._pick_changed(doc, args, rows, pool)
        view = self._still_view(picked) or "front"
        dest = fakes.film_mp4(self._gen(f"{sid}-sim-preview-run-{job.id[:6]}.mp4"),
                              label=sid, seed=self._still_seed(job, "preview-run"),
                              frames=preview_driver.FRAMES)
        if dest.suffix == ".mp4":
            seconds = round(float(clip_edit.info(dest)["sec"]), 1)
        else:  # no ffmpeg here: the poster stands in for the film
            seconds = round(preview_driver.FRAMES / preview_driver.FPS, 1)
        return {"ok": True, "video": self.rel(dest), "after": picked["path"], "view": view,
                "seconds": seconds,
                "added": self.register(sid, [dest], job), "simulated": True}

    def _sim_export(self, job: Job, sid: str, args: dict) -> dict:
        self._step(job, "Collecting sections", 20)
        hard = list(self._load(sid)["dirty"]["hard"])
        if hard and args.get("bypass"):
            job.emit("log", "[simulated] sent anyway past: " + ", ".join(hard))
        self._step(job, "Writing the game contract", 60)
        exported = self.store.export(sid, [a for a in (args.get("areas") or []) if a] or None, bypass_hard=bool(args.get("bypass")))
        self.mark_exported(sid)
        return {"ok": True, "export": self.rel(self.store.export_path(exported)), "areas": exported["areas"],
                "exported_at": exported["exported_at"], "bypassed": hard if args.get("bypass") else [], "simulated": True}


assert set(catalog.actions()) <= {n[5:].replace("_", "-") for n in dir(SimBackend) if n.startswith("_sim_")}
