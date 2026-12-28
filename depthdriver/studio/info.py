"""The backend's info surface, split out of studio/backend.py (#680):
the /info payload — the project's types with their step plans, the
command catalog and its action labels, the model registry, the
setting keys and adjust fields, the roles, the canvas and the views,
where the store, status, build and wip files live, and the reader's
own name and profile.

The method lives on InfoMixin and Backend composes it, so callers meet
it exactly where they always did. Three of its names stay read through
the backend module, imported inside the method, the way
studio/hardware.py does it: backend imports this module at its top
level, so a module-level import back would be a cycle — and
SETTING_KEYS and VIEWS stay defined in backend.py (the catalog-forms
tests read the setting lists on the backend module, and the view
helpers still use VIEWS), while who stays read through the backend
module, where the studio's tests patch it. The rest comes from its
true homes: the core flow, catalog and profiles modules, and the store
backends' db_path_for.
"""

from __future__ import annotations

from depthdriver import shipcatalog as catalog
from depthdriver import flow, hwprofiles as profiles
from depthdriver.core.backends import db_path_for


class InfoMixin:
    """The info surface of the studio backend, held as a mixin so
    backend.py stays the one façade (Backend, ApiError, NotWired)
    while this surface's method lives in its own module, unchanged."""

    def info(self) -> dict:
        from depthdriver.studio.backend import SETTING_KEYS, VIEWS, who

        types = self.game.type_ids()
        # Use gating (issue #1780): the actions this project does not
        # use are absent from the plan and the command catalog the page
        # reads, and the destinations a switched-off use owns are
        # named for the shell to leave out of its map.
        hidden = self.hidden_actions()
        return {
            "simulated": self.simulated,
            "game": self.game.name,
            "types": types,
            "type_meta": {t: {"label": self.game.types[t]["label"], "note": self.game.types[t].get("note", ""),
                              "flag_linked": self.game.flag_linked(t)} for t in types},
            "commands": {a: row for a, row in self.commands.items() if a not in hidden},
            "steps": {t: [{**row, "actions": [a for a in row["actions"] if a not in hidden]}
                          for row in flow.plan(self.game, t)] for t in types},
            "hidden_destinations": self.hidden_destinations(),
            "action_labels": flow.action_labels(),
            "registry": self.registry(),
            "setting_keys": list(SETTING_KEYS),
            "adjust_fields": catalog.adjust_fields(),
            "roles": sorted((self.game.checks.get("roles") or {})),
            "role_about": {r: str(role.get("about") or "") for r, role in
                           (self.game.checks.get("roles") or {}).items() if isinstance(role, dict)},
            "canvas": int(self.game.export["canvas_px"]),
            "views": list(VIEWS),
            "store_root": self.rel(self.layout.subjects),
            "status_file": self.rel(self.layout.status) if self.store.backend.kind == "files"
                           else self.rel(db_path_for(self.game, self.layout)),
            "build_file": self.rel(self.layout.build),
            "wip_root": self.rel(self.layout.wip),
            "protect": self.game.protect,
            "reserved": self.game.reserved,
            "me": who(),
            "profile": profiles.summary(self.profile, self.host),
        }
