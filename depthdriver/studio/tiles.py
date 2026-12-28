"""The tiles family, split out of studio/backend.py (#680): the
M6 picture jobs — making one seamless material tile and measuring
its seam, redrawing a facing over its guide render, the Wang tile
assembly, and the job bodies that slice, pixel, snap, map and
otherwise finish pictures for the tile steps (the frame, the
ingest, the palette snap, the normal map, the material maps), the
finish-a-picture helper those bodies share, the votes and cleanups
that ride it, and the mesh and proportion checks.

The methods live on TilesMixin and Backend composes it, so the
routes and the practice backend meet exactly where they always
did. ApiError is imported inside the methods that raise it, the
way studio/hardware.py does it: backend imports this module at
its top level, so a module-level import back would be a cycle.
The guide-redraw facing words, which nothing else read, moved
with the family; the rest (the Job record and its Cancelled, the
Path) come from their true homes. The picture helpers this family
shares (_picked_picture, _finish_picture) sit inside its banner
span and are called only from inside it, so they moved with it
too.
"""

from __future__ import annotations

from pathlib import Path

from depthdriver.core.jobs import Cancelled, Job

# The guide-redraw action's words for each facing it can be asked for: the
# viewpoint named the way a prompt needs it (docs/design/guide-redraw.md).
_GUIDE_FACING_VIEWS = {
    "down": "seen from the front",
    "down_left": "seen from the front, turned three-quarters to the left",
    "left": "seen in profile, facing left",
    "up_left": "seen from behind, turned three-quarters to the left",
    "up": "seen from behind",
    "up_right": "seen from behind, turned three-quarters to the right",
    "right": "seen in profile, facing right",
    "down_right": "seen from the front, turned three-quarters to the right",
}


def pixel_size(game, args: dict) -> int:
    """The pixel finish's output size for one run (#1896).

    The run's `to` setting — a whole number, or the name of a game export
    size (`canvas_px` / `source_px`, the symbols the style packs write,
    which the chain resolves before a plan row carries them) — else the
    game's canvas size, the standing default."""
    from depthdriver.studio.backend import ApiError

    to = args.get("to")
    if isinstance(to, str) and to in ("canvas_px", "source_px"):
        return int(game.export.get(to) or 128)
    if to in (None, ""):
        return int(game.export.get("canvas_px") or 128)
    try:
        return int(to)
    except (TypeError, ValueError):
        raise ApiError(400, "pixel size (to) must be a whole number") from None


