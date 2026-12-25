"""Coverage, split out of studio/backend.py (#680): the payload
behind the Coverage page — every slot in the project's plan, the state
the page renders for it, and which slots still stand open.

The method lives on CoverageMixin and Backend composes it, so the
route meets it exactly where it always did. The method reads only
its own backend's store and simulated flag, so nothing is imported
back from backend.py and no name travels with the move.
"""

from __future__ import annotations


class CoverageMixin:
    """The coverage surface of the studio backend, held as a mixin so
    backend.py stays the one façade (Backend, ApiError, NotWired)
    while this surface's method lives in its own module, unchanged."""

    def coverage(self) -> dict:
        doc = self.store.coverage()
        subjects = {r["id"] for r in self.store.list_subjects()}

        def view(s: dict) -> dict:
            # The state the Coverage page renders (§7.9): Sent once one
            # made here has gone to the game; In progress while a subject
            # stands in the slot; Empty until then. A slot whose send no
            # longer matches its record reads Out of date (the `stale`
            # state's word) until it is sent again (#1955).
            state = "stale" if s.get("stale") else "sent" if s["exported"] else "in_progress" if s["id"] in subjects else "empty"
            return {**s, "subject": s["id"] in subjects, "state": state}

        return {"slots": doc["slots"], "open": doc["open"], "simulated": self.simulated,
                "missing": [view(s) for s in doc["missing"]],
                "all": [view(s) for s in doc["all"]]}
