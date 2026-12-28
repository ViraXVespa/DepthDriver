"""The generation server at a glance, split out of studio/backend.py
(#680): what ComfyUI is up to right now for the header ticker, and
the Build page's registry — the workflows, actions and steps with
their gaps and seams, the model picks behind them and the pick
setter.

The methods live on ServerStatusMixin and Backend composes it, so
the routes and the practice backend's overrides meet exactly where
they always did. ApiError is imported inside the methods that raise
it, the way studio/hardware.py does it: backend imports this module
at its top level, so a module-level import back would be a cycle.
The catalog, the flow plans and the machine profiles come from
depthdriver.core and the style packs from depthdriver.style, their
true homes; the packs alias (packs_mod) was read only by this
section, so backend's import of it went with the move. The registry
reads the smoke states through self: the smoke family stays in
backend.py, and the composed class resolves the call as before.
"""

from __future__ import annotations

import time

from depthdriver import shipcatalog as catalog
from depthdriver import flow, hwprofiles as profiles
from depthdriver.style import packs as packs_mod


class ServerStatusMixin:
    """The generation-server surface of the studio backend, held as a
    mixin so backend.py stays the one façade (Backend, ApiError,
    NotWired) while this surface's methods live in their own module,
    unchanged."""

    def comfy_status(self) -> dict:
        """What ComfyUI is up to right now, for the header ticker: the server's
        own queue, read through the same client every run uses. One of
        practice (this studio never reaches a real server), down (the server
        did not answer), idle, or working — with how many prompts are waiting.
        The read is cached for a few seconds: the header polls on a beat, and
        the server should hear about it at most that often."""
        if self.simulated:
            return {"state": "practice"}
        now = time.monotonic()
        if self._comfy_cache and now - self._comfy_cache[0] < 4:
            return self._comfy_cache[1]
        client = self.comfy_client
        if client is None:
            from depthdriver.comfy.client import Client

            client = Client.from_host(self.host, None)
        ids = client.queue_ids()
        if ids is None:
            out: dict = {"state": "down"}
        else:
            running, pending = ids
            out = {"state": "working" if running else "idle", "waiting": len(pending)}
        self._comfy_cache = (now, out)
        return out

    def registry(self) -> dict:
        """What the Build page reads: workflows, actions, steps with gaps, project seams."""
        actions = {a: {"label": s["label"], "wired": bool(s.get("wired")), "recipe": bool(s.get("recipe")), "inputs": s.get("inputs", ""),
                       "setup": self.setup_for(s.get("workflow_kind")), "port": s.get("port")} for a, s in catalog.actions().items()}
        smoke = self.smoke_states()
        setups = {w["id"]: {"label": w["label"], "models": (w.get("models") or {}).get("plain", ""), "kind": w["kind"],
                            "file_state": catalog.workflow_file_state(w), "port": w.get("port"), "heavy": bool(w.get("heavy")),
                            "fit": profiles.fit(self.profile, w), "family": w["family"],
                            "smoke": smoke.get(w["id"]),
                            "lora": "DD:lora" in (w.get("inputs") or [])}
                  for w in catalog.workflows()}
        types = {}
        for t in self.game.type_ids():
            rows = []
            for st in flow.plan(self.game, t):
                acts = []
                for a in st["actions"]:
                    ok, seam = flow.available(self.game, a, t, st["id"], self.simulated)
                    acts.append({"id": a, "ok": ok, "seam": seam, "wired": actions[a]["wired"],
                                 "recipe": f"{t}/{st['id']}" if actions[a]["recipe"] else None})
                rows.append({"id": st["id"], "label": st["label"], "actions": acts, "open": st.get("open_question")})
            types[t] = {"label": self.game.types[t]["label"], "steps": rows}
        picks = {}
        for kind in profiles.KINDS:
            wid, by = self._pick(kind)
            if wid:
                picks[kind] = {"id": wid, "by": by}
        pack = self.active_pack()
        return {"setups": setups, "actions": actions, "types": types, "seams": self.game.seams, "picks": picks,
                "recipes_ready": sorted(self.game.recipes), "loras": self.lock_loras(),
                "packs": packs_mod.list_packs(self.game.root),
                "pack": packs_mod.public_pack(pack) if pack else None}

    def model_picks(self) -> dict:
        """The project's [models] picks, with practice-mode picks overlaid (None clears one)."""
        picks = dict(self.game.models)
        for kind, wid in self._practice_models().items():
            if wid is None:
                picks.pop(kind, None)
            else:
                picks[kind] = wid
        return picks

    def _practice_models(self) -> dict:
        return {}

    def set_model(self, body: dict) -> dict:
        """Pick the workflow for one kind: the project's [models] pick in real mode, a practice pick otherwise."""
        from depthdriver.studio.backend import ApiError

        kind = str(body.get("kind") or "")
        wid = str(body.get("workflow") or "") or None
        if kind not in profiles.KINDS:
            raise ApiError(400, f"unknown model kind {kind!r}")
        if wid is not None:
            w = catalog.workflow(wid)
            if w is None:
                raise ApiError(400, f"no model setup {wid!r}")
            if w["kind"] != kind:
                raise ApiError(400, f"{w['label']} makes {w['kind']}, not {kind}")
        if self.simulated:
            self._set_practice_model(kind, wid)
        else:
            from depthdriver.config.load import set_model_pick

            set_model_pick(self.game.root, kind, wid)
            models = self.game.config.setdefault("models", {})
            if wid is None:
                models.pop(kind, None)
            else:
                models[kind] = wid
        return {"registry": self.registry()}

    def _set_practice_model(self, kind: str, wid: str | None) -> None:
        from depthdriver.studio.backend import ApiError

        raise ApiError(400, "model picks are not set up here")

    def _pick(self, kind: str | None) -> tuple[str | None, str]:
        """The pick ladder as the studio speaks it (issue #1820): the
        project's [models] pick, then the active pack's declared setup
        for the kind, then this machine's profile, then the catalog —
        the same ladder the run path's `choose` walks, minus the step's
        own model, which is a run's word, not a surface's."""
        picks = self.model_picks()
        setup = packs_mod.setup_for(self.active_pack(), kind) if kind else None
        tiers = [("game", picks.get(kind)), ("pack", (setup or {}).get("workflow"))]
        return profiles.pick_tiered(kind, tiers, self.profile, picks)

    def setup_for(self, kind: str | None) -> str | None:
        """The workflow an action of this kind uses: the project's [models] pick, else the pack's declared setup, else this machine's profile, else the first of that kind."""
        return self._pick(kind)[0]
