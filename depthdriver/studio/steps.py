"""The steps surface's backend family, split out of studio/backend.py
(#680): one subject's chain of steps — their states and the pictures
the chain holds after each one, the gate that lets a step change only
when every earlier step is Done, the finish / reopen / autotune marks,
the per-step prompt and setting overrides, the words and the resolved
plan a run will use, the chain compiled into one workflow, and the
checks a job must pass before it runs — plus the subject-record
helpers that sat inside the same banner span (creating a record,
saving one of its sections, links, and the hard / soft flags).

The methods live on StepsMixin and Backend composes it, so the routes
and the practice backend meet exactly where they always did. ApiError,
NotWired, UI_KEY and the shared-paths helper are imported inside the
methods that use them, the way studio/hardware.py does it: backend
imports this module at its top level, so a module-level import back
would be a cycle — and the shared-paths helper stays read through the
backend module, where the studio's tests patch it. The family's other
names come from their true homes — the core flow, catalog and chain
modules, the store's `now`, the data layer's linked flags, the run's
reference assembly and the ComfyUI workflow tools. The setting-key lists are derived from the catalog here, the
way drivers/run.py derives its own; backend keeps its copies for its
info payload, and the catalog is the one source both read.
finish_message, the finish-blocker words, moves with the family:
nothing outside this span read it.
"""

from __future__ import annotations

import json

from depthdriver.comfy import workflows as comfy_workflows
from depthdriver import shipcatalog as catalog
from depthdriver import chain
from depthdriver import flow
from depthdriver.grammar import now
from depthdriver.data import check_value, linked_flags
from depthdriver.studio.run_refs import run_refs

# Catalog workflow kinds that do not hand a picture to the next step.
# The values are chain cables (core/chain.py): mesh and refine make a
# 3D model, video makes a clip, audio makes a sound.
_NON_PICTURE_KIND = {"mesh": "mesh", "refine": "mesh", "video": "clip", "audio": "sound"}

# The setting keys a step's saved overrides may carry, and which of them
# are floats — derived from the catalog, the one source (backend.py and
# drivers/run.py derive the same lists the same way).
SETTING_KEYS = catalog.setting_keys()
FLOAT_SETTING_KEYS = frozenset(f["name"] for f in catalog.adjust_fields() if f.get("float"))


def finish_message(row: dict) -> str:
    lack = ", ".join(row.get("finish_missing") or [])
    word = row.get("media_word") or "pictures"
    return {
        "pending": f"Some {word} on {row['label']} still need your OK.",
        "rejected": f"Regenerate or hide the rejected {word} first.",
        "fields": f"Fill in: {lack}.",
        "empty": "Fill something in first.",
        "no_approved": "Approve at least one picture first.",
        "no_mesh": "Approve the 3D model first.",
        "no_measures_read": "Take the sprite measures read first (dd data body-read).",
        "stale_measures_read": "The sprite measures read is stale — take it again (dd data body-read).",
        "no_clips": f"Approve an animation for: {lack}.",
        "no_panels": f"Approve a picture for: {lack}.",
        "no_panel_clips": f"Approve a clip for the panel(s): {lack}.",
        "no_slot_place": f"Fill in the slot placement (slot x and slot y) for: {lack}.",
        "no_slot_layers": f"Approve the behind picture and the mask for the slot panel: {lack}.",
        "no_views": f"Approve a picture for the view(s): {lack}.",
    }.get(row.get("finish_blocker") or "", "Not ready yet.")

def _stamp_actor(mark: dict, key: str, name: str | None) -> None:
    """Record who acted on a step mark, under `key` (#1946): the
    standing name when one stands, and no key at all when none does —
    the marks' own convention (host.who: "None when it is unset, so
    marks omit `by`"), so an unnamed act never inherits an earlier
    actor's name, and a mark with no key reads as approver unknown,
    never as a guessed name."""
    if name:
        mark[key] = name
    else:
        mark.pop(key, None)


