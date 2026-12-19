"""The panels family, split out of studio/backend.py (#680): the
story scenes — one picture per panel row. Which panel and layer a
subject's picture belongs to, the panel a run makes its picture
for (and the layer, when the panel is a character-slot panel), the
cast words and cast references a panel's picture is made with,
and the picture job body itself, with its variant colour change,
its palette note, and the used-entry record each made picture
leaves behind.

The methods live on PanelsMixin and Backend composes it, so the
routes and the practice backend meet exactly where they always
did. ApiError is imported inside the methods that raise it, the
way studio/hardware.py does it: backend imports this module at
its top level, so a module-level import back would be a cycle.
The panel composition itself — the player framings, the slot
layers and the words for each layer, the row's words, the cast
words and the cast picture pick — lives in style/panels.py, the
one composition every route speaks (issue #2512); this family
keeps the job-coupled picks (which panel a run is for, which
layer it makes) and the job's own record. The rest (the Job
record and its Cancelled, the Path) come from their true homes.
"""

from __future__ import annotations

from pathlib import Path

from depthdriver.core.jobs import Cancelled, Job
from depthdriver.style.panels import (PANEL_LAYER_WORDS, PANEL_PLAYER_WORDS,
                                      PANEL_SLOT_LAYERS)
from depthdriver.style import panels as panel_comp


