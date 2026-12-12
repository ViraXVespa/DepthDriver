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
The family's own panel words — the player framings, the slot
layers and the words for each layer — which nothing else read,
moved with it; the rest (the Job record and its Cancelled, the
Path) come from their true homes.
"""

from __future__ import annotations

from pathlib import Path

from depthdriver.core.jobs import Cancelled, Job

# How a story-scene panel's player-character framing is said in the panel's
# prompt (docs/design/story-scenes.md): the anonymous framings, in words a
# picture model can stage. "absent" says nothing; "slot" is not said at all —
# a slot panel is made in layers, and the layer being made has its own words
# instead (PANEL_LAYER_WORDS, below).
PANEL_PLAYER_WORDS = {
    "from-behind": "the newcomer is seen from behind, face hidden",
    "silhouette": "the newcomer is a silhouette against the light, features hidden",
    "hands": "only the newcomer's hands and arms are in frame",
    "over-shoulder": "the newcomer is seen over a cast member's shoulder, face turned away",
    "hooded": "the newcomer is a hooded figure, face in shadow",
}
# The layers a character-slot panel is made in (docs/design/story-scenes.md):
# the scene art behind the character, the art in front of them, and the mask
# that says where in the frame they may show. A slot panel's pictures are
# full-canvas and tagged with the layer they are; the game stacks behind,
# the player's character, front, clipped by the mask. The words say each
# layer's job in terms a picture model can stage — the mask's words ask for
# the mask itself, not for a scene.
PANEL_SLOT_LAYERS = ("behind", "front", "mask")
PANEL_LAYER_WORDS = {
    "behind": "the scene is drawn behind where the character will stand, and that place is left empty, with no person in it",
    "front": "only the foreground pieces that stand in front of where the character will stand, the rest of the frame empty",
    "mask": "a plain black and white mask of the scene: a solid white silhouette of a standing figure where the character will stand, solid black everywhere else",
}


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
        rows = [r for r in (fields or {}).get("panels") or [] if isinstance(r, dict)]
        return next((r for r in rows if str(r.get("id") or "") == panel), None)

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
        bits: list[str] = []
        for key in ("framing", "description"):
            text = str(row.get(key) or "").strip().rstrip(".")
            if text:
                bits.append(text)
        if layer:
            bits.append(PANEL_LAYER_WORDS[layer])
        else:
            phrase = PANEL_PLAYER_WORDS.get(str(row.get("player") or "absent"))
            if phrase:
                bits.append(phrase)
        cast_words = self._panel_cast_words(panel, row)
        if cast_words:
            bits.append(cast_words)
        return panel, (". ".join(bits) + "." if bits else None), layer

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

    def _panel_cast_words(self, panel: str, row: dict) -> str:
        """The identity words of a panel's cast: each cast subject's own
        description (its details section's words), in cast order — the words
        a panel's prompt carries for its people, beside the reference
        pictures their approved art lends the run (_panel_cast_references).
        A cast id with no subject behind it is refused in plain words:
        silently dropping a named person would make a panel of the wrong
        people."""
        from depthdriver.studio.backend import ApiError
        from depthdriver.style.compose import spoken_keys, subject_words

        bits = []
        for cid in row.get("cast") or []:
            cid = str(cid).strip()
            if not cid:
                continue
            if not self.store.exists(cid):
                raise ApiError(400, f"Panel {panel} names {cid} in its cast, but there is no subject "
                                    f"with that id. Fix the panel's cast list, or make the subject first.")
            cdoc = self.store.load(cid)
            details = ((cdoc.get("sections") or {}).get("details") or {}).get("data") or {}
            # Speak the details step's prose only. A choice such as role
            # ("quest giver") is data, and speaking it puts the pick into
            # the panel prompt as if the person had written it (issue #1024).
            keys = spoken_keys(self.game, str(cdoc.get("type") or ""), "details", details)
            words = subject_words(details, keys)
            if words:
                bits.append(words)
        return ". ".join(bits)

    def _panel_cast_references(self, job: Job, doc: dict, step: str, panel: str,
                               row: dict, fields: dict) -> tuple[list[Path], str | None]:
        """(reference pictures, a note for the run's record) for a panel
        generation: each cast subject's identity picture (their approved
        portrait when they have one, else their newest approved picture),
        in cast order — the designed route to a fixed cast member staying
        themselves across a scene's panels (docs/design/story-scenes.md,
        issue #229).

        The pictures go in ahead of the style lock's own references, as far
        as the workflow the run will use has picture slots for them; the
        lock's references keep the slots that are theirs. What cannot be
        fed is said — in the job log, and in the note when some were fed —
        never silently dropped: a cast member with no approved picture yet
        lends nothing (their words in the prompt still carry them), a
        workflow with no picture slots takes no references at all, and a
        panel naming more cast than the workflow has room for feeds the
        first in cast order and carries the rest by words. A workflow that
        cannot even be chosen lends nothing: the run below raises that
        refusal itself."""
        from depthdriver import shared
        from depthdriver.comfy import workflows as W
        from depthdriver.drivers import run as runner
        from depthdriver.style import compose as compose_mod
        from depthdriver.style.compose import PICTURE_KINDS

        cast = [str(c).strip() for c in row.get("cast") or [] if str(c).strip()]
        if not cast:
            return [], None
        lend: list[tuple[str, Path]] = []
        for cid in cast:
            crow = self._cast_picture(self.store.load(cid))
            if crow is None:
                job.emit("log", f"panel {panel}: {cid} has no approved picture yet, so no "
                                "reference picture goes in for them — their words in the "
                                "prompt carry them.")
            else:
                lend.append((cid, self.resolve_file(crow.get("kept") or crow["path"])))
        if not lend:
            return [], None
        recipe = self.game.recipe(doc["type"], step) or {}
        try:
            w = runner.choose(self.game, "still", recipe_model=recipe.get("model"))
            ui = W.load(shared("workflows") / w["file"])
            room = len(W.picture_slots(ui))
        except Exception:
            return [], None
        slots = room
        if w["kind"] in PICTURE_KINDS:
            try:
                lock_refs = [r for r in compose_mod.compose(
                    self.game, doc["type"], step, kind=w["kind"], fields=fields)["refs"]
                    if Path(r).is_file()]
            except Exception:
                lock_refs = []
            slots = max(0, slots - len(lock_refs))
        fed, unfed = lend[:slots], lend[slots:]
        for cid, _path in fed:
            job.emit("log", f"panel {panel}: {cid}'s approved picture goes in as a "
                            "reference picture.")
        if not fed:
            if room == 0:
                job.emit("log", f"panel {panel}: {w['label']} takes no reference pictures, "
                                "so the cast is carried by their words in the prompt alone.")
            else:
                job.emit("log", f"panel {panel}: the style lock's reference pictures fill "
                                f"the {room} picture slot(s) {w['label']} has, so the cast "
                                "is carried by their words in the prompt alone.")
            return [], None
        if unfed:
            names = ", ".join(cid for cid, _ in unfed)
            job.emit("log", f"panel {panel}: {w['label']} has room for {slots} reference "
                            f"picture(s) here, so {names} are carried by their words alone.")
        who = ", ".join(cid for cid, _ in fed)
        note = (f"Made with {who}'s approved picture as a reference picture."
                if len(fed) == 1 else
                f"Made with the approved pictures of {who} as reference pictures.")
        return [path for _cid, path in fed], note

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
        # scene (issue #229). A view run keeps its own single base picture;
        # a variant starts from its source picture, which already carries
        # the panel's look.
        cast_note = None
        if panel is not None and job.cmd == "generate" and view_row is None:
            refs, cast_note = self._panel_cast_references(
                job, doc, step, panel, self._panel_row(fields, panel) or {}, fields)
            if refs:
                images = refs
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