class StepsMixin:
    """The steps surface of the studio backend, held as a mixin so
    backend.py stays the one façade (Backend, ApiError, NotWired) while
    this surface's methods live in their own module, unchanged."""

    def step_states(self, doc: dict, stills: list[dict] | None = None, busy: dict | None = None) -> list[dict]:
        from depthdriver.core import pictures as picreg
        from depthdriver.studio.backend import UI_KEY
        rows = flow.states(self.game, doc, self.stills(doc) if stills is None else stills, busy,
                           pictures=picreg)
        hidden = self.hidden_actions()
        for row in rows:
            # Use gating (issue #1780): a hidden action is absent from
            # the step's actions, so it is offered nowhere and its
            # readiness is never spoken for.
            row["actions"] = self.offered_actions(row, hidden, doc["type"])
            row["not_ready"] = [a for a in row["actions"] if not flow.available(self.game, a, doc["type"], row["id"], self.simulated)[0]]
            row["finish_message"] = finish_message(row) if row.get("finish_blocker") else None
        if (doc.get(UI_KEY) or {}).get("preview"):
            # S9 previews: the picture the chain holds after each step — the newest
            # picture recorded on the step, or the one carried forward from before
            # it (a switched-off step passes its picture through unchanged).
            by_step: dict[str, list[dict]] = {}
            for s in (self.stills(doc) if stills is None else stills):
                if s.get("state") != "hidden" and s.get("kind", "still") == "still" and s.get("path"):
                    by_step.setdefault(s.get("step") or "", []).append(s)
            current: str | None = None
            for row in rows:
                mine = by_step.get(row["id"]) or []
                if mine:
                    current = mine[-1]["path"]
                row["preview"] = current
        return rows

    def _step_row(self, doc: dict, step: str) -> dict:
        from depthdriver.studio.backend import ApiError
        row = next((s for s in self.step_states(doc) if s["id"] == step), None)
        if row is None:
            raise ApiError(404, f"no step {step} on a {doc['type']}")
        return row

    def require_open(self, doc: dict, step: str) -> dict:
        """A step can change only when every earlier step is Done and it is not Done itself."""
        from depthdriver.studio.backend import ApiError
        row = self._step_row(doc, step)
        if row.get("bypassed"):
            raise ApiError(409, f"{row['label']} is switched off on this subject.", gate="bypassed", step=step)
        if not row["available"]:
            raise ApiError(409, f"Finish {row['blocked_by_label']} first.", gate="steps", step=step, blocked_by=row["blocked_by"])
        if row["status"] == "done":
            raise ApiError(409, f"{row['label']} is approved. Reopen it to change it.", gate="locked", step=step)
        return row

    def require_unlocked(self, doc: dict, step: str) -> dict:
        """The set gate (DD #2873): a step's fields may be set unless the
        step is switched off or already approved. The availability half
        of `require_open` is the walk's law, not the writer's — a field
        set may land ahead of the walk (the agent surface's standing
        use), an approved step's may not."""
        from depthdriver.studio.backend import ApiError
        row = self._step_row(doc, step)
        if row.get("bypassed"):
            raise ApiError(409, f"{row['label']} is switched off on this subject.", gate="bypassed", step=step)
        if row["status"] == "done":
            raise ApiError(409, f"{row['label']} is approved. Reopen it to change it.", gate="locked", step=step)
        return row

    def set_step(self, subject_id: str, step: str, body: dict, by: str | None = None) -> dict:
        from depthdriver.studio.backend import ApiError, who
        doc = self._load(subject_id)
        action = body.get("action")
        row = self._step_row(doc, step)
        mark = self._ui(doc)["steps"].setdefault(step, {})
        if action == "finish":
            if step == "export":
                raise ApiError(400, "Send to the project finishes this step.")
            self.require_open(doc, step)
            if row["finish_blocker"]:
                raise ApiError(409, finish_message(row), gate="finish", reason=row["finish_blocker"], missing=row["finish_missing"], step=step)
            mark["done_at"] = now()
            _stamp_actor(mark, "done_by", by or who())
            mark.pop("reopened_at", None)
            mark.pop("reopened_by", None)
        elif action == "autotune":
            mark["autotune"] = bool(body.get("on"))
        elif action == "reopen":
            if row["status"] != "done":
                raise ApiError(400, f"{row['label']} is not approved.")
            if not row["available"]:
                raise ApiError(409, f"Finish {row['blocked_by_label']} first.", gate="steps", step=step, blocked_by=row["blocked_by"])
            mark.pop("done_at", None)
            mark.pop("done_by", None)
            mark["reopened_at"] = now()
            _stamp_actor(mark, "reopened_by", by or who())
        else:
            raise ApiError(400, "action is finish, reopen or autotune")
        self.store.save(doc, propagate=False)
        return {"steps": self.step_states(doc)}

    def set_overrides(self, subject_id: str, body: dict) -> dict:
        from depthdriver.studio.backend import ApiError
        doc = self._load(subject_id)
        step = str(body.get("step") or "")
        row = self._step_row(doc, step)
        if not set(row.get("actions") or []) & flow.prompt_actions():
            raise ApiError(400, f"{row['label']} has no prompt settings.")
        self.require_open(doc, step)
        ui = self._ui(doc)
        if body.get("reset"):
            ui["overrides"].pop(step, None)
        else:
            entry: dict = {}
            for key in ("prompt", "negative"):
                value = body.get(key)
                if isinstance(value, str) and value.strip():
                    entry[key] = value.strip()
            settings = body.get("settings") or {}
            if not isinstance(settings, dict):
                raise ApiError(400, "settings must be an object")
            clean = {}
            for key in SETTING_KEYS:
                value = settings.get(key)
                if value in (None, ""):
                    continue
                try:
                    clean[key] = float(value) if key in FLOAT_SETTING_KEYS else int(value)
                except (TypeError, ValueError):
                    raise ApiError(400, f"{key} must be a number") from None
            if clean:
                entry["settings"] = clean
            if entry:
                entry["at"] = now()
                ui["overrides"][step] = entry
            else:
                ui["overrides"].pop(step, None)
        self.store.save(doc, propagate=False)
        return {"overrides": ui["overrides"]}

    def overrides_for(self, subject_id: str, step: str) -> dict:
        from depthdriver.studio.backend import UI_KEY
        return ((self._load(subject_id).get(UI_KEY) or {}).get("overrides") or {}).get(step) or {}

    def run_words(self, subject_id: str, step: str, args: dict) -> tuple[str | None, str | None, bool]:
        """The words a run will use: (prompt, negative, for_this_run).

        A job may carry its own words — the run form's "For this run only"
        scope (§7.4): each of the job's prompt/negative wins over the step's
        saved adjustment for this run alone, the resolution guide-redraw's
        per-facing words first used (its job's prompt was once silently
        dropped for the composed words — issue #289). The step's saved
        adjustments are only read here, never written: a per-run change
        leaves them exactly as they were, so the next run speaks with the
        step's words again. `for_this_run` says either word came from the
        job, so the run's record can say the words were adjusted for this
        run."""
        over = self.overrides_for(subject_id, step)
        prompt = str(args.get("prompt") or "").strip() or (over.get("prompt") or None)
        negative = str(args.get("negative") or "").strip() or (over.get("negative") or None)
        own = bool(str(args.get("prompt") or "").strip() or str(args.get("negative") or "").strip())
        return prompt, negative, own

    def run_plan(self, subject_id: str, step: str, cmd: str,
                 pick: list[str] | None = None, drop: list[str] | None = None,
                 working: int = 0) -> dict:
        """The resolved run record for the pre-flight card (design §7.4): the
        setup a run of this action on this step would actually use — the
        workflow the driver's own choose() picks (a recipe may name its own
        model, which the registry alone cannot know) and the size the recipe
        declares, with the step's saved settings overriding per side. A pure
        read: nothing is queued and nothing is written. When no workflow can
        be chosen (not set up yet, no pick for the kind), the plan is null
        and the card falls back to the registry's words.

        The plan also carries the run's reference assembly (issue #766):
        what a run would be fed from the subject's pool and the style lock,
        and who chose each ref — computed by the same `assemble_refs` the
        driver's plan() runs, over the pick and drop the card sends, so the
        card cannot promise what the run will not do. `working` is how many
        of the workflow's picture slots the run's own pictures take (a
        variant's source picture is one); the assembly's room is what is
        left. A pick the assembly refuses is carried as the refs' `error`,
        in the assembly's own plain words, for the card to show — and so
        is a workflow whose file cannot be read, which is a different
        thing from a workflow that takes no references at all."""
        from depthdriver.drivers import run as runner

        doc = self._load(subject_id)
        kind = (self.commands.get(cmd) or {}).get("workflow_kind")
        if not kind:
            return {"plan": None}
        recipe = self.game.recipe(doc["type"], step) or {}
        try:
            w = runner.choose(self.game, kind, recipe_model=recipe.get("model"),
                              recipe_override=bool(recipe.get("model_override")), host=self.host)
            size = runner.recipe_size(recipe)
        except Exception:
            return {"plan": None}
        settings = self.overrides_for(subject_id, step).get("settings") or {}
        width = settings.get("width") or (size[0] if size else None)
        height = settings.get("height") or (size[1] if size else None)
        plan = {"setup": w["label"], "model": (w.get("models") or {}).get("plain", ""),
                "workflow": w["id"], "width": width, "height": height,
                "refs": run_refs(self, doc, step, w, pick or [], drop or [], working)}
        return {"plan": plan}

    def compile_chain(self, subject_id: str) -> dict:
        """S2's other half: the subject's chain as ONE ComfyUI workflow.

        The steps stay separate saved workflows, run in sequence; this splices
        the same files into a single workflow for the subject, each generative
        step's saved picture feeding the next. A step that makes a 3D model,
        a clip or a sound cannot pass that on inside the one graph, so the
        compile refuses and that step stays a separate run. Steps whose work is a
        DepthDriver operation (pixelate, palette-snap, framing) cannot splice —
        they stay operations between the generative steps and are named in the
        result, as are steps whose workflow is not saved yet. The combined
        file lands in the work-in-progress folder; practice mode does the same
        file work and runs nothing.
        """
        from depthdriver.studio.backend import ApiError, shared
        doc = self._load(subject_id)
        rows = flow.plan(self.game, doc["type"], (doc.get("chain") or {}).get("edits"))
        parts: list[tuple[str, dict]] = []
        cables: list[str | None] = []
        spliced: list[dict] = []
        ops: list[dict] = []
        missing: list[dict] = []
        for row in rows:
            if row["id"] in ("start", "export") or row["bypassed"]:
                continue
            kind = next((catalog.actions()[a].get("workflow_kind") for a in row["actions"]
                         if catalog.actions()[a].get("workflow_kind")), None)
            if kind is None:
                if row["actions"]:
                    ops.append({"step": row["id"], "label": row["label"]})
                continue
            wid = self.setup_for(kind)
            w = catalog.workflow(wid) if wid else None
            if w is None or not w.get("file") or not (shared("workflows") / w["file"]).is_file():
                missing.append({"step": row["id"], "label": row["label"],
                                "setup": (w or {}).get("label") or wid or kind})
                continue
            try:
                ui = comfy_workflows.load(shared("workflows") / w["file"])
            except comfy_workflows.WorkflowError as exc:
                raise ApiError(400, str(exc)) from None
            parts.append((row["id"], ui))
            cables.append(_NON_PICTURE_KIND.get(w.get("kind") or ""))
            spliced.append({"step": row["id"], "label": row["label"], "setup": w["label"]})
        if not parts:
            raise ApiError(400, "Nothing to put together yet: no step of this chain has a saved workflow. "
                                "The steps still run one by one.")
        try:
            combined = comfy_workflows.splice(parts, cables=cables)
        except comfy_workflows.WorkflowError as exc:
            raise ApiError(400, str(exc)) from None
        folder = self.wip() / "compiled"
        folder.mkdir(parents=True, exist_ok=True)
        out = folder / f"{subject_id}.json"
        out.write_text(json.dumps(combined, indent=2) + "\n", encoding="utf-8")
        return {"file": self.rel(out), "steps": spliced, "ops": ops, "missing": missing,
                "simulated": self.simulated}

    def check_overrides(self, cmd: str, subject_id: str, step: str) -> dict:
        return self.overrides_for(subject_id, step) if cmd in flow.prompt_actions() else {}

    def check_step_job(self, cmd: str, subject_id: str, step: str | None, args: dict | None = None) -> str:
        from depthdriver.studio.backend import ApiError, NotWired
        doc = self._load(subject_id)
        step = step or ("export" if cmd == "export" else "")
        if not step:
            raise ApiError(400, "step is required")
        row = self.require_open(doc, step)
        if cmd not in row["actions"]:
            why = self.hidden_actions().get(cmd)
            planned = next((r for r in flow.plan(self.game, doc["type"], (doc.get("chain") or {}).get("edits"))
                            if r["id"] == step), {}) if why else {}
            if why and cmd in (planned.get("actions") or []):
                raise ApiError(400, f"{cmd} is hidden on {row['label']}: {why}")
            raise ApiError(400, f"{cmd} is not an action on {row['label']}")
        ok, seam = flow.available(self.game, cmd, doc["type"], step, self.simulated)
        if not ok:
            raise NotWired(seam or cmd, f"{flow.action_labels()[cmd]} on {row['label']} is not set up yet.")
        if cmd == "body":
            self._require_body_pictures(subject_id, args or {})
        if not self.simulated and cmd != "export":
            block = self._cable_block(doc, step, cmd, args or {})
            if block:
                raise ApiError(400, block)
        return step

    def step_args(self, subject_id: str, step: str, args: dict) -> dict:
        """A job's settings on a step: the step's own settings under the job's (#1896).

        The step's effective params — the plan row's, after links — are the
        base; the job's explicit args win, so a value typed for one run
        overrides the step's saved setting for that run only (the Author's
        ruling, 2026-12-13). A step carrying no settings hands the args
        back untouched."""
        doc = self._load(subject_id)
        rows = flow.plan(self.game, doc["type"], (doc.get("chain") or {}).get("edits"))
        row = next((r for r in rows if r["id"] == step), None)
        params = (row or {}).get("params") or {}
        if not params:
            return args
        return {**params, **args}

    def _cable_block(self, doc: dict, step: str, cmd: str, args: dict, stills: list[dict] | None = None) -> str | None:
        """Why one action cannot run on one step (S4): what it takes is nowhere to be found —
        not in the job's own fields, not in the subject's approved pictures and models, and not
        in the reference picture. Practice mode never blocks: its jobs are made up. None when it can run."""
        takes = chain.takes_of(cmd)
        if not takes:
            return None
        if cmd == "animate" and not args.get("mannequin") and self.sprite_subject(doc):
            takes = ["picture"]
        have: set[str] = set()
        spec = catalog.actions()[cmd]
        for fd in spec.get("fields") or []:
            kind = {"still": "picture", "glb": "mesh", "clip": "clip"}.get(fd.get("kind") or "")
            if kind and (args.get(fd["name"]) not in (None, "", [], {})):
                have.add(kind)
        for s in self.stills(doc) if stills is None else stills:
            if s.get("state") == "approved" and s.get("kind") in ("still", "mesh", "clip"):
                have.add({"still": "picture", "mesh": "mesh", "clip": "clip"}[s["kind"]])
        if (doc.get("studio") or {}).get("reference"):
            have.add("picture")
        if any(t in have for t in takes):
            return None
        need = " or ".join(chain.CABLE_WORDS[t] for t in takes)
        text = f"{spec['label']} needs {need}, but this subject has none yet."
        have_words = ", ".join(chain.CABLE_WORDS[t] for t in ("picture", "mesh", "clip", "sound") if t in have)
        if have_words:
            text += f" What it has so far: {have_words}."
        return text

    def create(self, body: dict) -> dict:
        from depthdriver.studio.backend import ApiError
        try:
            return self.store.create(str(body.get("type") or ""), str(body.get("name") or ""), body.get("id") or None, body.get("template") or None)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None

    def save_section(self, subject_id: str, section: str, body: dict) -> dict:
        from depthdriver.studio.backend import ApiError
        doc = self._load(subject_id)
        if section not in doc["sections"]:
            raise ApiError(404, f"no section {section}")
        self.require_open(doc, section)
        data = body.get("data")
        if not isinstance(data, dict):
            raise ApiError(400, "data must be an object")
        # The field law the data writer carries (DD #2872): where the step
        # declares fields, every key the write carries is one of them and
        # every value fits it — the same `check_value` discipline, so no
        # route's section write skips either half of the rule set.
        fields = {}
        if section in self.game.steps(doc["type"]):
            fields = {f["key"]: f for f in
                      self.game.step_spec(doc["type"], section).get("fields") or []
                      if f.get("key")}
        for key, value in data.items():
            field = fields.get(key)
            if field is None:
                if fields:
                    raise ApiError(400, f"{doc['type']} step {section} has no field {key!r}")
                continue
            try:
                check_value(field, value, f"{section}.{key}")
            except ValueError as exc:
                raise ApiError(400, str(exc)) from None
        doc["sections"][section]["data"] = data
        self._ui(doc).setdefault("edited", {})[section] = now()
        if section == "details" and body.get("name") is not None:
            if not str(body["name"]).strip():
                raise ApiError(400, "name is required")
            doc["name"] = str(body["name"]).strip()
        return self._save(doc)

    def _save(self, doc: dict) -> dict:
        from depthdriver.studio.backend import ApiError
        try:
            saved = self.store.save(doc)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        # The save raised its flags under the record's standing signature
        # (the store's `_flag_linked` rule), so the answer marks the
        # editor's own flags with that same name (issue #1919).
        return {"subject": saved,
                "flagged": linked_flags(self.store, saved["id"], by=saved.get("updated_by"))}

    def link(self, subject_id: str, body: dict) -> dict:
        """The Studio's typed link operation (DD #2872): the data layer's
        link writer is its body, so a link written here runs under the
        declared relation — its types, its `max`, its props — the one
        rule set every route writes under. `to` is a subject id or a
        `type/id`; the body's typed fields (props, about, phase, the
        kind flags, participation) pass through as stated."""
        from depthdriver import data as data_mod
        from depthdriver.studio.backend import ApiError
        doc = self._load(subject_id)
        to = str(body.get("to") or "")
        if "/" in to:
            target = to
        else:
            try:
                other = self.store.load(to)
            except (KeyError, ValueError):
                raise ApiError(400, f"no subject {to}") from None
            target = f"{other['type']}/{to}"
        try:
            return data_mod.add_link(self.store, doc["type"], subject_id,
                                     str(body.get("rel") or ""), target,
                                     props=body.get("props"), by=body.get("by"),
                                     about=body.get("about"), phase=body.get("phase"),
                                     from_kind=bool(body.get("from_kind")),
                                     to_kind=bool(body.get("to_kind")),
                                     participation=body.get("participation"))
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None

    def mark(self, subject_id: str, body: dict) -> dict:
        from depthdriver.studio.backend import ApiError
        reason = str(body.get("reason") or "").strip()
        if not reason:
            raise ApiError(400, "reason is required")
        return self.store.mark_hard(subject_id, reason)

    def clear_flag(self, subject_id: str, body: dict) -> dict:
        from depthdriver.studio.backend import ApiError
        kind, reason = body.get("kind"), str(body.get("reason") or "")
        if kind not in ("hard", "soft"):
            raise ApiError(400, "kind is hard or soft")
        try:
            return self.store.clear_flag(subject_id, kind=kind, reason=reason, all_soft=bool(body.get("all")))
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
