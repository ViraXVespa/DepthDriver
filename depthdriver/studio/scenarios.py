"""The scenario door's backend family, split out of studio/backend.py
(#680): the scenario catalog the studio lists and searches, one
scenario's resolve report and Apply preview sheet, and applying a
scenario through the backend's store — together with the style-lock
LoRA setter and its practice stub, which sat inside the section's
banner span with no banner of their own and moved with it unchanged.

The methods live on ScenariosMixin and Backend composes it, so the
routes and the practice backend's overrides meet exactly where they
always did. ApiError is imported inside the methods that raise or
catch it, the way studio/hardware.py does it: backend imports this
module at its top level, so a module-level import back would be a
cycle.
"""

from __future__ import annotations


class ScenariosMixin:
    """The scenarios surface of the studio backend, held as a mixin so
    backend.py stays the one façade (Backend, ApiError, NotWired) while
    this surface's methods live in their own module, unchanged."""

    def _scenario_marks(self) -> dict:
        from depthdriver.studio.backend import ApiError
        try:
            return self.marks()
        except ApiError:
            # marks() turns a damaged file into ApiError. The scenario
            # door degrades to no marks instead of answering 500.
            return {}

    def scenarios(self) -> dict:
        """The scenario catalog for the studio: summaries plus broken files."""
        from depthdriver.catalog import scenarios as scenarios_mod

        found = scenarios_mod.list_scenarios(self.game.root)
        return {"scenarios": [scenarios_mod.scenario_summary(s) for s in found["scenarios"]],
                "broken": found["broken"]}

    def _get_scenario(self, scenario_id: str):
        from depthdriver.catalog import scenarios as scenarios_mod
        from depthdriver.studio.backend import ApiError

        scenario = scenarios_mod.get_scenario(self.game.root, scenario_id)
        if scenario is None:
            raise ApiError(404, f"no scenario {scenario_id!r} — see the scenarios DepthDriver can list")
        return scenarios_mod, scenario

    def scenario_report(self, scenario_id: str) -> dict:
        """One scenario with its resolve report, the same report every surface reads."""
        from depthdriver.catalog import scenarios as scenarios_mod

        _, scenario = self._get_scenario(scenario_id)
        report = scenarios_mod.resolve_scenario(self.game, scenario, profile=self.profile,
                                                 marks=self._scenario_marks(), active_pack=self.active_pack())
        return {**report, "scenario": scenarios_mod.public_scenario(scenario)}

    def find_scenarios(self, query: str) -> dict:
        """Up to three matches for the words, each with its resolve report."""
        from depthdriver.catalog import scenarios as scenarios_mod

        matches = scenarios_mod.find_scenarios(self.game, str(query or ""), profile=self.profile,
                                               marks=self._scenario_marks(), active_pack=self.active_pack())
        return {"matches": matches}

    def scenario_preview(self, scenario_id: str, body: dict) -> dict:
        """The Apply preview sheet's data: every file and subject, conflicts as choices."""
        from depthdriver.studio.backend import ApiError
        scenarios_mod, scenario = self._get_scenario(scenario_id)
        name = str(body.get("name") or "").strip()
        if not name:
            raise ApiError(400, "Give the new subject a name first.")
        return scenarios_mod.plan_apply(self.game, scenario, name, keep_mine=bool(body.get("keep_mine")))

    def apply_scenario(self, scenario_id: str, body: dict) -> dict:
        """Apply a scenario through this backend's store (the practice store in practice mode)."""
        from depthdriver.studio.backend import ApiError
        scenarios_mod, scenario = self._get_scenario(scenario_id)
        name = str(body.get("name") or "").strip()
        if not name:
            raise ApiError(400, "Give the new subject a name first.")
        try:
            return scenarios_mod.apply_scenario(self.game, self.store, scenario, name,
                                                keep_mine=bool(body.get("keep_mine")))
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None

    def set_style_loras(self, body: dict) -> dict:
        """Set the project-wide style lock's LoRAs: the project's [style] loras in real mode, a practice pick otherwise."""
        from depthdriver.config.load import set_style_loras as write_loras
        from depthdriver.config.load import validate_loras

        loras = validate_loras(body.get("loras"))
        if self.simulated:
            self._set_practice_loras(loras)
        else:
            write_loras(self.game.root, loras)
            self.game.config.setdefault("style", {})["loras"] = loras
        return {"registry": self.registry()}

    def _set_practice_loras(self, loras: list[dict]) -> None:
        from depthdriver.studio.backend import ApiError
        raise ApiError(400, "style lock LoRAs are not set up here")
