"""The Verify screen's pending checks, split out of studio/marks.py
(DD #2023): what nobody has marked Working or Broken yet, in plain
words, with each group's marked/total counted over the same sets the
rows come from.

The method lives on VerifyMixin and MarksMixin composes it, so the
routes and the practice backend meet exactly where they always did.
The family's names come from their true homes — the catalog, chain,
flow and roadmap modules, and the not-proven lists.
"""

from __future__ import annotations

from depthdriver import shipcatalog as catalog
from depthdriver import chain
from depthdriver.core import roadmap
from depthdriver import flow
from depthdriver.notproven import VERIFY_NOT_PROVEN, not_proven

# What one workflow kind makes, in the words the Verify screen uses (the one
# map lives with the catalog; the studio borrows it from there).
KIND_WORDS = catalog.KIND_WORDS


class VerifyMixin:
    """The Verify screen's pending-checks surface of the studio
    backend, held as a mixin MarksMixin composes, unchanged."""

    def verify(self) -> dict:
        """Pending checks for the Verify screen: saved workflows and this project's step actions nobody has
        marked Working or Broken yet, each in plain words (what it is, what to do, what to look for).
        Each row carries a `group` (the setup kind for workflows, the type and step for actions,
        "Step kinds" for kinds) so the screen can fold the long list into sections.
        `checked` counts the ones already marked, so the screen can say "X of Y marked".
        A workflow whose file is missing is not a check to run — there is nothing to run —
        but it is still counted in its group's total and named in `missing`, so the totals
        never claim a group fully marked while one of its setups is absent.
        `plan` holds the repo plan items waiting for someone with the hardware to confirm (status
        pending-verification in design/roadmap.yaml): the studio cannot mark those, they are confirmed by updating
        the plan, so they carry no mark buttons — only the words. Today that list is empty.
        `groups` carries each group's own marked/total for the screen's group summaries, counted
        here over the same sets the rows come from, and each pending row carries a `note`: the one
        special thing about it (a setup's LoRA note, an action's not-set-up note), or empty."""
        marks = self.marks()
        wf_marks, act_marks = marks.get("workflows", {}), marks.get("actions", {})
        pending, missing, checked = [], [], 0
        group_counts: dict = {}

        def count(group: str, marked: bool) -> None:
            g = group_counts.setdefault(group, {"marked": 0, "total": 0})
            g["total"] += 1
            if marked:
                g["marked"] += 1

        for w in catalog.workflows():
            group = KIND_WORDS.get(w["kind"], w["kind"])
            state = (wf_marks.get(w["id"]) or {}).get("state")
            if state in ("working", "broken"):
                checked += 1
                count(group, True)
                continue
            if catalog.workflow_file_state(w) == "missing":
                count(group, False)
                missing.append({"scope": "workflows", "key": w["id"], "kind": "workflow", "title": w["label"],
                                "group": group,
                                "about": "This setup has no saved workflow file, so there is nothing to run yet.",
                                "how": "Save the setup's workflow file, and it becomes a check to run here."})
                continue
            note = ("It takes a LoRA from the style lock, so run it with a LoRA the lock names "
                    "and check the look carries." if "DD:lora" in (w.get("inputs") or []) else "")
            count(group, False)
            pending.append({"scope": "workflows", "key": w["id"], "kind": "workflow", "title": w["label"],
                            "group": group,
                            "about": "",
                            "specs": (w.get("models") or {}).get("plain") or "",
                            "note": note,
                            "how": f"Run a step that uses {w['label']} once, look at what it makes, then say if it worked."
                            + (f" {note}" if note else "")})
        acts = catalog.actions()
        for t in self.game.type_ids():
            for st in flow.plan(self.game, t):
                where = f"{self.game.types[t]['label']} > {st['label']}"
                for a in st["actions"]:
                    key = f"{t}/{st['id']}/{a}"
                    state = (act_marks.get(key) or {}).get("state")
                    if state in ("working", "broken"):
                        checked += 1
                        count(where, True)
                        continue
                    spec = acts.get(a) or {}
                    if not spec.get("wired"):
                        base = ("Not set up yet in real mode, so it cannot be confirmed there. "
                                "In practice mode it runs with made-up results")
                        note = base + "."
                        how = base + ": run it from the step and check the result looks right."
                    elif spec.get("inputs"):
                        note = ""
                        how = f"Run it from the step ({spec['inputs']}) and check the result looks right."
                    else:
                        note = ""
                        how = "Run it from the step and check the result looks right."
                    count(where, False)
                    pending.append({"scope": "actions", "key": key, "kind": "action", "group": where,
                                    "title": f"{spec.get('label', a)} on {where}",
                                    "about": spec.get("about", ""), "note": note, "how": how})
        kind_marks = marks.get("kinds", {})
        all_kinds = chain.kinds()
        used, places = {}, {}
        for t in self.game.type_ids():
            for st in flow.plan(self.game, t):
                where = f"{self.game.types[t]['label']} > {st['label']}"
                for a in st["actions"]:
                    kind = chain.kind_of(a)
                    used.setdefault(kind, all_kinds[kind])
                    if where not in places.setdefault(kind, []):
                        places[kind].append(where)
        for kind, spec in sorted(used.items()):
            state = (kind_marks.get(kind) or {}).get("state")
            if state in ("working", "broken"):
                checked += 1
                count("Step kinds", True)
                continue
            named = places.get(kind, [])
            about = "Used on " + ", ".join(named[:3]) + (f" and {len(named) - 3} more" if len(named) > 3 else "")
            count("Step kinds", False)
            pending.append({"scope": "kinds", "key": kind, "kind": "kind", "group": "Step kinds",
                            "title": spec["label"],
                            "about": about, "note": "",
                            "how": f"Run a step that uses {spec['label']} once, look at what it makes, then say if it worked."})
        plan = [{"key": i["id"], "title": i["title"], "about": i["want"],
                 "how": "Needs the real hardware to run or confirm. Confirm it by updating the plan in the repo."}
                for i in roadmap.open_items() if i["status"] == "pending-verification"]
        return {"checked": checked, "pending": pending, "missing": missing,
                "total": checked + len(pending) + len(missing), "plan": plan,
                "groups": group_counts,
                "notProven": not_proven(VERIFY_NOT_PROVEN),
                "new_reports": self.feedback_new_count()}