class TilesMixin:
    """The tiles surface of the studio backend, held as a mixin so
    backend.py stays the one façade (Backend, ApiError, NotWired)
    while this surface's methods live in their own module,
    unchanged."""

    def _material_words(self, fields: dict) -> str:
        """The material words a generate run's ask carries, from the step's
        tiles data — or "" when the step declares no materials.

        The tiles data is the shared tiles table: rows that name a
        material per piece (the area art step, the biome art and rooms
        steps). A run that makes one of them names them in its ask —
        the tile action's rule for its one material ("a floor and a
        path generated from one nameless ask could come out
        indistinguishable"), owed to generate too: the biome art step's
        fields carry no words of their own (no look, nothing compose
        speaks), so its generate ask was the style lock, the type line
        and "one seamless material" — framing with nothing named to
        draw — and the model returned a flat grey-green field at the
        correct size, run after run (issue #683).

        Only a row's name speaks. A piece id is a station in the set,
        never a material: the biome art step once picked pieces from a
        list (floor / wall / path / roof) and this helper spoke the
        pick itself, so a run announced "The material is floor." —
        framing wearing a material's clothes (issue #1766). A row with
        no name, a bare pick, a step whose tiles data names nothing,
        and a step with no tiles data at all get no words here: their
        asks carry their content another way (a look, a view's own
        words, a panel's words). The fill recipes carry the other half
        of the #683 fix — the surface words that make the model draw a
        texture at all; the name alone only changed the flat field's
        colour on the live rig."""
        tiles = (fields or {}).get("tiles")
        names: list[str] = []
        if isinstance(tiles, list):
            for entry in tiles:
                if isinstance(entry, dict):
                    name = str(entry.get("name") or "").strip()
                    if name and name not in names:
                        names.append(name)
        if not names:
            return ""
        if len(names) == 1:
            return f"The material is {names[0]}."
        return f"The materials are {', '.join(names)}."

    def _tile(self, job: Job, subject_id: str, args: dict) -> dict:
        """Make one seamless material tile through the tile workflow, then measure its seam.

        The workflow carries the seam pass (the dd_seamless_tile nodes); the check here only
        measures what came back — it reports the seam verdict in the log and the result and
        never remakes or alters the picture. The tile is registered with the material name
        the step's tiles table gives its piece, so a Wang run can find the material by name.

        The ask names that material too: the composed prompt carries "the material is
        <name>" as its adjust words, so two materials of one subject are made from
        different asks — a floor and a path generated from one nameless ask could come
        out indistinguishable, and nothing downstream could tell them apart."""
        from PIL import Image
        from depthdriver.studio.backend import ApiError

        from depthdriver.comfy.client import ComfyCancelled
        from depthdriver.drivers import run as runner
        from depthdriver.imaging import tile as tile_img

        exclude = self._exclude_streams(args)
        doc = self._load_for_run(subject_id, exclude)
        step = job.step or ""
        fields = ((doc.get("sections") or {}).get(step) or {}).get("data") or {}
        over = self.overrides_for(subject_id, step)
        run_prompt, run_negative, for_this_run = self.run_words(subject_id, step, args)
        folder = self.wip() / "gen" / f"{subject_id}-{step}"
        job.emit("stage", f"Making the {args.get('kind') or 'seamless'} tile", 20)
        before = {p.name for p in folder.iterdir()} if folder.is_dir() else set()
        piece = str(args.get("kind") or "")
        material = next((str(r["name"]) for r in fields.get("tiles") or []
                         if isinstance(r, dict) and str(r.get("piece") or "") == piece and r.get("name")), None)
        try:
            plan = runner.run(self.game, "tile", host=self.host, client=self.comfy_client, dest=folder,
                              type_id=doc["type"], step=step, subject=subject_id, fields=fields,
                              prompt=run_prompt, negative=run_negative,
                              adjust=f"The material is {material}." if material else "",
                              settings=over.get("settings"), store=self.store,
                              exclude_streams=exclude or None,
                              cancelled=lambda: job.cancel_requested)
        except ComfyCancelled:
            raise Cancelled() from None
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        for warning in plan.warnings:
            job.emit("log", warning)
        new = sorted(p for p in folder.iterdir() if p.is_file() and p.name not in before)
        if plan.dest is not None and plan.dest.is_file() and plan.dest not in new:
            new.append(plan.dest)
        if not new:
            raise ApiError(502, "the tile workflow finished without saving a picture")
        job.check_cancel()
        made = plan.dest if plan.dest in new else new[-1]
        try:
            with Image.open(made) as im:
                seam = tile_img.seam_score(im.convert("RGB"))
        except (OSError, ValueError) as exc:
            raise ApiError(400, str(exc)) from None
        words = {"ok": "wraps cleanly", "soft": "a faint seam shows when it repeats",
                 "seam": "a visible seam shows when it repeats"}
        job.emit("log", f"tile: saved {made.name}; seam check: {words.get(seam['verdict'], seam['verdict'])} "
                        f"(edge step {seam['worst']}x the usual step inside the picture)")
        used = [self._used_entry(plan, p, words="run" if for_this_run else None) for p in new]
        return {"ok": True, "outs": [self.rel(p) for p in new], "seam": seam,
                "added": self.register(subject_id, new, job, extra={"material": material} if material else None,
                                       extras=[{"seed": u["seed"], "settings": u["settings"],
                                                **({"words": u["words"]} if u.get("words") else {})} for u in used]),
                "used": used}

    def _guide_redraw(self, job: Job, subject_id: str, args: dict) -> dict:
        """Redraw one facing or frame over its guide render, then check the drawing against the guide.

        The guide-redraw workflow restyles the guide picture itself — the conditioning holds
        the guide's geometry while the prompt decides the look, so the words matter: they are
        the job's own prompt when it carries one, else the step's stored panel words, and the
        facing the caller picked is always spoken in them — and the real guide checker
        scores each drawing. A drawing that does not keep its guide is redrawn with a new
        seed; the better drawing is kept and the worse one discarded, never warped. Up to
        three drawings are tried, and the kept one is registered with the seed that made it
        and its verify result (docs/design/guide-redraw.md)."""
        import random
        from depthdriver.studio.backend import ApiError

        from PIL import Image

        from depthdriver.comfy.client import ComfyCancelled
        from depthdriver.drivers import run as runner
        from depthdriver.imaging import guidecheck

        if not args.get("image"):
            raise ApiError(400, "pick the guide render to redraw over first")
        guide_path = self.resolve_file(str(args["image"]))
        try:
            with Image.open(guide_path) as im:
                guide = im.convert("RGBA")
                guide.load()
        except (OSError, ValueError):
            raise ApiError(400, f"{guide_path.name} is not a picture DepthDriver can open") from None
        exclude = self._exclude_streams(args)
        doc = self._load_for_run(subject_id, exclude)
        step = job.step or ""
        fields = ((doc.get("sections") or {}).get(step) or {}).get("data") or {}
        over = self.overrides_for(subject_id, step)
        settings = dict(over.get("settings") or {})
        # One facing's words are per-run data, like the guide picture itself: a job
        # may carry its own prompt (a driver redrawing four facings sends four
        # different prompts), and those words win over the step's stored panel
        # words, which stay the fallback — the shared resolution in run_words.
        # Before this was honoured, a job's prompt was silently dropped and the
        # run fell back to the composed recipe words — no facing words, no
        # background instruction — which is what failed the real-guide proof
        # recorded on issue #289.
        prompt, negative, _own = self.run_words(subject_id, step, args)
        # The facing the caller picked is spoken in the run's words: the guide
        # holds the geometry loosely, and a prompt that never names the viewpoint
        # lets the model draw its own favourite angle inside the guide's massing.
        view = _GUIDE_FACING_VIEWS.get(str(args.get("facing") or ""))
        if prompt is not None:
            adjust = (f"Redraw the guide render as the finished subject, {view}, "
                      "keeping the guide's pose, proportions and silhouette."
                      if view else "")
        elif view:
            # No words of anyone's: the step recipe's still-words are for drawing
            # a fresh picture — the model step's say "front view, flat magenta
            # background" for every facing — and they fight the redraw (the plain
            # studio shape failed three of four facings on exactly that mix), so
            # the run's body is the redraw instruction itself. The subject's own
            # words still ride behind it from the step's fields when the prompt
            # is composed, and the style lock still leads.
            prompt = (f"Redraw the guide render as the finished subject, {view}, "
                      "keeping the guide's pose, proportions and silhouette, "
                      "on a plain light grey background.")
            adjust = ""
        else:
            adjust = ""
        folder = self.wip() / "gen" / f"{subject_id}-{step}"
        attempts = 3
        best: tuple[Path, dict, dict] | None = None
        tries = 0
        for n in range(attempts):
            job.check_cancel()
            tries = n + 1
            job.emit("stage", "Redrawing over the guide" + (f" — try {tries} of {attempts}" if n else ""), 15 + 25 * n)
            before = {p.name for p in folder.iterdir()} if folder.is_dir() else set()
            run_settings = dict(settings)
            if n:
                run_settings["seed"] = random.randint(1, 2**31 - 1)  # a redraw is a new seed on the same guide
            try:
                plan = runner.run(self.game, "frames", workflow="guide-redraw", client=self.comfy_client,
                                  dest=folder, type_id=doc["type"], step=step, subject=subject_id,
                                  fields=fields, images=[guide_path],
                                  prompt=prompt, negative=negative, adjust=adjust,
                                  settings=run_settings, store=self.store,
                                  exclude_streams=exclude or None,
                                  cancelled=lambda: job.cancel_requested)
            except ComfyCancelled:
                raise Cancelled() from None
            except ValueError as exc:
                raise ApiError(400, str(exc)) from None
            for warning in plan.warnings:
                job.emit("log", warning)
            made = plan.dest
            if made is None or not made.is_file():
                new = sorted(p for p in folder.iterdir() if p.is_file() and p.name not in before)
                if not new:
                    raise ApiError(502, "the guide-redraw workflow finished without saving a picture")
                made = new[-1]
            try:
                with Image.open(made) as im:
                    frame = im.convert("RGBA")
                    frame.load()
            except (OSError, ValueError) as exc:
                raise ApiError(400, str(exc)) from None
            check = guidecheck.check_guide(guide, frame)
            job.emit("log", f"guide check, try {tries}: {check['message']}")
            if "iou" not in check:
                # The checker gave this try no score — an empty picture,
                # or a canvas it refused (a different aspect is never
                # squeezed to fit, issue #1916); its message above names
                # which. The stated outcome is that it counts as
                # the worse drawing and the loop redraws — never a crash
                # on the missing key, which used to lose every try
                # already made (issue #1918).
                job.emit("log", f"guide-redraw, try {tries}: the checker gave this try "
                                "no score — it counts as the worse drawing")
            used = {"path": self.rel(made), "seed": plan.used.get("seed"),
                    "settings": {k: v for k, v in plan.used.items() if k != "seed"}}
            if plan.streams_excluded:
                used["streams_excluded"] = list(plan.streams_excluded)
            if plan.refs_used:
                used["refs"] = [dict(r) for r in plan.refs_used]
            if plan.refs_dropped:
                used["refs_dropped"] = [dict(r) for r in plan.refs_dropped]
            # _overlap is the checker's own ordering (#1311): a scoreless try
            # reads below every scored one, so the comparison never reaches
            # for a key an empty drawing does not carry.
            if best is None or guidecheck._overlap(check) > guidecheck._overlap(best[1]):
                if best is not None:
                    best[0].unlink(missing_ok=True)  # the worse drawing is discarded, never kept or warped
                best = (made, check, used)
            else:
                made.unlink(missing_ok=True)
            if check["ok"]:
                break
        kept, check, used = best
        job.check_cancel()
        job.emit("log", f"guide-redraw: kept {kept.name} after {tries} {'try' if tries == 1 else 'tries'}")
        return {"ok": True, "outs": [self.rel(kept)], "guide": self.rel(guide_path),
                "verify": check, "next": check["next"], "attempts": tries,
                "added": self.register(subject_id, [kept], job,
                                       extras=[{"seed": used["seed"], "settings": used["settings"]}]),
                "used": [used]}

    def _material_picture(self, doc: dict, name: str) -> Path:
        """The subject's approved seamless tile for one material name.

        A tile run records the material name its step's tiles table gives the piece it made;
        a tile made before that recording falls back to the table: the piece the table names
        `name`, then that piece's newest approved tile."""
        rows = self.stills(doc)
        from depthdriver.studio.backend import ApiError
        named = [r for r in rows if r.get("state") == "approved"
                 and str(r.get("material") or "").lower() == name.lower()]
        if not named:
            piece = None
            for section in (doc.get("sections") or {}).values():
                for row in ((section.get("data") or {}).get("tiles") or []):
                    if isinstance(row, dict) and str(row.get("name") or "").lower() == name.lower():
                        piece = str(row.get("piece") or "")
            if piece:
                named = [r for r in rows if r.get("state") == "approved" and r.get("cmd") == "tile"
                         and str((r.get("args") or {}).get("kind") or "") == piece]
        if not named:
            raise ApiError(409, f"No approved seamless tile for the {name} material yet — "
                                "make one with the tile action and approve it first.",
                           gate="approvals", needed=["tile"], missing=[name], cmd="wang")
        return self.resolve_file(named[0]["path"])

    def _wang(self, job: Job, subject_id: str, args: dict) -> dict:
        """Make a Wang or blob tileset from two approved seamless materials.

        Python builds the mask of every tile in the set; the masked-edit workflow paints one
        tile per mask (the first material everywhere, the second where the mask is white);
        Python then packs the sheet, draws a preview map from the painted tiles, and — for
        the terrain layouts — writes the Godot TileSet next to the sheet. Every tile of a set
        is painted with the one seed, so the second material reads the same way in each tile."""
        import random
        from depthdriver.studio.backend import ApiError

        from PIL import Image

        from depthdriver.comfy.client import ComfyCancelled
        from depthdriver.drivers import run as runner
        from depthdriver.export.godot import tileset
        from depthdriver.imaging import wang
        from depthdriver.imaging.resize import scale_to

        kind = str(args.get("kind") or "wang-corner-16")
        try:
            wang.check_kind(kind)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        first_name = str(args.get("from") or "").strip()
        second_name = str(args.get("to") or "").strip()
        if not first_name or not second_name:
            raise ApiError(400, "name both materials first")
        try:
            size = int(args.get("size") or 128)
        except (TypeError, ValueError):
            raise ApiError(400, "Tile size must be a whole number") from None
        layout = str(args.get("layout") or "sheet")
        exclude = self._exclude_streams(args)
        doc = self._load_for_run(subject_id, exclude)
        step = job.step or ""
        fields = ((doc.get("sections") or {}).get(step) or {}).get("data") or {}
        first = self._material_picture(doc, first_name)
        second = self._material_picture(doc, second_name)
        folder = self.wip() / "gen" / f"{subject_id}-{step}"
        folder.mkdir(parents=True, exist_ok=True)
        tag = f"{subject_id}-{step}-wang-{kind}-{job.id[:6]}"
        seed = random.randint(1, 2**31 - 1)
        tiles: dict[int, Image.Image] = {}
        if kind == "seamless":
            with Image.open(first) as im:
                tiles[0] = scale_to(im.convert("RGBA"), (size, size), "area")
        else:
            mask_dir = folder / f"{tag}-masks"
            mask_dir.mkdir(parents=True, exist_ok=True)
            order = tileset.masks(kind)
            for i, m in enumerate(order):
                job.check_cancel()
                job.emit("stage", f"Tile {i + 1} of {len(order)}: {first_name} into {second_name}",
                         10 + 70 * i // len(order))
                mask_path = mask_dir / f"mask-{i:02d}.png"
                wang.tile_mask(size, kind, m).save(mask_path)
                try:
                    plan = runner.run(self.game, "wang-tile", host=self.host, client=self.comfy_client, dest=folder,
                                      type_id=doc["type"], step=step, subject=subject_id, fields=fields,
                                      images=[first, second], mask=mask_path, seed=seed,
                                      adjust=f"Where the mask is white the material is {second_name}; "
                                             f"everywhere else it is {first_name}.",
                                      store=self.store, exclude_streams=exclude or None,
                                      cancelled=lambda: job.cancel_requested)
                except ComfyCancelled:
                    raise Cancelled() from None
                except ValueError as exc:
                    raise ApiError(400, str(exc)) from None
                for warning in plan.warnings:
                    job.emit("log", warning)
                with Image.open(plan.dest) as im:
                    tile_im = im.convert("RGBA")
                tiles[m] = scale_to(tile_im, (size, size), "area") if tile_im.size != (size, size) else tile_im
        job.check_cancel()
        job.emit("stage", "Packing the sheet", 85)
        # The export module's packaged path packs the sheet and — for the
        # terrain layouts — writes the TileSet beside it; the sheet-only
        # layout asks for the sheet alone. The preview is the studio's own.
        terrain = layout in ("terrain", "both")
        written = tileset.write(kind, tiles, folder, tag, res_folder=f"res://{self.rel(folder)}",
                                first=first_name, second=second_name, with_tres=terrain)
        sheet_path = folder / written["sheet"]
        preview_path = folder / f"{tag}-preview.png"
        wang.preview_tiles(kind, tiles).save(preview_path)
        job.emit("log", f"wang {kind}: {len(tiles)} tile(s) at {size}px from {first_name} and {second_name} (seed {seed})")
        # Every painted tile was sent the same composed request (one seed, one
        # adjust text), so the last tile's plan stands for all of them. The
        # seamless kind sends nothing — Python scales the material itself —
        # so it has no request to record.
        used = []
        if kind != "seamless":
            used = [{"seed": seed, "settings": {"size": size},
                     "prompt": plan.sent.get("prompt", plan.composed.get("prompt")),
                     "negative": plan.sent.get("negative", plan.composed.get("negative")),
                     "workflow": plan.workflow.get("id"),
                     **({"streams_excluded": list(plan.streams_excluded)}
                        if plan.streams_excluded else {})}]
        out: dict = {"ok": True, "kind": kind, "tiles": len(tiles), "columns": tileset.LAYOUT[kind][1],
                     "size": size, "layout": layout, "seed": seed, "used": used,
                     "added": self.register(subject_id, [sheet_path, preview_path], job)}
        if terrain:
            out["tileset"] = self.rel(folder / written["tileset"])
        return out

    def _picked_picture(self, args: dict, what: str):
        """The picked picture, resolved and loaded: the opening the
        picture steps share — refused in plain words when no picture is
        picked (`what` says what the pick is for) or the file is not a
        picture DepthDriver can open. Returns (source path, picture)."""
        from PIL import Image
        from depthdriver.studio.backend import ApiError

        if not args.get("image"):
            raise ApiError(400, f"pick a picture {what} first" if what else "pick a picture first")
        src = self.resolve_file(str(args.get("image")))
        try:
            with Image.open(src) as im:
                picture = im.convert("RGBA")
                picture.load()
        except (OSError, ValueError):
            raise ApiError(400, f"{src.name} is not a picture DepthDriver can open") from None
        return src, picture

    def _frame(self, job: Job, subject_id: str, args: dict) -> dict:
        """Trim empty edges, drop specks and centre the subject on the game canvas."""
        from depthdriver.ops import chains
        from depthdriver.ops.core import Context

        job.emit("stage", "Trimming and centring", 30)
        src, picture = self._picked_picture(args, "to frame")
        doc = self._load(subject_id) if subject_id else None
        used = []
        if args.get("remove_background"):
            picture, entry = self._without_background(job, subject_id, src, picture)
            used.append(entry)
        res = chains.run_chain([{"op": "trim"}, {"op": "despeckle"}, {"op": "fit", "size": "canvas"}],
                               [picture], Context.for_game(self.game, doc["type"] if doc else None))
        out = res.items[0]
        name = Path(str(args.get("out") or "")).name or f"{subject_id or 'frame'}-framed-{job.id[:6]}.png"
        if not name.lower().endswith(".png"):
            name += ".png"
        dest = self.wip() / "gen" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        out.save(dest)
        job.emit("log", f"framed {out.width}x{out.height} from {src.name}")
        job.check_cancel()  # a cancel asked during the work keeps the result unregistered
        return {"ok": True, "out": self.rel(dest), "added": self.register(subject_id, [dest], job),
                **({"used": used} if used else {})}

    def _ingest(self, job: Job, subject_id: str, args: dict) -> dict:
        """Bring art made elsewhere in: slice the stored sheet by its declared
        grid and register the frames on the subject, with provenance — the
        record says the art was brought in and from what file, the way a made
        picture records its workflow and seed. With a clip name the frames land
        in the clip's frame layout (review/<subject>-<clip>/down-NN.png, the
        layout the sheet action packs from) behind one registered sheet;
        without one, every frame registers as its own picture. Either way the
        pictures wait for an OK like anything born here — nothing is approved
        by being brought in."""
        from PIL import Image
        from depthdriver.studio.backend import ApiError

        from depthdriver import ingest as ingest_mod

        if not args.get("source"):
            raise ApiError(400, "upload a sprite sheet or picture first")
        src = self.resolve_file(str(args["source"]))
        try:
            cols, rows = int(args.get("cols") or 1), int(args.get("rows") or 1)
        except (TypeError, ValueError):
            raise ApiError(400, "columns and rows must be whole numbers") from None
        clip = str(args.get("clip") or "").strip()
        if clip and not self._CLIP_NAME.match(clip):
            raise ApiError(400, "clip name is letters, digits, - and _")
        job.emit("stage", f"Slicing {src.name}", 30)
        try:
            with Image.open(src) as im:
                picture = im.convert("RGBA")
                picture.load()
        except (OSError, ValueError):
            raise ApiError(400, f"{src.name} is not a picture DepthDriver can open") from None
        try:
            out = ingest_mod.slice_grid(picture, cols, rows)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        job.check_cancel()
        return self._register_ingested(job, subject_id, src.name, cols, rows, clip, out)

    def _register_ingested(self, job: Job, subject_id: str, filename: str, cols: int, rows: int,
                           clip: str, out: dict) -> dict:
        """Write a sliced sheet's frames where the pipeline keeps them and
        register them on the subject. Shared by the real ingest and its
        practice fake, so both land in exactly the same shape."""
        from depthdriver import ingest as ingest_mod
        from depthdriver.imaging import stack

        frames, cell = out["frames"], out["cell"]
        if out["skipped"]:
            job.emit("log", f"left out {out['skipped']} empty cell(s) at the end of the sheet")
        job.emit("stage", f"Bringing in {len(frames)} frame(s)", 70)
        if clip:
            folder = self.wip() / "review" / f"{subject_id}-{clip}"
            folder.mkdir(parents=True, exist_ok=True)
            for i, frame in enumerate(frames):
                frame.save(folder / f"down-{i:02d}.png")
            sheet, _meta = stack.pack_sheet(frames, cols=cols)
            sheet_path = folder / "down-sheet.png"
            sheet.save(sheet_path)
            job.emit("log", f"ingest: {clip} — {len(frames)} frames of {cell[0]}x{cell[1]}, "
                            f"{ingest_mod.provenance_words(ingest_mod.provenance(filename, cols, rows, None))}")
            job.check_cancel()  # a cancel asked during the work keeps the clip unregistered
            added = self.register(subject_id, [sheet_path], job, {"clip": clip},
                                  extras=[{"ingested": ingest_mod.provenance(filename, cols, rows, None)}])
            return {"ok": True, "clip": clip, "frames": len(frames), "source": filename, "added": added}
        folder = self.wip() / "gen" / f"{subject_id}-ingest-{job.id[:6]}"
        folder.mkdir(parents=True, exist_ok=True)
        paths = []
        for i, frame in enumerate(frames):
            path = folder / f"frame-{i:02d}.png"
            frame.save(path)
            paths.append(path)
        job.emit("log", f"ingest: {len(frames)} picture(s) of {cell[0]}x{cell[1]} "
                        f"brought in from {filename}")
        job.check_cancel()  # a cancel asked during the work keeps the frames unregistered
        prov = [ingest_mod.provenance(filename, cols, rows, i if len(frames) > 1 else None)
                for i in range(len(frames))]
        added = self.register(subject_id, paths, job, extras=[{"ingested": p} for p in prov])
        return {"ok": True, "frames": len(frames), "source": filename, "added": added}

    def _pixel(self, job: Job, subject_id: str, args: dict) -> dict:
        """Shrink a picture to the game canvas and keep its colours clean (the pixel finish)."""
        from PIL import Image

        from depthdriver.drivers import finish
        from depthdriver.studio.backend import ApiError

        job.emit("stage", "Shrinking to game size", 30)
        src = self.resolve_file(str(args.get("image") or ""))
        doc = self._load(subject_id) if subject_id else None
        palette = (self.game.style_for(doc["type"]).get("palette") if doc else None) or None
        size = pixel_size(self.game, args)
        method = str(args.get("method") or "nearest")
        if method != "nearest":
            raise ApiError(400, f"the pixel finish shrinks by nearest neighbour, not {method}")
        out = finish.pixel(Image.open(src), size, palette=palette)
        dest = self.wip() / "gen" / f"{subject_id or 'pixel'}-pixel-{job.id[:6]}.png"
        dest.parent.mkdir(parents=True, exist_ok=True)
        out.save(dest)
        job.emit("log", f"pixel art {out.width}x{out.height} from {src.name}")
        job.check_cancel()  # a cancel asked during the work keeps the result unregistered
        return {"ok": True, "out": self.rel(dest), "added": self.register(subject_id, [dest], job)}

    def _palette_snap(self, job: Job, subject_id: str, args: dict) -> dict:
        """Repaint a picture with the style lock's palette (the pack's palette step)."""
        from PIL import Image
        from depthdriver.studio.backend import ApiError

        from depthdriver.imaging import palette as pal

        job.emit("stage", "Snapping to the palette", 30)
        if not args.get("image"):
            raise ApiError(400, "pick a picture to snap first")
        src = self.resolve_file(str(args.get("image")))
        doc = self._load(subject_id) if subject_id else None
        spec = (self.game.style_for(doc["type"]).get("palette") if doc else None) or None
        if not spec:
            raise ApiError(400, "no palette to snap to — set one in the style lock first")
        try:
            with Image.open(src) as im:
                picture = im.convert("RGBA")
                picture.load()
        except (OSError, ValueError):
            raise ApiError(400, f"{src.name} is not a picture DepthDriver can open") from None
        try:
            cols = pal.load_palette(spec)
            out = pal.snap(picture, cols)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        name = Path(str(args.get("out") or "")).name or f"{subject_id or 'palette'}-snap-{job.id[:6]}.png"
        if not name.lower().endswith(".png"):
            name += ".png"
        dest = self.wip() / "gen" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        out.save(dest)
        job.emit("log", f"snapped to {len(cols)} colours from {src.name}")
        job.check_cancel()  # a cancel asked during the work keeps the result unregistered
        return {"ok": True, "out": self.rel(dest), "added": self.register(subject_id, [dest], job)}

    def _normal_map(self, job: Job, subject_id: str, args: dict) -> dict:
        """Make a normal map from a picture itself: silhouette pillow plus shading relief."""
        from depthdriver.imaging import normal
        from depthdriver.studio.backend import ApiError

        job.emit("stage", "Making the normal map", 30)
        src, picture = self._picked_picture(args, "to make a normal map from")
        try:
            strength = float(args.get("strength") or 2.0)
        except (TypeError, ValueError):
            raise ApiError(400, "Strength must be a number") from None
        try:
            out = normal.normal_map(picture, strength=strength)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        name = Path(str(args.get("out") or "")).name or f"{subject_id or 'normal'}-normal-{job.id[:6]}.png"
        if not name.lower().endswith(".png"):
            name += ".png"
        dest = self.wip() / "gen" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        out.save(dest)
        job.emit("log", f"normal map {out.width}x{out.height} from {src.name}")
        job.check_cancel()  # a cancel asked during the work keeps the result unregistered
        return {"ok": True, "out": self.rel(dest), "added": self.register(subject_id, [dest], job)}

    def _material_maps(self, job: Job, subject_id: str, args: dict) -> dict:
        """Make the normal map's companions from a picture itself — height, roughness
        and emissive maps — plus a lit preview of the sprite under a few point
        lights, so the set can be judged the way an engine's 2D lights will use
        it. Every picture of the set is registered with its map role."""
        from depthdriver.imaging import imgio, material
        from depthdriver.studio.backend import ApiError

        job.emit("stage", "Making the material maps", 30)
        src, picture = self._picked_picture(args, "to make material maps from")

        def number(key, default, words):
            try:
                return float(args.get(key) or default)
            except (TypeError, ValueError):
                raise ApiError(400, f"{words} must be a number") from None

        color = None
        if args.get("emissive_color"):
            try:
                color = imgio.parse_color(args["emissive_color"])
            except ValueError:
                raise ApiError(400, f"{args['emissive_color']} is not a colour — "
                                    "write it as #rrggbb or r,g,b") from None
        kw = {"base": number("base", 0.85, "Base roughness"),
              "gloss": number("gloss", 1.0, "Gloss"),
              "emissive_color": color,
              "emissive_strength": number("emissive_strength", 1.0, "Emissive strength")}
        try:
            maps = material.material_maps(picture, **kw)
            maps["lit"] = material.lit_preview(picture, strength=number("strength", 2.0, "Strength"), **kw)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        gen = self.wip() / "gen"
        gen.mkdir(parents=True, exist_ok=True)
        paths, extras = [], []
        for role in ("height", "roughness", "emissive", "lit"):
            dest = gen / f"{subject_id or 'material'}-{role}-{job.id[:6]}.png"
            maps[role].save(dest)
            paths.append(dest)
            extras.append({"map": role})
        job.emit("log", f"material maps {picture.width}x{picture.height} from {src.name}: "
                        "height, roughness, emissive and a lit preview")
        job.check_cancel()  # a cancel asked during the work keeps the results unregistered
        added = self.register(subject_id, paths, job, extras=extras)
        return {"ok": True, "out": self.rel(paths[-1]), "added": added}

    def _unfake(self, job: Job, subject_id: str, args: dict) -> dict:
        """Recover the real pixel grid of a fake pixel-art picture and rebuild it at its native size."""
        from depthdriver.imaging import gridfix
        from depthdriver.studio.backend import ApiError

        job.emit("stage", "Recovering the real pixel grid", 30)
        src, picture = self._picked_picture(args, "to recover the pixel grid of")
        try:
            out, info = gridfix.recover(picture)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        name = Path(str(args.get("out") or "")).name or f"{subject_id or 'unfake'}-unfake-{job.id[:6]}.png"
        if not name.lower().endswith(".png"):
            name += ".png"
        dest = self.wip() / "gen" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        out.save(dest)
        job.emit("log", f"recovered a {info['cols']}x{info['rows']} grid from {src.name} "
                        f"({info['decided']}; confidence {info['confidence']})")
        return {"ok": True, "out": self.rel(dest), "added": self.register(subject_id, [dest], job),
                "grid": {k: info[k] for k in ("cols", "rows", "step_x", "step_y", "decided", "confidence")}}

    def _finish_picture(self, job: Job, subject_id: str, args: dict, stage: str, suffix: str, transform) -> tuple[dict, object]:
        """Shared shape of the flat-finish steps: load the picked picture, transform it
        deterministically, save and register the result. `transform` returns
        (picture, facts dict); the facts ride along in the job result."""
        job.emit("stage", stage, 30)
        from depthdriver.studio.backend import ApiError
        src, picture = self._picked_picture(args, "")
        try:
            out, facts = transform(picture, args)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        name = Path(str(args.get("out") or "")).name or f"{subject_id or suffix}-{suffix}-{job.id[:6]}.png"
        if not name.lower().endswith(".png"):
            name += ".png"
        dest = self.wip() / "gen" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        out.save(dest)
        return {"ok": True, "out": self.rel(dest), "added": self.register(subject_id, [dest], job)}, facts

    def _majority_vote(self, job: Job, subject_id: str, args: dict) -> dict:
        """Shrink flat art by majority vote: no blended colours, ever."""
        from depthdriver.imaging import flatfinish
        from depthdriver.studio.backend import ApiError

        def go(picture, a):
            to = a.get("to")
            try:
                to = int(to) if to not in (None, "") else None
            except (TypeError, ValueError):
                raise ApiError(400, "Cells across must be a whole number") from None
            block = a.get("block") or flatfinish.DEFAULT_BLOCK
            try:
                block = int(block)
            except (TypeError, ValueError):
                raise ApiError(400, "Block must be a whole number") from None
            out = flatfinish.majority_downscale(picture, to=to, block=block)
            return out, {"size": list(out.size)}

        result, facts = self._finish_picture(job, subject_id, args, "Downscaling by majority vote", "majority", go)
        job.emit("log", f"majority vote: {facts['size'][0]}x{facts['size'][1]} cells")
        return {**result, **facts}

    def _lone_cleanup(self, job: Job, subject_id: str, args: dict) -> dict:
        """Repaint lone pixels, sparing the high-contrast ones in worked
        spots; a lone pixel interrupting a flat field is repainted
        whatever its contrast."""
        from depthdriver.imaging import flatfinish
        from depthdriver.studio.backend import ApiError

        def go(picture, a):
            try:
                spare = float(a.get("spare_contrast") or 90.0)
            except (TypeError, ValueError):
                raise ApiError(400, "Spare contrast must be a number") from None
            out, n = flatfinish.clean_lone_pixels(picture, spare_contrast=spare)
            return out, {"cleaned": n}

        result, facts = self._finish_picture(job, subject_id, args, "Cleaning lone pixels", "lone", go)
        job.emit("log", f"cleaned {facts['cleaned']} lone pixel(s)")
        return {**result, **facts}

    def _outline(self, job: Job, subject_id: str, args: dict) -> dict:
        """Repaint the silhouette edge with the picture's own derived outline colour."""
        from depthdriver.imaging import flatfinish

        def go(picture, a):
            return flatfinish.apply_outline(picture)

        result, facts = self._finish_picture(job, subject_id, args, "Adding the derived outline", "outline", go)
        job.emit("log", f"outline {facts['outline']} on {facts['pixels']} pixel(s)")
        return {**result, **facts}

    def _shade_steps(self, job: Job, subject_id: str, args: dict) -> dict:
        """Emit the per-colour darker/lighter shade steps and the lighter (hit-flash) picture."""
        from depthdriver.imaging import flatfinish
        from depthdriver.studio.backend import ApiError

        def go(picture, a):
            try:
                amount = float(a.get("amount") or 0.25)
            except (TypeError, ValueError):
                raise ApiError(400, "Amount must be a number") from None
            steps = flatfinish.shade_steps(picture, amount=amount)
            return flatfinish.shade_picture(picture, amount=amount, which="lighter"), {"shades": steps}

        result, facts = self._finish_picture(job, subject_id, args, "Making the shade steps", "shades", go)
        job.emit("log", f"shade steps for {len(facts['shades'])} colour(s)")
        return {**result, **facts}

    def _measure_gates(self, subject_id: str | None, step: str) -> dict | None:
        """The subject's proportion measures, as `drivers/proportion.gates_for` reads them.

        The step's own section data lists them first; the step's recipe lists them otherwise.
        Section data written by the form lists the picked measure names, with their allowed
        ranges in the sibling `bands` group; authored rows ({id, view, min, max}) pass as-is.
        None when the subject lists no measures anywhere — measuring needs bounds to check against.
        A measures list that names an unknown measure or a missing bound is refused in plain words.
        """
        from depthdriver.drivers import proportion
        from depthdriver.studio.backend import ApiError

        spec = None
        if subject_id:
            doc = self._load(subject_id)
            fields = ((doc.get("sections") or {}).get(step) or {}).get("data") or {}
            if isinstance(fields.get("measures"), list):
                spec = {"measures": fields["measures"]}
                if isinstance(fields.get("deltas"), dict):
                    spec["deltas"] = fields["deltas"]
                if isinstance(fields.get("bands"), dict):
                    spec["bands"] = fields["bands"]
            else:
                recipe = self.game.recipe(doc["type"], step) or {}
                if isinstance(recipe.get("measures"), list):
                    spec = {"measures": recipe["measures"]}
                    if isinstance(recipe.get("deltas"), dict):
                        spec["deltas"] = recipe["deltas"]
                    if isinstance(recipe.get("bands"), dict):
                        spec["bands"] = recipe["bands"]
        if spec is None:
            return None
        try:
            return proportion.gates_for(spec)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None

    def _mesh(self, job: Job, subject_id: str | None, args: dict) -> dict:
        """Check the 3D model is one clean piece of the right height, then its proportions
        when the subject lists measures. A check makes no file, so nothing is registered."""
        from depthdriver.drivers import mesh as mesh_driver
        from depthdriver.studio.backend import ApiError

        job.emit("stage", "Checking the 3D model", 30)
        if not args.get("glb"):
            raise ApiError(400, "pick a mesh to check first")
        src = self.resolve_file(str(args.get("glb")))
        gates = self._measure_gates(subject_id, job.step or "") if subject_id else None
        try:
            report = mesh_driver.judge(src, gates)
        except (OSError, ValueError) as exc:
            raise ApiError(400, str(exc)) from None
        job.emit("log", f"mesh {src.name}: {'one clean piece' if report['ok'] else report.get('reason', 'failed')}")
        job.check_cancel()  # a check adopts nothing, but a cancel asked during it still ends the job cancelled
        return {"ok": report["ok"], "glb": self.rel(src), "verts": report.get("verts"), "share": report.get("share"),
                "pieces": report.get("pieces"), "reason": report.get("reason", ""),
                "proportion": report.get("proportion", "")}

    def _proportion(self, job: Job, subject_id: str, args: dict) -> dict:
        """Measure a picture or a mesh against the subject's allowed ranges. A check makes no file."""
        from depthdriver.drivers import proportion
        from depthdriver.studio.backend import ApiError

        job.emit("stage", "Measuring proportions", 30)
        gates = self._measure_gates(subject_id, job.step or "")
        if gates is None:
            raise ApiError(400, "this subject lists no measures yet — add them to the step first")
        view = None
        if args.get("role"):
            spec = (self.game.checks.get("roles") or {}).get(str(args["role"]))
            if spec is None:
                raise ApiError(400, f"unknown checklist role {args['role']}")
            view = proportion.still_view(spec)
        try:
            if args.get("glb"):
                src = self.resolve_file(str(args["glb"]))
                measure = proportion.check_glb(src, gates)
                job.check_cancel()  # a check adopts nothing, but a cancel still ends the job cancelled
                return {"ok": measure["ok"], "target": self.rel(src), "reason": measure["reason"],
                        "failed": measure["failed"]}
            src = self.resolve_file(str(args["image"]))
            measure = proportion.measure_image(src, gates, view=view)
            measure = proportion.with_reference(self.wip(), subject_id, measure, gates["deltas"], gates=gates)
        except (OSError, ValueError) as exc:
            raise ApiError(400, str(exc)) from None
        job.emit("log", f"proportions {src.name}: {measure['reason']}")
        job.check_cancel()  # a check adopts nothing, but a cancel still ends the job cancelled
        return {"ok": measure["ok"], "target": self.rel(src), "view": measure["view"], "reason": measure["reason"],
                "failed": measure["failed"], "head_ratio": measure["head_ratio"], "thigh_ratio": measure["thigh_ratio"],
                "calf_ratio": measure["calf_ratio"], "aspect_ratio": measure["aspect_ratio"]}
