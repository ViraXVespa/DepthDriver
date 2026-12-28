"""The film family (issue #2542): the studio job that executes a
story scene's compiled clip plan — the take queue. It lives in its
own module the way the panels family lives in studio/panels.py:
Backend composes FilmMixin beside PanelsMixin, so the job dispatch
and the practice backend meet the film body where they meet every
other body.

The compile the job executes is style/film.py — the one compile,
spoken by this job and the MCP art-needs surface alike. What the job
adds is the chain: the route resolved the standing way, the plan
record written beside the takes, the takes run in order through the
route-neutral seam, and each take registered against its panel with
its route and cost. A segment's frame post treatments (issue #2550)
are applied to the take's frames by the tooling after the render,
before registration, and recorded on the take's entry. ApiError is
imported inside the method that raises it, the way the panels family
does it: backend imports this module at its top level, so a
module-level import back would be a cycle."""

from __future__ import annotations

from pathlib import Path

from depthdriver.core.jobs import Cancelled, Job


class FilmMixin:
    """The film job body, composed into the studio Backend."""

    def _film(self, job: Job, subject_id: str, args: dict) -> dict:
        """Film the panels that ask for a clip: compile the scene's clip
        plan (style/film.py — the one compile), then run its takes in
        order through the route-neutral seam, registering each take
        against its panel.

        The chain's gates are the record's own standings, not judgement
        calls: the compile refuses in plain words when an asking panel
        holds no approved picture to start from; only an approved
        picture is a take's first frame; and the seam's planning-time
        capability refusal stands before anything executes — a route
        that cannot make a video (an agent backend without the
        image-to-video capability, a game with no video workflow set
        up) refuses with its own words, never mid-run. The take queue
        is the compiled plan itself: segments in panel-table order,
        takes in order, each take rendered only from the compiled
        segment — its prompt and frames as compiled when the job
        started — and the plan record stands in the step's gen folder
        beside the takes. A take's route and cost ride its registry
        entry the way a seam run's step record carries them, so a
        panel's clip says how it was made.

        The route is the project's declared one, resolved the standing way
        (drivers/backends.py for_game): the local route runs through
        the studio's ComfyUI client, as the picture jobs do; an agent
        route waits inside the job on the take's own session — one
        session folder per take under the job's name, named in the
        request the run emits, so two takes never share an answer —
        and the answer files the take against its panel, as a seam
        run's does. Where the route takes two pictures the next
        panel's approved picture rides as the segment's last frame;
        where it takes one, the compile's note says the frame stands
        unfed, in the job's log — never silently dropped.

        The run's model is resolved with the route (the recipe's
        model locally, the declared agent tool on the agent route),
        and its derivation, when it carries one (issue #2546), is
        resolved and passed to the compile: the plan names the
        model and the derivation, each segment's negative additions
        join the run's negative, its strength defaults stand under
        the run's own settings, and each take's entry names the
        derivation it was rendered under."""
        from depthdriver.studio.backend import ApiError

        import json

        from depthdriver.comfy.client import ComfyCancelled
        from depthdriver.drivers import backends as backends_mod
        from depthdriver.drivers import run as runner
        from depthdriver.style import film as film_comp

        exclude = self._exclude_streams(args)
        doc = self._load_for_run(subject_id, exclude)
        step = job.step or ""
        fields = ((doc.get("sections") or {}).get(step) or {}).get("data") or {}
        over = self.overrides_for(subject_id, step)
        run_prompt, run_negative, for_this_run = self.run_words(subject_id, step, args)
        try:
            takes = int(args.get("takes") or 1)
        except (TypeError, ValueError):
            raise ApiError(400, "Takes per panel must be a whole number") from None
        if takes < 1 or takes > 4:
            raise ApiError(400, "Takes per panel is between 1 and 4 — a take is a "
                                "whole video run, and a panel that needs more looks "
                                "is a panel to re-look at, not to out-roll")
        seconds = args.get("seconds")
        if seconds in (None, ""):
            seconds = None
        else:
            try:
                seconds = float(seconds)
            except (TypeError, ValueError):
                raise ApiError(400, "Length in seconds must be a number") from None
            if seconds <= 0:
                raise ApiError(400, "Length in seconds must be more than none")
        adjust = str(args.get("text") or "")
        named = str(args.get("panel") or "").strip() or None
        try:
            backend = backends_mod.for_game(self.game, str(args.get("backend") or "") or None)
        except backends_mod.BackendError as exc:
            raise ApiError(400, str(exc)) from None
        slots: int | None = None
        capabilities = None
        # The run's model, and its derivation when it carries one
        # (issue #2546): the recipe's model on the local route, the
        # declared agent tool on the agent route. The compile
        # renders through the derivation, and the plan names both.
        model_key: str | None = None
        if backend.id == "comfyui":
            recipe = self.game.recipe(doc["type"], step) or {}
            model_key = str(recipe.get("model") or "") or None
            try:
                slots = runner.video_picture_slots(self.game, recipe_model=recipe.get("model"), host=self.host)
            except (runner.RunError, ValueError, OSError) as exc:
                raise ApiError(400, str(exc)) from None
        else:
            capabilities = tuple(getattr(backend, "capabilities", ()) or ())
            model_key = str(getattr(backend, "tool", "") or "") or backend.id
        from depthdriver.style import derivations as deriv_mod

        derivation = deriv_mod.resolve_derivation(self.game.root, model_key)
        try:
            if named:
                plan = film_comp.compile_panel(self.game, self.store, doc, step, named,
                                               seconds=seconds, takes=takes, adjust=adjust,
                                               model=model_key, derivation=derivation)
            else:
                plan = film_comp.compile_scene(self.game, self.store, doc, step,
                                               seconds=seconds, takes=takes, adjust=adjust,
                                               model=model_key, derivation=derivation)
        except film_comp.FilmError as exc:
            raise ApiError(400, str(exc)) from None
        if not plan["segments"]:
            raise ApiError(409, "No panel on this step asks for a clip. Tick "
                                "'Make a clip' on a panel row first — or name the "
                                "panel to film.", gate="fields", missing=["clip"],
                           cmd="film")
        folder = self.wip() / "gen" / f"{subject_id}-{step}"
        folder.mkdir(parents=True, exist_ok=True)
        plan_path = folder / f"{subject_id}-{step}-film-plan.json"
        plan_path.write_text(json.dumps(plan, indent=1) + "\n", encoding="utf-8")
        total = sum(seg["takes"] for seg in plan["segments"])
        made: list[Path] = []
        used: list[dict] = []
        done = 0
        for seg in plan["segments"]:
            frames, note = film_comp.frames_for(seg, self.game.root, slots=slots,
                                                capabilities=capabilities)
            if note:
                job.emit("log", f"film: {note}")
            # The segment's derivation data (issue #2546): its
            # negative additions join the run's negative — the
            # composed one, read from the one composition when the
            # caller wrote none of their own — and its strength
            # defaults stand under the run's own settings, which win.
            seg_negative = run_negative
            if seg.get("negative_additions"):
                base = run_negative
                if base is None:
                    from depthdriver.style import compose as compose_mod

                    base = compose_mod.compose(self.game, doc["type"], step,
                                               fields=fields)["negative"]
                seg_negative = ", ".join(
                    p for p in [base, *seg["negative_additions"]] if p)
            seg_settings = dict(seg.get("strengths") or {})
            seg_settings.update(over.get("settings") or {})
            seg_settings = seg_settings or None
            for treatment_note in seg.get("treatment_notes") or []:
                job.emit("log", f"film: {treatment_note}")
            for take in range(1, seg["takes"] + 1):
                job.check_cancel()
                done += 1
                job.emit("stage", f"Filming panel {seg['panel']}"
                                  + (f" — take {take} of {seg['takes']}" if seg["takes"] > 1 else ""),
                         10 + 80 * (done - 1) // max(1, total))
                before = {p.name for p in folder.iterdir()} if folder.is_dir() else set()
                try:
                    if backend.id == "comfyui":
                        rplan = runner.run(self.game, "video", host=self.host, client=self.comfy_client,
                                           dest=folder, type_id=doc["type"], step=step,
                                           subject=subject_id, fields=fields, images=frames,
                                           prompt=run_prompt or seg["prompt"],
                                           negative=seg_negative, seconds=seg["seconds"],
                                           settings=seg_settings, store=self.store,
                                           exclude_streams=exclude or None,
                                           panel=seg["panel"],
                                           cancelled=lambda: job.cancel_requested)
                    else:
                        from depthdriver.drivers import execute as execute_mod

                        rplan = runner.run(self.game, "video", host=self.host, backend=backend,
                                           dest=folder, type_id=doc["type"], step=step,
                                           subject=subject_id, fields=fields, images=frames,
                                           prompt=run_prompt or seg["prompt"],
                                           negative=seg_negative, seconds=seg["seconds"],
                                           settings=seg_settings, store=self.store,
                                           exclude_streams=exclude or None,
                                           panel=seg["panel"],
                                           emit=job.emit,
                                           session_dir=execute_mod.session_dir(
                                               self.game, f"{job.id}-{seg['panel']}-{take}"),
                                           cancelled=lambda: job.cancel_requested)
                except ComfyCancelled:
                    raise Cancelled() from None
                except runner.RunError as exc:
                    raise ApiError(400, str(exc)) from None
                for warning in rplan.warnings:
                    job.emit("log", warning)
                new = [p for p in rplan.saved if p.is_file()]
                if not new:
                    new = sorted(p for p in folder.iterdir()
                                 if p.is_file() and p.name not in before)
                if rplan.dest is not None and rplan.dest.is_file() and rplan.dest not in new:
                    new.append(rplan.dest)
                # The segment's frame post treatments (issue #2550) are
                # applied to the take's frames now, by the tooling, in
                # the compile's fixed order — a take that cannot be
                # treated refuses in plain words rather than registering
                # untreated under a treated name.
                treated_ids: list[str] = []
                if seg.get("treatments"):
                    from depthdriver.clip import ClipError, NeedsFFmpeg
                    from depthdriver.imaging import treat as treat_mod

                    for p in new:
                        if p.suffix.lower() not in (".mp4", ".webm", ".mov"):
                            continue
                        try:
                            treat_mod.treat_clip(p, seg["treatments"])
                        except (ClipError, NeedsFFmpeg, ValueError, OSError) as exc:
                            raise ApiError(400, f"panel {seg['panel']} take {take} "
                                                f"could not be treated as the scene "
                                                f"authors it: {exc}") from None
                    treated_ids = [str(t.get("id") or t["kind"])
                                   for t in seg["treatments"]]
                    job.emit("log", f"film: panel {seg['panel']} take {take} — "
                                    f"treatments applied: {', '.join(treated_ids)}")
                for p in new:
                    made.append(p)
                    used.append(self._used_entry(rplan, p,
                                                 words="run" if for_this_run else None))
                    used[-1].update({"panel": seg["panel"], "take": take,
                                     "route": backend.id,
                                     **({"derivation": seg["derivation"]["name"]}
                                        if seg.get("derivation") else {}),
                                     **({"treatments": treated_ids} if treated_ids else {}),
                                     **({"tool": rplan.provenance["tool"]}
                                        if rplan.provenance.get("tool") else {}),
                                     **({"cost": rplan.provenance["cost"]}
                                        if rplan.provenance.get("cost") not in (None, "") else {})})
                job.emit("log", f"film: panel {seg['panel']} take {take} — "
                                f"{len(new)} clip file(s) by the {backend.id} route")
        job.check_cancel()
        job.emit("log", f"film: saved {len(made)} clip file(s) to {self.rel(folder)}; "
                        f"the plan stands at {self.rel(plan_path)}")
        return {"ok": True, "outs": [self.rel(p) for p in made],
                "plan": self.rel(plan_path),
                "segments": [{**seg, "frames_fed": len(film_comp.frames_for(
                    seg, self.game.root, slots=slots, capabilities=capabilities)[0])}
                    for seg in plan["segments"]],
                "added": self.register(subject_id, made, job,
                                       extras=[{"seed": u["seed"], "settings": u["settings"],
                                                "panel": u["panel"], "take": u["take"],
                                                "route": u["route"],
                                                **({"derivation": u["derivation"]}
                                                   if u.get("derivation") else {}),
                                                **({"treatments": u["treatments"]}
                                                   if u.get("treatments") else {}),
                                                **({"tool": u["tool"]} if u.get("tool") else {}),
                                                **({"cost": u["cost"]} if u.get("cost") else {}),
                                                **({"words": u["words"]} if u.get("words") else {})}
                                               for u in used]),
                "used": used}