class PanelsMixin:
    """The panels surface of the studio backend, held as a mixin so
    backend.py stays the one façade (Backend, ApiError, NotWired)
    while this surface's methods live in their own module,
    unchanged."""

    def _panel_of(self, doc: dict, path: str | None) -> str | None:
        """The panel a subject's picture belongs to, from its stills record."""
        if not path:
            return None
        row = next((s for s in self.stills(doc) if s["path"] == path), None)
        return (row or {}).get("panel") or None

    def _panel_layer_of(self, doc: dict, path: str | None) -> str | None:
        """The layer a subject's picture belongs to, from its stills record."""
        if not path:
            return None
        row = next((s for s in self.stills(doc) if s["path"] == path), None)
        return (row or {}).get("layer") or None

    def _step_needs(self, doc: dict, step: str) -> list:
        try:
            return list(self.game.step_spec(doc["type"], step).get("needs") or [])
        except (KeyError, TypeError):
            return []

    def _panel_row(self, fields: dict, panel: str) -> dict | None:
        return panel_comp.panel_row(fields, panel)

    def _panel_for(self, job: Job, doc: dict, step: str, fields: dict, args: dict) -> tuple[str | None, str | None, str | None]:
        """(panel id, prompt words, layer) for a picture run on a panels step.

        The panel comes from the run's own pick, or — for a variant of an
        existing picture — from the picture it changes, so the new picture
        stays the same panel. A step that declares `needs: panels` makes one
        picture per panel row, so a generate that names no panel is refused
        in plain words, as are a panel id the table does not hold and a cast
        id with no subject behind it.

        A character-slot panel is made in layers (behind, front, mask): the
        run names the layer it makes, and the picture is tagged with it —
        see _panel_layer_for for how the layer is picked. An ordinary panel
        has no layer, and its tag stays off the picture.

        The prompt words are the row's own: its framing, its description as
        the core, the player-character framing in words (or, for a slot
        panel, the layer's own words), and each cast subject's own
        description words, so the model draws the people the row names.
        They take the recipe text's place; the step's style lock still goes
        in front of them (a caller's prompt never replaces the lock —
        compose joins the lock first)."""
        from depthdriver.studio.backend import ApiError
        panel = str(args.get("panel") or "").strip() or None
        if panel is None and job.cmd == "variant" and args.get("image"):
            panel = self._panel_of(doc, str(args["image"]))
        if panel is None:
            if job.cmd == "generate" and "panels" in self._step_needs(doc, step):
                raise ApiError(400, "Pick a panel first — this step makes one picture per panel row.")
            return None, None, None
        row = self._panel_row(fields, panel)
        if row is None:
            ids = ", ".join(str(r.get("id")) for r in (fields.get("panels") or [])
                            if isinstance(r, dict) and r.get("id")) or "none yet"
            raise ApiError(400, f"There is no panel called {panel} on this step. Its panels are: {ids}.")
        layer = self._panel_layer_for(job, doc, panel, row, args)
        try:
            words = panel_comp.panel_words(self.game, self.store, panel, row, layer)
        except panel_comp.PanelError as exc:
            raise ApiError(400, str(exc)) from None
        return panel, words, layer

    def _panel_layer_for(self, job: Job, doc: dict, panel: str, row: dict, args: dict) -> str | None:
        """The layer a panel run makes, or None for an ordinary panel.

        Only a character-slot panel has layers. The run's own pick names
        the layer; a variant that names none takes the layer of the picture
        it changes; a generate that names none makes the behind layer, the
        scene art the rest of the panel hangs on. A layer named for a panel
        that is not a slot panel, and a layer name the convention does not
        hold, are refused in plain words."""
        from depthdriver.studio.backend import ApiError
        named = str(args.get("layer") or "").strip() or None
        if str(row.get("player") or "absent") != "slot":
            if named:
                raise ApiError(400, f"Panel {panel} is not a character-slot panel, so it has no layers "
                                    "to make. Clear the layer pick — or frame the character as a slot "
                                    "in the panel's row, if the character must be placed into the panel.")
            return None
        if named is None and job.cmd == "variant" and args.get("image"):
            named = self._panel_layer_of(doc, str(args["image"]))
        if named is None:
            named = "behind"
        if named not in PANEL_SLOT_LAYERS:
            raise ApiError(400, f"There is no layer called {named} on a slot panel. "
                                "Its layers are: behind, front and mask.")
        return named

    def _picture(self, job: Job, subject_id: str, args: dict) -> dict:
        """Queue the step's picture workflow through the driver and keep what comes back.

        The job's cancel flag rides into the driver's wait as its `cancelled` callback, so a
        cancel reaches ComfyUI's /interrupt while the run is waiting; the wait's ComfyCancelled
        becomes the job system's Cancelled, and nothing from the run is registered."""
        from depthdriver.studio.backend import ApiError
        from depthdriver.comfy.client import ComfyCancelled
        from depthdriver.drivers import run as runner

        exclude = self._exclude_streams(args)
        pick, drop = self._ref_pick(args)
        doc = self._load_for_run(subject_id, exclude)
        step = job.step or ""
        fields = ((doc.get("sections") or {}).get(step) or {}).get("data") or {}
        over = self.overrides_for(subject_id, step)
        # The job's own words, when it carries any, win over the step's saved
        # adjustments for this run only (§7.4); the panel's words stay the
        # fallback behind both, as they were behind the step's.
        run_prompt, run_negative, for_this_run = self.run_words(subject_id, step, args)
        panel, panel_words, layer = self._panel_for(job, doc, step, fields, args)
        kind = "edit" if job.cmd == "variant" else "still"
        count = 1
        if job.cmd == "generate":
            try:
                count = max(1, min(int(args.get("count") or 2), 6))
            except (TypeError, ValueError):
                raise ApiError(400, "How many must be a whole number") from None
        images = [self.resolve_file(str(args["image"]))] if args.get("image") else []
        # A named view (a building's linked exterior/interior set): the run is
        # for that view — its own words join the prompt, a view it is made from
        # lends its approved picture as the reference, and what comes back is
        # tagged as that view's picture, so the set can be checked and exported.
        view_row = self._declared_view(doc, step, args.get("view")) if args.get("view") else None
        if view_row is not None:
            if str(view_row.get("shows") or "").strip():
                fields = {**fields, "shows": str(view_row["shows"]).strip()}
            base_id = str(view_row.get("based_on") or "").strip()
            if base_id and job.cmd == "generate":
                self._declared_view(doc, step, base_id)
                base = self._approved_view_row(doc, step, base_id)
                if base is None:
                    raise ApiError(409, f"Approve a picture for the {base_id} view first — "
                                        f"the {view_row['id']} view is made from it.",
                                   gate="approvals", needed=[base_id], missing=[base_id], cmd="generate")
                images = [self.resolve_file(base.get("kept") or base["path"])]
        # A story-scene panel's cast lend their approved pictures as
        # references, so a fixed cast member stays themselves across the
        # scene (issue #229): the run composer feeds the lend itself since
        # issue #2512 (style/panels.py is the one composition), and the
        # used entry's note below is read off the plan's own cast records.
        # A view run keeps its own single base picture; a variant starts
        # from its source picture, which already carries the panel's look.
        cast_note = None
        size = None
        if job.cmd == "icon":
            side = int(self.game.export.get("icon_px") or 128)
            size = (side, side)
        folder = self.wip() / "gen" / f"{subject_id}-{step}"
        # A generate run names the step's materials in its ask when the
        # step declares them (see _material_words): a material ask that
        # names no material draws a flat field (issue #683).
        material_words = self._material_words(fields) if job.cmd == "generate" else ""
        made: list[Path] = []
        used: list[dict] = []  # one entry per picture made, parallel to `made`
        for i in range(count):
            job.check_cancel()
            job.emit("stage", f"Making picture {i + 1} of {count}" if count > 1 else "Making the picture",
                     10 + 80 * i // count)
            if job.cmd == "variant" and images:
                # A pure colour change on an SD repaint never reaches the
                # model: the repaint cannot make it, so the action makes
                # it exactly instead (see _variant_colour_change).
                exact = self._variant_colour_change(job, subject_id, doc, step, images[0],
                                                    str(args.get("text") or ""), folder)
                if exact is not None:
                    made.append(exact[0])
                    used.append(exact[1])
                    continue
            before = {p.name for p in folder.iterdir()} if folder.is_dir() else set()
            try:
                plan = runner.run(self.game, kind, client=self.comfy_client, dest=folder,
                                  type_id=doc["type"], step=step, subject=subject_id, fields=fields, images=images,
                                  adjust=str(args.get("text") or "") if job.cmd == "variant" else material_words,
                                  prompt=run_prompt or panel_words or None, negative=run_negative, size=size,
                                  settings=over.get("settings"), store=self.store,
                                  exclude_streams=exclude or None,
                                  pick=pick or None, drop=drop or None,
                                  panel=panel,
                                  cancelled=lambda: job.cancel_requested)
            except ComfyCancelled:
                raise Cancelled() from None
            for warning in plan.warnings:
                job.emit("log", warning)
            new = sorted(p for p in folder.iterdir() if p.is_file() and p.name not in before)
            if plan.dest is not None and plan.dest.is_file() and plan.dest not in new:
                new.append(plan.dest)
            for p in new:
                made.append(p)
                note = None
                if panel is not None and job.cmd == "generate" and view_row is None:
                    fed = [str(r["subject"]) for r in plan.refs_used
                           if r.get("chose") == "cast" and r.get("subject")]
                    if fed:
                        who = ", ".join(fed)
                        cast_note = (f"Made with {who}'s approved picture as a "
                                     "reference picture." if len(fed) == 1 else
                                     f"Made with the approved pictures of {who} "
                                     "as reference pictures.")
                if job.cmd == "variant" and images and runner.is_sd_repaint(plan.workflow):
                    # The detection floor: a variant the model repainted
                    # whose described change does not show in its colours
                    # is said plainly, never silently succeeded.
                    note = self._palette_note(images[0], p, str(args.get("text") or ""))
                    if note:
                        job.emit("log", f"variant: {note}")
                used.append(self._used_entry(plan, p, note=note or cast_note,
                                             words="run" if for_this_run else None))
        job.check_cancel()
        job.emit("log", f"{job.cmd}: saved {len(made)} picture(s) to {self.rel(folder)}")
        return {"ok": True, "outs": [self.rel(p) for p in made],
                "added": self.register(subject_id, made, job,
                                       extra={**({"panel": panel} if panel else {}),
                                              **({"layer": layer} if layer else {}),
                                              **({"view_for": str(view_row["id"])} if view_row is not None else {})} or None,
                                       extras=[{"seed": u["seed"], "settings": u["settings"],
                                                **({"words": u["words"]} if u.get("words") else {})} for u in used]),
                "used": used}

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

        The route is the game's declared one, resolved the standing way
        (drivers/backends.py for_game): the local route runs through
        the studio's ComfyUI client, as the picture jobs do; an agent
        route waits inside the job on the take's own session — one
        session folder per take under the job's name, named in the
        request the run emits, so two takes never share an answer —
        and the answer files the take against its panel, as a seam
        run's does. Where the route takes two pictures the next
        panel's approved picture rides as the segment's last frame;
        where it takes one, the compile's note says the frame stands
        unfed, in the job's log — never silently dropped."""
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
            if named:
                plan = film_comp.compile_panel(self.game, self.store, doc, step, named,
                                               seconds=seconds, takes=takes, adjust=adjust)
            else:
                plan = film_comp.compile_scene(self.game, self.store, doc, step,
                                               seconds=seconds, takes=takes, adjust=adjust)
        except film_comp.FilmError as exc:
            raise ApiError(400, str(exc)) from None
        if not plan["segments"]:
            raise ApiError(409, "No panel on this step asks for a clip. Tick "
                                "'Make a clip' on a panel row first — or name the "
                                "panel to film.", gate="fields", missing=["clip"],
                           cmd="film")
        try:
            backend = backends_mod.for_game(self.game, str(args.get("backend") or "") or None)
        except backends_mod.BackendError as exc:
            raise ApiError(400, str(exc)) from None
        slots: int | None = None
        capabilities = None
        if backend.id == "comfyui":
            recipe = self.game.recipe(doc["type"], step) or {}
            try:
                slots = runner.video_picture_slots(self.game, recipe_model=recipe.get("model"))
            except (runner.RunError, ValueError, OSError) as exc:
                raise ApiError(400, str(exc)) from None
        else:
            capabilities = tuple(getattr(backend, "capabilities", ()) or ())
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
            for take in range(1, seg["takes"] + 1):
                job.check_cancel()
                done += 1
                job.emit("stage", f"Filming panel {seg['panel']}"
                                  + (f" — take {take} of {seg['takes']}" if seg["takes"] > 1 else ""),
                         10 + 80 * (done - 1) // max(1, total))
                before = {p.name for p in folder.iterdir()} if folder.is_dir() else set()
                try:
                    if backend.id == "comfyui":
                        rplan = runner.run(self.game, "video", client=self.comfy_client,
                                           dest=folder, type_id=doc["type"], step=step,
                                           subject=subject_id, fields=fields, images=frames,
                                           prompt=run_prompt or seg["prompt"],
                                           negative=run_negative, seconds=seg["seconds"],
                                           settings=over.get("settings"), store=self.store,
                                           exclude_streams=exclude or None,
                                           panel=seg["panel"],
                                           cancelled=lambda: job.cancel_requested)
                    else:
                        from depthdriver.drivers import execute as execute_mod

                        rplan = runner.run(self.game, "video", backend=backend,
                                           dest=folder, type_id=doc["type"], step=step,
                                           subject=subject_id, fields=fields, images=frames,
                                           prompt=run_prompt or seg["prompt"],
                                           negative=run_negative, seconds=seg["seconds"],
                                           settings=over.get("settings"), store=self.store,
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
                for p in new:
                    made.append(p)
                    used.append(self._used_entry(rplan, p,
                                                 words="run" if for_this_run else None))
                    used[-1].update({"panel": seg["panel"], "take": take,
                                     "route": backend.id,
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
                                                **({"tool": u["tool"]} if u.get("tool") else {}),
                                                **({"cost": u["cost"]} if u.get("cost") else {}),
                                                **({"words": u["words"]} if u.get("words") else {})}
                                               for u in used]),
                "used": used}

    def _variant_colour_change(self, job: Job, subject_id: str, doc: dict, step: str,
                               start: Path, text: str, folder: Path) -> tuple[Path, dict] | None:
        """A variant whose words ask for one pure colour change, on a run
        the SD repaint workflow would serve: the change is made exactly,
        as a recolour of the start picture, and no model runs — an SD
        repaint cannot make a described colour change on flat content
        (imaging/recolour.py), so sending it to the model would silently
        return the picture unchanged. Returns (path, used entry), or None
        when the ask is not a pure colour change, the workflow is not an
        SD repaint, or the named colour is not in the picture — the model
        path then runs as it always has. A workflow that cannot be chosen
        also returns None: the run below raises that refusal itself."""
        from PIL import Image

        from depthdriver.drivers import run as runner
        from depthdriver.imaging import palette as palette_mod
        from depthdriver.imaging import recolour as recolour_mod

        change = recolour_mod.parse_colour_change(text)
        if change is None:
            return None
        source, target = change
        recipe = self.game.recipe(doc["type"], step) or {}
        try:
            w = runner.choose(self.game, "edit", recipe_model=recipe.get("model"))
        except runner.RunError:
            return None
        if not runner.is_sd_repaint(w):
            return None
        try:
            with Image.open(start) as im:
                picture = im.convert("RGBA")
                picture.load()
        except (OSError, ValueError):
            return None
        shares = palette_mod.colour_shares(picture)
        if shares.get(source, 0.0) < recolour_mod.SOURCE_PRESENT_SHARE:
            return None
        out = recolour_mod.recolour(picture, source, target)
        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / f"{subject_id}-{step}-recolour-{job.id[:6]}.png"
        out.save(dest)
        note = (f"the words asked to change {source} to {target}, and an SD repaint cannot "
                f"make that change itself, so the colour change was made exactly, pixel for "
                f"pixel, without a model run")
        job.emit("log", f"variant: {note}")
        entry = {"path": self.rel(dest), "seed": None, "settings": {},
                 "prompt": text, "negative": None, "workflow": w["id"], "note": note}
        return dest, entry

    def _palette_note(self, start: Path, made: Path, text: str) -> str | None:
        """The variant detection floor: when the words name colours but
        the repaint's palette is much the same as the picture it started
        from — no named colour grew, and no colour's share moved
        materially — the described change does not show in the colours,
        and that is said plainly. Pixel differences cannot detect this
        (an identity repaint redraws every pixel), so the comparison is
        of colour-word palettes. Anything unreadable, and any run whose
        colours did move, says nothing."""
        from PIL import Image

        from depthdriver.imaging import palette as palette_mod
        from depthdriver.imaging import recolour as recolour_mod

        named = recolour_mod.colour_words_in(text)
        if not named:
            return None
        try:
            with Image.open(start) as im:
                before = palette_mod.colour_shares(im.convert("RGBA"))
            with Image.open(made) as im:
                after = palette_mod.colour_shares(im.convert("RGBA"))
        except (OSError, ValueError):
            return None
        grew = any(after.get(word, 0.0) - before.get(word, 0.0) >= 0.02 for word in named)
        if grew or palette_mod.share_delta(before, after) >= 0.02:
            return None
        words = " and ".join(named) if len(named) <= 2 else ", ".join(named)
        return (f"the words named {words}, but the new picture's colours are much the same "
                f"as the picture it started from — the change does not show in its colours. "
                f"An SD repaint often cannot make a described colour change; naming the "
                f"colour to change from and to (\"change the blue circle to a yellow "
                f"circle\") lets DepthDriver make that change exactly")

    def _used_entry(self, plan, path: Path, note: str | None = None, words: str | None = None) -> dict:
        """One made thing's record in a job result: where it is, the seed and
        settings that actually reached the workflow — and the prompt the filled
        workflow actually held, read back from it at plan time, with the
        workflow that ran. The smoke runner keeps this as the run's request,
        so a kept result can be judged against what was actually asked, not
        what the recipe says. (A plan built by hand outside the run driver
        has no read-back; the composed words stand in for it there.)
        A `note` rides along when the run has something plain to say about
        how the picture was (or was not) made — the variant's exact colour
        change, or a change that does not show. `words` names where the
        run's words came from when that is worth saying on the picture's
        own record: "run" when the job carried its own words (§7.4's
        for-this-run scope), so provenance can say they were adjusted for
        this run rather than for the step."""
        entry = {"path": self.rel(path), "seed": plan.used.get("seed"),
                 "settings": {k: v for k, v in plan.used.items() if k != "seed"},
                 "prompt": plan.sent.get("prompt", plan.composed.get("prompt")),
                 "negative": plan.sent.get("negative", plan.composed.get("negative")),
                 "workflow": plan.workflow.get("id")}
        if getattr(plan, "streams_excluded", None):
            # The ablation's name, beside the prompt: a made thing whose run
            # left streams out of its subject says so on its own record.
            entry["streams_excluded"] = list(plan.streams_excluded)
        if getattr(plan, "refs_used", None):
            # What the run was fed, and who chose each ref (issue #766):
            # when a picture comes out wrong, the first diagnostic question
            # — was it even shown the right refs? — is answered here, not
            # from memory. Refs selected but not fed (the slots ran out)
            # stand beside them as dropped, never silently absent.
            entry["refs"] = [dict(r) for r in plan.refs_used]
        if getattr(plan, "refs_dropped", None):
            entry["refs_dropped"] = [dict(r) for r in plan.refs_dropped]
        if note:
            entry["note"] = note
        if words:
            entry["words"] = words
        return entry
