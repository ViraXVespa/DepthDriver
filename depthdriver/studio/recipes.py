"""The Build page's recipe door backend family, split out of
studio/backend.py (#680): one step's default recipe for the
viewer/editor sheet and saving it back, together with the style-lock
LoRA and pack methods that sat inside the section's banner span with
no banner of their own — the project-wide lock's LoRAs and a type's
effective LoRAs, the pack in force and setting it — moved with it
unchanged.

The methods live on RecipesMixin and Backend composes it, so the
routes meet exactly where they always did. ApiError is imported inside
the methods that raise it, the way studio/hardware.py does it: backend
imports this module at its top level, so a module-level import back
would be a cycle.
"""

from __future__ import annotations

from pathlib import Path

from depthdriver.core import flow
from depthdriver.style import packs as packs_mod


class RecipesMixin:
    """The recipes surface of the studio backend, held as a mixin so
    backend.py stays the one façade (Backend, ApiError, NotWired) while
    this surface's methods live in their own module, unchanged."""

    def _recipe_source(self, type_id: str, step: str) -> Path | None:
        """The file a recipe read comes from, or None when the step has none.
        Real mode reads the project's own recipe file; practice mode reads its
        own saved copy first and falls back to the project's file."""
        from depthdriver.config.load import recipe_file

        real = recipe_file(self.game, type_id, step)
        if self.simulated:
            mine = self._practice_recipe_file(type_id, step)
            if mine.is_file():
                return mine
        return real if real.is_file() else None

    def _practice_recipe_file(self, type_id: str, step: str) -> Path:
        """Practice mode's own recipe copies, under the practice store root —
        a practice save never touches the project's real recipe files (the
        _set_practice_model pattern)."""
        return self.layout.subjects.parent / "recipes" / type_id / f"{step}.yaml"

    def recipe(self, type_id: str, step: str) -> dict:
        """One step's default recipe, for the viewer/editor sheet: the file's
        contents in plain words (the words, the model pick, the counts of the
        parts the sheet does not edit), the raw YAML the editor works on, and
        the step's action labels — a missing recipe's sheet says what the
        step's actions would fill it with. A step or type the project does not
        have is a 404 in words."""
        from depthdriver import yamlio
        from depthdriver.config.load import recipe_file
        from depthdriver.studio.backend import ApiError

        if type_id not in self.game.types:
            raise ApiError(404, f"This project has no type {type_id!r}.")
        if step not in self.game.steps(type_id):
            raise ApiError(404, f"{type_id} has no step {step!r}.")
        spec = self.game.step_spec(type_id, step)
        hidden = self.hidden_actions()
        actions = [{"id": a, "label": (self.commands.get(a) or {}).get("label") or a}
                   for a in self.offered_actions({"id": step, "actions": spec.get("actions") or [], "needs": spec.get("needs")}, hidden, type_id)]
        source = self._recipe_source(type_id, step)
        out: dict = {"type": type_id, "step": step,
                     "type_label": self.game.types[type_id]["label"],
                     "step_label": flow.label(self.game, type_id, step),
                     "path": self.rel(recipe_file(self.game, type_id, step)),
                     "actions": actions, "exists": source is not None,
                     "simulated": self.simulated}
        if source is None:
            return out
        try:
            doc = yamlio.load(source)
            text = source.read_text(encoding="utf-8")
        except Exception as exc:  # a damaged file is read as words, not a crash
            raise ApiError(500, f"The recipe file cannot be read: {exc}") from None
        if not isinstance(doc, dict):
            raise ApiError(500, "The recipe file is not a recipe: it does not hold a set of named settings.")
        out.update({"text": text, "prompt": doc.get("prompt") or "",
                    "negative": doc.get("negative") or "",
                    "role": doc.get("role"), "model": doc.get("model"),
                    "ops": len(doc.get("ops") or []),
                    "views": sorted((doc.get("views") or {}).keys()),
                    "prepare": len(doc.get("prepare") or []),
                    "sheet": bool(doc.get("sheet"))})
        return out

    def save_recipe(self, type_id: str, step: str, body: dict) -> dict:
        """Save one recipe from the editor: the YAML text the sheet sends is
        parsed and written through the generation backend's recipe loading
        (config.load.save_recipe — the recipe schema plus the ops-chain
        checks). A recipe that would not load is refused with the reasons in
        words and the file is left exactly as it was."""
        import yaml

        from depthdriver import yamlio
        from depthdriver.config.load import save_recipe as write_recipe
        from depthdriver.studio.backend import ApiError

        text = body.get("text")
        if not isinstance(text, str) or not text.strip():
            raise ApiError(400, "The recipe is empty — there is nothing to save.")
        try:
            doc = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            raise ApiError(400, f"The recipe cannot be saved: the YAML does not parse — {exc}") from None
        target = self._practice_recipe_file(type_id, step) if self.simulated else None
        try:
            write_recipe(self.game, type_id, step, doc, path=target)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        self.write_build()
        return {"recipe": self.recipe(type_id, step), "build": self.build(),
                "text": yamlio.dumps(doc)}

    def lock_loras(self) -> list[dict]:
        """The project-wide style lock's LoRAs, with the practice overlay in practice mode."""
        from depthdriver.config.load import normalize_loras

        practice = self._practice_loras()
        if practice is not None:
            return normalize_loras(practice)
        return normalize_loras((self.game.config.get("style") or {}).get("loras"))

    def _practice_loras(self) -> list[dict] | None:
        return None

    def effective_loras(self, type_id: str) -> list[dict]:
        """The style lock's LoRAs for one type: the project-wide lock plus the type's own (extend, or replace), plus the pack's."""
        from depthdriver.config.load import normalize_loras

        style = self.game.config.get("style") or {}
        over = (style.get("types") or {}).get(type_id) or {}
        replace = over.get("mode") == "replace"
        base = [] if replace and over.get("loras") else self.lock_loras()
        pack_loras = [] if replace and over.get("loras") else list((self.active_pack() or {}).get("loras") or [])
        return normalize_loras(list(base) + list(over.get("loras") or []) + pack_loras)

    def active_pack_ref(self) -> str | None:
        """The pack reference in force: the practice pick in practice mode, else the project's [style] pack."""
        practice = self._practice_pack()
        if practice is not None:
            return practice.get("pack")
        return (self.game.config.get("style") or {}).get("pack")

    def active_pack(self) -> dict | None:
        """The pack in force, resolved — None when the project names none, or when the named pack is gone."""
        ref = self.active_pack_ref()
        if not ref:
            return None
        try:
            return packs_mod.resolve_pack(self.game.root, ref)
        except ValueError:
            return None

    def _practice_pack(self) -> dict | None:
        return None

    def set_pack(self, body: dict) -> dict:
        """Set the project-wide style pack: the project's [style] pack in real mode, a practice pick otherwise."""
        from depthdriver.config.load import set_style_pack as write_pack
        from depthdriver.studio.backend import ApiError

        ref = body.get("pack")
        if ref:
            try:
                pack = packs_mod.resolve_pack(self.game.root, ref)
            except ValueError as exc:
                raise ApiError(400, str(exc)) from None
            if pack is None:
                raise ApiError(400, f"no pack {ref!r} — see the packs DepthDriver can list")
        else:
            ref = None
        if self.simulated:
            self._set_practice_pack(ref)
        else:
            write_pack(self.game.root, ref)
            self.game.config.setdefault("style", {})["pack"] = ref
            self.game.pack = packs_mod.resolve_pack(self.game.root, ref) if ref else None
        # The warnings belong where the pack is chosen: a palette-snapping
        # pack on a game with no palette runs without its snap step (#1933),
        # and a pack step whose kind a type already has stands beside the
        # type's own step, flagged, neither dropped (#1905).
        warnings = packs_mod.missing_palette_warnings(self.active_pack(), self.game)
        warnings += packs_mod.overlap_warnings(self.active_pack(), self.game)
        return {"registry": self.registry(), "warnings": warnings}

    def _set_practice_pack(self, ref: str | None) -> None:
        from depthdriver.studio.backend import ApiError

        raise ApiError(400, "style packs are not set up here")
